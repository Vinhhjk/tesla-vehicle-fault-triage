from __future__ import annotations

from datetime import datetime
from enum import Enum
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


class UrgencyTag(str, Enum):
    SAFETY_URGENT = "safety_urgent"
    SOON = "soon"
    ROUTINE = "routine"


class FixPath(str, Enum):
    SAFETY_HOLD_PRIORITY_BAY = "safety_hold_priority_bay"
    REMOTE_CHECK_NEAR_TERM_BOOKING = "remote_check_near_term_booking"
    SELF_SERVICE_GUIDANCE = "self_service_guidance"
    NEXT_VISIT_BUNDLE = "next_visit_bundle"


FIX_PATH_ACTIONS: dict[FixPath, str] = {
    FixPath.SAFETY_HOLD_PRIORITY_BAY: (
        "Immediate advisor/technician callback; owner must not drive the car until cleared; "
        "dispatch a tow/flatbed to the service center if needed; assign a priority safety "
        "inspection bay with loaner/rideshare support."
    ),
    FixPath.REMOTE_CHECK_NEAR_TERM_BOOKING: (
        "Run remote diagnostics/software check first where possible (for UI, charging, or key "
        "pairing), follow up within 24-48 hours, and book a service center or mobile service "
        "appointment within the week."
    ),
    FixPath.SELF_SERVICE_GUIDANCE: (
        "Owner keeps driving normally; send a non-urgent app/email reply within 3-5 business "
        "days with self-service or FAQ steps (e.g., winter range tips, app reset, setup help)."
    ),
    FixPath.NEXT_VISIT_BUNDLE: (
        "Owner keeps driving normally; reply within 3-5 business days and bundle the item into "
        "the owner's next scheduled service visit or standard mobile service slot within "
        "2-4 weeks (e.g., wiper swap, dash rattle)."
    ),
}

ALLOWED_FIX_PATHS_BY_URGENCY: dict[UrgencyTag, frozenset[FixPath]] = {
    UrgencyTag.SAFETY_URGENT: frozenset({FixPath.SAFETY_HOLD_PRIORITY_BAY}),
    UrgencyTag.SOON: frozenset({FixPath.REMOTE_CHECK_NEAR_TERM_BOOKING}),
    UrgencyTag.ROUTINE: frozenset(
        {FixPath.SELF_SERVICE_GUIDANCE, FixPath.NEXT_VISIT_BUNDLE}
    ),
}


class Channel(str, Enum):
    EMAIL = "email"
    MOBILE_APP = "mobile_app"
    PHONE = "phone"
    SERVICE_CENTER_WALK_IN = "service_center_walk_in"


class VehicleModel(str, Enum):
    MODEL_S = "Model S"
    MODEL_3 = "Model 3"
    MODEL_X = "Model X"
    MODEL_Y = "Model Y"


class AlertCode(str, Enum):
    # Safety alert codes (6): brakes, stability control, steering
    ABS_W002 = "ABS_w002"
    BRK_A001 = "BRK_a001"
    BRK_W003 = "BRK_w003"
    ESP_W003 = "ESP_w003"
    EPAS_A191 = "EPAS_a191"
    EPAS_W202 = "EPAS_w202"

    # Non-safety alert codes (4)
    CP_A004 = "CP_a004"
    HVAC_W003 = "HVAC_w003"
    UI_A004 = "UI_a004"
    WIP_W001 = "WIP_w001"

    # Uncoded
    NONE = "NONE"


SAFETY_ALERT_CODES: frozenset[AlertCode] = frozenset(
    {
        AlertCode.ABS_W002,
        AlertCode.BRK_A001,
        AlertCode.BRK_W003,
        AlertCode.ESP_W003,
        AlertCode.EPAS_A191,
        AlertCode.EPAS_W202,
    }
)


def _parse_strict_int(value: Any, field_name: str) -> int:
    """Accept ints or clean integer strings (for CSV), reject bools, floats, blanks, and garbage."""
    if isinstance(value, bool):
        raise ValueError(f"{field_name} must be an integer, not a boolean")
    if isinstance(value, int):
        return value
    if isinstance(value, str):
        stripped = value.strip()
        if stripped.isdigit():
            return int(stripped)
        raise ValueError(f"{field_name} must be a non-negative integer string, got {value!r}")
    raise ValueError(f"{field_name} must be an integer, got {type(value).__name__}")


def _parse_optional_bool(value: Any, field_name: str) -> bool | None:
    """Accept None, bool, or TRUE/FALSE strings; reject ambiguous values like numbers or 'maybe'."""
    if value is None:
        return None
    if isinstance(value, bool):
        return value
    if isinstance(value, str):
        upper = value.strip().upper()
        if upper == "TRUE":
            return True
        if upper == "FALSE":
            return False
    raise ValueError(f"{field_name} must be a boolean or 'TRUE'/'FALSE', got {value!r}")


class FaultMessage(BaseModel):
    """Strict input record for a customer fault message. Rejects missing, wrong, or extra fields."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    message_id: str = Field(..., pattern=r"^MSG-\d+$")
    received_at: datetime
    channel: Channel
    customer_name: str = Field(..., min_length=1)
    vehicle_model: VehicleModel
    model_year: int = Field(..., ge=2012, le=2030)
    vin_last6: str = Field(..., pattern=r"^[A-Z0-9]{6}$")
    odometer_km: int = Field(..., ge=0, le=2_000_000)
    service_center: str = Field(..., min_length=1)
    vehicle_alert_code: AlertCode
    message_subject: str = Field(..., min_length=1)
    message_text: str = Field(..., min_length=1)
    hand_checked: bool | None = None
    hand_checked_safety_fault: bool | None = None

    @field_validator("model_year", mode="before")
    @classmethod
    def validate_model_year(cls, value: Any) -> int:
        return _parse_strict_int(value, "model_year")

    @field_validator("odometer_km", mode="before")
    @classmethod
    def validate_odometer_km(cls, value: Any) -> int:
        return _parse_strict_int(value, "odometer_km")

    @field_validator("hand_checked", mode="before")
    @classmethod
    def validate_hand_checked(cls, value: Any) -> bool | None:
        return _parse_optional_bool(value, "hand_checked")

    @field_validator("hand_checked_safety_fault", mode="before")
    @classmethod
    def validate_hand_checked_safety_fault(cls, value: Any) -> bool | None:
        return _parse_optional_bool(value, "hand_checked_safety_fault")

    @field_validator("received_at", mode="before")
    @classmethod
    def validate_received_at(cls, value: Any) -> Any:
        if isinstance(value, (int, float, bool)):
            raise ValueError("received_at must be an ISO-8601 datetime string or datetime object")
        return value


class TriageDecision(BaseModel):
    """Validated triage output enforcing urgency-to-fix-path and safety-code invariants."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    message_id: str = Field(..., pattern=r"^MSG-\d+$")
    vehicle_alert_code: AlertCode
    urgency_tag: UrgencyTag
    fix_path: FixPath
    fix_action: str = Field(..., min_length=1)
    reason: str = Field(..., min_length=1)
    safety_override_triggered: bool = False

    @model_validator(mode="after")
    def enforce_triage_invariants(self) -> TriageDecision:
        if (
            self.vehicle_alert_code in SAFETY_ALERT_CODES
            and self.urgency_tag != UrgencyTag.SAFETY_URGENT
        ):
            raise ValueError(
                f"Safety alert code {self.vehicle_alert_code.value} must be classified as "
                f"{UrgencyTag.SAFETY_URGENT.value}, got {self.urgency_tag.value}"
            )

        allowed_paths = ALLOWED_FIX_PATHS_BY_URGENCY[self.urgency_tag]
        if self.fix_path not in allowed_paths:
            allowed_str = ", ".join(sorted(p.value for p in allowed_paths))
            raise ValueError(
                f"Fix path {self.fix_path.value!r} is invalid for urgency tag "
                f"{self.urgency_tag.value!r} (allowed: {allowed_str})"
            )

        expected_action = FIX_PATH_ACTIONS[self.fix_path]
        if self.fix_action != expected_action:
            raise ValueError(
                f"fix_action does not match the canonical action for {self.fix_path.value}"
            )

        return self


class RejectedRecord(BaseModel):
    """Captures a row that failed Pydantic validation."""

    model_config = ConfigDict(extra="forbid")

    row_number: int = Field(..., ge=1)
    message_id: str | None = None
    errors: list[str] = Field(..., min_length=1)


class TriageBatchResult(BaseModel):
    """Summary of a validated and triaged batch."""

    model_config = ConfigDict(extra="forbid")

    decisions: list[TriageDecision]
    rejected: list[RejectedRecord]
