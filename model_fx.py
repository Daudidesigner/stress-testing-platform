"""The model's FX Risk sheet (PART E) shock calculations.

Three shocks, each built from the same parts:
    Shock 1  a depreciation of the local currency
    Shock 2  an appreciation of the local currency - direct effects only
    Shock 3  a mixed depreciation and appreciation

    Part 1 Direct    the P&L on the net open foreign exchange position
    Part 2 Indirect  the rate move turns a share of foreign-currency loans
                     into NPLs; provisions are taken and capital falls
    Part 3           direct and indirect combined - the headline post-shock CAR

Shock 2 has no indirect part: the sheet's own note reads "direct effects only
as assumed", and its carry-over rows return 0 for the indirect lines.

This is a *fourth* engine, alongside the three already in the project:
    app.py         rows = institutions, from the 2019 supervisory returns
    model_shocks   credit risk (PART C), rows = line items, columns = entities
    model_ir       interest rate risk (PART D), same shape as model_shocks
    this module    foreign exchange risk (PART E), same shape again

Formulas below are transcribed from the FX Risk sheet, whose banner reads
"PART E : FOREIGN EXCHANGE RISK STRESS TEST"; the sheet row each one comes from
is given in the comments and carried through to the API.

Differences from the sheet, all deliberate:
    * capital is Tier 1 & 2 (Data row 74), not Tier 1 (row 75) - the sheet's
      own assumptions sheet says tests run against Tier 1 & 2, the same
      contradiction already resolved that way for the other two sheets
    * the direct impact pairs each currency position with the assumption that
      names it, instead of the sheet's shifted pairing - see DEVIATIONS
    * Shock 2 subtracts its P&L from RWA where shocks 1 and 3 add it. That is
      reproduced as the sheet has it, not corrected; it is a question for the
      Bank, not an obvious slip.

DEVIATIONS
----------
The direct-impact block sits one row out of step with its own assumptions.
Every one of its formulas is

    =-SUMPRODUCT(G$33:G$36, 'FX Risk'!$D$10:$D$13)/100

which pairs the assumption rows Net US$ / Net Euro / Net GBP / other curr. with
the position rows Net Euro / Net GBP / Net ZAR / Net CHF. So the US$ position -
the largest for most institutions - is never shocked, and every other position
is shocked at the currency above it's rate. The same shift shows in row 43,
labelled "Net open foreign exchange position" but reading the Net US$ row.

This module keeps the labels: each position meets the assumption that names it,
and ZAR, CHF and "other currencies" share the 'other' bucket. The effect is
large and runs both ways - under the sheet's pairing NMB's direct impact is
-0.31 TZS bn against -3.32 when paired by label, while for CRDB it is -3.29
against -0.30. Reverting to the sheet's wiring is the CURRENCY_LEGS and
OPEN_POSITION_ROW tables below.
"""
import numpy as np
import pandas as pd

# --- Data sheet source rows ---------------------------------------------
# The sheet reads Data!G75 for capital; we use 74 (Tier 1 & 2) throughout,
# matching the decision already taken for credit risk and interest rate risk.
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

# Exchange rate risk data, Data rows 346-353.
D_NET_OPEN_POSITION = 346
D_USD = 347
D_EUR = 348
D_GBP = 349
D_ZAR = 350
D_CHF = 351
D_OTHER_CCY = 352
D_FX_LOANS = 353

# Each assumption of the direct-impact block and the position rows it applies
# to. The sheet's own wiring is one row out of step with these labels - see
# DEVIATIONS - and is kept beside them so the verifier can reproduce it: swap
# CURRENCY_LEGS for SHEET_CURRENCY_LEGS and the engine runs the sheet's way.
# Both are read at call time, never bound at import.
CURRENCY_LEGS = [
    ('usd', [D_USD]),
    ('eur', [D_EUR]),
    ('gbp', [D_GBP]),
    ('other', [D_ZAR, D_CHF, D_OTHER_CCY]),
]
SHEET_CURRENCY_LEGS = [
    ('usd', [D_EUR]),
    ('eur', [D_GBP]),
    ('gbp', [D_ZAR]),
    ('other', [D_CHF]),
]

# The row the block's "Net open foreign exchange position" line shows. The
# sheet reads the Net US$ row there; see DEVIATIONS.
OPEN_POSITION_ROW = D_NET_OPEN_POSITION
SHEET_OPEN_POSITION_ROW = D_USD


def fidelity_legs(a):
    """The pairing the round selects for the direct-impact block.

    Returns (legs, open_position_row) - the platform's label pairing, or the
    sheet's own one-row-out ranges when `sheet_fx_pairing` is on (BOT_QUESTIONS
    B7/Q15).
    """
    if pct(a, 'sheet_fx_pairing'):
        return SHEET_CURRENCY_LEGS, SHEET_OPEN_POSITION_ROW
    return CURRENCY_LEGS, OPEN_POSITION_ROW

# The minimum capital rate the sheet's own N10 cell reads, for the top-up rows.
SHEET_MIN_CAR_REF = "'Assumptions S'!C10"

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


def ratio(numerator, denominator):
    """A percentage ratio, guarded as the sheet guards every one."""
    result = numerator / denominator.replace(0, np.nan) * 100
    return pd.Series(np.where(denominator == 0, 0.0, result), index=denominator.index)


def minimum_capital_rows(capital_post, rwa_post, min_car, rows, first_row,
                         include_pct=True):
    """The top-up rows the sheet repeats after every block.

    Shock 1's blocks carry a fourth row expressing the top-up as a share of
    post-shock capital; shocks 2 and 3 stop after three. No block in this sheet
    has an "Allocation of Top up %" row.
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


def baseline(w):
    """Sheet rows 26-38. What all three shocks start from.

    Row 27 reads Data!G75 on the sheet; row 74 is used here - see the module
    docstring. The exchange rate position rows are carried through so the tab
    can show what the shock is computed from.
    """
    capital = w[D_TOTAL_CAPITAL]
    rwa = w[D_RWA]
    car_pre = pd.Series(car(capital, rwa), index=w.index)

    rows = [
        (27, 'Capital pre shock', TZS, capital),
        (28, 'RWA pre shock', TZS, rwa),
        (29, 'CAR Pre Shock', PCT, car_pre),
        (31, 'Net open position', TZS, w[D_NET_OPEN_POSITION]),
        (32, 'Net US$ position', TZS, w[D_USD]),
        (33, 'Net Euro position', TZS, w[D_EUR]),
        (34, 'Net GBP position', TZS, w[D_GBP]),
        (35, 'Net ZAR position', TZS, w[D_ZAR]),
        (36, 'Net CHF position', TZS, w[D_CHF]),
        (37, 'Net positions in other curr.', TZS, w[D_OTHER_CCY]),
        (38, 'Foreign exchange loans', TZS, w[D_FX_LOANS]),
    ]
    return rows, capital, rwa, car_pre


def direct_impact(w, a, prefix):
    """Sheet rows 44, 87 and 102. The P&L on the net open position.

    Each currency position is met with the assumption that names it; see
    DEVIATIONS. The sheet's own wiring - its SUMPRODUCT reads the four rows
    below the ones its assumption block names - is the SHEET_CURRENCY_LEGS
    table above, and the verifier runs the engine through that to prove the
    rest of the transcription.
    """
    total = None
    legs, _ = fidelity_legs(a)
    for key, rows in legs:
        amount = sum(w[row] for row in rows) * pct(a, f'fx_{prefix}_{key}') / 100
        total = amount if total is None else total + amount
    return -total


def indirect_impact(w, a, prefix):
    """The indirect block's three figures: loans, new NPLs and provisions.

    Sheet rows 57-59 for shock 1 and 114-117 for shock 3. Both read the same
    foreign-currency loan row; only the assumptions differ.
    """
    loans = w[D_FX_LOANS]
    new_npl = loans * pct(a, f'fx_{prefix}_npl_increase') / 100
    provisions = new_npl * pct(a, f'fx_{prefix}_provisioning_rate') / 100
    return loans, new_npl, provisions


def shock1(w, a, min_car):
    """Sheet rows 40-81. A depreciation of the local currency.

    Rows 43-54 direct, 57-70 indirect, 73-81 the two combined.
    """
    rows, capital, rwa, car_pre = baseline(w)

    # --- Part 1: direct (rows 43-54) --------------------------------------
    direct = direct_impact(w, a, 'depreciation')
    capital_d = capital + direct                                   # row 46
    rwa_d = rwa + direct                                           # row 47
    car_d = pd.Series(car(capital_d, rwa_d), index=w.index)        # row 48

    rows.append((43, 'Net open foreign exchange position', TZS,
                 w[fidelity_legs(a)[1]]))
    rows.append((44, 'P&L impact of rate change on NOP', TZS, direct))
    rows.append((46, 'Capital post shock', TZS, capital_d))
    rows.append((47, 'RWA Post Shock', TZS, rwa_d))
    rows.append((48, 'CAR post shock (%)', PCT, car_d))
    rows.append((49, 'Change in CAR (percentage points)', PCT, car_d - car_pre))
    minimum_capital_rows(capital_d, rwa_d, min_car, rows, 51)

    # --- Part 2: indirect (rows 57-70) ------------------------------------
    loans, new_npl, provisions = indirect_impact(w, a, 'depreciation')
    impact = pct(a, 'fx_depreciation_rwa_impact')
    capital_i = capital - provisions                               # row 62
    rwa_i = rwa - provisions * impact / 100                        # row 63
    car_i = pd.Series(car(capital_i, rwa_i), index=w.index)        # row 64

    rows.append((57, 'Foreign exchange loans', TZS, loans))
    rows.append((58, 'Assumed increase in NPLs due to rate change', TZS, new_npl))
    rows.append((59, 'Provisions required against new NPLs', TZS, provisions))
    rows.append((61, 'Impact on RWA/impact on capital (%)', PCT,
                 pd.Series(impact, index=w.index)))
    rows.append((62, 'Capital post shock', TZS, capital_i))
    rows.append((63, 'RWA Post Shock', TZS, rwa_i))
    rows.append((64, 'Post-shock CAR (%)', PCT, car_i))
    rows.append((65, 'CAR change due to Indirect risk', PCT, car_i - car_pre))
    minimum_capital_rows(capital_i, rwa_i, min_car, rows, 67)

    # --- Part 3: direct and indirect (rows 73-81) -------------------------
    capital_c = capital + direct - provisions                      # row 73
    rwa_c = rwa + direct - provisions * impact / 100               # row 74
    car_c = pd.Series(car(capital_c, rwa_c), index=w.index)        # row 75

    rows.append((73, 'Capital post shock', TZS, capital_c))
    rows.append((74, 'RWA Post Shock', TZS, rwa_c))
    rows.append((75, 'Post-shock CAR (%)', PCT, car_c))
    rows.append((76, 'CAR Change due to direct & indirect risk', PCT, car_c - car_pre))
    minimum_capital_rows(capital_c, rwa_c, min_car, rows, 78)

    carry = {
        'direct': direct,
        'rwa_direct': rwa_d - rwa,
        'car_direct': car_d - car_pre,
        'new_npl': new_npl,
        'provisions': provisions,
        'rwa_indirect': rwa_i - rwa,
        'car_indirect': car_i - car_pre,
    }
    return rows, 75, car_pre, carry


def shock2(w, a, min_car):
    """Sheet rows 84-96. An appreciation of the local currency.

    Direct effects only. The sheet's own note says so, and its carry-over rows
    test for it. Row 90 subtracts the P&L from RWA where shocks 1 and 3 add it;
    that is reproduced as the sheet has it - see the module docstring.
    """
    rows, capital, rwa, car_pre = baseline(w)

    direct = direct_impact(w, a, 'appreciation')
    capital_d = capital + direct                                   # row 89
    rwa_d = rwa - direct                                           # row 90
    car_d = pd.Series(car(capital_d, rwa_d), index=w.index)        # row 91

    rows.append((86, 'Net open foreign exchange position', TZS,
                 w[fidelity_legs(a)[1]]))
    rows.append((87, 'Impact on capital (P&L impact of rate change)', TZS, direct))
    rows.append((89, 'Capital post shock', TZS, capital_d))
    rows.append((90, 'RWA Post Shock', TZS, rwa_d))
    rows.append((91, 'CAR post shock (%)', PCT, car_d))
    rows.append((92, 'Change in CAR (percentage points)', PCT, car_d - car_pre))
    minimum_capital_rows(capital_d, rwa_d, min_car, rows, 94, include_pct=False)

    zero = pd.Series(0.0, index=w.index)
    carry = {
        'direct': direct,
        'rwa_direct': rwa_d - rwa,
        'car_direct': car_d - car_pre,
        'new_npl': zero,
        'provisions': zero,
        'rwa_indirect': zero,
        'car_indirect': zero,
    }
    return rows, 91, car_pre, carry


def shock3(w, a, min_car):
    """Sheet rows 98-137. A mixed depreciation and appreciation.

    Rows 101-111 direct, 114-127 indirect, 130-137 the two combined.
    """
    rows, capital, rwa, car_pre = baseline(w)

    # --- Part 1: direct (rows 101-111) ------------------------------------
    direct = direct_impact(w, a, 'mixed')
    capital_d = capital + direct                                   # row 104
    rwa_d = rwa + direct                                           # row 105
    car_d = pd.Series(car(capital_d, rwa_d), index=w.index)        # row 106

    rows.append((101, 'Net open foreign exchange position', TZS,
                 w[fidelity_legs(a)[1]]))
    rows.append((102, 'Impact on capital (P&L impact of rate change)', TZS, direct))
    rows.append((104, 'Capital post shock', TZS, capital_d))
    rows.append((105, 'RWA Post Shock', TZS, rwa_d))
    rows.append((106, 'CAR post shock (%)', PCT, car_d))
    rows.append((107, 'Change in CAR (percentage points)', PCT, car_d - car_pre))
    minimum_capital_rows(capital_d, rwa_d, min_car, rows, 109, include_pct=False)

    # --- Part 2: indirect (rows 114-127) ----------------------------------
    loans, new_npl, provisions = indirect_impact(w, a, 'mixed')
    impact = pct(a, 'fx_mixed_rwa_impact')
    capital_i = capital - provisions                               # row 120
    rwa_i = rwa - provisions * impact / 100                        # row 121
    car_i = pd.Series(car(capital_i, rwa_i), index=w.index)        # row 122

    rows.append((114, 'Foreign exchange loans', TZS, loans))
    rows.append((116, 'Assumed increase in NPLs due to rate change', TZS, new_npl))
    rows.append((117, 'Provisions required against new NPLs', TZS, provisions))
    rows.append((119, 'Impact on RWA/impact on capital (%)', PCT,
                 pd.Series(impact, index=w.index)))
    rows.append((120, 'Capital post shock', TZS, capital_i))
    rows.append((121, 'RWA Post Shock', TZS, rwa_i))
    rows.append((122, 'Post-shock CAR (%)', PCT, car_i))
    rows.append((123, 'CAR change due to Indirect risk', PCT, car_i - car_pre))
    minimum_capital_rows(capital_i, rwa_i, min_car, rows, 125, include_pct=False)

    # --- Part 3: direct and indirect (rows 130-137) -----------------------
    capital_c = capital + direct - provisions                      # row 130
    rwa_c = rwa + direct - provisions * impact / 100               # row 131
    car_c = pd.Series(car(capital_c, rwa_c), index=w.index)        # row 132

    rows.append((130, 'Capital post shock', TZS, capital_c))
    rows.append((131, 'RWA Post Shock', TZS, rwa_c))
    rows.append((132, 'Post-shock CAR (%)', PCT, car_c))
    rows.append((133, 'CAR Change due to direct & indirect risk', PCT, car_c - car_pre))
    minimum_capital_rows(capital_c, rwa_c, min_car, rows, 135, include_pct=False)

    carry = {
        'direct': direct,
        'rwa_direct': rwa_d - rwa,
        'car_direct': car_d - car_pre,
        'new_npl': new_npl,
        'provisions': provisions,
        'rwa_indirect': rwa_i - rwa,
        'car_indirect': car_i - car_pre,
    }
    return rows, 132, car_pre, carry


FUNCTIONS = {1: shock1, 2: shock2, 3: shock3}

TITLES = {
    1: 'Shock 1. Local currency depreciation',
    2: 'Shock 2. Local currency appreciation',
    3: 'Shock 3. Local currency - mixed FX rate move',
}

# Each shock's headline: Part 3 for shocks 1 and 3, the only CAR for shock 2.
CAR_ROW = {1: 75, 2: 91, 3: 132}

# The sheet's carry-over block, rows 139-147: what the selected shock hands to
# the Scenario sheet. The sheet picks one with Assumptions S!C270.
CARRYOVER_ROWS = [
    (140, 'FX 1, 2 or 3 - Direct impact', TZS, 'direct'),
    (141, 'FX 1, 2 or 3 - Change in RWA (direct)', TZS, 'rwa_direct'),
    (142, 'FX 1, 2 or 3 - Change in CAR (direct)', PCT, 'car_direct'),
    (144, 'FX 1, 2 or 3 - New NPLs (indirect)', TZS, 'new_npl'),
    (145, 'FX 1, 2 or 3 - New provisioning (indirect)', TZS, 'provisions'),
    (146, 'FX 1, 2 or 3 - Change in RWA (indirect)', TZS, 'rwa_indirect'),
    (147, 'FX 1, 2 or 3 - Change in CAR (indirect)', PCT, 'car_indirect'),
]

# Which part of the shock each sheet row belongs to. The sheet repeats
# "Capital post shock" three times inside one shock - once per part - so the
# row number is the only thing that tells them apart, and the tab needs the
# divider to be readable.
PART_ROWS = {
    'baseline': [27, 28, 29, 31, 32, 33, 34, 35, 36, 37, 38],
    'direct': [43, 44, 46, 47, 48, 49, 51, 52, 53, 54,
               86, 87, 89, 90, 91, 92, 94, 95, 96,
               101, 102, 104, 105, 106, 107, 109, 110, 111],
    'indirect': [57, 58, 59, 61, 62, 63, 64, 65, 67, 68, 69, 70,
                 114, 116, 117, 119, 120, 121, 122, 123, 125, 126, 127],
    'combined': [73, 74, 75, 76, 78, 79, 80, 81,
                 130, 131, 132, 133, 135, 136, 137],
}
PART_OF = {row: part for part, rows in PART_ROWS.items() for row in rows}

ASSUMPTIONS_USED = {
    1: ['fx_depreciation_usd', 'fx_depreciation_eur', 'fx_depreciation_gbp',
        'fx_depreciation_other', 'fx_depreciation_npl_increase',
        'fx_depreciation_provisioning_rate', 'fx_depreciation_rwa_impact'],
    2: ['fx_appreciation_usd', 'fx_appreciation_eur', 'fx_appreciation_gbp',
        'fx_appreciation_other'],
    3: ['fx_mixed_usd', 'fx_mixed_eur', 'fx_mixed_gbp', 'fx_mixed_other',
        'fx_mixed_npl_increase', 'fx_mixed_provisioning_rate',
        'fx_mixed_rwa_impact'],
}

PAIRING_NOTE = (
    "The sheet's direct-impact formula pairs its four currency assumptions with "
    "the position rows one place below them, so the net US$ position is never "
    "shocked and each other position is shocked at the wrong currency's rate. "
    "The platform pairs each position with the assumption that names it, and "
    "groups ZAR, CHF and 'other currencies' as the 'other' bucket, as the "
    "labels on both ranges say. See Q15 in BOT_QUESTIONS.md.")

SHEET_PAIRING_NOTE = (
    "This round reproduces the sheet's own pairing: its four currency "
    "assumptions meet the position rows one place below them, so the net US$ "
    "position is never shocked and each other position is shocked at the "
    "currency above it (BOT_QUESTIONS Q15 / B7). Turn the setting off to pair "
    "each position with the assumption that names it.")

SHOCK2_NOTE = (
    "The sheet defines no indirect impact for an appreciation - its carry-over "
    "rows return 0 for the indirect lines - so only the direct impact is shown. "
    "It also subtracts the P&L from RWA where shocks 1 and 3 add it; that is "
    "reproduced as the sheet has it. See Q16 in BOT_QUESTIONS.md.")

ZERO_POSITION_NOTE = (
    "These institutions reported no foreign exchange position and no "
    "foreign-currency loans, so their direct and indirect impacts are zero and "
    "their post-shock CAR equals their baseline.")


def build(wide, assumptions, min_car, shocks, selected=None):
    """Run the requested shocks and return API-shaped payloads.

    Returns (shocks, carryover). The carry-over block is what the sheet's
    rows 139-147 hand to the Scenario sheet for whichever shock is selected
    (Assumptions S!C270, the fx_scenario_shock assumption here).

    Blank source cells are read as zero, which is what Excel does inside a
    formula. Institutions that reported no capital and no RWA are left blank
    rather than zero, as in model_shocks.
    """
    wide = apply_capital_basis(wide, assumptions)
    no_data = sorted(wide.index[wide[D_TOTAL_CAPITAL].isna() | wide[D_RWA].isna()].tolist())
    wide = wide.fillna(0)

    # A row can be missing outright: the loader only stores the rows its PARTS
    # list names, and a refresh could drop an all-null one. Excel reads an
    # absent cell as zero inside a formula, so that is what it becomes here.
    for row in (D_NET_OPEN_POSITION, D_USD, D_EUR, D_GBP, D_ZAR, D_CHF,
                D_OTHER_CCY, D_FX_LOANS, D_TOTAL_CAPITAL, D_RWA):
        if row not in wide.columns:
            wide[row] = 0.0

    # An institution with nothing on the FX rows gets zero impacts, exactly as
    # the sheet gives it - but the UI should be able to say why.
    reported = (wide[[D_NET_OPEN_POSITION, D_USD, D_EUR, D_GBP, D_ZAR, D_CHF,
                      D_OTHER_CCY, D_FX_LOANS]].abs().sum(axis=1))
    no_position = sorted(wide.index[reported == 0].tolist())

    def emit(series):
        return {k: (None if k in no_data or pd.isna(v) else float(v))
                for k, v in pd.Series(series, index=wide.index).items()}

    out, carries = [], {}
    for number in shocks:
        rows, car_row, car_pre, carry = FUNCTIONS[number](wide, assumptions, min_car)
        carries[number] = carry
        line_items = [{
            "row_number": 29,
            "label": "Capital adequacy ratio (CAR) % - baseline",
            "unit": PCT,
            "is_car": False,
            "part": "baseline",
            "values": emit(car_pre),
        }]
        for row_number, label, unit, series in rows:
            if row_number == 29:
                continue          # already emitted as the baseline CAR
            line_items.append({
                "row_number": int(row_number),
                "label": label,
                "unit": unit,
                "is_car": row_number == car_row,
                "part": PART_OF.get(row_number),
                "values": emit(series),
            })

        payload = {
            "shock": number,
            "title": TITLES[number],
            "car_row": CAR_ROW[number],
            "no_capital_data": no_data,
            "no_position_data": no_position,
            "assumptions_used": {k: assumptions[k] for k in ASSUMPTIONS_USED[number]
                                 if k in assumptions},
            "rows": line_items,
        }
        if no_position:
            payload["note"] = ZERO_POSITION_NOTE
        payload["pairing_note"] = (SHEET_PAIRING_NOTE
                                   if pct(assumptions, 'sheet_fx_pairing')
                                   else PAIRING_NOTE)
        if number == 2:
            payload["shock_note"] = SHOCK2_NOTE
        out.append(payload)

    choice = int(pct(assumptions, 'fx_scenario_shock')) or 1
    if choice not in FUNCTIONS:
        choice = 1
    carry = carries.get(choice)
    carryover = None
    if carry is not None:
        carryover = {
            "selected_shock": choice,
            "title": TITLES[choice],
            "rows": [{
                "row_number": int(row_number),
                "label": label,
                "unit": unit,
                "is_car": False,
                "values": emit(carry[key]),
            } for row_number, label, unit, key in CARRYOVER_ROWS],
        }
    return out, carryover
