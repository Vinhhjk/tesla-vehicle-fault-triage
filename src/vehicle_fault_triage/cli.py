from __future__ import annotations

import argparse
from collections import Counter
from pathlib import Path

from vehicle_fault_triage.classifier import DEFAULT_BATCH_CSV, triage_csv


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Validate and triage vehicle fault messages from a CSV file."
    )
    parser.add_argument(
        "csv_path",
        nargs="?",
        type=Path,
        default=DEFAULT_BATCH_CSV,
        help="Path to the fault message CSV file (defaults to bundled data/ batch)",
    )
    args = parser.parse_args(argv)

    result = triage_csv(args.csv_path)

    urgency_counts = Counter(d.urgency_tag.value for d in result.decisions)
    path_counts = Counter(d.fix_path.value for d in result.decisions)
    override_count = sum(1 for d in result.decisions if d.safety_override_triggered)

    print(f"Triaged records: {len(result.decisions)}")
    print(f"Rejected records: {len(result.rejected)}")
    print("\nBy urgency tag:")
    for tag, count in sorted(urgency_counts.items()):
        print(f"  {tag:<16} {count}")

    print("\nBy fix path:")
    for path, count in sorted(path_counts.items()):
        print(f"  {path:<32} {count}")

    print(f"\nSafety overrides triggered on non-safety/NONE codes: {override_count}")

    if result.rejected:
        print("\nRejected rows:")
        for item in result.rejected:
            print(f"  Row {item.row_number} ({item.message_id}): {'; '.join(item.errors)}")

    return 0 if not result.rejected else 1


if __name__ == "__main__":
    raise SystemExit(main())
