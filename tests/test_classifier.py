import csv
import unittest

from vehicle_fault_triage.classifier import DEFAULT_BATCH_CSV, triage_csv, triage_message
from vehicle_fault_triage.models import (
    AlertCode,
    FaultMessage,
    FixPath,
    SAFETY_ALERT_CODES,
    UrgencyTag,
)

BATCH_CSV = DEFAULT_BATCH_CSV


def make_valid_record(**overrides):
    record = {
        "message_id": "MSG-10002",
        "received_at": "2026-11-15T18:19:00",
        "channel": "email",
        "customer_name": "Carl Brodeur",
        "vehicle_model": "Model 3",
        "model_year": "2021",
        "vin_last6": "9KD013",
        "odometer_km": "61280",
        "service_center": "San Jose Service Center",
        "vehicle_alert_code": "NONE",
        "message_subject": "pedal feels soft lately",
        "message_text": "Brake pedal feels softer than it used to.",
        "hand_checked": "TRUE",
        "hand_checked_safety_fault": "TRUE",
    }
    record.update(overrides)
    return record


class TestTriageClassifier(unittest.TestCase):
    def test_all_six_safety_codes_route_to_safety_urgent(self):
        self.assertEqual(len(SAFETY_ALERT_CODES), 6)
        for code in SAFETY_ALERT_CODES:
            with self.subTest(code=code.value):
                msg = FaultMessage.model_validate(
                    make_valid_record(
                        vehicle_alert_code=code.value,
                        message_subject="calm note",
                        message_text="No rush at all, just mentioning this light.",
                    )
                )
                decision = triage_message(msg)
                self.assertEqual(decision.urgency_tag, UrgencyTag.SAFETY_URGENT)
                self.assertEqual(decision.fix_path, FixPath.SAFETY_HOLD_PRIORITY_BAY)
                self.assertFalse(decision.safety_override_triggered)

    def test_calm_none_brake_or_steering_triggers_safety_override(self):
        cases = [
            (
                "pedal feels soft lately",
                "Hello, no rush at all. Only thing is the brake pedal feels a bit softer and sinks further before it bites.",
            ),
            (
                "steering wheel pulls a little",
                "Hi there, the steering wheel tugs a little to the left when I brake gently at low speed.",
            ),
            (
                "steering feels loose",
                "Caller reports steering wheel wobbles at highway speed and feels loose.",
            ),
        ]
        for subject, text in cases:
            with self.subTest(subject=subject):
                msg = FaultMessage.model_validate(
                    make_valid_record(
                        vehicle_alert_code="NONE",
                        message_subject=subject,
                        message_text=text,
                    )
                )
                decision = triage_message(msg)
                self.assertEqual(decision.urgency_tag, UrgencyTag.SAFETY_URGENT)
                self.assertEqual(decision.fix_path, FixPath.SAFETY_HOLD_PRIORITY_BAY)
                self.assertTrue(decision.safety_override_triggered)

    def test_alarmed_wiper_message_is_not_safety_urgent(self):
        msg = FaultMessage.model_validate(
            make_valid_record(
                message_id="MSG-10252",
                vehicle_alert_code="NONE",
                message_subject="wiper arm grinding",
                message_text=(
                    "Honestly the wiper arm is making a horrible grinding noise every time it parks "
                    "and I am worried something is about to snap. Could this be swapped at my next visit?"
                ),
            )
        )
        decision = triage_message(msg)
        self.assertEqual(decision.urgency_tag, UrgencyTag.ROUTINE)
        self.assertEqual(decision.fix_path, FixPath.NEXT_VISIT_BUNDLE)
        self.assertFalse(decision.safety_override_triggered)

    def test_negated_brake_or_steering_mentions_do_not_false_positive(self):
        msg = FaultMessage.model_validate(
            make_valid_record(
                message_id="MSG-10283",
                vehicle_alert_code="NONE",
                message_subject="clunk over bumps",
                message_text=(
                    "Clunk from the rear end over speed bumps. "
                    "The car drives normally otherwise and the brakes feel just the same as always."
                ),
            )
        )
        decision = triage_message(msg)
        self.assertEqual(decision.urgency_tag, UrgencyTag.SOON)
        self.assertEqual(decision.fix_path, FixPath.REMOTE_CHECK_NEAR_TERM_BOOKING)
        self.assertFalse(decision.safety_override_triggered)

    def test_soon_and_routine_fix_paths(self):
        soon_msg = FaultMessage.model_validate(
            make_valid_record(
                vehicle_alert_code="CP_a004",
                message_subject="charge port will not latch",
                message_text="The charge port fails to latch twice in a row.",
            )
        )
        soon_decision = triage_message(soon_msg)
        self.assertEqual(soon_decision.urgency_tag, UrgencyTag.SOON)
        self.assertEqual(soon_decision.fix_path, FixPath.REMOTE_CHECK_NEAR_TERM_BOOKING)

        self_service_msg = FaultMessage.model_validate(
            make_valid_record(
                vehicle_alert_code="NONE",
                message_subject="range worry this winter",
                message_text="Range has dropped a lot since the cold snap. Is that normal?",
            )
        )
        self_service_decision = triage_message(self_service_msg)
        self.assertEqual(self_service_decision.urgency_tag, UrgencyTag.ROUTINE)
        self.assertEqual(self_service_decision.fix_path, FixPath.SELF_SERVICE_GUIDANCE)

        bundle_msg = FaultMessage.model_validate(
            make_valid_record(
                vehicle_alert_code="WIP_w001",
                message_subject="wiper streaking since the rain",
                message_text="Driver side wiper leaves a streak. Can this be swapped at my next visit?",
            )
        )
        bundle_decision = triage_message(bundle_msg)
        self.assertEqual(bundle_decision.urgency_tag, UrgencyTag.ROUTINE)
        self.assertEqual(bundle_decision.fix_path, FixPath.NEXT_VISIT_BUNDLE)

    def test_full_overnight_csv_batch(self):
        self.assertTrue(BATCH_CSV.exists(), f"Bundled CSV missing at {BATCH_CSV}")
        result = triage_csv()
        self.assertEqual(len(result.rejected), 0)
        self.assertEqual(len(result.decisions), 300)

        by_id = {d.message_id: d for d in result.decisions}

        # Every hand-checked safety fault in the dataset must be classified safety_urgent.
        with BATCH_CSV.open(encoding="utf-8", newline="") as f:
            for row in csv.DictReader(f):
                if row["hand_checked_safety_fault"] == "TRUE":
                    decision = by_id[row["message_id"]]
                    self.assertEqual(
                        decision.urgency_tag,
                        UrgencyTag.SAFETY_URGENT,
                        f"Missed hand-checked safety fault {row['message_id']}",
                    )

        # The 4 un-checked NONE brake/steering faults must also be caught by the override rule.
        for msg_id in ("MSG-10006", "MSG-10112", "MSG-10176", "MSG-10185"):
            decision = by_id[msg_id]
            self.assertEqual(decision.urgency_tag, UrgencyTag.SAFETY_URGENT)
            self.assertTrue(decision.safety_override_triggered)

        # Total safety_urgent = 64 coded + 41 uncoded NONE brake/steering = 105.
        safety_decisions = [
            d for d in result.decisions if d.urgency_tag == UrgencyTag.SAFETY_URGENT
        ]
        self.assertEqual(len(safety_decisions), 105)
        self.assertEqual(
            sum(1 for d in safety_decisions if d.safety_override_triggered), 41
        )


if __name__ == "__main__":
    unittest.main()
