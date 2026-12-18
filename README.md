# Vehicle Fault Triage

A Pydantic-validated Python package for triaging customer vehicle fault messages into three urgency tags (`safety_urgent`, `soon`, `routine`) and four concrete fix paths.

## Urgency Tags & Fix Paths

| Urgency Tag | Fix Path | Operational Action |
| :--- | :--- | :--- |
| `safety_urgent` | `safety_hold_priority_bay` | Immediate advisor/technician callback; owner must not drive until cleared; dispatch tow/flatbed if needed; assign priority safety inspection bay with loaner/rideshare support. |
| `soon` | `remote_check_near_term_booking` | Run remote diagnostics/software check first where possible (UI, charging, key pairing); follow up within 24–48 hours; book service center or mobile service within the week. |
| `routine` | `self_service_guidance` | Owner keeps driving normally; send non-urgent app/email reply within 3–5 business days with self-service or FAQ steps. |
| `routine` | `next_visit_bundle` | Owner keeps driving normally; reply within 3–5 business days and bundle into next scheduled visit or mobile service slot within 2–4 weeks. |

## Safety Override Rule

- **6 safety alert codes:** `ABS_w002`, `BRK_a001`, `BRK_w003`, `ESP_w003`, `EPAS_a191`, `EPAS_w202`.
- **Override rule:** Any message about brakes, ABS, stability control, or steering is classified as `safety_urgent`, even if `vehicle_alert_code` is `NONE`. This overrides calm/polite wording, while alarmed tone on trivial items (such as wipers) does not trigger `safety_urgent`.

## Quick Start

```powershell
# Run tests (no extra test runner required)
$env:PYTHONPATH="src"
python -m unittest discover -s tests -v

# Triage the bundled CSV batch (data/Overnight Fault Message Batch (16 November 2026).csv)
python -m vehicle_fault_triage.cli

# Or pass a custom CSV path
python -m vehicle_fault_triage.cli "data\Overnight Fault Message Batch (16 November 2026).csv"
```
