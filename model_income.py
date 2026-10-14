"""The model's Income Risk sheet (PART F) calculations.

The sheet's banner reads "PART F : INTEREST INCOME LOSS". It takes the new
NPLs that the *other* three sheets create and asks what income those loans
would have earned - the loss is charged against capital and RWA, and the
post-shock CAR follows.

    Credit shocks   the NPLs from Credit Risk shocks 2, 3 and 4
    Interest shocks the NPLs from Interest Rate Risk shocks 1 and 2
    FX shocks       the NPLs from FX Risk shocks 1 (depreciation) and 3 (mixed)

Shock 2 of the FX sheet has no indirect block, so it contributes no lost income
here either - the sheet lists only the depreciation and mixed FX shocks.

Lost income on a new NPL is

    new NPLs x average rate on net loans and advances x months / 12

and the last block carries the *selected* shocks into the Scenario sheet: the
credit leg (with the large-exposure add-on, mirroring the Credit Risk sheet's
own selection), the interest leg and the FX leg, summed and charged once.

This is a *fifth* engine, alongside the four already in the project:
    app.py         rows = institutions, from the 2019 supervisory returns
    model_shocks   credit risk (PART C), rows = line items, columns = entities
    model_ir       interest rate risk (PART D), same shape
    model_fx       foreign exchange risk (PART E), the same shape again
    this module    income risk (PART F), which *consumes* the other three

Because it consumes them, it does not re-derive their new-NPL figures: it calls
model_shocks, model_ir and model_fx and reads the rows the sheet itself points
at ('Credit Risk'!G142/G283/G302, 'Interest Rate Risk'!G154/G243 and
'FX Risk'!G58/G116). Those figures depend on loan stocks and percentages, never
on capital or the reporting period, so they are identical under every engine's
own deviations - the linkage is safe.

Differences from the sheet, all deliberate:
    * capital is Tier 1 & 2 (Data row 74), not the sheet's Tier 1 (row 75) -
      the fourth sheet to read row 75 where the assumptions sheet says Tier 1&2
    * lost income uses the real reporting period, not Data!$P$1 - see DEVIATIONS
    * the aggregate columns are computed as consistent sums, which the sheet's
      own attempts at rows 71-123 are not

DEVIATIONS
----------
1. The period. Every "Lost Income" row on the sheet is

       =<new NPLs> * $D$13/100 * Data!$P$1/12

   `Data!$P$1` is 16 - the helper row of column numbers (G1=7 ... P1=16), not a
   period. The Data sheet's real month count is `Data!D2` - 6 in the 2024 round,
   3 in the 2023 one. Using 16/12 instead of the real period overstates every
   lost income (about 2.7x over a six-month period, 5.3x over a three-month
   one). The same defect
   was found on the Interest Rate Risk sheet and is corrected there the same
   way; see MONTH_COUNT below.

2. The aggregate columns. Most of the sheet sums its own hand-maintained member
   lists, as the other sheets do. But the interest and FX blocks are worse than
   that - their formulas mix the aggregate columns into each other and reach
   into the two columns the header row marks "Do not use this column":

       D71 (DOMESTIC) = SUM(E71, F71, G71, BL71)
       E71 (FOREIGN)  = SUM(F71, G71, H71, BM71)

   so DOMESTIC is FOREIGN + EAC + one bank + an unused column. Those aggregate
   columns are meaningless on the sheet. The engine computes them as consistent
   sums of member banks, as everywhere else in the platform.
"""
import numpy as np
import pandas as pd

import model_fx
import model_ir
import model_shocks

# --- Data sheet source rows ---------------------------------------------
# The sheet reads Data!G75 for capital; we use 74 (Tier 1 & 2) throughout,
# as already decided for the other three risk sheets.
D_TOTAL_CAPITAL = 74
SHEET_TOTAL_CAPITAL = 75


def apply_capital_basis(wide, assumptions):
    """Feed the engine's capital row from the basis Assumptions S!C9 selects.

    The sheet's formulas always read Tier 1 (SHEET_TOTAL_CAPITAL) whatever C9
    says, so the workbook contradicts its own switch (BOT_QUESTIONS A1). The
    platform makes the switch real: `capital_basis_tier1_and_2` = 0 means
    Tier 1, and the engine's capital row is filled from the sheet's row before
    the shocks run. Anything else keeps Tier 1 & 2, the platform's default.
    """
    basis = assumptions.get('capital_basis_tier1_and_2')
    if basis is None or float(basis) != 0:
        return wide
    if SHEET_TOTAL_CAPITAL in wide.columns:
        wide = wide.copy()
        wide[D_TOTAL_CAPITAL] = wide[SHEET_TOTAL_CAPITAL]
    return wide
D_RWA = 86

# The reporting period, in months. The sheet multiplies by Data!$P$1 instead,
# which is a column-index helper row and always 16; see the module docstring.
MONTH_COUNT = 6
SHEET_PERIOD_REF = 'Data!$P$1'   # what the sheet actually multiplies by

# The other sheets' new-NPL rows, as the Income Risk sheet points at them.
CREDIT_NPL_ROWS = {2: 142, 3: 283, 4: 302}
INTEREST_NPL_ROWS = {1: 154, 2: 243}
FX_NPL_ROWS = {1: 58, 3: 116}

TZS = 'TZS Billions'
PCT = '%'


def pct(assumptions, name):
    """A percentage assumption, where a blank cell counts as zero."""
    value = assumptions.get(name)
    if value is None or (isinstance(value, float) and pd.isna(value)):
        return 0.0
    return float(value)


def car(capital, rwa):
    """The sheet guards every CAR with IF(rwa=0, 0, capital/rwa*100)."""
    return np.where(pd.isna(rwa), np.nan,
                    np.where(rwa == 0, 0.0, capital / rwa.replace(0, np.nan) * 100))


def minimum_capital_rows(capital_post, rwa_post, min_car, rows, first_row,
                         include_pct=False):
    """The three top-up rows the sheet repeats after every shock block.

    Only the carried-over block adds a fourth, expressing the top-up as a share
    of post-shock capital (its row 139).
    """
    required = rwa_post * min_car / 100
    excess = capital_post - required
    top_up = (-excess).clip(lower=0)
    rows.append((first_row, 'Assumed Regulatory Minimum Capital', TZS, required))
    rows.append((first_row + 1, 'Capital held in excess of minimum', TZS, excess))
    rows.append((first_row + 2, 'Top up required to meet minimum Capital', TZS, top_up))
    if include_pct:
        top_up_pct = np.where(pd.isna(capital_post), np.nan,
                              np.where(capital_post == 0, 0.0,
                                       top_up / capital_post.replace(0, np.nan) * 100))
        rows.append((first_row + 3, 'Top up as % of Post Shock Capital', PCT,
                     pd.Series(top_up_pct, index=capital_post.index)))


def series_at(rows, row_number):
    """One emitted row's series, by its sheet row number."""
    for number, _label, _unit, series in rows:
        if number == row_number:
            return series
    raise KeyError(f'row {row_number} was not emitted by the engine')


def new_npls(wide, a, min_car, months):
    """Every source shock's new-NPL figure, taken from its own engine.

    The income sheet does not recompute these; it reads the row each shock
    block produces on the sheet it belongs to.
    """
    out = {}
    for number, row in CREDIT_NPL_ROWS.items():
        rows = model_shocks.FUNCTIONS[number](wide, a, min_car)
        out[('credit', number)] = series_at(rows, row)
    for number, row in INTEREST_NPL_ROWS.items():
        rows, _car_row, _car_pre = model_ir.FUNCTIONS[number](wide, a, min_car, months)
        out[('interest', number)] = series_at(rows, row)
    for number, row in FX_NPL_ROWS.items():
        rows, _car_row, _car_pre, _carry = model_fx.FUNCTIONS[number](wide, a, min_car)
        out[('fx', number)] = series_at(rows, row)
    return out


def baseline(w):
    """Sheet rows 22-24. What every block starts from."""
    capital = w[D_TOTAL_CAPITAL]
    rwa = w[D_RWA]
    car_pre = pd.Series(car(capital, rwa), index=w.index)
    return ([
        (22, 'Capital pre Shocks', TZS, capital),
        (23, 'RWA pre Shocks', TZS, rwa),
        (24, 'CAR Pre Shocks', PCT, car_pre),
    ], capital, rwa, car_pre)


def income_block(w, capital, rwa, car_pre, npls, rate, months, min_car, rows,
                 first_row, labels):
    """One "lost income" block. Every block on the sheet has the same shape.

    `first_row` is the block's "New NPLs" row; the sheet then leaves a row for
    the lost income, a blank row, capital and RWA, the CAR and its change, a
    blank, and the three top-up rows - at fixed offsets, checked against each
    of the seven blocks. `labels` carries the few labels the sheet words
    differently from block to block.
    """
    lost = npls * rate / 100 * months / 12
    capital_post = capital - lost
    rwa_post = rwa - lost
    car_post = pd.Series(car(capital_post, rwa_post), index=w.index)

    rows.append((first_row, labels['npls'], TZS, npls))
    rows.append((first_row + 1, labels['income'], TZS, lost))
    rows.append((first_row + 3, labels['capital'], TZS, capital_post))
    rows.append((first_row + 4, labels['rwa'], TZS, rwa_post))
    rows.append((first_row + 5, 'CAR after-shock (percent)', PCT, car_post))
    rows.append((first_row + 6, 'CAR change after-shock (pct points)', PCT,
                 car_post - car_pre))
    minimum_capital_rows(capital_post, rwa_post, min_car, rows, first_row + 8)
    return lost, capital_post, rwa_post, car_post


# The label sets the sheet uses, block by block. They differ only in wording,
# and reproducing them keeps the tab reading like the workbook.
CREDIT_LABELS = {
    2: {'npls': 'New NPLs', 'income': 'Lost Income on new NPLs',
        'capital': 'Capital after general increase in NPLs',
        'rwa': 'RWA after general increase in NPLs'},
    3: {'npls': 'New NPLs', 'income': 'Lost Income on new NPLs',
        'capital': 'Capital after Sector increase in NPLs',
        'rwa': 'RWA after Sector increase in NPLs'},
    4: {'npls': 'New NPLs', 'income': 'Lost Income on new NPLs',
        'capital': 'Capital after Failure of Large Exposure(s)',
        'rwa': 'RWA after Failure of Large Exposure(s)'},
}
INTEREST_LABELS = {
    1: {'npls': 'New NPLs', 'income': 'Lost Income (pa) on new NPLs',
        'capital': 'Capital after Parallel Shift', 'rwa': 'RWA after Parallel Shift'},
    2: {'npls': 'Change in NPLs', 'income': 'Lost Income (pa) on new NPLs',
        'capital': 'Capital after Yield Curve Shape Change',
        'rwa': 'RWA after Yield Curve Shape Change'},
}
FX_LABELS = {
    1: {'npls': 'New NPLs', 'income': 'Lost Income (pa) on new NPLs',
        'capital': 'Capital after Depreciation', 'rwa': 'RWA after Depreciation'},
    3: {'npls': 'New NPLs', 'income': 'Lost Income (pa) on new NPLs',
        'capital': 'Capital after Deprec\\Apprec', 'rwa': 'RWA after Deprec\\Apprec'},
}

# Where each block starts on the sheet, and where its CAR row lands.
BLOCK_ROWS = {
    ('credit', 2): 29, ('credit', 3): 42, ('credit', 4): 55,
    ('interest', 1): 71, ('interest', 2): 84,
    ('fx', 1): 100, ('fx', 3): 113,
}
# Each block's CAR row sits five rows below its "New NPLs" row, in all seven.
CAR_ROW_OF = {key: first_row + 5 for key, first_row in BLOCK_ROWS.items()}


def carryover_series(wide, assumptions, min_car, months=None):
    """The selected shocks' lost income, as raw series.

    `carryover_payload` shapes these for the API; the Scenario sheet reads them
    directly, so they are also available without the payload wrapper.
    """
    months = MONTH_COUNT if months is None else months
    # The credit legs come from model_shocks, so the frame has to be the one
    # model_shocks computes them on - including the agreed largest-exposure
    # ladder. Preparing the frame here without it made the Income tab's credit
    # shock 4 read zero while the Credit Risk tab showed it live.
    wide = model_shocks.prepare(wide, assumptions)[0]
    rate = pct(assumptions, 'income_average_lending_rate')
    npls = new_npls(wide, assumptions, min_car, months)

    def lost(series):
        return series * rate / 100 * months / 12

    legs = {
        'credit': {2: lost(npls[('credit', 2)]), 3: lost(npls[('credit', 3)]),
                   4: lost(npls[('credit', 4)])},
        'interest': {n: lost(npls[('interest', n)]) for n in INTEREST_NPL_ROWS},
        'fx': {n: lost(npls[('fx', n)]) for n in FX_NPL_ROWS},
    }

    credit_choice = int(pct(assumptions, 'cr_scenario_shock')) or 1
    add_large = pct(assumptions, 'cr_add_large_exposure') != 0
    if add_large and credit_choice in (2, 3):
        credit = legs['credit'][credit_choice] + legs['credit'][4]
    else:
        credit = legs['credit'].get(credit_choice, pd.Series(0.0, index=wide.index))

    interest_choice = int(pct(assumptions, 'ir_scenario_shock')) or 1
    interest = legs['interest'].get(interest_choice, pd.Series(0.0, index=wide.index))

    fx_choice = int(pct(assumptions, 'fx_scenario_shock')) or 1
    fx = legs['fx'].get(fx_choice, pd.Series(0.0, index=wide.index))

    return {'credit': credit, 'interest': interest, 'fx': fx,
            'total': credit + interest + fx}


def build(wide, assumptions, min_car, groups=None, months=None):
    """Run the requested groups and return API-shaped payloads.

    Groups are 'credit', 'interest', 'fx' and 'carryover'; all four by default.
    Each payload is one table, with its shocks separated by part dividers.
    """
    months = MONTH_COUNT if months is None else months
    groups = ['credit', 'interest', 'fx', 'carryover'] if groups is None else groups

    # As in carryover_series: model_shocks owns the frame its shocks read.
    wide, no_data = model_shocks.prepare(wide, assumptions)[:2]

    rate = pct(assumptions, 'income_average_lending_rate')
    npls = new_npls(wide, assumptions, min_car, months)
    rows0, capital, rwa, car_pre = baseline(wide)

    def emit(series):
        return {k: (None if k in no_data or pd.isna(v) else float(v))
                for k, v in pd.Series(series, index=wide.index).items()}

    def group_payload(kind, title, numbers, labels, first_rows):
        rows = list(rows0)
        car_rows = []
        for number in sorted(numbers):
            car_rows.append(CAR_ROW_OF[(kind, number)])
            income_block(wide, capital, rwa, car_pre, npls[(kind, number)],
                         rate, months, min_car, rows, first_rows[number], labels[number])
        return _payload(kind, title, rows, car_rows, car_pre, no_data, emit, months, {
            'income_average_lending_rate': assumptions.get('income_average_lending_rate'),
        })

    out = []
    if 'credit' in groups:
        out.append(group_payload('credit', 'Credit shocks - lost income on new NPLs',
                                 CREDIT_NPL_ROWS, CREDIT_LABELS,
                                 {n: BLOCK_ROWS[('credit', n)] for n in CREDIT_NPL_ROWS}))
    if 'interest' in groups:
        out.append(group_payload('interest', 'Interest shocks - lost income on new NPLs',
                                 INTEREST_NPL_ROWS, INTEREST_LABELS,
                                 {n: BLOCK_ROWS[('interest', n)] for n in INTEREST_NPL_ROWS}))
    if 'fx' in groups:
        out.append(group_payload('fx', 'FX shocks - lost income on new NPLs',
                                 FX_NPL_ROWS, FX_LABELS,
                                 {n: BLOCK_ROWS[('fx', n)] for n in FX_NPL_ROWS}))
    if 'carryover' in groups:
        out.append(carryover_payload(wide, assumptions, min_car, npls, rate, months,
                                     capital, rwa, car_pre, no_data, emit))
    return out


def _payload(key, title, rows, car_rows, car_pre, no_data, emit, months,
             assumptions_used):
    """One group's table, in the same shape the other engines return."""
    line_items = [{
        "row_number": 24,
        "label": "Capital adequacy ratio (CAR) % - baseline",
        "unit": PCT,
        "is_car": False,
        "part": "baseline",
        "values": emit(car_pre),
    }]
    for row_number, label, unit, series in rows:
        if row_number == 24:
            continue
        line_items.append({
            "row_number": int(row_number),
            "label": label,
            "unit": unit,
            "is_car": row_number in car_rows,
            "part": PART_OF.get(row_number),
            "values": emit(series),
        })
    return {
        "shock": key,
        "title": title,
        "car_row": car_rows[-1] if car_rows else None,
        "no_capital_data": no_data,
        "month_count": months,
        "assumptions_used": assumptions_used,
        "period_note": PERIOD_NOTE.format(months=months, ratio=16 / months),
        "aggregate_note": AGGREGATE_NOTE,
        "rows": line_items,
    }


def carryover_payload(wide, assumptions, min_car, npls, rate, months,
                      capital, rwa, car_pre, no_data, emit):
    """Sheet rows 126-139: the selected shocks, summed and charged once.

    The credit leg mirrors the Credit Risk sheet's own selection: when the
    large-exposure add-on is switched on and the credit shock is 2 or 3, shock
    4's lost income is added to it.
    """
    def lost(series):
        return series * rate / 100 * months / 12

    credit_leg = {
        2: lost(npls[('credit', 2)]), 3: lost(npls[('credit', 3)]),
        4: lost(npls[('credit', 4)]),
    }
    credit_choice = int(pct(assumptions, 'cr_scenario_shock')) or 1
    add_large = pct(assumptions, 'cr_add_large_exposure') != 0
    if add_large and credit_choice in (2, 3):
        credit = credit_leg[credit_choice] + credit_leg[4]
    else:
        credit = credit_leg.get(credit_choice, pd.Series(0.0, index=wide.index))

    interest_choice = int(pct(assumptions, 'ir_scenario_shock')) or 1
    interest = lost(npls[('interest', interest_choice)]) if interest_choice in INTEREST_NPL_ROWS \
        else pd.Series(0.0, index=wide.index)

    fx_choice = int(pct(assumptions, 'fx_scenario_shock')) or 1
    fx = lost(npls[('fx', fx_choice)]) if fx_choice in FX_NPL_ROWS \
        else pd.Series(0.0, index=wide.index)

    total = credit + interest + fx
    capital_post = capital - total
    rwa_post = rwa - total
    car_post = pd.Series(car(capital_post, rwa_post), index=wide.index)

    rows = [
        (127, 'Lost income on Selected Credit Shock', TZS, credit),
        (128, 'Lost income on Selected Interest Shock', TZS, interest),
        (129, 'Lost income on Selected FX Shock', TZS, fx),
        (126, 'Lost Income on new NPLs on Selected Shocks', TZS, total),
        (131, 'Capital after Combined Funding Charge', TZS, capital_post),
        (132, 'RWA after Combined Funding Charge', TZS, rwa_post),
        (133, 'CAR after-shock (percent)', PCT, car_post),
        (134, 'CAR change after-shock (pct points)', PCT, car_post - car_pre),
    ]
    minimum_capital_rows(capital_post, rwa_post, min_car, rows, 136, include_pct=True)

    return _payload('carryover', 'Carried over to the Scenario sheet', rows, [133],
                    car_pre, no_data, emit, months,
                    {'income_average_lending_rate': assumptions.get('income_average_lending_rate'),
                     'cr_scenario_shock': assumptions.get('cr_scenario_shock'),
                     'cr_add_large_exposure': assumptions.get('cr_add_large_exposure'),
                     'ir_scenario_shock': assumptions.get('ir_scenario_shock'),
                     'fx_scenario_shock': assumptions.get('fx_scenario_shock')})


# Which block each sheet row belongs to, so the tab can draw the dividers. The
# label "New NPLs" repeats in every block, so the row number is what tells them
# apart.
PART_ROWS = {
    'baseline': [22, 23, 24],
    'Credit Shock 2. General increase in NPLs': [29, 30, 32, 33, 34, 35, 37, 38, 39],
    'Credit Shock 3. Sectoral increase in NPLs': [42, 43, 45, 46, 47, 48, 50, 51, 52],
    'Credit Shock 4. Default of large exposures': [55, 56, 58, 59, 60, 61, 63, 64, 65],
    'Interest Shock 1. Parallel shift in Tz rates': [71, 72, 74, 75, 76, 77, 79, 80, 81],
    'Interest Shock 2. Change in the yield curve': [84, 85, 87, 88, 89, 90, 92, 93, 94],
    'FX Shock 1. Depreciation of the shilling': [100, 101, 103, 104, 105, 106, 108, 109, 110],
    'FX Shock 3. Mixed depreciation and appreciation': [113, 114, 116, 117, 118, 119, 121, 122, 123],
    'Selected shocks combined': [126, 127, 128, 129, 131, 132, 133, 134, 136, 137, 138, 139],
}
PART_OF = {row: part for part, rows in PART_ROWS.items() for row in rows}

PERIOD_NOTE = (
    "The sheet multiplies lost income by Data!$P$1, which is a helper row of "
    "column numbers (always 16) rather than the reporting period. The platform "
    "uses the real month count, which the Data sheet gives as "
    "{months} - the same correction already applied to the interest rate test. "
    "As the sheet stands, every lost income is about {ratio:.1f}x too large.")

AGGREGATE_NOTE = (
    "The sheet's own aggregate columns for the interest and FX blocks sum the "
    "aggregate columns into each other and reach into the two columns the "
    "header marks 'Do not use this column', so DOMESTIC comes out as FOREIGN "
    "plus EAC plus one bank. The platform computes every aggregate as a "
    "consistent sum of its member banks instead.")
