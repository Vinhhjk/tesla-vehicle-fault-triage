import unittest

from pydantic import ValidationError

from vehicle_fault_triage.models import (
    AlertCode,
    FIX_PATH_ACTIONS,
    FaultMessage,
    FixPath,
    TriageDecision,
    UrgencyTag,
)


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


class TestFaultMessageValidation(unittest.TestCase):
    def test_valid_record_parses(self):
        msg = FaultMessage.model_validate(make_valid_record())
        self.assertEqual(msg.message_id, "MSG-10002")
        self.assertEqual(msg.model_year, 2021)
        self.assertEqual(msg.odometer_km, 61280)
        self.assertEqual(msg.vehicle_alert_code, AlertCode.NONE)
        self.assertTrue(msg.hand_checked)

    def test_missing_required_fields_rejected(self):
        required_fields = [
            "message_id",
            "received_at",
            "channel",
            "customer_name",
            "vehicle_model",
            "model_year",
            "vin_last6",
            "odometer_km",
            "service_center",
            "vehicle_alert_code",
            "message_subject",
            "message_text",
        ]
        for field in required_fields:
            with self.subTest(missing=field):
                payload = make_valid_record()
                del payload[field]
                with self.assertRaises(ValidationError):
                    FaultMessage.model_validate(payload)

    def test_blank_string_rejected(self):
        with self.assertRaises(ValidationError):
            FaultMessage.model_validate(make_valid_record(message_text="   "))

    def test_extra_unexpected_field_rejected(self):
        with self.assertRaises(ValidationError):
            FaultMessage.model_validate(make_valid_record(unexpected_col="oops"))

    def test_wrong_alert_code_rejected(self):
        with self.assertRaises(ValidationError):
            FaultMessage.model_validate(make_valid_record(vehicle_alert_code="UNKNOWN_999"))

    def test_wrong_channel_and_model_rejected(self):
        with self.assertRaises(ValidationError):
            FaultMessage.model_validate(make_valid_record(channel="carrier_pigeon"))
        with self.assertRaises(ValidationError):
            FaultMessage.model_validate(make_valid_record(vehicle_model="Model Z"))

    def test_wrong_types_and_ranges_rejected(self):
        bad_cases = [
            {"message_id": "BAD-1"},
            {"received_at": "not-a-timestamp"},
            {"received_at": 1234567890},
            {"model_year": "not-a-year"},
            {"model_year": True},
            {"model_year": 1995},
            {"odometer_km": -50},
            {"odometer_km": "12.5"},
            {"odometer_km": False},
            {"vin_last6": "123"},
            {"vin_last6": "lowercase"},
            {"hand_checked": "MAYBE"},
        ]
        for bad in bad_cases:
            with self.subTest(bad=bad):
                with self.assertRaises(ValidationError):
                    FaultMessage.model_validate(make_valid_record(**bad))


class TestTriageDecisionInvariants(unittest.TestCase):
    def test_safety_code_cannot_be_downgraded(self):
        with self.assertRaises(ValidationError):
            TriageDecision(
                message_id="MSG-10003",
                vehicle_alert_code=AlertCode.ABS_W002,
                urgency_tag=UrgencyTag.ROUTINE,
                fix_path=FixPath.NEXT_VISIT_BUNDLE,
                fix_action=FIX_PATH_ACTIONS[FixPath.NEXT_VISIT_BUNDLE],
                reason="Invalid downgrade attempt",
            )

    def test_mismatched_urgency_and_fix_path_rejected(self):
        with self.assertRaises(ValidationError):
            TriageDecision(
                message_id="MSG-10007",
                vehicle_alert_code=AlertCode.CP_A004,
                urgency_tag=UrgencyTag.SOON,
                fix_path=FixPath.SELF_SERVICE_GUIDANCE,
                fix_action=FIX_PATH_ACTIONS[FixPath.SELF_SERVICE_GUIDANCE],
                reason="Wrong fix path for soon",
            )

    def test_wrong_fix_action_text_rejected(self):
        with self.assertRaises(ValidationError):
            TriageDecision(
                message_id="MSG-10003",
                vehicle_alert_code=AlertCode.BRK_A001,
                urgency_tag=UrgencyTag.SAFETY_URGENT,
                fix_path=FixPath.SAFETY_HOLD_PRIORITY_BAY,
                fix_action="Just keep driving",
                reason="Mismatched action text",
            )


if __name__ == "__main__":
    unittest.main()
