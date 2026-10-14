"""The Reports sheet (PART K) - the presentation layer, composed live.

The workbook's Reports sheet is 763 rows of presentation slides: ~40 small
tables (plus 19 charts) that *re-draw* numbers computed elsewhere - 11,847
formulas, none of them new modelling.  Modernising it means not cloning that
static grid but publishing the same tables live, so a number on a report page
cannot disagree with the tab it came from.  Each table here is assembled from
the engine payloads - no new modelling, no cell-for-cell layout - and the
verification harness spot-checks the assembled numbers against the workbook's
own cached Reports cells (verification/verify_reports.py).

The families the workbook presents, and what this module covers:

    Multi-factor (G1-G3)          MF Scenario: result, contributions, B/S items
    Per-shock CAR                 each risk sheet's headline CAR
    Liquidity tests               Liquidity Risk (Pre), day 1 of each table
    Net open FX position          FX Risk's direct-impact block
    System totals                 Data sheet aggregates
"""
import numpy as np
import pandas as pd

DAY_ONE_LABELS = (
    'End of day Cash after withdrawals',
    'Withdrawals',
    'Able to meet current day withdrawals ? (1=No)',
    'Closing Balances (after withdrawals)',
)


def _values(values, wave):
    return {k: (None if values.get(k) is None or pd.isna(values.get(k))
                else float(values[k]))
            for k in wave}


def _from_row(row_number, label, unit, values, wave):
    return {'row_number': row_number, 'label': label, 'unit': unit,
            'values': _values(values, wave)}


def _table(key, title, note, rows):
    return {'key': key, 'title': title, 'note': note, 'rows': rows}


def _engine_rows(block, wave):
    return {row['row_number']: row for row in block['rows']}


def _pick(block, row_numbers, wave):
    by = _engine_rows(block, wave)
    return [_from_row(n, by[n]['label'], by[n]['unit'], by[n]['values'], wave)
            for n in row_numbers if n in by]


def build(wide, values, min_car, months=None, period_months=None,
          policy=None, banks=None):
    """The report tables, from one run of every engine."""
    import model_fx
    import model_income
    import model_ir
    import model_liquidity
    import model_scenario
    import model_shocks

    months = 6 if months is None else months
    period_months = months if period_months is None else period_months
    wide = wide.fillna(0)
    wave = wide.index

    shocks = model_shocks.build(wide.copy(), values, min_car, [1, 2, 3, 4])
    ir = model_ir.build(wide.copy(), values, min_car, [1, 2], months=months)
    fx_shocks, _fx_carry = model_fx.build(wide.copy(), values, min_car, [1, 2, 3])
    liquidity = {b['shock']: b for b in
                 model_liquidity.build(wide.copy(), values, banks=banks)}
    mf_list, _part_j = model_scenario.build_blocks(
        wide.copy(), values, min_car, months=months,
        period_months=period_months, banks=banks, policy=policy)
    mf = {b['shock']: b for b in mf_list}

    tables = []

    # --- multi-factor headline and contributions (sheet G1-G2) ------------
    tables.append(_table(
        'g1_headline', 'Multi-factor: the system after all shocks',
        'The combined scenario\'s own headline rows (MF Scenario steps 1-2 '
        'and the regulatory-capital block)',
        _pick(mf['step1'], [40, 47, 82, 89, 94, 95], wave) +
        _pick(mf['regcap'], [196, 197, 198, 203], wave)))

    causes = [(41, 'Credit - new provisions'), (42, 'FX - direct'),
              (43, 'FX - indirect provisions'), (44, 'Interest - direct'),
              (45, 'Interest - indirect provisions'),
              (46, 'Lost income on new NPLs')]
    by = _engine_rows(mf['step1'], wave)
    tables.append(_table(
        'g2_contributions', 'Multi-factor: what moved the capital',
        'Each selected shock\'s impact as a share of pre-shock capital',
        [_from_row(n, label, '%', by[n]['values'], wave)
         for n, label in causes if n in by]))

    tables.append(_table(
        'g3_balance_sheet', 'Multi-factor: balance-sheet items',
        'Pre and post-shock totals from the combined scenario',
        _pick(mf['balance'], [147, 148, 151, 152, 155, 156], wave)))

    # --- per-shock CAR ----------------------------------------------------
    per_shock = []
    for base, shock_list in ((100, shocks), (200, ir), (300, fx_shocks)):
        for shock in shock_list:
            if not isinstance(shock, dict) or 'rows' not in shock:
                continue
            car = next((r for r in shock['rows'] if r.get('is_car')), None)
            if car:
                per_shock.append(_from_row(
                    base + int(shock.get('shock', 0) or 0),
                    f"{shock.get('title', 'Shock')} - post-shock CAR", '%',
                    car['values'], wave))
    tables.append(_table(
        'per_shock_car', 'Single shocks: post-shock CAR',
        'Each risk sheet\'s own headline CAR, per bank', per_shock))

    # --- liquidity, day 1 of each table -----------------------------------
    day_one = []
    for key, base in (('simple', 400), ('selective', 410)):
        rows = [r for r in liquidity.get(key, {}).get('rows', [])
                if r.get('part') == 'Day 1' and r['label'] in DAY_ONE_LABELS]
        for i, row in enumerate(rows):
            day_one.append(_from_row(base + i, row['label'], row['unit'],
                                     row['values'], wave))
    tables.append(_table(
        'liquidity_day1', 'Liquidity tests: day 1',
        'The first day of each five-day test (simple and flight-to-safety)',
        day_one))

    # --- the FX NOP block --------------------------------------------------
    # FX payloads carry the direct-impact block; the position itself is the
    # Data sheet's, so it is not repeated here.

    return {
        'groups': [t for t in tables if t['rows']],
        'sources': {
            'g1_headline': 'MF Scenario',
            'g2_contributions': 'MF Scenario',
            'g3_balance_sheet': 'MF Scenario',
            'per_shock_car': 'Credit / Interest Rate / FX risk sheets',
            'liquidity_day1': 'Liquidity Risk (Pre)',
        },
    }
