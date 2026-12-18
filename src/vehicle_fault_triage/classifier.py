from __future__ import annotations

import csv
import re
from pathlib import Path

from pydantic import ValidationError

from vehicle_fault_triage.models import (
    AlertCode,
    FIX_PATH_ACTIONS,
    FaultMessage,
    FixPath,
    RejectedRecord,
    SAFETY_ALERT_CODES,
    TriageBatchResult,
    TriageDecision,
    UrgencyTag,
)

DEFAULT_BATCH_CSV = (
    Path(__file__).resolve().parents[2]
    / "data"
    / "Overnight Fault Message Batch (16 November 2026).csv"
)

# Clauses where the customer explicitly states brakes/steering are normal (prevents false positives).
_NEGATED_SAFETY_RE = re.compile(
    r"(?:"
    r"\b(?:the\s+)?brakes?\s+(?:and\s+steers?\s+)?(?:feel|are)\s+(?:completely\s+)?(?:normal|fine|just\s+the\s+same(?:\s+as\s+always)?)"
    r"|\bbrakes?\s+and\s+steers?\s+exactly\s+as\s+before\b"
    r"|\b(?:the\s+)?(?:pedal\s+and\s+)?steering\s+(?:is|feels?)\s+(?:completely\s+)?(?:normal|fine)\b"
    r"|\bsteers?\s+(?:completely\s+)?(?:normal|fine)\b"
    r")",
    re.IGNORECASE,
)

# Wiper-only grinding clauses (alarmed tone about wipers must not trigger brake grinding override).
_WIPER_GRINDING_RE = re.compile(
    r"\bwiper(?:\s+arm|\s+blade)?s?\b[^.!?]*\bgrind(?:ing|s)?\b"
    r"|\bgrind(?:ing|s)?\b[^.!?]*\b(?:when\s+(?:it|the\s+arm|the\s+wipers?)\s+(?:parks?|swings?\s+down\s+to\s+park)|wiper)\b",
    re.IGNORECASE,
)

# Safety override patterns (brakes, ABS, stability control, steering — even when code is NONE).
_SAFETY_TEXT_RULES: tuple[tuple[str, re.Pattern[str]], ...] = (
    (
        "ABS or stability control issue mentioned in message",
        re.compile(
            r"\b(?:abs|esp|stability\s+(?:control|warning|light)|traction\s+(?:control|warning|light))\b",
            re.IGNORECASE,
        ),
    ),
    (
        "brake or pedal fault mentioned in message",
        re.compile(
            r"(?:"
            r"\b(?:brake\s+pedal|brakes?|pedal)\b[^.!?]*\b(?:soft(?:er)?|spongy|sink(?:s|ing)?|floor|long|bite(?:s|ing)?|grind(?:ing|s)?|scrap(?:ing|e)|shudder|grab(?:s|by)?|pull(?:s|ing)?|tug(?:s|ging)?|drift(?:s|ing)?|uneven|feel(?:s)?\s+(?:a\s+bit\s+)?off|warning|fluid|press\s+(?:further|harder)|stopping\s+takes)\b"
            r"|\b(?:soft(?:er)?|spongy|sinking|grinding|grabby)\s+(?:brake\s+)?pedal\b"
            r"|\bpedal\s+goes\s+(?:soft|long|to\s+(?:the\s+)?floor)\b"
            r"|\bgrind(?:ing|s)?\b[^.!?]*\b(?:when\s+(?:i\s+)?stop|when\s+stopping|at\s+(?:the\s+)?(?:traffic\s+|red\s+)?lights?|through\s+(?:the\s+)?(?:brake\s+)?pedal|front\s+wheels?\s+when)\b"
            r")",
            re.IGNORECASE,
        ),
    ),
    (
        "pulling or drifting while braking/stopping mentioned in message",
        re.compile(
            r"(?:"
            r"\b(?:pull(?:s|ing)?|tug(?:s|ging)?|drift(?:s|ing)?)\b[^.!?]*\b(?:when\s+(?:i\s+)?(?:brake|braking|stop|stopping|slow\s+down)|under\s+braking|on\s+stops?|at\s+(?:the\s+)?(?:lights?|stops?|junctions?)|to\s+a\s+(?:stop|halt))\b"
            r"|\bwhen\s+(?:i\s+)?(?:brake|braking|stop|stopping|slow\s+down)\b[^.!?]*\b(?:pull(?:s|ing)?|tug(?:s|ging)?|drift(?:s|ing)?|shudder\s+through\s+(?:the\s+)?wheel)\b"
            r")",
            re.IGNORECASE,
        ),
    ),
    (
        "steering fault mentioned in message",
        re.compile(
            r"(?:"
            r"\bsteering(?:\s+wheel)?\b[^.!?]*\b(?:heavy|heavier|stiff|loose|wobble(?:s|ing)?|shimmy|jerk(?:s|ing)?|catch(?:es|ing)?|pull(?:s|ing)?|tug(?:s|ging)?|uneven|odd|off(?:-|\s)?cent(?:re|er)|assist|fault|warning|chime|shudder)\b"
            r"|\b(?:stiff|heavy|loose)\s+steering\b"
            r"|\bwheel\s+(?:shimmy|wobble(?:s)?|tug(?:s|ging)?)\b"
            r"|\b(?:car\s+)?pulls?\s+(?:gently\s+)?to\s+the\s+(?:left|right)\s+on\s+a\s+straight\b"
            r")",
            re.IGNORECASE,
        ),
    ),
)

_SOON_CODES: frozenset[AlertCode] = frozenset({AlertCode.CP_A004, AlertCode.UI_A004})

_SOON_TEXT_RE = re.compile(
    r"\b(?:"
    r"charge\s+port|charging\s+door|stopped\s+charging|stops?\s+at\s+\d+\s*percent|"
    r"slow\s+charging|charges?\s+noticeably\s+slower|supercharger|"
    r"screen\s+(?:reboot|restart)|brightness\s+keeps?\s+flicker|"
    r"phone\s+key|key\s+card|door\s+handle\s+sticks?|door\s+chime|"
    r"coolant\s+smell|burnt\s+smell|defrost|seat\s+heater\s+(?:seems\s+)?stuck\s+on|"
    r"suspension|pothole|bouncy\s+ride|tyre\s+pressure|tire\s+pressure|wheel\s+bearing|"
    r"clunk|knock\s+from\s+the\s+back|thump\s+from|hum\s+from"
    r")\b",
    re.IGNORECASE,
)

_SELF_SERVICE_TEXT_RE = re.compile(
    r"\b(?:"
    r"range\s+(?:drop|dropped|dropping|worry|estimate|is\s+lower|fell|coming\s+in\s+well\s+short)|"
    r"cold\s+snap|preconditioning|mileage\s+check|odometer|"
    r"app\s+(?:will\s+not|keeps?|login|shows\s+stale)|password\s+screen|sign\s+in\s+again|"
    r"delivery\s+screen|profile\s+setup|set\s+up\s+the\s+new\s+screen"
    r")\b",
    re.IGNORECASE,
)


def _strip_false_positive_clauses(text: str) -> str:
    cleaned = _NEGATED_SAFETY_RE.sub(" ", text)
    cleaned = _WIPER_GRINDING_RE.sub(" ", cleaned)
    return cleaned


def _detect_safety_override(message: FaultMessage) -> str | None:
    combined = f"{message.message_subject}. {message.message_text}"
    cleaned = _strip_false_positive_clauses(combined)
    for reason, pattern in _SAFETY_TEXT_RULES:
        if pattern.search(cleaned):
            return reason
    return None


def _build_decision(
    message: FaultMessage,
    urgency_tag: UrgencyTag,
    fix_path: FixPath,
    reason: str,
    *,
    safety_override_triggered: bool = False,
) -> TriageDecision:
    return TriageDecision(
        message_id=message.message_id,
        vehicle_alert_code=message.vehicle_alert_code,
        urgency_tag=urgency_tag,
        fix_path=fix_path,
        fix_action=FIX_PATH_ACTIONS[fix_path],
        reason=reason,
        safety_override_triggered=safety_override_triggered,
    )


def triage_message(message: FaultMessage) -> TriageDecision:
    """Classify a validated FaultMessage into one of 3 urgency tags and 4 fix paths."""
    # 1. Six safety alert codes always route to safety_urgent.
    if message.vehicle_alert_code in SAFETY_ALERT_CODES:
        return _build_decision(
            message,
            UrgencyTag.SAFETY_URGENT,
            FixPath.SAFETY_HOLD_PRIORITY_BAY,
            f"Safety alert code {message.vehicle_alert_code.value} (brake/stability/steering).",
            safety_override_triggered=False,
        )

    # 2. Override rule: any brake, ABS, stability control, or steering fault is safety_urgent,
    #    even when vehicle_alert_code is NONE or the customer sounds calm.
    override_reason = _detect_safety_override(message)
    if override_reason is not None:
        return _build_decision(
            message,
            UrgencyTag.SAFETY_URGENT,
            FixPath.SAFETY_HOLD_PRIORITY_BAY,
            f"Safety override: {override_reason}.",
            safety_override_triggered=True,
        )

    combined = f"{message.message_subject}. {message.message_text}"

    # 3. Soon: drivable, but impairs daily usability/reliability or could escalate if ignored.
    if message.vehicle_alert_code in _SOON_CODES:
        return _build_decision(
            message,
            UrgencyTag.SOON,
            FixPath.REMOTE_CHECK_NEAR_TERM_BOOKING,
            f"Functional alert code {message.vehicle_alert_code.value} requiring remote check and near-term booking.",
        )

    if message.vehicle_alert_code != AlertCode.WIP_W001 and _SOON_TEXT_RE.search(combined):
        return _build_decision(
            message,
            UrgencyTag.SOON,
            FixPath.REMOTE_CHECK_NEAR_TERM_BOOKING,
            "Functional/usability or suspension/charging/access issue requiring near-term attention.",
        )

    # 4. Routine: split between self-service guidance (non-hardware) and next-visit bundle (minor hardware/wear).
    if message.vehicle_alert_code == AlertCode.NONE and _SELF_SERVICE_TEXT_RE.search(combined):
        return _build_decision(
            message,
            UrgencyTag.ROUTINE,
            FixPath.SELF_SERVICE_GUIDANCE,
            "Informational or software/account question suitable for self-service guidance.",
        )

    return _build_decision(
        message,
        UrgencyTag.ROUTINE,
        FixPath.NEXT_VISIT_BUNDLE,
        "Low-impact comfort, cosmetic, or wear-and-tear item suitable for next-visit bundling.",
    )


def triage_csv(csv_path: str | Path = DEFAULT_BATCH_CSV) -> TriageBatchResult:
    """Load, validate with Pydantic, and triage every row in a CSV file."""
    decisions: list[TriageDecision] = []
    rejected: list[RejectedRecord] = []

    with Path(csv_path).open(mode="r", encoding="utf-8", newline="") as f:
        reader = csv.DictReader(f)
        for row_number, raw_row in enumerate(reader, start=2):
            try:
                message = FaultMessage.model_validate(raw_row)
            except ValidationError as exc:
                errors = [
                    f"{'.'.join(str(part) for part in err['loc']) or 'record'}: {err['msg']}"
                    for err in exc.errors()
                ]
                rejected.append(
                    RejectedRecord(
                        row_number=row_number,
                        message_id=raw_row.get("message_id") or None,
                        errors=errors,
                    )
                )
                continue

            decisions.append(triage_message(message))

    return TriageBatchResult(decisions=decisions, rejected=rejected)
