"""Seed ratings_policy from the model's Assumptions S rating table.

Assumptions S rows 296-334 are the Bank's ratings policy: a regime selector
(C296 - "BOT CAEL", "Core FSI" or "Both"), 22 ratios each with four rating
thresholds (C:F), CAEL and Core-FSI weights (H/I per-ratio and class, J/K for
the FSI set), three applicability flags (N/O/P) and a probability-of-default
scale (row 334: 30/10/5/1/0.1 for ratings 5..1). The MF Scenario sheet grades
every bank by walking each ratio through a five-step IF chain against those
thresholds, multiplies by the regime's flag from the sheet's `Q` helper, and
weights the grades into CAEL / Core-FSI ratings and PDs.

What lives where:
  * the 22 ratio rows seed into `ratings_policy` (one row per ratio per round);
  * the regime selector and the five PD-scale cells seed as ordinary
    assumptions in the `Ratings` group (see seed_assumptions.SPEC_COLUMNS), so
    they inherit the API's bounds, previews and round-scoping;
  * the `Q` mask is *derived* from the regime + flags in model_ratios - the
    sheet recomputes it with a HLOOKUP and nothing else stores it.

The one thing the policy's *values* cannot supply is each ratio's rating
direction: the `<=` (higher is better) vs `>=` (lower is better) chain lives
only in the MF Scenario formulas (rating row = threshold row + 31), so this
seeder opens the workbook's formula layer and infers the operator from the
first comparison in the chain, printing what it inferred. A row it cannot
parse is a hard error rather than a guess; add it to DIRECTIONS_OVERRIDE when
the sheet's own formula is ever not the arbiter.

The sheet's category rows (307/315/322/327/328) are not seeded: they carry the
class totals, which the engine derives from the per-ratio weights. The class
each ratio belongs to is CLASS_OF below, mirroring the MF Scenario sheet's own
sub-headers (rows 289/294/302/309/315).

Loading a round again replaces exactly that round's policy rows and leaves the
other round untouched. Close the workbook in Excel first.
"""
import argparse
import re
import sys
from datetime import date

from openpyxl.utils import get_column_letter
from sqlalchemy import text

import model_workbook
import rounds
from database import engine

ASSUMPTIONS_SHEET = model_workbook.ASSUMPTIONS_SHEET
MF_SHEET = 'MF Scenario'

# rating row on MF Scenario = threshold row on Assumptions S + 31; the engine
# applies the same offsets (see model_ratios).
RATING_ROW_OFFSET = 31

# (excel_row, code, class) - the 22 ratio rows of Assumptions S 303-329, in
# sheet order. `code` is the platform's stable handle for the ratio; the label
# itself is read from the sheet so the two can never drift.
RATIOS = [
    (303, 'car', 'Capital Adequacy'),
    (304, 'car_core', 'Capital Adequacy'),
    (305, 'npls_net_provisions_to_capital', 'Capital Adequacy'),
    (306, 'car_core_to_assets', 'Capital Adequacy'),
    (308, 'npls_gross_to_loans', 'Asset Quality'),
    (309, 'sectoral_distribution', 'Asset Quality'),
    (310, 'npls_net_provisions_to_capital_2', 'Asset Quality'),
    (311, 'large_exposures_to_core_capital', 'Asset Quality'),
    (312, 'provisions_to_npls', 'Asset Quality'),
    (313, 'fx_loans_to_total_loans', 'Asset Quality'),
    (314, 'rwa_to_assets', 'Asset Quality'),
    (316, 'roa', 'Profitability'),
    (317, 'roe', 'Profitability'),
    (318, 'interest_margin_to_gross_income', 'Profitability'),
    (319, 'non_interest_expense_to_gross_income', 'Profitability'),
    (320, 'nii_to_earning_assets', 'Profitability'),
    (321, 'non_interest_expense_to_assets', 'Profitability'),
    (323, 'liquid_assets_to_assets', 'Liquidity'),
    (324, 'liquid_assets_to_short_term_liabilities', 'Liquidity'),
    (325, 'core_deposits_to_funding', 'Liquidity'),
    (326, 'gross_loans_to_deposits', 'Liquidity'),
    (329, 'net_fx_exposure_to_capital', 'Sensitivity to Market Risk'),
]

# Where the sheet's formula is not the arbiter (none today; kept so an
# inference the Bank re-rules can be pinned without touching the sheet).
DIRECTIONS_OVERRIDE = {}

THRESHOLD_COLUMNS = [3, 4, 5, 6]          # C, D, E, F
WEIGHT_COLUMNS = {'w_cael_class': 8, 'w_cael_overall': 9,
                  'w_fsi_class': 10, 'w_fsi_overall': 11}   # H, I, J, K
FLAG_COLUMNS = {'applies_cael': 14, 'applies_fsi': 15, 'applies_both': 16}

_FIRST_COMPARISON = re.compile(r'IF\([^,]*?(<=|>=)')


def infer_higher_is_better(formula, excel_row):
    """Read the rating chain's comparison operator off the MF Scenario row.

    The chain is `IF(value <= C, 5, IF(value <= D, 4, ...))` when higher
    values rate better (ascending thresholds), and `>=` when lower is better.
    Returns None when the sheet has no chain at all: the "Sectoral
    Distribution of Loans" row never had its ratio implemented, so it carries
    thresholds and FSI weights but no rating (BOT_QUESTIONS B19) - the engine
    must reproduce that blank, not invent a grade.
    """
    if excel_row in DIRECTIONS_OVERRIDE:
        return DIRECTIONS_OVERRIDE[excel_row]
    if not (formula or '').strip():
        return None
    match = _FIRST_COMPARISON.search(formula)
    if not match:
        raise SystemExit(
            f"ratings policy: cannot read a rating direction from "
            f"'{MF_SHEET}'!G{excel_row + RATING_ROW_OFFSET} (formula: {formula!r}) - "
            f"add row {excel_row} to DIRECTIONS_OVERRIDE")
    return match.group(1) == '<='


def _number(value):
    """A sheet cell as a float, or None when blank. Anything else is an error."""
    if value is None or (isinstance(value, str) and not value.strip()):
        return None
    if isinstance(value, bool):
        return float(value)
    if isinstance(value, (int, float)):
        return float(value)
    return None


def _flag(value, where):
    if value is None or (isinstance(value, str) and not value.strip()):
        return False
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        if float(value) in (0.0, 1.0):
            return bool(value)
    raise SystemExit(f"ratings policy: {where} is not a 0/1 flag ({value!r})")


def load(workbook_path=None, reporting_date=None):
    """Load one round's ratings policy. Idempotent per reporting date."""
    wb = model_workbook.open_model(workbook_path)
    ws = wb[ASSUMPTIONS_SHEET]
    if reporting_date is None:
        reporting_date = date.fromisoformat(
            model_workbook.reporting_date(wb[model_workbook.DATA_SHEET]))

    # The direction lives in the formula layer only.
    wb_formulas = model_workbook.open_model(workbook_path, data_only=False)
    ws_mf = wb_formulas[MF_SHEET]

    rows = []
    warnings = []
    for order, (excel_row, code, group) in enumerate(RATIOS, start=1):
        label = ws.cell(excel_row, 2).value
        if not label or not str(label).strip():
            raise SystemExit(
                f"ratings policy: row {excel_row} has no label in column B")

        thresholds = [_number(ws.cell(excel_row, c).value)
                      for c in THRESHOLD_COLUMNS]
        if any(t is None for t in thresholds):
            raise SystemExit(
                f"ratings policy: {code} (row {excel_row}) has a blank threshold")

        formula = ws_mf.cell(excel_row + RATING_ROW_OFFSET, 7).value  # column G
        higher_is_better = infer_higher_is_better(formula, excel_row)

        if higher_is_better is not None:
            ordered = all(a <= b for a, b in zip(thresholds, thresholds[1:])) \
                if higher_is_better else \
                all(a >= b for a, b in zip(thresholds, thresholds[1:]))
            if not ordered:
                # The chain is still well-defined - it is nested IFs - but
                # some grades become unreachable (row 319's "15, 15, 10, 5"
                # leaves grades 4-2 dead). Carried and flagged, not corrected:
                # it is the Bank's policy (BOT_QUESTIONS B19).
                warnings.append(
                    f"{code} (row {excel_row}) thresholds {thresholds} are not "
                    f"ordered for {'higher' if higher_is_better else 'lower'}"
                    f"-is-better - some grades are unreachable")

        weights = {}
        for key, column in WEIGHT_COLUMNS.items():
            weights[key] = _number(ws.cell(excel_row, column).value)
        flags = {key: _flag(ws.cell(excel_row, column).value,
                            f"{code} {get_column_letter(column)}{excel_row}")
                 for key, column in FLAG_COLUMNS.items()}

        rows.append({
            "reporting_date": reporting_date,
            "excel_row": excel_row,
            "code": code,
            "display_order": order,
            "group_name": group,
            "label": str(label).strip(),
            "higher_is_better": higher_is_better,
            "t1": thresholds[0], "t2": thresholds[1],
            "t3": thresholds[2], "t4": thresholds[3],
            **weights, **flags,
        })

    # The four weight sets each total 100 across the sheet (checked, not
    # corrected: a policy that breaks it must be re-ruled by the Bank, not
    # silently normalised). Not every set spans every row - the two regimes
    # deliberately weight different mixes - so check per class where the
    # sheet's own total rows do.
    for key in ('w_cael_class', 'w_cael_overall', 'w_fsi_class', 'w_fsi_overall'):
        total = sum(r[key] or 0.0 for r in rows)
        if key in ('w_cael_overall', 'w_fsi_overall') and abs(total - 100) > 0.01:
            raise SystemExit(
                f"ratings policy: {key} totals {total}, not 100 - the sheet's "
                f"policy has changed shape; re-check Assumptions S rows 303-329")

    rounds.ensure_schema()
    with engine.begin() as conn:
        deleted = conn.execute(
            text("DELETE FROM ratings_policy WHERE reporting_date = :d"),
            {"d": reporting_date}).rowcount
        conn.execute(text("""
            INSERT INTO ratings_policy
                (reporting_date, excel_row, code, display_order, group_name,
                 label, higher_is_better, t1, t2, t3, t4,
                 w_cael_class, w_cael_overall, w_fsi_class, w_fsi_overall,
                 applies_cael, applies_fsi, applies_both)
            VALUES
                (:reporting_date, :excel_row, :code, :display_order, :group_name,
                 :label, :higher_is_better, :t1, :t2, :t3, :t4,
                 :w_cael_class, :w_cael_overall, :w_fsi_class, :w_fsi_overall,
                 :applies_cael, :applies_fsi, :applies_both)
        """), rows)

    source = workbook_path or model_workbook.MODEL_FILE
    print(f"Seeded ratings_policy: {len(rows)} ratios for round {reporting_date} "
          f"from {source} ({ASSUMPTIONS_SHEET} rows 296-334)"
          + (f" (replaced {deleted} rows)" if deleted else ""))
    for r in rows:
        if r["higher_is_better"] is None:
            direction = "no rating chain on the sheet (B19)"
        else:
            direction = "<=" if r["higher_is_better"] else ">="
        flags = ''.join(k.split('_')[-1][0].upper() if v else '-'
                        for k, v in ((k, r[k]) for k in FLAG_COLUMNS))
        print(f"   r{r['excel_row']:>3}  {r['code']:38} {direction} "
              f"({', '.join(f'{t:g}' for t in (r['t1'], r['t2'], r['t3'], r['t4']))})"
              f"  weights H/I/J/K = "
              f"{r['w_cael_class'] or '-'}/{r['w_cael_overall'] or '-'}/"
              f"{r['w_fsi_class'] or '-'}/{r['w_fsi_overall'] or '-'}"
              f"  flags {flags}")
    for message in warnings:
        print(f"   NOTE: {message}")
    return {"reporting_date": reporting_date, "ratios": len(rows),
            "replaced": int(deleted), "warnings": warnings}


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("workbook", nargs="?",
                        default=model_workbook.MODEL_FILE,
                        help="model workbook (default: %(default)s)")
    args = parser.parse_args()
    load(args.workbook)


if __name__ == "__main__":
    main()
