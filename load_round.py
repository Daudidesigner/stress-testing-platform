"""Load one workbook round: its registration, data, assumptions and baseline.

Usage:
    python load_round.py "BOT_ST_Model (1).xlsm" [--label "2023 round"]
    python load_round.py ST_Model.xlsm

Reads the reporting date (Data!B2) and the reporting period (Data!D2) from the
workbook itself, registers the round in reporting_rounds, then runs the three
round-scoped loaders for it. Re-running a round replaces exactly that round's
rows; the other round is untouched.

The two rounds:
    BOT_ST_Model (1).xlsm  as at 2023-03-31 - the Bank's model, 3-month period
    ST_Model.xlsm          as at 2024-03-30 - the verification round, 6 months

Close the workbook in Excel first: Excel holds an exclusive lock.
"""
import argparse
import os
import sys
from datetime import date

import load_credit_risk_baseline
import load_data_sheet
import model_workbook
import rounds
import seed_assumptions
import seed_ratings_policy

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                'verification'))
from snapshot import snapshot_if_locked                    # noqa: E402


def month_count(wb):
    """Data!D2, beside its "Month count is" label at C2 (3 or 6)."""
    value = wb[model_workbook.DATA_SHEET].cell(2, 4).value
    try:
        months = int(value)
    except (TypeError, ValueError):
        raise SystemExit(f"Data!D2 is not a month count ({value!r})")
    if not 1 <= months <= 12:
        raise SystemExit(f"Data!D2 is out of range ({months})")
    return months


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("workbook", nargs="?", default=model_workbook.MODEL_FILE,
                        help="model workbook (default: %(default)s)")
    parser.add_argument("--label", help="round label, e.g. '2023 round'")
    args = parser.parse_args()

    # Excel holds an exclusive lock while a workbook is open; read a snapshot
    # instead of asking for it to be closed.  The round is still registered
    # against the real workbook's name and mtime.
    read_path = snapshot_if_locked(args.workbook)
    if os.path.abspath(read_path) != os.path.abspath(args.workbook):
        print(f"{args.workbook} is open in Excel - reading a snapshot of it")

    wb = model_workbook.open_model(read_path)
    reporting_date = date.fromisoformat(
        model_workbook.reporting_date(wb[model_workbook.DATA_SHEET]))
    months = month_count(wb)

    rounds.ensure_schema()
    meta = rounds.register_round(args.workbook, reporting_date, months, args.label)
    print(f"Round {meta['reporting_date']} ({meta['label']}): "
          f"{meta['month_count']} months from {meta['source_workbook']}")

    load_data_sheet.load(read_path, reporting_date)
    seed_assumptions.load(read_path, reporting_date)
    seed_ratings_policy.load(read_path, reporting_date)
    load_credit_risk_baseline.load(reporting_date)

    print()
    print("Loaded rounds:")
    for r in rounds.available_rounds():
        flag = " (default)" if r["is_default"] else ""
        print(f"  {r['reporting_date']}  {r['label']:12} "
              f"{r['source_workbook']:26} {r['month_count']} months  "
              f"data={r['data_rows']} assumptions={r['assumptions']} "
              f"baseline={r['baseline_rows']}{flag}")


if __name__ == "__main__":
    main()
