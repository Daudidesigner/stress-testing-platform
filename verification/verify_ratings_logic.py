"""Prove the ratings mechanics against the workbook's own numbers.

The harness excuses the MF Scenario tail in one family (explanations.TAIL_CHAIN)
because every tail value is built from rows that already carry documented
deviations.  That would hide a wrong threshold or a flipped comparison, so the
mechanics get their own test: feed the workbook's *cached ratios* (MF Scenario
rows 290-316) through model_ratios' rating engine and compare against the
workbook's *cached grades* (rows 334-360) and probabilities of default (rows
375-401), then feed those cached grades through the grouping weights and
compare the grouped rows (323-331, 364-372).  Everything compared here comes
from the workbook's own cells, so a mismatch is the platform's policy handling
- the thresholds, each ratio's direction, the weights, the regime mask or the
PD scale - and nothing else.

Usage:
    python verification/verify_ratings_logic.py --round 2024-03-30
"""
import argparse
import sys
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / 'verification'))

import model_ratios                                          # noqa: E402
import seed_assumptions                                      # noqa: E402
from verify_round import (cell_value, letter_map, load_cells,  # noqa: E402
                          load_round)

TOL = 1e-6
SHEET = 'MF Scenario'


def workbook_regime(cells, values):
    """The regime the workbook itself is set to: Assumptions S!C296.

    Read from the file rather than from the round's stored assumptions.  The
    selector is editable - the Ratings tab writes it, and app.py accepts a
    `ratings_regime` query override - so reading it live would turn this proof
    red whenever someone changed a setting, which says nothing about the
    rating engine the test exists to check.  The workbook's own cell is the
    reference the grades and PDs beside it were computed under.

    The text is mapped exactly as seed_assumptions maps it, so the two cannot
    drift apart.  The cell holds a word ('BOT CAEL'), so it has to be read
    raw: verify_round.cell_value() is numeric-only and gives None for text.
    """
    cell = cells.get('Assumptions S', {}).get('C296')
    raw = cell[1] if cell else None
    if isinstance(raw, str):
        mapped = seed_assumptions.TEXT_AS_NUMBER.get(raw.strip())
        if mapped is not None:
            return int(mapped)
    try:
        return int(float(raw))
    except (TypeError, ValueError):
        return model_ratios.regime_key(values)

GROUP_ROWS = {
    'grades': [(323, 'CAEL overall'), (325, 'CAEL class'), (326, 'CAEL class'),
               (327, 'CAEL class'), (328, 'CAEL class'), (330, 'FSI overall')],
    'pds': [(364, 'CAEL overall'), (366, 'CAEL class'), (367, 'CAEL class'),
            (368, 'CAEL class'), (369, 'CAEL class'), (371, 'FSI overall')],
}


def _row_series(cells, letters, keys, row):
    return pd.Series({key: cell_value(cells, SHEET, letters[key], row)
                      for key in keys}, dtype='float64')


def _compare(name, checked, mismatches, row, key, want, got):
    if want is None or pd.isna(want):
        return checked
    checked += 1
    if got is None or pd.isna(got) or abs(float(got) - float(want)) > TOL:
        mismatches.append((name, row, key, want, got))
    return checked


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument('--round', required=True)
    args = parser.parse_args()

    meta, _wide, values = load_round(args.round)
    policy = model_ratios.load_policy(meta['reporting_date'])
    if not policy:
        raise SystemExit(f'No ratings policy for round {meta["reporting_date"]} '
                         f'- run load_round.py first')
    workbook = ROOT / meta['source_workbook']
    from snapshot import snapshot_if_locked
    cells = load_cells(snapshot_if_locked(str(workbook)))
    letters = letter_map(cells, SHEET)
    keys = sorted(letters)
    if not keys:
        raise SystemExit(f'No institution columns mapped on {SHEET!r}')

    regime = workbook_regime(cells, values)
    scale = model_ratios.pd_scale(values)
    if regime != model_ratios.regime_key(values):
        print(f'Note: the round is set to '
              f'{model_ratios.regime_label(model_ratios.regime_key(values))!r} '
              f'(ratings_regime={model_ratios.regime_key(values)}); the workbook '
              f'it was loaded from is set to {model_ratios.regime_label(regime)!r} '
              f'(Assumptions S!C296). Testing against the workbook.')

    # 1. The workbook's cached ratios -> the platform's grades.
    ratios = {}
    for po in policy:
        series = _row_series(cells, letters, keys,
                             po['excel_row'] - model_ratios.RATIO_ROW_OFFSET)
        if series.notna().any():
            ratios[po['excel_row']] = series
    grades = model_ratios.rating_series(ratios, policy, regime)
    mismatches = []
    graded_checked = 0
    for po in policy:
        row = po['excel_row']
        want = _row_series(cells, letters, keys,
                           row + model_ratios.RATING_ROW_OFFSET)
        got = grades.get(row)
        for key in keys:
            graded_checked = _compare('grade', graded_checked, mismatches,
                                      row, key, want.get(key),
                                      None if got is None else got.get(key))

    # 2. The workbook's cached grades -> the platform's PD scale.
    workbook_grades = {po['excel_row']: _row_series(
        cells, letters, keys, po['excel_row'] + model_ratios.RATING_ROW_OFFSET)
        for po in policy}
    pds = {row: model_ratios.pd_for(series, scale)
           for row, series in workbook_grades.items()}
    pd_checked = 0
    for po in policy:
        row = po['excel_row'] + model_ratios.PD_ROW_OFFSET
        want = _row_series(cells, letters, keys, row)
        got = pds.get(po['excel_row'])
        for key in keys:
            pd_checked = _compare('pd', pd_checked, mismatches, row, key,
                                  want.get(key),
                                  None if got is None else got.get(key))

    # 3. The workbook's cached grades through the grouping weights.
    index = pd.Index(keys)
    groups = model_ratios.group_ratings(workbook_grades, policy, regime, index)
    group_pds = model_ratios.group_pds(pds, policy, regime, index)
    group_checked = 0
    for group_row, _kind in GROUP_ROWS['grades']:
        want = _row_series(cells, letters, keys, group_row)
        got = groups.get(group_row)
        for key in keys:
            group_checked = _compare('group', group_checked, mismatches,
                                     group_row, key, want.get(key),
                                     None if got is None else got.get(key))
    for group_row, _kind in GROUP_ROWS['pds']:
        want = _row_series(cells, letters, keys, group_row)
        got = group_pds.get(group_row)
        for key in keys:
            group_checked = _compare('group-pd', group_checked, mismatches,
                                     group_row, key, want.get(key),
                                     None if got is None else got.get(key))

    print(f"Ratings logic vs {workbook.name} (round {meta['reporting_date']}, "
          f"regime {model_ratios.regime_label(regime)}):")
    print(f'  grades checked   {graded_checked}')
    print(f'  PDs checked      {pd_checked}')
    print(f'  grouped checked  {group_checked}')
    if mismatches:
        print(f'  MISMATCHES: {len(mismatches)}')
        for name, row, key, want, got in mismatches[:20]:
            print(f'    [{name}] row {row} {key}: workbook={want} platform={got}')
        return 1
    print('VERDICT: the rating engine reproduces every cached grade and PD.')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
