"""Dump an xlsm sheet as a grid of (cell, formula, value).

Stdlib only - reads the raw OOXML so we see the formulas Excel actually stored,
including shared-formula masters, rather than a library's interpretation.
"""
import re
import sys
import zipfile
import xml.etree.ElementTree as ET

NS = {
    'main': 'http://schemas.openxmlformats.org/spreadsheetml/2006/main',
    'r': 'http://schemas.openxmlformats.org/officeDocument/2006/relationships',
}
M = '{%s}' % NS['main']


def col_to_num(ref):
    letters = re.match(r'([A-Z]+)', ref).group(1)
    n = 0
    for ch in letters:
        n = n * 26 + (ord(ch) - 64)
    return n


def num_to_col(n):
    s = ''
    while n:
        n, rem = divmod(n - 1, 26)
        s = chr(65 + rem) + s
    return s


def sheet_paths(z):
    """sheet name -> zip path, via workbook.xml and its rels."""
    wb = ET.fromstring(z.read('xl/workbook.xml'))
    rels = ET.fromstring(z.read('xl/_rels/workbook.xml.rels'))
    rid_target = {r.get('Id'): r.get('Target') for r in rels}
    out = []
    for sh in wb.iter(M + 'sheet'):
        target = rid_target[sh.get('{%s}id' % NS['r'])]
        if not target.startswith('xl/'):
            target = 'xl/' + target.lstrip('/')
        out.append((sh.get('name'), target))
    return out


def shared_strings(z):
    if 'xl/sharedStrings.xml' not in z.namelist():
        return []
    root = ET.fromstring(z.read('xl/sharedStrings.xml'))
    out = []
    for si in root.iter(M + 'si'):
        out.append(''.join(t.text or '' for t in si.iter(M + 't')))
    return out


def dump(z, path, strings):
    """(ref, formula, value) for every cell that has either."""
    root = ET.fromstring(z.read(path))
    cells = {}
    # Shared formulas: master holds the text, the rest reference it by si.
    masters = {}
    for c in root.iter(M + 'c'):
        f = c.find(M + 'f')
        if f is not None and f.get('t') == 'shared' and f.get('ref'):
            masters[f.get('si')] = (c.get('r'), f.text or '')

    for c in root.iter(M + 'c'):
        ref = c.get('r')
        f = c.find(M + 'f')
        v = c.find(M + 'v')
        formula = None
        if f is not None:
            if f.get('t') == 'shared' and not f.text:
                master_ref, master_text = masters.get(f.get('si'), (None, None))
                if master_text:
                    # Translate the master's relative refs to this cell.
                    formula = shift(master_ref, ref, master_text)
            else:
                formula = f.text
        value = None
        if v is not None:
            value = v.text
            if c.get('t') == 's':
                value = strings[int(value)]
            elif c.get('t') == 'str':
                pass
        if formula is not None or value is not None:
            cells[ref] = (formula, value)
    return cells


CELL_RE = re.compile(r'(\$?)([A-Z]+)(\$?)(\d+)')


def shift(src_ref, dst_ref, formula):
    """Rewrite a shared formula from src_ref to dst_ref."""
    sc, sr = re.match(r'([A-Z]+)(\d+)', src_ref).groups()
    dc, dr = re.match(r'([A-Z]+)(\d+)', dst_ref).groups()
    dcol, drow = col_to_num(dc + '1'), int(dr)
    scol, srow = col_to_num(sc + '1'), int(sr)

    def repl(m):
        abs_col, col, abs_row, row = m.groups()
        nc = col if abs_col else num_to_col(col_to_num(col + '1') + dcol - scol)
        nr = row if abs_row else str(int(row) + drow - srow)
        return f'{abs_col}{nc}{abs_row}{nr}'

    return CELL_RE.sub(repl, formula)


def cell_order(ref):
    return int(re.search(r'\d+', ref).group()), col_to_num(ref)


def main():
    z = zipfile.ZipFile(sys.argv[1])
    want = sys.argv[2] if len(sys.argv) > 2 else None
    strings = shared_strings(z)
    for name, path in sheet_paths(z):
        if want and name != want:
            continue
        print(f'===== SHEET: {name}  ({path}) =====')
        cells = dump(z, path, strings)
        for ref in sorted(cells, key=cell_order):
            formula, value = cells[ref]
            if formula:
                print(f'{ref}\t={formula}\t[{value}]')
            else:
                print(f'{ref}\t{value!r}')


if __name__ == '__main__':
    main()
