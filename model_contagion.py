"""The Contagion Risk sheet (PART H) - the interbank contagion test.

The sheet owns the model's net large-exposure matrix (Table F1) and runs the
"who fails because a counterparty failed" rule over it twice (Table F2).  In
the workbook that matrix is *hand-typed* - pasted from an external master, not
linked to the Data sheet - and it is a different dataset from the Data sheet's
reported exposure block (only 75 of its 656 non-zero cells appear anywhere in
Data's).  The Bank has ruled - via the platform's documented position - that
the *reported* matrix governs: this engine reads Data rows 379-438, the same
block MF Scenario's step 4 uses, so the two contagion surfaces cannot
disagree (BOT_QUESTIONS B18).

The shape of the rule, exactly as both sheets iterate it:

    capital_n = capital_{n-1} + sum over newly failed r of min(M[r, l], 0)
    rwa_n     = rwa_{n-1} + (capital_n - capital_{n-1}) x impact / 100
    new failures = banks whose capital was positive entering and is negative
                   leaving

`iterate` is the single implementation; MF Scenario's step 4 and this sheet's
engine both call it.  Counterparties are paired *by name* (the sheet's own
lists are mis-ordered against the matrix - B14), and the iteration stops when
no new bank fails.

The sheet's own iteration blocks are not a verification target: its failure
vectors are typed values whose cached results contradict them, and its third
iteration is gated but never computed.  What the platform emits against the
sheet is the exposure strip (rows 82-137), its column totals (row 142), the
original capital/RWA/CAR (rows 143-145) and the position after the first round
(rows 213-215).  That last block deliberately departs from the sheet's own
MAX(G83:G141), which charges each column only its smallest single loss and so
leaves the aggregate columns looking untouched; the platform shows the first
iteration's capital, RWA and CAR instead, which is what the cascade table
beneath it publishes.  The iterations themselves are published as a
`diagnostics` block for the Contagion tab.
"""
import numpy as np
import pandas as pd

# The Data sheet's exposure block: one counterparty per row, in the sheet's
# own order (data-row 379 = NMB ... 438 = FIRSTHOUSING).  Cell (r, l) is the
# signed net position of counterparty r vis-a-vis lender l; a negative cell
# means r owes l, and only negative cells become losses.
EXPOSURE_COUNTERPARTIES = [
    ('NMB', 379), ('CRDB', 380), ('NBC', 381), ('STANCHART', 382),
    ('STANBIC', 383), ('DTB', 384), ('EXIM', 385), ('CITIBANK', 386),
    ('BBT', 387), ('PBZ', 388), ('TOP 5', 389), ('TOP 10', 390),
    ('FROM 11 TO 30', 391), ('FROM 31 TO 52', 392), ('TIBD', 393),
    ('TADB', 394), ('KCB', 395), ('EQUITY', 396), ('AZANIA', 397),
    ('TPB', 398), ('I&M', 399), ('BOA', 400), ('TIBC', 401), ('CBA', 402),
    ('ABC', 403), ('FNB', 404), ('HABIB', 405), ('AMANA', 406), ('ECO', 407),
    ('MCB', 408), ('BARODA', 409), ('NIC', 410), ('BOI', 411), ('AKIBA', 412),
    ('DCB', 413), ('ICB', 414), ('ACCESS', 415), ('UBA', 416),
    ('CHINAD', 417), ('UBL', 418), ('CANARA', 419), ('FINCA', 420),
    ('MAENDELEO', 421), ('LETSHEGO', 422), ('VISION', 423), ('UCHUMI', 424),
    ('MWALIMU', 425), ('GT', 426), ('EFC', 427), ('MWANGA', 428),
    ('MUCOBA', 429), ('YETU', 430), ('CHINAC', 431), ('KCBL', 432),
    ('TCB', 433), ('HAKIKA', 434), ('GOV', 435), ('BOT', 436),
    ('TMRC', 437), ('FIRSTHOUSING', 438),
]


def exposure_matrix(wide, counterparties=EXPOSURE_COUNTERPARTIES):
    """{counterparty: per-lender loss series} - only the "owes" cells."""
    return {name: (wide[row].clip(upper=0) if row in wide.columns
                   else pd.Series(0.0, index=wide.index))
            for name, row in counterparties}


def iterate(exposure, capital, rwa, impact, max_iterations=4):
    """The sheet's contagion rule, iterated until no new failures.

    Returns a list of per-iteration dicts: the loss charged, the capital and
    RWA leaving the iteration, the CAR, and the new-failure flags.  The first
    entry starts from the banks whose capital is already negative; later ones
    from the previously new failures.
    """
    index = pd.Series(capital).index
    failed = {name: float((capital.get(name, 0) or 0) < 0)
              for name, _row in exposure.items()}
    # A bank with no data cannot be judged; treat missing as not failed.
    failed = {name: (1.0 if flag == 1.0 else 0.0) for name, flag in failed.items()}
    cap_now, rwa_now = pd.Series(capital), pd.Series(rwa)
    history = []
    for _n in range(max_iterations):
        loss = pd.Series(0.0, index=index)
        for name, series in exposure.items():
            flag = failed.get(name)
            if flag:
                loss = loss + flag * series
        cap_next = cap_now + loss
        rwa_next = rwa_now + (cap_next - cap_now) * impact / 100
        new_failures = ((cap_now > 0) & (cap_next < 0)).astype(float)
        car_next = pd.Series(
            np.where(rwa_next == 0, 0.0, 100 * cap_next / rwa_next),
            index=index)
        history.append({
            'loss': loss, 'capital': cap_next, 'rwa': rwa_next,
            'car': car_next, 'new_failures': new_failures,
            'failed_entering': dict(failed),
        })
        if not bool(new_failures.any()):
            break
        failed = {name: float(new_failures.get(name, 0.0))
                  for name, _row in exposure.items()}
        cap_now, rwa_now = cap_next, rwa_next
    return history


def build(wide, assumptions, banks=None, counterparties=EXPOSURE_COUNTERPARTIES):
    """The Contagion Risk sheet's payloads, plus the iteration diagnostics."""
    from model_scenario import D_TOTAL_CAPITAL, D_RWA, pct

    wide = wide.fillna(0)
    capital = wide[D_TOTAL_CAPITAL]
    rwa = wide[D_RWA]
    impact = pct(assumptions, 'contagion_impact_ratio')
    exposure = exposure_matrix(wide, counterparties)

    index = wide.index
    car = pd.Series(np.where(rwa == 0, 0.0, 100 * capital / rwa), index=index)

    # The exposure strip: one row per counterparty, per lender column.
    strip_rows = []
    strip = {}
    for i, (name, _row) in enumerate(counterparties):
        strip[name] = exposure[name]
        strip_rows.append((82 + i, name, 'TZS', exposure[name]))
    totals = pd.Series(0.0, index=index)
    for name in strip:
        totals = totals + strip[name]

    history = iterate(exposure, capital, rwa, impact)
    # The "lowest" trio is the position after the first round of the cascade:
    # every loss the failed counterparties actually charge.  The sheet's own
    # cells take MAX(G83:G141) instead, which picks out the *smallest* single
    # write-off in the column and leaves the four aggregate columns looking
    # untouched - and since the platform runs its own matrix (B18), that
    # formula could match neither the sheet's figure nor the cascade below it.
    # These are literally the series the cascade table publishes for iteration
    # 1, so the block and the table cannot disagree.
    first = history[0]
    diagnostics = {
        'impact_ratio': impact,
        'iterations': [
            {
                'iteration': n + 1,
                'capital': {k: (None if pd.isna(v) else float(v))
                            for k, v in h['capital'].items()},
                'car': {k: (None if pd.isna(v) else float(v))
                        for k, v in h['car'].items()},
                'new_failures': [k for k, v in h['new_failures'].items() if v],
                'failed_entering': [k for k, v in h['failed_entering'].items() if v],
            }
            for n, h in enumerate(history)
        ],
        'converged': len(history) < 4 or not bool(
            history[-1]['new_failures'].any()),
    }

    return {
        'matrix': {
            'key': 'contagion_matrix',
            'title': 'Interbank exposures (reported matrix)',
            'rows': [
                {'row_number': 82 + i, 'label': name, 'unit': 'TZS',
                 'series': exposure[name]}
                for i, (name, _row) in enumerate(counterparties)
            ] + [{'row_number': 142, 'label': 'Total', 'unit': 'TZS',
                  'series': totals}],
            'parts': {},
        },
        'capital': {
            'key': 'contagion_capital',
            'title': 'Capital before and after the first round',
            'rows': [
                {'row_number': 143, 'label': 'Capital (original, before any shocks)',
                 'unit': 'TZS', 'series': capital},
                {'row_number': 144, 'label': 'RWA (original, before any shocks)',
                 'unit': 'TZS', 'series': rwa},
                {'row_number': 145, 'label': 'CAR (original, before any shocks)',
                 'unit': '%', 'series': car},
                {'row_number': 213, 'label': 'Capital after the first round',
                 'unit': 'TZS', 'series': first['capital']},
                {'row_number': 214, 'label': 'RWA after the first round',
                 'unit': 'TZS', 'series': first['rwa']},
                {'row_number': 215, 'label': 'CAR after the first round',
                 'unit': '%', 'series': first['car']},
            ],
            'parts': {},
        },
        'diagnostics': diagnostics,
        'iterations': history,
    }


def payloads(wide, values, banks=None):
    """(API-shaped payloads, diagnostics) - the harness consumes the same shape."""
    built = build(wide, values, banks=banks)
    out = []
    for block in (built['matrix'], built['capital']):
        out.append({
            'shock': block['key'],
            'title': block['title'],
            'rows': [
                {'row_number': item['row_number'], 'label': item['label'],
                 'unit': item['unit'],
                 'values': {k: (None if pd.isna(v) else float(v))
                            for k, v in item['series'].items()}}
                for item in block['rows']
            ],
        })
    return out, built['diagnostics']
