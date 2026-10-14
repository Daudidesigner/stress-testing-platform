"""The model's Interest Rate Risk sheet (PART D) shock calculations.

Two shocks, each with the same three parts:
    Shock 1  a parallel shift in Tz rates
    Shock 2  a change in the shape of the Tz yield curve

    Part 1 Direct    Section A  net interest income impact, bucket by bucket
                     Section B  bond duration repricing
                     Section C  the two combined
    Part 2 Indirect  a rate rise turns a share of local-currency performing
                     loans into NPLs; provisions are taken and capital falls
    Part 3           direct and indirect combined - the headline post-shock CAR

This is a *third* engine, alongside the two in app.py and model_shocks.py:
    app.py         rows = institutions, from the 2019 supervisory returns
    model_shocks   credit risk (PART C), rows = line items, columns = entities
    this module    interest rate risk (PART D), same shape as model_shocks

Formulas below are transcribed from the Interest Rate Risk sheet; the sheet row
each one comes from is given in the comments and carried through to the API.

Differences from the sheet, all deliberate (see DEVIATIONS below):
    * the period factor comes from the Data sheet's month count, not Data!$P$1
    * capital is Tier 1 & 2 (Data row 74), not Tier 1 (row 75)
    * the ">3 yrs" liability bucket reads its own row, not the empty one below

Section B (bond repricing) is switched off in the model - "Include revaluation
of bonds?" is "No" - and the bond volume block on the Data sheet is empty for
every institution. The section is reproduced as the sheet has it, which means
its "capital after repricing" rows return 0 rather than capital.
"""
import numpy as np
import pandas as pd

# --- Data sheet source rows ---------------------------------------------
# The sheet reads Data!G75 for capital; we use 74 (Tier 1 & 2) throughout,
# matching the decision already taken for credit risk. See DEVIATIONS.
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
D_PERFORMING_LOANS = 90
D_GOVT_BONDS = 8          # 'Government Bonds', for the bond-volume check

# Interest-sensitive local-currency buckets, by time to reprice.
D_BUCKET_ASSETS = [252, 253, 254, 255, 256, 257]
# 259-264 are the six buckets. The sheet reads 265 for ">3 yrs", which is an
# empty row, so that bucket is always zero - see DEVIATIONS.
D_BUCKET_LIABILITIES = [259, 260, 261, 262, 263, 264]
SHEET_LAST_LIABILITY = 265


def liability_rows(a):
    """The six liability bucket rows the round reads.

    The sheet's ">3 yrs" cell points at the empty row below the bucket
    (BOT_QUESTIONS B3); the platform reads the bucket's own row unless the
    round asks to reproduce the sheet. The sheet's row is not one the loader
    stores, so callers read it as empty - exactly what Excel does.
    """
    if pct(a, 'sheet_last_liability_row'):
        return D_BUCKET_LIABILITIES[:5] + [SHEET_LAST_LIABILITY]
    return D_BUCKET_LIABILITIES

# Bond portfolio volumes, Bond 1..6. Empty for every institution in the model.
D_BOND_VOLUME = [286, 287, 288, 289, 290, 291]

# The Data sheet's banner reads "Month count is  <n>" in C2/D2. That cell is not
# one of the rows load_data_sheet.py stores, so the period is kept here and
# updated when the workbook moves reporting period.
#
# The sheet itself multiplies by Data!$P$1 instead, which is not a period at
# all: it is the helper row of column indices (G1=7 ... P1=16), so it is always
# 16. The sheet's own bucket weight IF(Data!P1<=6, 0, 4/12) only makes sense if
# that cell is the period - which is why we read the real one.
MONTH_COUNT = 6
SHEET_MONTH_COUNT_REF = 'Data!$P$1'   # what the sheet actually multiplies by

BUCKETS = ['< 3 months', '3-6 months', '6-12 months', '1-2yrs', '2-3yrs', '>3 yrs']

# The assumption carrying each bucket's parallel shift, in bucket order. These
# are the names seed_assumptions.py creates from Assumptions S rows 155-160;
# an engine that invents its own names silently reads every shift as zero.
PARALLEL_SHIFT_KEYS = [
    'ir_parallel_shift_lt_3m', 'ir_parallel_shift_3_6m',
    'ir_parallel_shift_6_12m', 'ir_parallel_shift_1_2y',
    'ir_parallel_shift_2_3y', 'ir_parallel_shift_gt_3y',
]

# The sheet's own shift cells (Interest Rate Risk!F16:F21), seeded per round
# as `ir_sheet_shift_*` so a round can reproduce the sheet's wiring: bucket 1
# links to Assumptions S, the other five are hardcoded literals (BOT_QUESTIONS
# A3 - 5.74 in both workbooks).
SHEET_SHIFT_KEYS = [
    'ir_sheet_shift_lt_3m', 'ir_sheet_shift_3_6m',
    'ir_sheet_shift_6_12m', 'ir_sheet_shift_1_2y',
    'ir_sheet_shift_2_3y', 'ir_sheet_shift_gt_3y',
]


def parallel_shifts(a):
    """The six parallel shifts, from the source the round selects.

    Assumptions S carries them for every bucket - the platform's reading. The
    sheet links only the first bucket and hardcodes the rest, so a round with
    `sheet_parallel_shift` on gets the sheet's own cells instead.
    """
    keys = SHEET_SHIFT_KEYS if pct(a, 'sheet_parallel_shift') else PARALLEL_SHIFT_KEYS
    return [pct(a, key) for key in keys]

# Part of the year each bucket is exposed to a rate move (sheet column L).
# The middle weight is zero for a reporting period of six months or less.
BUCKET_WEIGHTS = [10 / 12, 8 / 12, None, 0.0, 0.0, 0.0]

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


def shape_shifts(a):
    """Column I: the levelled yield curve, from three anchors.

    The sheet sets the <3m, 6-12m and >3yr buckets straight from the
    assumptions and interpolates the three between them - its rows 17, 19 and
    20. Kept as an interpolation rather than six stored values so that editing
    an anchor moves the curve, which is what the sheet does.
    """
    short = pct(a, 'ir_shape_shift_lt_3m')
    mid = pct(a, 'ir_shape_shift_6_12m')
    long_ = pct(a, 'ir_shape_shift_gt_3y')
    return [
        short,
        short + (mid - short) / 2,
        mid,
        mid + (long_ - mid) / 3,
        mid + (long_ - mid) / 3 + (long_ - short) / 5,
        long_,
    ]


def bucket_weights(months):
    """Column L: the share of the year each bucket is exposed."""
    weights = list(BUCKET_WEIGHTS)
    weights[2] = 0.0 if months <= 6 else 4 / 12
    return weights


def minimum_capital_rows(capital_post, rwa_post, min_car, rows, first_row,
                         alloc_denominator=None):
    """The four top-up rows the sheet repeats after every block.

    The sheet's last row in each block expresses the top-up as a share of the
    total across institutions (G99/$C99), which needs the aggregate column; the
    caller passes that denominator when it has one.
    """
    required = rwa_post * min_car / 100
    excess = capital_post - required
    top_up = (-excess).clip(lower=0)
    top_up_pct = np.where(pd.isna(capital_post), np.nan,
                          np.where(capital_post == 0, 0.0,
                                   top_up / capital_post.replace(0, np.nan) * 100))
    rows.append((first_row, 'Assumed Regulatory Minimum Capital', TZS, required))
    rows.append((first_row + 1, 'Capital held in excess of minimum', TZS, excess))
    rows.append((first_row + 2, 'Top up required to meet minimum Capital', TZS, top_up))
    rows.append((first_row + 3, 'Top up as % of Post Shock Capital', PCT,
                 pd.Series(top_up_pct, index=capital_post.index)))
    if alloc_denominator is not None:
        rows.append((first_row + 4, 'Allocation of Top up %', PCT,
                     np.where(top_up == 0, 0.0,
                              top_up / alloc_denominator.replace(0, np.nan) * 100)))


def baseline(w, a, min_car, months):
    """Sheet rows 46-76. What every part of both shocks starts from."""
    capital = w[D_TOTAL_CAPITAL]
    rwa = w[D_RWA]
    car_pre = pd.Series(car(capital, rwa), index=w.index)          # row 50

    assets = [w[r] for r in D_BUCKET_ASSETS]                        # rows 53-58
    liabs = [w[r] if r in w.columns else pd.Series(0.0, index=w.index)
             for r in liability_rows(a)]                            # rows 61-66
    total_assets = sum(assets)                                      # row 52
    total_liabs = sum(liabs)                                        # row 60
    gaps = [a_ - l_ for a_, l_ in zip(assets, liabs)]               # rows 69-74

    rows = [
        (48, 'Capital pre shock', TZS, capital),
        (49, 'RWA pre shock', TZS, rwa),
        (50, 'CAR Pre Shock %', PCT, car_pre),
        (52, 'Total Interest sensitive Tz Assets (incl bonds)', TZS, total_assets),
    ]
    for i, label in enumerate(BUCKETS):
        rows.append((53 + i, label, TZS, assets[i]))
    rows.append((60, 'Total Interest sensitive Tz Liabilities', TZS, total_liabs))
    for i, label in enumerate(BUCKETS):
        rows.append((61 + i, label, TZS, liabs[i]))
    rows.append((68, 'Tz Gap (Assets incl bonds minus Liabilities)', TZS,
                 total_assets - total_liabs))
    for i, label in enumerate(BUCKETS):
        rows.append((69 + i, label, TZS, gaps[i]))
    rows.append((75, 'Percentage of Liabilities < 1 yr', PCT,
                 ratio(sum(liabs[:3]), total_liabs)))
    rows.append((76, 'Percentage of Assets (incl bonds) > 1 yr', PCT,
                 ratio(sum(assets[3:]), total_assets)))
    return rows, capital, rwa, car_pre, gaps


def bond_inputs(w, a, rows):
    """Sheet rows 108-118. The bond portfolio's size and duration.

    Shock 1 owns these rows; shock 2 reuses the same figures rather than
    repeating them, so this is emitted once per shock but only for shock 1's
    block, exactly as the sheet lays it out.
    """
    volumes = [w[r] for r in D_BOND_VOLUME]
    total_volume = sum(volumes)
    durations = [pct(a, f'ir_bond{i + 1}_duration') for i in range(6)]

    rows.append((108, 'Volume', TZS, total_volume))
    for i in range(6):
        rows.append((109 + i, f'Bond {i + 1}', TZS, volumes[i]))
    # The sheet's own cross-check against the government bond total. It is not
    # zero in the model because the bond volumes are only partly reported.
    rows.append((115, 'Check (should equal 0)', TZS, total_volume - w[D_GOVT_BONDS]))

    weighted = sum(v * d for v, d in zip(volumes, durations))
    rows.append((118, 'WA Average duration of bonds held', TZS,
                 np.where(total_volume == 0, 0.0,
                          weighted / total_volume.replace(0, np.nan))))
    return volumes, durations


def bond_change_rows(w, rows, total_row, first_bond_row, changes, enabled):
    """The mark-to-market legs, at whichever rows the block owns.

    Switched off in the model: the rows test "Include revaluation of bonds?"
    and the sheet answers "No", so the total is zero. The six legs still
    compute, as they do on the sheet. The caller blanks the capital rows that
    follow, which is what the sheet does too.
    """
    series = list(changes)
    total = sum(series)
    rows.append((total_row, 'Change in the value of the bond portfolio', TZS,
                 total if enabled else pd.Series(0.0, index=w.index)))
    for i in range(6):
        rows.append((first_bond_row + i, f'Bond {i + 1}', TZS, series[i]))
    return total if enabled else pd.Series(0.0, index=w.index)


def indirect_block(w, a, capital, rwa, car_pre, rows, first_row, car_row,
                   npl_key, prov_key, rwa_key, min_car, scale_rwa,
                   alloc_denominator=None):
    """The indirect-impact block: a rate rise turns loans into NPLs.

    The two shocks net the same provisions off RWA differently. Shock 1 scales
    the whole post-provision RWA - `(rwa - prov) * impact/100`, its row 159 -
    while Shock 2 takes the impact only off the provisions themselves -
    `rwa - prov * impact/100`, its row 248. The two agree at the model's 100%
    but diverge the moment that assumption is edited, so they are kept apart.
    """
    performing = w[D_PERFORMING_LOANS]
    new_npl = performing * pct(a, npl_key) / 100
    provisions = new_npl * pct(a, prov_key) / 100

    capital_post = capital - provisions
    if scale_rwa:
        rwa_post = (rwa - provisions) * pct(a, rwa_key) / 100
    else:
        rwa_post = rwa - provisions * pct(a, rwa_key) / 100
    car_post = pd.Series(car(capital_post, rwa_post), index=w.index)

    rows.append((first_row, 'Local Currency Loans (Performing)', TZS, performing))
    rows.append((first_row + 2, 'Assumed increase in NPLs due to rate change', TZS, new_npl))
    rows.append((first_row + 3, 'Provisions required against new NPLs', TZS, provisions))
    rows.append((first_row + 6, 'Capital after Indirect impact', TZS, capital_post))
    rows.append((first_row + 7, 'RWA after Indirect impact', TZS, rwa_post))
    rows.append((car_row, 'CAR after-shock %', PCT, car_post))
    rows.append((car_row + 1, 'Change in CAR %', PCT, car_post - car_pre))
    minimum_capital_rows(capital_post, rwa_post, min_car, rows, car_row + 3,
                         alloc_denominator)
    return capital_post, rwa_post, car_post


def shock1(w, a, min_car, months):
    """Sheet rows 78-179. A parallel shift in Tz rates."""
    weights = bucket_weights(months)
    rows, capital, rwa, car_pre, gaps = baseline(w, a, min_car, months)
    alloc = None

    # --- Part 1, Section A: net interest income (rows 83-100) --------------
    shifts = parallel_shifts(a)
    bucket_impact = [g * s / 100 * wt * months / 12
                     for g, s, wt in zip(gaps, shifts, weights)]
    nii = sum(bucket_impact)                                     # row 83

    rows.append((83, 'Net interest income impact on NOP', TZS, nii))
    for i, label in enumerate(BUCKETS):
        rows.append((84 + i, label, TZS, bucket_impact[i]))

    capital_a = capital + nii                                    # row 92
    rwa_a = (rwa + nii) * pct(a, 'ir_parallel_rwa_impact') / 100  # row 93
    car_a = pd.Series(car(capital_a, rwa_a), index=w.index)
    rows.append((92, 'Capital post Int Shock 1', TZS, capital_a))
    rows.append((93, 'RWA Post Int Shock 1', TZS, rwa_a))
    rows.append((94, 'CAR after-shock %', PCT, car_a))
    rows.append((95, 'Change in CAR %', PCT, car_a - car_pre))
    minimum_capital_rows(capital_a, rwa_a, min_car, rows, 97, alloc)

    # --- Part 1, Section B: bond repricing (rows 103-136) ------------------
    enabled = pct(a, 'ir_include_bond_revaluation') != 0
    volumes, durations = bond_inputs(w, a, rows)
    bond_changes = [-v * s * d / 100
                    for v, s, d in zip(volumes, shifts, durations)]
    bond_change = bond_change_rows(w, rows, 119, 120, bond_changes, enabled)
    capital_b = capital + bond_change if enabled else pd.Series(0.0, index=w.index)
    rwa_b = rwa + bond_change if enabled else pd.Series(0.0, index=w.index)
    car_b = pd.Series(car(capital_b, rwa_b), index=w.index)
    rows.append((127, 'Capital after Repricing of Bonds', TZS, capital_b))
    rows.append((128, 'RWA after Repricing of Bonds', TZS, rwa_b))
    rows.append((129, 'CAR after Repricing of Bonds %', PCT, car_b))
    rows.append((130, 'Change in CAR %', PCT, car_b - car_pre if enabled
                 else pd.Series(0.0, index=w.index)))
    minimum_capital_rows(capital_b, rwa_b, min_car, rows, 132, alloc)

    # --- Part 1, Section C: combined (rows 139-148) ------------------------
    capital_c = capital + nii + bond_change                       # row 139
    rwa_c = rwa + nii + bond_change                               # row 140
    car_c = pd.Series(car(capital_c, rwa_c), index=w.index)
    rows.append((139, 'Capital after combined impacts', TZS, capital_c))
    rows.append((140, 'RWA after combined impacts', TZS, rwa_c))
    rows.append((141, 'CAR after combined impacts %', PCT, car_c))
    rows.append((142, 'Change in CAR %', PCT, car_c - car_pre))
    minimum_capital_rows(capital_c, rwa_c, min_car, rows, 144, alloc)

    # --- Part 2: indirect (rows 151-167) ----------------------------------
    capital_i, rwa_i, car_i = indirect_block(
        w, a, capital, rwa, car_pre, rows, 152, 160,
        'ir_parallel_npl_increase', 'ir_parallel_provisioning_rate',
        'ir_parallel_rwa_impact', min_car, scale_rwa=True)

    # --- Part 3: direct and indirect (rows 169-179) -----------------------
    provisions = capital - capital_i
    capital_d = capital + nii + bond_change - provisions          # row 170
    rwa_d = rwa + nii + bond_change - provisions * pct(a, 'ir_parallel_rwa_impact') / 100
    car_d = pd.Series(car(capital_d, rwa_d), index=w.index)
    rows.append((170, 'Capital post shock', TZS, capital_d))
    rows.append((171, 'RWA Post Shock', TZS, rwa_d))
    rows.append((172, 'Post-shock CAR (%)', PCT, car_d))
    rows.append((173, 'CAR Change due to direct & indirect risk %', PCT, car_d - car_pre))
    minimum_capital_rows(capital_d, rwa_d, min_car, rows, 175, alloc)

    return rows, 172, car_pre


def shock2(w, a, min_car, months):
    """Sheet rows 181-271. A change in the shape of the Tz yield curve."""
    weights = bucket_weights(months)
    rows, capital, rwa, car_pre, gaps = baseline(w, a, min_car, months)
    alloc = None

    # --- Part 1, Section A (rows 186-203) ---------------------------------
    shifts = shape_shifts(a)
    bucket_impact = [g * s / 100 * wt * months / 12
                     for g, s, wt in zip(gaps, shifts, weights)]
    nii = sum(bucket_impact)                                     # row 186

    rows.append((186, 'Net interest income impact', TZS, nii))
    for i, label in enumerate(BUCKETS):
        rows.append((187 + i, label, TZS, bucket_impact[i]))

    capital_a = capital + nii                                    # row 194
    rwa_a = rwa + nii                                            # row 195
    car_a = pd.Series(car(capital_a, rwa_a), index=w.index)
    rows.append((194, 'Capital after Int Shock 2', TZS, capital_a))
    rows.append((195, 'RWA after Int Shock 2', TZS, rwa_a))
    rows.append((196, 'CAR after Int Shock 2 %', PCT, car_a))
    rows.append((197, 'Change in CAR %', PCT, car_a - car_pre))
    minimum_capital_rows(capital_a, rwa_a, min_car, rows, 199, alloc)

    # --- Part 1, Section B: bond repricing (rows 205-225) ------------------
    enabled = pct(a, 'ir_include_bond_revaluation') != 0
    volumes = [w[r] for r in D_BOND_VOLUME]
    durations = [pct(a, f'ir_bond{i + 1}_duration') for i in range(6)]
    bond_changes = [v * d * -s / 100
                    for v, s, d in zip(volumes, shifts, durations)]
    # Shock 2 has no Volume block of its own - it reads shock 1's figures.
    bond_change = bond_change_rows(w, rows, 208, 209, bond_changes, enabled)
    capital_b = capital + bond_change if enabled else pd.Series(0.0, index=w.index)
    rwa_b = rwa + bond_change if enabled else pd.Series(0.0, index=w.index)
    car_b = pd.Series(car(capital_b, rwa_b), index=w.index)
    rows.append((216, 'Capital after Bond Repricing', TZS, capital_b))
    rows.append((217, 'RWA after Bond Repricing', TZS, rwa_b))
    rows.append((218, 'CAR after Bond Repricing %', PCT, car_b))
    rows.append((219, 'Change in CAR %', PCT, car_b - car_pre if enabled
                 else pd.Series(0.0, index=w.index)))
    minimum_capital_rows(capital_b, rwa_b, min_car, rows, 221, alloc)

    # --- Part 1, Section C: combined (rows 228-237) ------------------------
    capital_c = capital + nii + bond_change                       # row 228
    rwa_c = rwa + nii + bond_change                               # row 229
    car_c = pd.Series(car(capital_c, rwa_c), index=w.index)
    rows.append((228, 'Capital after combined impacts', TZS, capital_c))
    rows.append((229, 'RWA after combined impacts', TZS, rwa_c))
    rows.append((230, 'CAR after combined impacts %', PCT, car_c))
    rows.append((231, 'Change in CAR %', PCT, car_c - car_pre))
    minimum_capital_rows(capital_c, rwa_c, min_car, rows, 233, alloc)

    # --- Part 2: indirect (rows 241-256) ----------------------------------
    capital_i, rwa_i, car_i = indirect_block(
        w, a, capital, rwa, car_pre, rows, 241, 249,
        'ir_shape_npl_increase', 'ir_shape_provisioning_rate',
        'ir_shape_rwa_impact', min_car, scale_rwa=False)

    # --- Part 3: direct and indirect (rows 259-268) -----------------------
    provisions = capital - capital_i
    capital_d = capital + nii + bond_change - provisions          # row 259
    rwa_d = rwa + nii + bond_change - provisions * pct(a, 'ir_shape_rwa_impact') / 100
    car_d = pd.Series(car(capital_d, rwa_d), index=w.index)
    rows.append((259, 'Capital after Direct & Indirect impacts', TZS, capital_d))
    rows.append((260, 'RWA after Direct & Indirect impacts', TZS, rwa_d))
    rows.append((261, 'CAR after Direct & Indirect impacts %', PCT, car_d))
    rows.append((262, 'Change in CAR %', PCT, car_d - car_pre))
    minimum_capital_rows(capital_d, rwa_d, min_car, rows, 264, alloc)

    return rows, 261, car_pre


def carryover(w, a, min_car, months=None):
    """Sheet rows 271-278. What the selected interest rate shock hands the
    Scenario sheet.

    The sheet's own selection (its D43) picks shock 1 or shock 2 and carries
    that shock's direct and indirect legs across one at a time.
    """
    months = MONTH_COUNT if months is None else months
    w = apply_capital_basis(w, a)
    rows = {n: {r[0]: r[3] for r in FUNCTIONS[n](w, a, min_car, months)[0]}
            for n in (1, 2)}
    rwa_pre = rows[1][49]                    # the baseline RWA, the same in both

    choice = int(pct(a, 'ir_scenario_shock')) or 1
    if choice not in (1, 2):
        choice = 1
    if choice == 1:
        direct = rows[1][83] + rows[1][119]
        rwa_direct = rows[1][140] - rwa_pre
        car_direct = rows[1][142]
        new_npls, new_prov = rows[1][154], rows[1][155]
        rwa_indirect = rows[1][159] - rwa_pre
        car_indirect = rows[1][161]
    else:
        direct = rows[2][186] + rows[2][208]
        rwa_direct = rows[2][229] - rwa_pre
        car_direct = rows[2][231]
        new_npls, new_prov = rows[2][243], rows[2][244]
        rwa_indirect = rows[2][248] - rwa_pre
        car_indirect = rows[2][250]

    return [
        (271, 'Interest 1 or 2 - Rate change impact (direct)', TZS, direct),
        (272, 'Interest 1 or 2 - Change in RWA (direct)', TZS, rwa_direct),
        (273, 'Interest 1 or 2 - Change in CAR (direct)', PCT, car_direct),
        (275, 'Interest 1 or 2 - New NPLs (indirect)', TZS, new_npls),
        (276, 'Interest 1 or 2 - New Provisioning (indirect)', TZS, new_prov),
        (277, 'Interest 1 or 2 - Change in RWA (indirect)', TZS, rwa_indirect),
        (278, 'Interest 1 or 2 - Change in CAR (indirect)', PCT, car_indirect),
    ]


FUNCTIONS = {1: shock1, 2: shock2}

TITLES = {
    1: 'Shock 1. Parallel shift in Tz rates',
    2: 'Shock 2. Change in shape of Tz yield curve',
}

CAR_ROW = {1: 172, 2: 261}

# Which assumptions each shock consumes, for the "assumptions used" block. The
# current weighted average rates and the bond parameters are shared by both.
_SHARED = ['ir_include_bond_revaluation'] + [f'ir_bond{i}_duration' for i in range(1, 7)]

ASSUMPTIONS_USED = {
    1: _SHARED + PARALLEL_SHIFT_KEYS + [
                  'ir_parallel_npl_increase', 'ir_parallel_provisioning_rate',
                  'ir_parallel_rwa_impact'],
    2: _SHARED + ['ir_shape_shift_lt_3m', 'ir_shape_shift_6_12m',
                  'ir_shape_shift_gt_3y', 'ir_shape_npl_increase',
                  'ir_shape_provisioning_rate', 'ir_shape_rwa_impact'],
}


def used_keys(number, assumptions):
    """The assumption names one shock's payload should report.

    Shock 1's shift values come from the sheet's own cells when the round asks
    for that (`sheet_parallel_shift`), so the panel must show those names
    rather than Assumptions S's.
    """
    keys = ASSUMPTIONS_USED[number]
    if number == 1 and pct(assumptions, 'sheet_parallel_shift'):
        keys = [k for k in keys if k not in PARALLEL_SHIFT_KEYS] + SHEET_SHIFT_KEYS
    return keys


BOND_NOTE = (
    "'Include revaluation of bonds?' is answered 'No' on the assumptions sheet. "
    "Every row in the section tests it, so the mark-to-market comes out as zero "
    "and the capital-after-repricing rows read 0 rather than capital - which is "
    "what the sheet itself shows. The Data sheet's bond volumes are reported "
    "for most institutions, so answering 'Yes' on the Assumptions tab brings "
    "the section to life.")

NO_BUCKET_NOTE = (
    "The Data sheet's interest-sensitive local-currency buckets are empty for "
    "some institutions, so their direct net interest income impact is zero and "
    "their post-shock CAR equals their baseline. The indirect impact still "
    "applies.")


def build(wide, assumptions, min_car, shocks, months=None):
    """Run the requested shocks and return API-shaped payloads.

    Blank source cells are read as zero, which is what Excel does inside a
    formula. Institutions that reported no capital and no RWA are left blank
    rather than zero, as in model_shocks.

    `months` overrides the reporting period. It exists so the verifier can run
    the engine with the sheet's own 16 in place of the real month count, which
    is what proves the transcription is faithful and isolates that deviation.
    """
    months = MONTH_COUNT if months is None else months
    wide = apply_capital_basis(wide, assumptions)
    no_data = sorted(wide.index[wide[D_TOTAL_CAPITAL].isna() | wide[D_RWA].isna()].tolist())
    wide = wide.fillna(0)

    # A row can be missing outright: the loader only stores the rows its PARTS
    # list names, and a refresh could drop an all-null one. Excel reads an
    # absent cell as zero inside a formula, so that is what it becomes here.
    for row in (D_BUCKET_ASSETS + D_BUCKET_LIABILITIES + D_BOND_VOLUME
                + [D_TOTAL_CAPITAL, D_RWA, D_PERFORMING_LOANS]):
        if row not in wide.columns:
            wide[row] = 0.0

    # An institution with no bucket data at all gets a zero impact, exactly as
    # the sheet gives it - but the UI should be able to say why.
    reported = wide[D_BUCKET_ASSETS + D_BUCKET_LIABILITIES].abs().sum(axis=1)
    no_buckets = sorted(wide.index[reported == 0].tolist())

    def emit(series):
        return {k: (None if k in no_data or pd.isna(v) else float(v))
                for k, v in pd.Series(series, index=wide.index).items()}

    out = []
    for number in shocks:
        rows, car_row, car_pre = FUNCTIONS[number](wide, assumptions, min_car, months)
        line_items = [{
            "row_number": 50,
            "label": "Capital adequacy ratio (CAR) % - baseline",
            "unit": PCT,
            "is_car": False,
            "values": emit(car_pre),
        }]
        for row_number, label, unit, series in rows:
            if row_number == 50:
                continue          # already emitted as the baseline CAR
            line_items.append({
                "row_number": int(row_number),
                "label": label,
                "unit": unit,
                "is_car": row_number == car_row,
                "values": emit(series),
            })

        payload = {
            "shock": number,
            "title": TITLES[number],
            "car_row": CAR_ROW[number],
            "no_capital_data": no_data,
            "no_bucket_data": no_buckets,
            "month_count": months,
            "assumptions_used": {k: assumptions[k]
                                 for k in used_keys(number, assumptions)
                                 if k in assumptions},
            "rows": line_items,
        }
        if no_buckets:
            payload["note"] = NO_BUCKET_NOTE
            payload["synthetic_columns"] = no_buckets
        if pct(assumptions, 'ir_include_bond_revaluation') == 0:
            payload["bond_note"] = BOND_NOTE
        out.append(payload)
    return out
