"""Spot-check the Reports tables' sources against the workbook's own links.

The Reports sheet re-draws numbers computed elsewhere; the platform publishes
the same tables live.  This check proves the *mapping*: for a sample of the
sheet's cells it confirms the workbook's own Reports cell and the source cell
the platform's table reads hold the same number in the workbook - so the live
table traces to the same place the slide does.  It is a mapping audit, not a
full comparison: the report tables carry the engines' documented deviations
wherever their sources do.

Usage:
    python verification/verify_reports.py --round 2024-03-30
"""
import argparse
import re
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / 'verification'))

from xlsxdump import dump, shared_strings, sheet_paths      # noqa: E402
from verify_round import load_cells                          # noqa: E402

# The Reports cells to trace.  Each one's *own formula* (read from the
# workbook) names the source cell, so the check is self-describing and works
# for both files - the 2023 file's links sit on its own rows.
ANCHORS = ['C6', 'C7', 'C252', 'C280', 'C290', 'C296',
           'G6', 'G7', 'G252', 'H7']

_PLAIN_REFERENCE = re.compile(r"^'?([^'!]+)'?!\$?([A-Z]{1,3})\$?(\d+)$")


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument('--round', required=True)
    args = parser.parse_args()

    from verify_round import load_round
    from snapshot import snapshot_if_locked
    meta, _wide, _values = load_round(args.round)
    workbook = ROOT / meta['source_workbook']
    z = zipfile.ZipFile(snapshot_if_locked(str(workbook)))
    strings = shared_strings(z)
    sheets = dict(sheet_paths(z))
    cells = {name: dump(z, path, strings) for name, path in sheets.items()}

    def value(sheet, ref):
        cell = cells[sheet].get(ref)
        if not cell:
            return None
        try:
            return float(cell[1])
        except (TypeError, ValueError):
            return None

    bad = skipped = checked = 0
    for reports_ref in ANCHORS:
        cell = cells['Reports'].get(reports_ref)
        formula = (cell[0] or '') if cell else ''
        match = _PLAIN_REFERENCE.match(formula.strip())
        if not match:
            skipped += 1          # a computed cell (an IF chain), not a link
            continue
        source_sheet, col, row = match.groups()
        source_ref = f'{col}{row}'
        want = value('Reports', reports_ref)
        source = value(source_sheet, source_ref)
        if want is None and source is None:
            continue
        checked += 1
        # A blank source cell links as 0 in Excel, so an empty source under a
        # link that caches 0 is consistent, not a mismatch.
        source_reading = 0.0 if source is None else source
        if want is None or abs(want - source_reading) > 1e-6 * max(1.0, abs(source_reading)):
            bad += 1
            print(f'  MISMATCH Reports!{reports_ref} = {want} but '
                  f"{source_sheet}!{source_ref} = {source}")
    print(f'Reports mapping spot-check vs {workbook.name}: '
          f'{checked} links traced, {skipped} computed cells skipped, '
          f'{bad} mismatches.')
    if bad:
        return 1
    print('VERDICT: every checked Reports cell traces to the source the '
          'platform\'s tables read.')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
