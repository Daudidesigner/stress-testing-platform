"""Verify one round: the platform's engines against the workbook it came from.

Usage:
    python verification/verify_round.py --round 2024-03-30
    python verification/verify_round.py --round 2023-03-31 --mode bot-wiring

Modes
    shipping    The engines exactly as the API runs them, with the round's own
                data and assumptions. This is the acceptance test: the 2024
                round must reproduce ST_Model.xlsm cell for cell, except for
                the deviations the platform documents. The 2023 round must
                differ from BOT_ST_Model (1).xlsm only where that workbook's
                own wiring defect reaches (proved by --mode bot-wiring).

    bot-wiring  The engines with their Data-row constants moved onto the rows
                the 2023 workbook's own formulas read (WIRING_2023), so the
                platform reproduces what the file computes. The residual is
                then only the platform's deliberate corrections (B1, A1-A5,
                B3, B7, B9, B11, B12, C2) - that is what proves the shipping
                differences are the wiring, nothing else.

Every comparison is per cell: the engine's payload row_number is the sheet's
row, the payload key maps to the sheet's column through the sheet's own header
row 3. Cells are equal when |engine - sheet| <= 1e-6 * max(1, |sheet|); a blank
on both sides is a match.

Aggregate columns (ALL, DOMESTIC, ...) are counted apart from institution
columns: the platform deliberately computes them as consistent member sums
while the sheets use hand-maintained lists (see BOT_QUESTIONS A7/B10), so they
are expected to differ and never decide the verdict.
"""
import argparse
import re
import sys
import zipfile
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / 'verification'))

from sqlalchemy import text                                   # noqa: E402

import model_fx                                               # noqa: E402
import model_income                                           # noqa: E402
import model_ir                                               # noqa: E402
import model_liquidity                                        # noqa: E402
import model_ratios                                           # noqa: E402
import model_scenario                                         # noqa: E402
import model_shocks                                           # noqa: E402
import rounds                                                 # noqa: E402
from database import engine                                   # noqa: E402
from xlsxdump import dump, shared_strings, sheet_paths        # noqa: E402

TOL = 1e-6
AGG = {'ALL', 'DOMESTIC', 'FOREIGN', 'EAC', 'GOV',
       'TOP 5', 'TOP 10', 'FROM 11 TO 30', 'FROM 31 TO 52'}


# --------------------------------------------------------------------------
# Round inputs
# --------------------------------------------------------------------------

def load_round(round_date):
    """The round's data grid, assumptions and period, exactly as the API sees
    them: same tables, same pivots (app.py's load_wide / load_assumptions)."""
    meta = rounds.round_meta(round_date)
    if meta is None:
        raise SystemExit(f"Round {round_date} is not loaded - run load_round.py first")

    df = pd.read_sql(
        text("SELECT row_number, column_key, value FROM data_sheet_official "
             "WHERE reporting_date = :d"), engine, params={"d": round_date})
    df['value'] = pd.to_numeric(df['value'], errors='coerce')
    wide = df.pivot_table(index='column_key', columns='row_number',
                          values='value', aggfunc='first')

    a = pd.read_sql(
        text("SELECT assumption_name, assumption_value FROM credit_risk_assumptions "
             "WHERE reporting_date = :d"), engine, params={"d": round_date})
    values = {r.assumption_name: (None if pd.isna(r.assumption_value)
                                  else float(r.assumption_value))
              for r in a.itertuples(index=False)}
    return meta, wide, values


# --------------------------------------------------------------------------
# Workbook cells
# --------------------------------------------------------------------------

def load_cells(workbook_path):
    z = zipfile.ZipFile(workbook_path)
    strings = shared_strings(z)
    return {name: dict(dump(z, path, strings))
            for name, path in sheet_paths(z)}


def letter_map(cells, sheet, payload=None):
    """Column key -> column letter, from the sheet's own header row 3.

    A payload may carry its own map (`column_letters`): the Ratios sheet lays
    three sections side by side over the same rows, repeating the bank names
    and keeping their headers off row 3, so its engines emit the map instead
    (the keys are section-qualified there, e.g. 'ratings/NMB').
    """
    if payload and payload.get('column_letters'):
        return dict(payload['column_letters'])
    out = {}
    for ref, (_f, v) in cells[sheet].items():
        m = re.match(r'^([A-Z]{1,2})3$', ref)
        if m and isinstance(v, str) and v.strip() and m.group(1) != 'B':
            out.setdefault(v.strip(), m.group(1))
    return out


def is_agg(key):
    """An aggregate column, however the key is qualified (BOT_QUESTIONS A7)."""
    return key.rsplit('/', 1)[-1] in AGG


def cell_value(cells, sheet, col, row):
    c = cells[sheet].get(f'{col}{row}')
    if not c:
        return None
    try:
        return float(c[1])
    except (TypeError, ValueError):
        return None


# --------------------------------------------------------------------------
# Engines
# --------------------------------------------------------------------------

def bank_keys(wide):
    return [k for k in wide.index if k not in AGG]


def _contagion_payloads(wide, values, banks):
    """The Contagion Risk sheet's payloads, in the harness's payload shape."""
    import model_contagion                                  # noqa: E402
    return model_contagion.payloads(wide, values, banks=banks)[0]


def run_engines(wide, values, min_car, months, only=None, period_months=None,
                policy=None):
    """Every engine, as the API calls it. Returns [(name, sheet, payloads)]."""
    banks = bank_keys(wide)
    built = [
        ('credit', 'Credit Risk',
         model_shocks.build(wide.copy(), values, min_car, [1, 2, 3, 4])),
        ('interest', 'Interest Rate Risk',
         model_ir.build(wide.copy(), values, min_car, [1, 2], months=months)),
        ('fx', 'FX Risk',
         model_fx.build(wide.copy(), values, min_car, [1, 2, 3])[0]),
        ('income', 'Income Risk',
         model_income.build(wide.copy(), values, min_car, None, months=months)),
        ('liquidity', 'Liquidity Risk (Pre)',
         model_liquidity.build(wide.copy(), values, banks=banks)),
        ('liquidity-post', 'Liquidity Risk (Post)',
         model_scenario.build_post_liquidity(wide.copy(), values, min_car, months,
                                             period_months=period_months,
                                             banks=banks)),
        ('scenario', 'MF Scenario',
         model_scenario.build(wide.copy(), values, min_car, months,
                              period_months=period_months, banks=banks,
                              policy=policy)),
        ('ratios', 'Ratios',
         model_scenario.build_part_j(wide.copy(), values, min_car, months,
                                     period_months=period_months, banks=banks,
                                     policy=policy)),
        ('contagion', 'Contagion Risk',
         _contagion_payloads(wide.copy(), values, banks)),
    ]
    return [(n, s, p) for n, s, p in built if only in (None, n)]


# --------------------------------------------------------------------------
# Comparison
# --------------------------------------------------------------------------

def fmt(v):
    return 'blank' if v is None else f'{v:.6f}'


def workbook_kinds(engines, cells):
    """(sheet, row, key) -> 'absent' | 'text' | 'error' for payload cells the
    workbook has no number for (no cell, an empty cell, a text cell, or a
    cached error such as #REF!).  Cells the workbook does hold a number for are
    omitted.  The reference verifiers skip exactly these cells."""
    out = {}
    for _name, sheet, payloads in engines:
        for payload in payloads:
            letters = letter_map(cells, sheet, payload)
            for item in payload.get('rows', []):
                row = item.get('row_number')
                if row is None:
                    continue
                for key in item.get('values', {}):
                    col = letters.get(key)
                    if col is None:
                        continue
                    c = cells[sheet].get(f'{col}{row}')
                    if not c or c[1] is None:
                        out[(sheet, row, key)] = 'absent'
                        continue
                    try:
                        float(c[1])
                    except (TypeError, ValueError):
                        text = c[1] if isinstance(c[1], str) else str(c[1])
                        out[(sheet, row, key)] = ('error' if text.startswith('#')
                                                  else 'text')
    return out


def engine_values(engines):
    """{(sheet, row, key): value} over every payload cell of every engine."""
    out = {}
    for _name, sheet, payloads in engines:
        for payload in payloads:
            for item in payload.get('rows', []):
                row = item.get('row_number')
                if row is None:
                    continue
                for key, got in item.get('values', {}).items():
                    out[(sheet, row, key)] = got
    return out


def compare(name, sheet, payloads, cells, explain, shown):
    """shown: row -> {key: got} for one example column, for UNEXPLAINED output."""
    counts = {'bank': [0, 0], 'agg': [0, 0], 'blank': 0}
    unexplained = []
    explained = {}
    owners = {}
    worst = 0.0

    for payload in payloads:
        letters = letter_map(cells, sheet, payload)
        for item in payload.get('rows', []):
            row = item.get('row_number')
            if row is None:
                continue
            for key, got in item.get('values', {}).items():
                col = letters.get(key)
                if col is None:
                    continue
                want = cell_value(cells, sheet, col, row)
                if want is None and got is None:
                    counts['blank'] += 1
                    continue
                bucket = 'agg' if is_agg(key) else 'bank'
                counts[bucket][1] += 1
                if want is None or got is None:
                    ok = False
                    d = float('inf') if (want is None) != (got is None) else 0.0
                else:
                    d = abs(got - want)
                    worst = max(worst, d)
                    ok = d <= TOL * max(1.0, abs(want))
                if ok:
                    continue
                counts[bucket][0] += 1
                if bucket == 'agg':
                    continue
                reason = explain(sheet, row, key)
                if reason:
                    explained[reason] = explained.get(reason, 0) + 1
                    owners.setdefault(reason, (row, key, got))
                elif len(unexplained) < 12:
                    pick = shown.get(row, {}).get(key)
                    if pick is None:
                        pick = got
                    unexplained.append(
                        f'row {row} {key}: workbook={fmt(want)} '
                        f'platform={fmt(pick)}')

    return counts, worst, explained, owners, unexplained


# --------------------------------------------------------------------------
# The 2023 workbook's wiring defect
# --------------------------------------------------------------------------
# BOT_ST_Model (1).xlsm carries the same risk sheets as ST_Model.xlsm but every
# Data reference sits two rows lower (the Interest Rate Risk sheet reads the
# ">3 yrs" liability at 267 where the 2024 file reads 265; MF Scenario shifts
# by one row on some inputs and two on others).  That is the file's own wiring
# defect - see dataref_analysis.py and the row maps the previous investigation
# left in this directory.
#
# Bot-wiring mode replaces each engine Data-row constant with the row the 2023
# file's formulas actually read for that input, so the engines reproduce what
# the file computes.  Constants with no workbook counterpart are left alone:
# the Shock 4 exposures/cover rows 211-230 are empty in both files (the
# platform synthesises them - C2), and model_income's CREDIT_NPL_ROWS /
# INTEREST_NPL_ROWS / FX_NPL_ROWS are risk-sheet row numbers, identical in the
# two files.
#
# Where the platform deliberately reads a different row from the sheet (capital
# from Total capital rather than Tier 1 - A1; the ">3 yrs" liability from its
# own row rather than the empty 265 - B3), the target is the row the *sheet*
# reads, because this mode reproduces the file, not the platform's correction.
# Those corrections are what runs 1 and 3 exercise.
WIRING_2023 = {
    'model_shocks': {
        'D_TOTAL_CAPITAL': 77,          # sheet reads 75 in 2024 (A1 target)
        'D_RWA': 88,
        'D_GROSS_LOANS': 91,
        'D_PERFORMING': 92,
        'D_PASS': 93,
        'D_SPECIAL_MENTION': 94,
        'D_NPL': 95,
        'D_SUBSTANDARD': 96,
        'D_DOUBTFUL': 97,
        'D_LOSS': 98,
        'D_PROV_TOTAL': 101,
        'D_PROV_PASS': 103,
        'D_PROV_SM': 104,
        'D_PROV_SUB': 106,
        'D_PROV_DOUBTFUL': 107,
        'D_PROV_LOSS': 108,
        'D_CASH_BACKED': 135,
        'D_GOVT_GUARANTEED': 136,
        'D_INTL_GUARANTEE': 137,
        # Credit Risk rows 28-38's sectors: the 2024 sheet's rows 165-175/191-201
        # read Data 147-157/163-173, the 2023 sheet's read two rows lower.
        'SECTORS': [
            ('shock3_agriculture', 149, 165),
            ('shock3_mining', 150, 166),
            ('shock3_manufacturing', 151, 167),
            ('shock3_construction', 152, 168),
            ('shock3_trade', 153, 169),
            ('shock3_tourism', 154, 170),
            ('shock3_nbfi', 155, 171),
            ('shock3_transport_communication', 156, 172),
            ('shock3_personal', 157, 173),
            ('shock3_electricity_gas', 158, 174),
            ('shock3_other', 159, 175),
        ],
    },
    'model_ir': {
        'D_TOTAL_CAPITAL': 77,
        'D_RWA': 88,
        'D_PERFORMING_LOANS': 92,
        'D_BUCKET_ASSETS': [254, 255, 256, 257, 258, 259],
        'D_BUCKET_LIABILITIES': [261, 262, 263, 264, 265, 267],
        'D_BOND_VOLUME': [288, 289, 290, 291, 292, 293],
        'D_GOVT_BONDS': 8,              # same row in both files
    },
    'model_fx': {
        'D_TOTAL_CAPITAL': 77,
        'D_RWA': 88,
        'D_NET_OPEN_POSITION': 348,
        'D_USD': 349,
        'D_EUR': 350,
        'D_GBP': 351,
        'D_ZAR': 352,
        'D_CHF': 353,
        'D_OTHER_CCY': 354,
        'D_FX_LOANS': 355,
        'OPEN_POSITION_ROW': 349,       # the sheet's row-43 read (B7)
    },
    'model_income': {
        'D_TOTAL_CAPITAL': 77,
        'D_RWA': 88,
    },
    'model_liquidity': {
        'D_TOTAL_ASSETS': 19,           # same row in both files
        'D_LIQUID_ASSETS': 334,
        'D_DEPOSITS': [236, 237, 239, 240, 242, 243],
    },
    'model_scenario': {
        'D_TOTAL_ASSETS': 19,           # same row in both files
        'D_LIQUID_ASSETS': 334,         # MF Scenario row 230's read (2024: 332)
        'D_TOTAL_LIABILITIES': 29,
        'D_TOTAL_EQUITY': 35,
        'D_GROSS_INTEREST_INCOME': 39,
        'D_NET_INTEREST_INCOME': 41,
        'D_NON_INTEREST_INCOME': 46,
        'D_NON_INTEREST_EXPENSE': 50,
        'D_PROVISIONS': 53,
        'D_NPAT': 59,
        'D_TOTAL_CAPITAL': 76,
        'D_RWA': 88,
        'D_PROFITS_3YR': [360, 361, 362],
        'D_PROFITS_5YR': 363,
        # The balance-sheet comparisons block and the tail ratios.
        'D_GROSS_LOANS': 91,            # 2024: 89
        'D_NPL': 95,                    # 2024: 93
        'D_PROVISIONS_HELD': 101,       # 2024: 99
        'D_INTEREST_IN_SUSPENSE': 132,  # 2024: 130
        'D_NET_LOANS': 133,             # 2024: 131
        'D_TOTAL_DEPOSITS': 234,        # 2024: 232
        'D_LARGEST_EXPOSURES': [214, 218],   # 2024: (212, 216)
        'D_FX_LOANS': 355,              # 2024: 353
        'D_ROA_STDEV': 372,             # 2024: 370
    },
}

MODULES = {'model_shocks': model_shocks, 'model_ir': model_ir,
           'model_fx': model_fx, 'model_income': model_income,
           'model_liquidity': model_liquidity, 'model_scenario': model_scenario}


def wiring_rows():
    """Every Data row the 2023 sheet references through these constants."""
    rows = set()
    for attrs in WIRING_2023.values():
        for value in attrs.values():
            if isinstance(value, list):
                for item in value:
                    rows.update(item[1:] if isinstance(item, tuple) else (item,))
            else:
                rows.add(value)
    return rows


def apply_wiring(on, wide=None):
    """Swap the engine constants for the rows the 2023 file reads.

    With a frame, any of those rows the round's pivot dropped (all-null in the
    sheet, e.g. row 243) is added as zero - Excel reads an absent cell as zero
    inside a formula.  This matters for the paths that call another engine's
    shock functions directly (model_income -> model_shocks), which do not go
    through that engine's own missing-column guard.
    """
    saved = []
    for mod_name, attrs in WIRING_2023.items():
        module = MODULES[mod_name]
        for attr, target in attrs.items():
            old = getattr(module, attr)
            saved.append((module, attr, old))
            if on:
                setattr(module, attr, target)
    if on and wide is not None:
        for row in wiring_rows():
            if row not in wide.columns:
                wide[row] = 0.0
        # Credit Risk row 159's post-shock provisioning ratio divides by
        # AQ80+AQ83, the sheet's provision subtotal; the platform keeps that
        # subtotal in D_PROV_TOTAL (Data row 99, which equals the grade rows in
        # the 2024 file).  The 2023 sheet builds the subtotal from the same
        # grade rows its wiring moved (Data 103/104/106/107/108), so
        # materialise the subtotal the sheet computes, as its formulas do.
        attrs = WIRING_2023['model_shocks']
        grades = [attrs[key] for key in ('D_PROV_PASS', 'D_PROV_SM',
                                         'D_PROV_SUB', 'D_PROV_DOUBTFUL',
                                         'D_PROV_LOSS')]
        wide[attrs['D_PROV_TOTAL']] = wide[grades].sum(axis=1)
    return saved


def restore(saved):
    for module, attr, old in saved:
        setattr(module, attr, old)


# --------------------------------------------------------------------------

def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument('--round', required=True, help='reporting date, e.g. 2024-03-30')
    parser.add_argument('--mode', choices=['shipping', 'bot-wiring'], default='shipping')
    parser.add_argument('--sheet', help='only this engine (credit, interest, fx, income, liquidity, liquidity-post, scenario)')
    parser.add_argument('--workbook', help='override the workbook path')
    args = parser.parse_args()

    meta, wide, values = load_round(args.round)
    workbook = Path(args.workbook) if args.workbook else ROOT / meta['source_workbook']
    if not workbook.exists():
        raise SystemExit(f'workbook not found: {workbook}')
    # Excel locks an open workbook against readers; run against a snapshot of
    # it instead (the file name - which drives the wiring mode below - is
    # unchanged by the snapshot's prefix).
    from snapshot import snapshot_if_locked
    read_path = Path(snapshot_if_locked(str(workbook)))
    if read_path != workbook:
        print(f"{workbook.name} is open in Excel - reading a snapshot")

    min_car = values.get('minimum_capital_requirement')
    if min_car is None:
        raise SystemExit('minimum_capital_requirement is blank for this round')
    months = rounds.effective_months(meta['month_count'], values)

    print(f"Round {meta['reporting_date']} ({meta['label']}) - {months} months - "
          f"{meta['source_workbook']}")
    print(f"Mode: {args.mode}   workbook: {workbook.name}")
    print()

    cells = load_cells(read_path)

    import explanations                                # noqa: E402  (same package)
    from explanations import explain                   # noqa: E402

    wiring = 'BOT' in workbook.name.upper()
    policy = model_ratios.load_policy(meta['reporting_date'])

    if args.mode == 'bot-wiring':
        saved = apply_wiring(True, wide)
        try:
            engines = run_engines(wide, values, min_car, months, only=args.sheet,
                            period_months=meta['month_count'], policy=policy)
        finally:
            restore(saved)
        wiring_cells = set()
    else:
        engines = run_engines(wide, values, min_car, months, only=args.sheet,
                            period_months=meta['month_count'], policy=policy)
        wiring_cells = set()
        if wiring:
            # Which of the shipping differences are the 2023 file's mis-wiring?
            # A cell qualifies when the wiring run reproduces the workbook and
            # the shipping run does not - per-cell evidence, not a row list.
            saved = apply_wiring(True, wide)
            try:
                wired = run_engines(wide, values, min_car, months, only=args.sheet,
                            period_months=meta['month_count'], policy=policy)
            finally:
                restore(saved)
            shipping_vals = engine_values(engines)
            wired_vals = engine_values(wired)
            for name, sheet, payloads in engines:
                for payload in payloads:
                    letters = letter_map(cells, sheet, payload)
                    for item in payload.get('rows', []):
                        row = item.get('row_number')
                        if row is None:
                            continue
                        for key in item.get('values', {}):
                            if is_agg(key):
                                continue
                            got = shipping_vals.get((sheet, row, key))
                            got_w = wired_vals.get((sheet, row, key))
                            if got is None or got_w is None:
                                continue
                            col = letters.get(key)
                            if col is None:
                                continue
                            want = cell_value(cells, sheet, col, row)
                            if want is None:
                                continue
                            tol = TOL * max(1.0, abs(want))
                            if abs(got_w - want) <= tol and abs(got - want) > tol:
                                wiring_cells.add((sheet, row, key))

    explanations.CONTEXT = {
        'round': meta['reporting_date'],
        'workbook': workbook.name,
        'mode': args.mode,
        'wiring_cells': wiring_cells,
        'no_value': workbook_kinds(engines, cells),
        'null_cells': {cell for cell, got in engine_values(engines).items()
                       if got is None},
    }

    total_unexplained = 0
    for name, sheet, payloads in engines:
        if sheet not in cells:
            print(f'{name:10} sheet {sheet!r} missing from the workbook - skipped')
            continue
        shown = {item.get('row_number'): item.get('values', {})
                 for payload in payloads
                 for item in payload.get('rows', [])}
        counts, worst, explained, owners, unexplained = compare(
            name, sheet, payloads, cells, explain, shown)
        bank_bad, bank_all = counts['bank']
        agg_bad, agg_all = counts['agg']
        print(f'{name:10} {sheet:20} institutions {bank_bad}/{bank_all} differ, '
              f'aggregates {agg_bad}/{agg_all} (worst {worst:.2e}, '
              f'identical blanks {counts["blank"]})')
        for reason, n in sorted(explained.items(), key=lambda kv: -kv[1]):
            r, k, g = owners[reason]
            print(f'      documented: {n:5}  {reason}   [{k} r{r}, e.g. '
                  f'{fmt(shown.get(r, {}).get(k))}]')
        total_unexplained += len(unexplained)
        for example in unexplained[:8]:
            print(f'      UNEXPLAINED {example}')

    print()
    if total_unexplained == 0:
        print('VERDICT: no unexplained differences.')
        return 0
    print(f'VERDICT: {total_unexplained} unexplained differences (showing up to 8 each).')
    return 1


if __name__ == '__main__':
    raise SystemExit(main())
