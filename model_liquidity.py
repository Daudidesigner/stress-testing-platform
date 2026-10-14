"""The model's Liquidity Risk sheet (PART G), the pre-shock test.

The sheet runs a five-day test twice from the bank's opening position:

    Table G1  a simple, non-selective run - every bank loses the same share of
              each deposit class per day
    Table G2  a flight-to-safety run - each bank's withdrawal rate is scaled by
              a "comparative safety index", so the safest bank is drawn on at
              the minimum rate and the least safe at the maximum

Day 1 raises what the bank can get in a day - a share of its liquid and other
assets - and charges the day's withdrawals against it. Each later day rolls
forward: what was left of the unraised assets becomes available, and the
deposits still on the book are drawn on again. A bank whose cash goes negative
is one that cannot meet that day's withdrawals, which the sheet records as 1.

`Liquidity Risk (Post)` runs the same test from the balance sheet the macro
shocks leave behind - total assets and liquid assets are the opening figures
plus the scenario's retained NPAT and net cash losses (its rows 139 and 141),
and the sheet's tables sit one row above the Pre sheet's. `build(..., post=True)`
runs it and `post_carryover` publishes the block the MF Scenario step 3 reads
(rows 301/303/319/339, plus the five Table G1 day flags).

This is a *sixth* engine, alongside the five already in the project:
    app.py          rows = institutions, from the 2019 supervisory returns
    model_shocks    credit risk (PART C)
    model_ir        interest rate risk (PART D)
    model_fx        foreign exchange risk (PART E)
    model_income    income risk (PART F), which consumes C, D and E
    this module     liquidity risk (PART G)

Formulas are transcribed from the sheet and the sheet row each one comes from
is carried through to the API. Deposits are the Data sheet's customer deposits
(234, 235, 237, 238, 240 and 241), and the opening balance sheet is Data rows
19 (total assets) and 332 (short-term assets).

Differences from the sheet, all deliberate - see DEVIATIONS:
    * one broken cell reference in Table G2's Day 1
    * the safety index is scaled over individual banks, which is what the
      sheet's own min/max range selects, rather than over every column
    * aggregate columns are consistent member sums (BOT_QUESTIONS A7), where
      the sheet's own selective-table aggregates run through the safety index
      and scale beyond the bank range

DEVIATIONS
----------
1. Row 218 - Table G2, Day 1, "Liquid Assets Available" - is

       =G198-G216

   G198 holds the "other assets available in a day" percentage and G216 an
   amount of liquid assets not yet available, so the row returns a small
   negative number instead of a stock of liquid assets (-489.04 for NMB). All
   five of Table G1's days and G2's four later days read
   `<liquid assets> - <liquid assets not yet available>`, and the engine
   follows those nine. The Post sheet's same row (217) is blank altogether.

2. The "Comparative Safety Index" (row 179) is scaled between the smallest and
   largest *bank* in the chosen measure - the sheet's own range is
   `$G175:$P175,$U175:$BM175`, which skips the four aggregate columns and the
   four peer groups. The engine scales over the columns the caller marks as
   banks, so the index does not move when an aggregate is shown alongside.

3. The "Potential Future Sources of Cash" row of each day (87, 107, ...) carries
   no formula on the sheet and is not emitted.

4. Row 176, "As adjusted where criteria applies" (option B of the safety
   measure), marks up the assets of the banks a criteria group selects, keyed
   off each bank's domestic/foreign classification in Data row 4. The loader
   does not carry that row, so the adjustment cannot be made; it feeds only
   option B, and the model is set to option A. See BOT_QUESTIONS.

5. The "carried over to Scenario sheet" workings (Post rows 305-353, Pre rows
   305-347) point at the wrong rows in two places, in both sheets: the
   option-1 day-2 customer-liability working reads the day's *cash* row
   instead of the closing-balance row (Post G307 = G92 where the day-2
   closing is at G98; Pre G306 = G93 where it is at G99), and the option-1
   day-5 core-deposit working reads one row high (Post G328 = SUM(G142:G145),
   day 4's lines shifted by one; the day-5 lines are G161:G164). The engine
   reads the closing-balance and day-5 rows the other nine workings use. The
   workbook's own selected combination (shock 2, day 3) reads correct cells,
   so the defect only bites a round that selects option 1, day 2 or day 5.
   See BOT_QUESTIONS B16.
"""
import numpy as np
import pandas as pd

# --- Data sheet source rows ---------------------------------------------
D_TOTAL_ASSETS = 19
D_LIQUID_ASSETS = 332          # "Short Term Assets"
# Customer deposits, in the order both sheets list them.
D_DEPOSITS = [234, 235, 237, 238, 240, 241]

DEPOSIT_LABELS = [
    'Demand deposits (domestic)',
    'Demand deposits (foreign)',
    'Savings deposits (domestic)',
    'Savings deposits (foreign)',
    'Time deposits (domestic)',
    'Time deposits (foreign)',
]

# The six withdrawal rates, in the same order.
RATE_KEYS = [
    'liquidity_demand_domestic', 'liquidity_demand_foreign',
    'liquidity_savings_domestic', 'liquidity_savings_foreign',
    'liquidity_time_domestic', 'liquidity_time_foreign',
]
RATE_KEYS_MAX = [f'{key}_max' for key in RATE_KEYS]
RATE_KEYS_MIN = [f'{key}_min' for key in RATE_KEYS]

# Where each table's five day-blocks start, and how far apart they are.
SIMPLE_DAYS = [72, 91, 111, 131, 151]
SELECTIVE_DAYS = [200, 219, 239, 259, 279]

# The Post sheet's tables sit one row higher than the Pre sheet's.
POST_SIMPLE_DAYS = [71, 90, 110, 130, 150]
POST_SELECTIVE_DAYS = [199, 218, 238, 258, 278]

# The Post sheet's opening block starts one row higher too: its "Total
# Customer Liabilities" is row 47 (the Pre sheet's is 48).
FIRST_OPENING = {'pre': 48, 'post': 47}

# The sheet's six columns (BE-BJ) read the next bank's Data figures for the
# rows this engine uses - MUCOBA reads YETU's balance sheet, and so on down to
# HAKIKA reading GOV's (BOT_QUESTIONS B11/Q21). Kept as data so a round can
# reproduce the sheet's wiring.
SHEET_NEXT_COLUMN = {
    'MUCOBA': 'YETU', 'YETU': 'CHINAC', 'CHINAC': 'KCBL',
    'KCBL': 'TCB', 'TCB': 'HAKIKA', 'HAKIKA': 'GOV',
}

# The rows each shifted column reads from its OWN column instead. Taken from
# the workbooks' own formulas - identical in both rounds: the fifth deposit
# line (Time deposits, foreign - Data row 241) always reads its own, and the
# liquid-assets row (332) reads its own in every other column, so the sheet's
# patching of those two lines is itself inconsistent. The other deposit lines
# (234/235/237/238/240) and total assets (19) always read the next bank's.
SHEET_OWN_ROWS = {
    'MUCOBA': [241], 'YETU': [241, 332], 'CHINAC': [241],
    'KCBL': [241, 332], 'TCB': [241], 'HAKIKA': [241, 332],
}

# The workbook's member lists for the aggregate and peer-group columns - the
# same lists its Baseline macros rewrite across every sheet.  Aggregate cells
# are the consistent sums of these banks (BOT_QUESTIONS A7); the sheet's own
# selective-table aggregates are not reproduced, because its safety index
# scales them beyond the bank range and they turn negative.
AGG_MEMBERS = {
    'DOMESTIC': ['NMB', 'CRDB', 'EXIM', 'AZANIA', 'AMANA', 'MCB', 'AKIBA',
                 'DCB', 'MAENDELEO', 'UCHUMI', 'MWALIMU', 'MWANGA', 'MUCOBA',
                 'YETU', 'KCBL', 'TCB', 'HAKIKA'],
    'FOREIGN': ['NBC', 'STANCHART', 'STANBIC', 'CITIBANK', 'BBT', 'BOA', 'ABC',
                'FNB', 'HABIB', 'ECO', 'BARODA', 'BOI', 'ICB', 'ACCESS', 'UBA',
                'CHINAD', 'UBL', 'CANARA', 'FINCA', 'LETSHEGO', 'VISION', 'GT',
                'EFC', 'CHINAC'],
    'EAC': ['DTB', 'KCB', 'EQUITY', 'I&M', 'CBA', 'NIC'],
    'GOV': ['PBZ', 'TIBD', 'TADB', 'TPB', 'TIBC'],
    'TOP 5': ['NMB', 'CRDB', 'NBC', 'STANCHART', 'STANBIC'],
    'TOP 10': ['NMB', 'CRDB', 'NBC', 'STANCHART', 'STANBIC', 'DTB', 'EXIM',
               'CITIBANK', 'BBT', 'PBZ'],
    'FROM 11 TO 30': ['TIBD', 'TADB', 'KCB', 'EQUITY', 'AZANIA', 'TPB', 'I&M',
                      'BOA', 'TIBC', 'CBA', 'ABC', 'FNB', 'HABIB', 'AMANA',
                      'ECO', 'MCB', 'BARODA', 'NIC', 'BOI', 'AKIBA'],
    'FROM 31 TO 52': ['DCB', 'ICB', 'ACCESS', 'UBA', 'CHINAD', 'UBL', 'CANARA',
                      'FINCA', 'MAENDELEO', 'LETSHEGO', 'VISION', 'UCHUMI',
                      'MWALIMU', 'GT', 'EFC', 'MWANGA', 'MUCOBA', 'YETU',
                      'CHINAC', 'KCBL', 'TCB', 'HAKIKA'],
}
AGG_GROUPS = ['DOMESTIC', 'FOREIGN', 'EAC', 'GOV']


def aggregate_columns(series):
    """Fill the aggregate columns as consistent sums of their member banks.

    Only meaningful for additive quantities (stocks, flows, flags) - the
    sheet builds every such column as SUM(members), and C/D/E/F as sums of
    each other.  Ratios and rates keep their own per-column formulas.
    """
    series = pd.Series(series)
    out = series.copy()
    for name, members in AGG_MEMBERS.items():
        present = [m for m in members if m in series.index]
        if present and name in series.index:
            out[name] = series[present].sum()
    if 'ALL' in series.index:
        out['ALL'] = sum(out[group] for group in AGG_GROUPS
                         if group in out.index)
    return out


def apply_sheet_columns(wide, assumptions):
    """Read the six shifted banks from the next bank's column, as the sheet does.

    The platform reads each bank's own figures; a round with
    `sheet_liquidity_columns` on reproduces the sheet's shift, including the
    two lines whose own-column reads make it inconsistent (BOT_QUESTIONS
    B11/Q21).
    """
    if not pct(assumptions, 'sheet_liquidity_columns'):
        return wide
    original = wide
    wide = wide.copy()
    for bank, source in SHEET_NEXT_COLUMN.items():
        if bank in wide.index and source in wide.index:
            wide.loc[bank] = original.loc[source]
            own = [r for r in SHEET_OWN_ROWS.get(bank, []) if r in wide.columns]
            if own:
                wide.loc[bank, own] = original.loc[bank, own]
    return wide

TZS = 'TZS Billions'
PCT = '%'


def pct(assumptions, name):
    """A percentage assumption, where a blank cell counts as zero."""
    value = assumptions.get(name)
    if value is None or (isinstance(value, float) and pd.isna(value)):
        return 0.0
    return float(value)


def ratio(numerator, denominator):
    """A percentage ratio, guarded as the sheet guards every one."""
    result = numerator / denominator.replace(0, np.nan) * 100
    return pd.Series(np.where(denominator == 0, 0.0, result), index=denominator.index)


def _rows(part, first, label, unit, series, out):
    out.append({'row': first, 'part': part, 'label': label, 'unit': unit, 'series': series})


def openings(w, out=None, first=48, total_assets=None, liquid_assets=None):
    """The sheet's opening block: rows 45-67 (Pre) / 44-66 (Post).

    `total_assets` and `liquid_assets` override the Data rows where the caller
    has already moved them onto the post-shock balance sheet (Post rows 63/64
    are Data rows 19/332 plus the scenario's capital and cash changes).
    """
    deposits = [w[row] for row in D_DEPOSITS]
    total_liabilities = sum(deposits)
    if total_assets is None:
        total_assets = w[D_TOTAL_ASSETS]
    if liquid_assets is None:
        liquid_assets = w[D_LIQUID_ASSETS]
    liquid = liquid_assets
    non_liquid = total_assets - liquid

    part = 'Bank opening positions'
    _rows(part, first, 'Total Customer Liabilities', TZS, total_liabilities, out)
    for i, label in enumerate(DEPOSIT_LABELS):
        _rows(part, first + 1 + i, label, TZS, deposits[i], out)
    _rows(part, first + 8, 'Total Customer Liabilities (%)', PCT,
          ratio(total_liabilities, total_liabilities), out)
    for i, label in enumerate(DEPOSIT_LABELS):
        _rows(part, first + 9 + i, label, PCT, ratio(deposits[i], total_liabilities), out)
    base = first + 16
    _rows(part, base, 'Total Assets', TZS, total_assets, out)
    _rows(part, base + 1, 'Liquid Assets', TZS, liquid, out)
    _rows(part, base + 2, 'Non-liquid assets (Total Assets minus Liquid Assets)',
          TZS, non_liquid, out)
    _rows(part, base + 3, 'Liquid Assets as % of Customer Liabilities', PCT,
          ratio(liquid, total_liabilities), out)
    return deposits, liquid, non_liquid


def day_block(out, head, day, state, rates, av_liquid, av_other,
              emit_liquid_avail=True):
    """One day of a table; the sheet's rows 74-90 for Day 1, 93-110 for Day 2.

    The arithmetic is the same every day - what changes is that Day 1 draws on
    the whole balance sheet while later days draw on what is left of it, which
    shifts the rows below the cash line by one.

    `state` carries the day forward: the deposits still on the book, the part
    of the liquid and other assets not yet raised, the liquid assets already
    available, and the cash left at the end of the previous day.  The Post
    sheet never filled the "Liquid Assets Available" row (DEVIATIONS 1), so
    its build skips emitting it.
    """
    deposits, liquid_not_avail, nonliquid_left, liquid_avail, carried = state
    if day == 1:
        at = {'day': head + 2, 'cash': head + 3, 'withdrawals': head + 4,
              'able': head + 5, 'closing': head + 7,
              'liquid_not_avail': head + 16, 'nonliquid': head + 17,
              'liquid_avail': head + 18}
    else:
        at = {'day': head + 2, 'carried': head + 3, 'cash': head + 4,
              'withdrawals': head + 5, 'able': head + 6, 'closing': head + 8,
              'liquid_not_avail': head + 17, 'nonliquid': head + 18,
              'liquid_avail': head + 19}

    cash = (liquid_not_avail * av_liquid + nonliquid_left * av_other) / 100
    withdrawals = -sum(dep * rate for dep, rate in zip(deposits, rates)) / 100
    end_of_day = carried + cash + withdrawals
    able = pd.Series(np.where(end_of_day < 0, 1.0, 0.0), index=end_of_day.index)

    closing = [dep * (1 - rate / 100) for dep, rate in zip(deposits, rates)]
    new_not_avail = liquid_not_avail * (1 - av_liquid / 100)
    new_nonliquid = nonliquid_left * (1 - av_other / 100)
    # The liquid stock is drawn down by what has newly become unavailable; the
    # sheet's Post G2 Day 1 reads a percentage here instead - see DEVIATIONS.
    new_liquid_avail = liquid_avail - new_not_avail

    part = f'Day {day}'
    _rows(part, at['day'], 'End of day Cash after withdrawals', TZS, end_of_day, out)
    if day == 1:
        _rows(part, at['cash'], 'Opening cash', TZS, cash, out)
    else:
        _rows(part, at['carried'], 'Surplus cash from Previous day', TZS, carried, out)
        _rows(part, at['cash'], 'New Cash available to meet withdrawals', TZS, cash, out)
    _rows(part, at['withdrawals'], 'Withdrawals', TZS, withdrawals, out)
    _rows(part, at['able'], 'Able to meet current day withdrawals ? (1=No)', '', able, out)
    _rows(part, at['closing'], 'Closing Balances (after withdrawals)', TZS,
          sum(closing), out)
    for i, label in enumerate(DEPOSIT_LABELS):
        _rows(part, at['closing'] + 1 + i, label, TZS, closing[i], out)
    _rows(part, at['liquid_not_avail'], 'Liquid assets not yet available', TZS,
          new_not_avail, out)
    _rows(part, at['nonliquid'], 'Non-liquid assets', TZS, new_nonliquid, out)
    if emit_liquid_avail:
        _rows(part, at['liquid_avail'], 'Liquid Assets Available', TZS,
              new_liquid_avail, out)
    return closing, new_not_avail, new_nonliquid, new_liquid_avail, end_of_day


def safety_index(a, drivers, banks):
    """Sheet row 179. Each bank's safety, scaled 0 (least safe) to 100.

    Option A ranks total assets, B the criteria-adjusted assets and C the
    inverse of the pre-shock rating. See DEVIATIONS for the column range.
    """
    choice = str(a.get('liquidity_safety_measure') or 'A').strip().upper()
    key = {'A': 'total_assets', 'B': 'adjusted_assets', 'C': 'inverse_rating'}.get(choice)
    series = drivers.get(key)
    if series is None:
        return pd.Series(0.0, index=drivers['total_assets'].index)
    if banks:
        series = series.reindex(banks)
    lo, hi = series.min(), series.max()
    if not np.isfinite(lo) or not np.isfinite(hi) or hi == lo:
        return pd.Series(0.0, index=drivers['total_assets'].index)
    return ((series - lo) / (hi - lo) * 100).reindex(drivers['total_assets'].index)


def table_inputs(wide, assumptions, banks, deposits, selective, rows):
    """The withdrawal rates and per-day availability shares for one table.

    The selective table's rates are scaled by each bank's comparative safety
    index; its driver rows (175-198) are appended to `rows`.
    """
    zero = pd.Series(0.0, index=wide.index)
    if not selective:
        rates = [zero + pct(assumptions, name) for name in RATE_KEYS]
        return (rates, pct(assumptions, 'liquidity_liquid_available_day'),
                pct(assumptions, 'liquidity_other_available_day'))

    # --- the drivers each bank's rate is scaled by (rows 173-198) ----------
    total_assets = wide[D_TOTAL_ASSETS]
    premium = pct(assumptions, 'liquidity_safety_premium')
    criteria = str(assumptions.get('liquidity_safety_criteria') or '').strip()
    # Row 176 marks up the assets of the banks the criteria selects -
    # `IF(G4=$D$24, G175*(1+$D25/100), G175)`, where G4 is the bank's
    # domestic/foreign classification. The loader does not carry that
    # row, so the adjustment cannot be applied; it only feeds option B,
    # and the model is set to option A. See BOT_QUESTIONS.
    adjusted = total_assets
    drivers = {
        'total_assets': total_assets,
        'adjusted_assets': adjusted,
        'inverse_rating': zero,
    }
    index = safety_index(assumptions, drivers, banks)
    rates = [
        zero + pct(assumptions, RATE_KEYS_MIN[i])
        + (pct(assumptions, RATE_KEYS_MAX[i]) - pct(assumptions, RATE_KEYS_MIN[i]))
        * (1 - index / 100)
        for i in range(6)
    ]
    av_liquid = pct(assumptions, 'liquidity_selective_liquid_available_day')
    av_other = pct(assumptions, 'liquidity_selective_other_available_day')

    _rows('Scenario drivers', 175,
          'Total (pre-shock) assets (ie option A)', TZS, total_assets, rows)
    _rows('Scenario drivers', 176,
          'As adjusted where criteria applies (ie option B)', TZS, adjusted, rows)
    _rows('Scenario drivers', 178,
          'Inverse of Pre shock rating (ie Option C)', TZS, zero, rows)
    _rows('Scenario drivers', 179,
          '"Comparative Safety Index" (100=max, 0=min)', PCT, index, rows)
    for i, label in enumerate(DEPOSIT_LABELS):
        _rows('Scenario drivers', 182 + i, label, TZS, deposits[i], rows)
    for i, label in enumerate(DEPOSIT_LABELS):
        _rows('Scenario drivers', 190 + i, label, PCT, rates[i], rows)
    _rows('Scenario drivers', 197, 'Liquid Assets Available per day (%)', PCT,
          pd.Series(av_liquid, index=wide.index), rows)
    _rows('Scenario drivers', 198, 'Non Liquid Assets Available per day (%)', PCT,
          pd.Series(av_other, index=wide.index), rows)
    return rates, av_liquid, av_other


def run_days(out, days, state, rates, av_liquid, av_other, emit_liquid_avail=True):
    """Run one table's five day-blocks; return the state after each day."""
    states = []
    for number, head in enumerate(days, start=1):
        state = day_block(out, head, number, state, rates, av_liquid, av_other,
                          emit_liquid_avail=emit_liquid_avail)
        states.append(state)
    return states


def build(wide, assumptions, groups=None, banks=None, post=False,
          total_assets=None, liquid_assets=None):
    """Run both tables and return API-shaped payloads.

    `banks` lists the column keys that are individual banks, which the safety
    index scales over.  `post` runs the Post-shock sheet instead: its tables
    and opening block sit one row higher, and `total_assets`/`liquid_assets`
    carry the post-shock balance sheet (Data rows 19/332 plus the scenario's
    rows 139/141).
    """
    groups = ['simple', 'selective'] if groups is None else groups
    wide = wide.fillna(0)
    for row in D_DEPOSITS + [D_TOTAL_ASSETS, D_LIQUID_ASSETS]:
        if row not in wide.columns:
            wide[row] = 0.0
    if not post:
        # The B11 column shift is the Pre sheet's own wiring; the Post sheet
        # reads every column's own Data figures (BOT_QUESTIONS B16).
        wide = apply_sheet_columns(wide, assumptions)
    first = FIRST_OPENING['post' if post else 'pre']
    day_bases = ((POST_SIMPLE_DAYS if post else SIMPLE_DAYS, False),
                 (POST_SELECTIVE_DAYS if post else SELECTIVE_DAYS, True))

    def emit(series, additive=True):
        series = pd.Series(series, index=wide.index)
        if additive:
            series = aggregate_columns(series)
        return {k: (None if pd.isna(v) else float(v)) for k, v in series.items()}

    out = []
    for key, title, (days, selective) in zip(
            ('simple', 'selective'),
            ('Table G1. Simple liquidity test (run on all banks)',
             'Table G2. Flight to safety/contagion liquidity test'),
            day_bases):
        if key not in groups:
            continue
        rows = []
        deposits, liquid, non_liquid = openings(
            wide, rows, first=first,
            total_assets=total_assets if post else None,
            liquid_assets=liquid_assets if post else None)
        zero = pd.Series(0.0, index=wide.index)
        rates, av_liquid, av_other = table_inputs(
            wide, assumptions, banks, deposits, selective, rows)
        run_days(rows, days, (deposits, liquid, non_liquid, liquid, zero),
                 rates, av_liquid, av_other, emit_liquid_avail=not post)

        line_items = []
        for item in sorted(rows, key=lambda r: (r['row'], r['part'])):
            line_items.append({
                "row_number": int(item['row']),
                "label": item['label'],
                "unit": item['unit'],
                "is_car": False,
                "part": item['part'],
                # Stocks, flows and flags sum across the members (the sheet's
                # SUM formulas); ratios and rates keep their own values.
                "values": emit(item['series'], additive=item['unit'] != PCT),
            })
        out.append({
            "shock": key,
            "title": title,
            "car_row": None,
            "no_capital_data": [],
            "assumptions_used": {
                name: assumptions.get(name)
                for name in (RATE_KEYS + RATE_KEYS_MAX + RATE_KEYS_MIN
                             + ['liquidity_liquid_available_day',
                                'liquidity_other_available_day',
                                'liquidity_selective_liquid_available_day',
                                'liquidity_selective_other_available_day',
                                'liquidity_safety_measure',
                                'liquidity_safety_criteria',
                                'liquidity_safety_premium'])
                if name in assumptions
            },
            "rows": line_items,
        })
    if post:
        carry = post_carryover(wide, assumptions, banks,
                               total_assets=total_assets,
                               liquid_assets=liquid_assets)
        out.append(_carry_payload(carry))
    return out


def _carry_payload(carry):
    """The Post sheet's "carried over to Scenario Sheet" rows, as a payload.

    The rows the MF Scenario sheet reads back (its step 3 takes rows 220/221
    from these).  The workings (305-353) are folded in, so they are not
    emitted; the core-deposit and non-liquid chains (319-321, 355-357) are not
    consumed anywhere and are left out too.
    """
    def emit(series):
        return {k: (None if pd.isna(v) else float(v))
                for k, v in pd.Series(series).items()}

    line_items = []
    for row_number, label, series in (
            (301, 'Change in Customer Liabilities', carry['change_liabilities']),
            (302, 'Pre Shock Customer Liabilities', carry['pre_liabilities']),
            (303, 'Post Shock Customer Liabilities', carry['liabilities']),
            (338, 'Pre Shock Liquid Assets', carry['pre_liquid_assets']),
            (339, 'Post Shock Liquid Assets', carry['liquid_assets'])):
        line_items.append({
            "row_number": int(row_number),
            "label": label,
            "unit": TZS,
            "is_car": False,
            "part": 'Carried over to Scenario Sheet',
            "values": emit(series),
        })
    return {
        "shock": "carried",
        "title": "Carried over to Scenario Sheet",
        "car_row": None,
        "no_capital_data": [],
        "rows": line_items,
    }


def post_carryover(wide, assumptions, banks, total_assets, liquid_assets):
    """The Post sheet's "carried over to Scenario sheet" block (rows 301-339)
    and the five Table G1 day flags, for the MF Scenario step 3.

    The block publishes the *selected* combination - `liquidity_shock_selected`
    (1 = simple, 2 = selective) and `liquidity_days` (0 = opening, 1-5) - the
    sheet multiplies every day's figure by an IF(AND($D$39=opt,$D$40=day),1,0)
    flag, so only that one is non-zero.  The flags the Scenario sheet shows
    (its rows 214-218) are always Table G1's "able to meet" rows.

    Returns a dict of series: the five flags, the selected customer
    liabilities (303) / core deposits (321) / liquid assets (339) and their
    pre-shock counterparts, and the change rows (301/319/337).
    """
    wide = wide.fillna(0)
    for row in D_DEPOSITS + [D_TOTAL_ASSETS, D_LIQUID_ASSETS]:
        if row not in wide.columns:
            wide[row] = 0.0
    # The Post sheet reads every column's own Data figures - the B11 shift is
    # the Pre sheet's wiring only (BOT_QUESTIONS B16), so no sheet-columns
    # switch applies here.

    deposits, liquid, non_liquid = openings(
        wide, [], first=FIRST_OPENING['post'],
        total_assets=total_assets, liquid_assets=liquid_assets)
    zero = pd.Series(0.0, index=wide.index)
    states = {}
    for key, days, selective in (('simple', POST_SIMPLE_DAYS, False),
                                 ('selective', POST_SELECTIVE_DAYS, True)):
        rates, av_liquid, av_other = table_inputs(
            wide, assumptions, banks, deposits, selective, [])
        states[key] = run_days([], days, (deposits, liquid, non_liquid, liquid, zero),
                               rates, av_liquid, av_other)

    def core(lines):
        # Savings (domestic and foreign) and time deposits make up the core.
        return lines[2] + lines[3] + lines[4] + lines[5]

    def closing_total(state):
        return sum(state[0])

    def liquid_stock(state):
        # The day's cash after withdrawals plus the liquid assets not yet
        # drawn on - the stocks the "Post Shock Liquid Assets" row adds.
        return state[4] + state[1]

    pre_liabilities = sum(deposits)
    pre_core = core(deposits)

    shock = int(pct(assumptions, 'liquidity_shock_selected') or 1)
    day = int(pct(assumptions, 'liquidity_days') or 0)
    table = {1: 'simple', 2: 'selective'}.get(shock)
    chosen = states.get(table, [])

    def selected(opening, by_day):
        if table is None or not 0 <= day <= 5:
            return zero.copy()
        return opening if day == 0 else by_day[day - 1]

    liabilities = selected(pre_liabilities, [closing_total(s) for s in chosen])
    core_deposits = selected(pre_core, [core(s[0]) for s in chosen])
    liquid_assets = selected(liquid, [liquid_stock(s) for s in chosen])
    able = [(s[4] < 0).astype(float) for s in states['simple']]
    # The pre-shock liquid stock is the Data sheet's own row 332 (the sheet's
    # row 338); `liquid` above is the post-shock figure its row 64 adds the
    # scenario's net cash losses to.
    pre_liquid = wide[D_LIQUID_ASSETS]

    return {
        'able': [aggregate_columns(s) for s in able],
        'liabilities': aggregate_columns(liabilities),
        'pre_liabilities': aggregate_columns(pre_liabilities),
        'change_liabilities': aggregate_columns(liabilities - pre_liabilities),
        'core_deposits': aggregate_columns(core_deposits),
        'pre_core_deposits': aggregate_columns(pre_core),
        'change_core_deposits': aggregate_columns(core_deposits - pre_core),
        'liquid_assets': aggregate_columns(liquid_assets),
        'pre_liquid_assets': aggregate_columns(pre_liquid),
        'change_liquid_assets': aggregate_columns(liquid_assets - pre_liquid),
    }
