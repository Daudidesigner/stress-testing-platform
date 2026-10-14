"""Selected ratios, ratings and probabilities of default (MF Scenario tail + Part J).

The model grades every bank twice over the same 22 ratios.  MF Scenario rows
334-360 turn each ratio into a 5..1 grade by walking it down the rating table's
four thresholds; rows 323-331 weight the grades into a CAEL rating (and, under
the Core FSI regime, a Core FSI rating); rows 375-401 map each grade to a
probability of default (30/10/5/1/0.1 for grades 5..1) and rows 364-372 weight
those into overall PDs.  The `Ratios` sheet (Part J) restates the same three
layers for every bank as baseline / shocked / difference.

The policy itself lives in the `ratings_policy` table (Assumptions S rows
296-334; seeded by seed_ratings_policy.py) plus the `ratings_regime` and
`ratings_pd_rating_*` assumptions.  Nothing here hardcodes a threshold: the
sheet's own numbers drive every grade.

Row arithmetic (all on the sheet's own rows):
    ratio row   = threshold row - 13      (Assumptions S 303 -> MF 290)
    rating row  = threshold row + 31      (303 -> 334)
    PD row      = threshold row + 72      (303 -> 375)
    PD group row = rating group row + 41  (325 -> 366)

Two deliberate differences, both documented (BOT_QUESTIONS B17/B19):

* The sheet's baseline half is dead: `Ratios` rows 7-44 and MF Scenario's
  "change from pre-shock" rows (324/331/365/372) read a Data-sheet block
  (rows 479-601) that neither workbook carries.  `baseline_ratios` computes
  the intended pre-shock ratios from reported pre-shock figures instead, so
  the change rows are real numbers rather than 0.
* The "Sectoral Distribution of Loans" row (threshold 309) never had its ratio
  or its rating implemented on the sheet: it carries thresholds and FSI weights
  but no chain.  The platform reproduces the blank (no grade), not a guess.

The grade a ratio earns is the sheet's nested IF chain, evaluated in order:
`5 if v <= t1 else 4 if v <= t2 ... else 1` for "higher is better" ratios,
with `>=` and descending thresholds for the rest.  Whether a grade counts
towards a methodology is the sheet's `Q` helper: the flag column the regime
selects (N for BOT CAEL, O for Core FSI, P for Both), derived here from the
stored booleans.  Weights are stored as the sheet has them (percentages), and
the grouped rows divide the weighted sum by 100 exactly as the SUMPRODUCT
formulas do.
"""
import numpy as np
import pandas as pd

RATIO_ROW_OFFSET = 13
RATING_ROW_OFFSET = 31
PD_ROW_OFFSET = 72
PD_GROUP_OFFSET = 41

REGIME_LABELS = {0: 'BOT CAEL', 1: 'Core FSI', 2: 'Both'}

# The five grades, riskiest first - the sheet's own column order for them.
GRADES = [5, 4, 3, 2, 1]

# The grouped rows and the component ranges each weights together:
# (rating group row, first threshold row, last threshold row).
CAEL_CLASSES = [
    (325, 303, 306),      # Capital Adequacy
    (326, 308, 314),      # Asset Quality
    (327, 316, 321),      # Earnings
    (328, 323, 326),      # Liquidity
]


def ratio(numerator, denominator):
    """A percentage ratio, guarded as the sheet guards every one."""
    numerator = pd.Series(numerator)
    denominator = pd.Series(denominator)
    result = numerator / denominator.replace(0, np.nan) * 100
    return pd.Series(np.where(denominator == 0, 0.0, result), index=denominator.index)


def load_policy(reporting_date):
    """The round's ratings policy as a list of dicts, ordered by sheet row."""
    from sqlalchemy import text
    from database import engine
    with engine.connect() as conn:
        rows = conn.execute(text("""
            SELECT excel_row, code, group_name, label, higher_is_better,
                   t1, t2, t3, t4, w_cael_class, w_cael_overall,
                   w_fsi_class, w_fsi_overall,
                   applies_cael, applies_fsi, applies_both
            FROM ratings_policy WHERE reporting_date = :d
            ORDER BY excel_row
        """), {"d": reporting_date}).fetchall()
    return [{
        'excel_row': r[0], 'code': r[1], 'group_name': r[2], 'label': r[3],
        'higher_is_better': r[4],
        't1': None if r[5] is None else float(r[5]),
        't2': None if r[6] is None else float(r[6]),
        't3': None if r[7] is None else float(r[7]),
        't4': None if r[8] is None else float(r[8]),
        'w_cael_class': None if r[9] is None else float(r[9]),
        'w_cael_overall': None if r[10] is None else float(r[10]),
        'w_fsi_class': None if r[11] is None else float(r[11]),
        'w_fsi_overall': None if r[12] is None else float(r[12]),
        'applies_cael': bool(r[13]), 'applies_fsi': bool(r[14]),
        'applies_both': bool(r[15]),
    } for r in rows]


def regime_key(values):
    """The regime selector (0 BOT CAEL, 1 Core FSI, 2 Both); blank -> BOT CAEL."""
    try:
        key = int(values.get('ratings_regime'))
    except (TypeError, ValueError):
        return 0
    return key if key in REGIME_LABELS else 0


def regime_label(key):
    return REGIME_LABELS.get(key, 'BOT CAEL')


def pd_scale(values):
    """grade -> probability of default, from the ratings_pd_rating_* cells."""
    return {grade: (0.0 if values.get(f'ratings_pd_rating_{grade}') is None
                    else float(values[f'ratings_pd_rating_{grade}']))
            for grade in GRADES}


def regime_mask(policy, regime):
    """The sheet's `Q` column, derived: which ratios grade under this regime."""
    key = {0: 'applies_cael', 1: 'applies_fsi', 2: 'applies_both'}[regime]
    return {po['excel_row']: (1.0 if po[key] else 0.0) for po in policy}


def rate(series, po, mask):
    """One ratio's grades: the sheet's IF chain, times the regime mask.

    None when the sheet has no chain for this ratio at all (a defect the
    platform reproduces as a blank, not a guess - BOT_QUESTIONS B19).
    """
    if po['higher_is_better'] is None:
        return None
    v = pd.Series(series, dtype='float64')
    t = [po['t1'], po['t2'], po['t3'], po['t4']]
    if po['higher_is_better']:
        conditions = [v <= t[0], v <= t[1], v <= t[2], v <= t[3]]
    else:
        conditions = [v >= t[0], v >= t[1], v >= t[2], v >= t[3]]
    grades = np.select(conditions, [5.0, 4.0, 3.0, 2.0], default=1.0)
    out = pd.Series(grades, index=v.index)
    out[v.isna()] = 0.0        # the sheet shows "Error"; no data reads as 0
    return out * mask[po['excel_row']]


def pd_for(ratings, scale):
    """grade -> probability of default, as the sheet's nested IF does."""
    out = pd.Series(0.0, index=ratings.index)
    for grade in GRADES:
        out[ratings == grade] = scale[grade]
    return out


def weighted(components, weights, index):
    """SUMPRODUCT(components, weights)/100 over (series, weight) pairs."""
    total = pd.Series(0.0, index=index)
    for series, weight in zip(components, weights):
        if weight is None:
            continue
        total = total + pd.Series(series, dtype='float64').fillna(0.0) * float(weight)
    return total / 100


def rating_series(ratio_values, policy, regime):
    """{threshold row: grade series}; rows with no chain are omitted."""
    mask = regime_mask(policy, regime)
    out = {}
    for po in policy:
        row = po['excel_row']
        value = ratio_values.get(row)
        if value is None:
            continue
        grades = rate(value, po, mask)
        if grades is not None:
            out[row] = grades
    return out


def _pairs(series_by_row, policy, first, last, weight_key):
    series, weights = [], []
    for po in policy:
        row = po['excel_row']
        if first <= row <= last and row in series_by_row:
            series.append(series_by_row[row])
            weights.append(po[weight_key])
    return series, weights


def group_ratings(ratings, policy, regime, index):
    """The grouped rating rows (MF 323-330), gated as the sheet gates them."""
    zero = pd.Series(0.0, index=index)
    rows = sorted(ratings)
    components = [ratings[row] for row in rows]
    out = {
        323: (weighted(components,
                       [po['w_cael_overall'] for po in policy
                        if po['excel_row'] in ratings], index)
              if regime == 0 else zero.copy()),
        330: (weighted(components,
                       [po['w_fsi_overall'] for po in policy
                        if po['excel_row'] in ratings], index)
              if regime == 1 else zero.copy()),
    }
    for group_row, first, last in CAEL_CLASSES:
        series, weights = _pairs(ratings, policy, first, last, 'w_cael_class')
        out[group_row] = weighted(series, weights, index)
    return out


def group_pds(pds, policy, regime, index):
    """The grouped PD rows (MF 364-371), on the same components and weights."""
    zero = pd.Series(0.0, index=index)
    rows = sorted(pds)
    components = [pds[row] for row in rows]
    out = {
        364: (weighted(components,
                       [po['w_cael_overall'] for po in policy
                        if po['excel_row'] in pds], index)
              if regime == 0 else zero.copy()),
        371: (weighted(components,
                       [po['w_fsi_overall'] for po in policy
                        if po['excel_row'] in pds], index)
              if regime == 1 else zero.copy()),
    }
    for group_row, first, last in CAEL_CLASSES:
        series, weights = _pairs(pds, policy, first, last, 'w_cael_class')
        out[group_row + PD_GROUP_OFFSET] = weighted(series, weights, index)
    return out


# --------------------------------------------------------------------------
# The 22 ratios, per threshold row, from the scenario's own series
# --------------------------------------------------------------------------

def _exposure_total(wide, exposures):
    """The five largest exposures (Data rows 212-216).

    Empty rows read as zero, exactly as Excel reads an absent cell: the 2023
    round's block sits at 214-218 and one of those rows is all-null there, so
    the pivot drops it.
    """
    total = None
    for row in range(exposures[0], exposures[1] + 1):
        if row not in wide.columns:
            continue
        series = wide[row]
        total = series if total is None else total + series
    if total is None:
        return pd.Series(0.0, index=wide.index)
    return total


def ratios_after_shocks(rows, wide, fx_position, exposures, fx_loans):
    """{threshold row: ratio series} - MF Scenario rows 290-316, shocked."""
    return {
        303: rows[198],
        304: rows[198],                                   # 291 repeats 290 (B19)
        305: ratio(rows[164] - rows[168], rows[196]),
        306: ratio(rows[196], (rows[147] + rows[148]) / 2),
        308: ratio(rows[164], rows[161]),
        309: None,                                        # never implemented (B19)
        310: ratio(rows[164] - rows[168], rows[196]),     # 297 repeats 292 (B19)
        311: ratio(_exposure_total(wide, exposures), rows[196]),
        312: ratio(rows[168], rows[164]),
        313: ratio(wide[fx_loans], rows[161]),
        314: ratio(rows[197], rows[148]),
        316: rows[187],
        317: rows[188],
        318: ratio(rows[125], rows[118]),
        319: ratio(-(rows[132] - rows[134]), rows[118]),
        320: ratio(rows[125], rows[176]),
        321: ratio(-(rows[132] + rows[134]), (rows[147] + rows[148]) / 2),
        323: rows[231],
        324: rows[226],
        325: ratio(rows[184], rows[152]),
        326: ratio(rows[161], rows[184]),
        329: ratio(fx_position.abs(), rows[47]),
    }


def baseline_ratios(rows, wide, exposures, fx_loans, net_open_position):
    """The same ratios on the pre-shock state (see the module docstring).

    Every input is either a pre-shock row the sheet itself defines (step 1's
    row 94, step 2's current NII, the balance block's pre columns) or a
    reported Data figure; the autonomous-shock terms drop to their base rows,
    exactly as a "pre" reading would.
    """
    assets = wide[19]
    capital = wide[74]
    rwa = wide[86]
    return {
        303: rows[94],
        304: rows[94],
        305: ratio(wide[93] - wide[99], capital),
        306: ratio(capital, assets),
        308: ratio(wide[93], wide[89]),
        309: None,
        310: ratio(wide[93] - wide[99], capital),
        311: ratio(_exposure_total(wide, exposures), capital),
        312: ratio(wide[99], wide[93]),
        313: ratio(wide[fx_loans], wide[89]),
        314: ratio(rwa, assets),
        316: ratio(wide[58], assets),                     # ROA on reported NPAT
        317: pd.Series(np.where(wide[34] <= 0, 0.0, wide[58] / wide[34]),
                       index=wide.index),                 # ROE, as row 188 reads
        318: ratio(rows[121], rows[118]),
        319: ratio(-rows[132], rows[118]),
        320: ratio(rows[121], rows[175]),
        321: ratio(-rows[132], rows[147]),
        323: rows[230],
        324: rows[225],
        325: ratio(rows[183], wide[28]),
        326: ratio(rows[161], rows[183]),
        329: ratio(net_open_position.abs(), capital),
    }


def z_score(rows, wide, stdev):
    """MF row 318: (100 x capital / assets + ROA) / stdev(5-year ROA)."""
    numerator = ratio(rows[196], rows[148]) + rows[187]
    denominator = wide[stdev]
    return pd.Series(np.where(denominator == 0, 0.0, numerator / denominator),
                     index=denominator.index)


def _share_of_all(series):
    total = series['ALL'] if 'ALL' in series.index else series.sum()
    if not total:
        return pd.Series(0.0, index=series.index)
    return series / total * 100


# --------------------------------------------------------------------------
# Payload blocks (Part I tail).  model_scenario wraps these with _payload.
# --------------------------------------------------------------------------

def build_tail(rows, wide, values, policy, gdp, banks=None,
               exposures=(212, 216), fx_loans=353, stdev=370,
               fx_position=None, net_open_position=None):
    """The four tail blocks, in payload-ready form.

    `rows` is the scenario's own {sheet row: series}; the keyword defaults are
    the 2024 round's Data rows and are swapped by the harness's wiring map.
    """
    regime = regime_key(values)
    scale = pd_scale(values)
    index = rows[196].index

    # --- system metrics (274-285) ---
    npl_share_pre = _share_of_all(rows[163])
    npl_share_post = _share_of_all(rows[164])
    asset_share_pre = _share_of_all(rows[147])
    asset_share_post = _share_of_all(rows[148])
    injection = (rows[203] * 100 / gdp if gdp else pd.Series(0.0, index=index))
    stats_rows = [
        (276, '% of Banking System NPLs Pre Shock', '%', npl_share_pre),
        (277, '% of Banking System NPLs Post Shock', '%', npl_share_post),
        (278, 'Change', '%', npl_share_post - npl_share_pre),
        (280, '% of Banking System Assets Pre Shock', '%', asset_share_pre),
        (281, '% of Banking System Assets Post Shock', '%', asset_share_post),
        (282, 'Change', '%', asset_share_post - asset_share_pre),
        (284, 'Capital injection needed as a % of GDP', '%', injection),
        (285, 'Allocation of Required Capital Injection', '%',
         _share_of_all(injection)),
    ]

    # --- banking ratios (287-318) ---
    shock_ratios = ratios_after_shocks(rows, wide, fx_position, exposures,
                                       fx_loans)
    ratio_labels = {
        303: 'Reg Capital / RWA+OBS (CAR) *',
        304: 'Reg Core Capital / RWA+OBS *',
        305: '(NPLs-provisions)/ Reg Capital *',
        306: 'Reg Capital / Average On Bal Sheet Assets',
        308: 'NPLs (gross)/ Total Loans *',
        309: 'Sectoral Distrib of Loans / Total Loans *',
        310: '(NPLs-provisions)/ Reg Capital ',
        311: 'Large Exposures / Core Capital',
        312: 'Provisions/NPLs',
        313: 'FX loans/Total Loans',
        314: 'RWA/Total Assets',
        316: 'ROA (after-tax) *',
        317: 'ROE (after-tax) *',
        318: 'Interest Margin / Gross Income *',
        319: 'Non Interest Expense / Gross Income *',
        320: 'NII / Av Interest Earning Assets',
        321: 'Non Interest Exp / Av Assets',
        323: 'Liquid assets/total assets',
        324: 'Liquid assets/short-term liabilities*',
        325: 'Core Deposits to Total Funding',
        326: 'Gross Loans / Total Deposits',
        329: 'Net FX exposure / capital *',
    }
    blank = pd.Series(np.nan, index=index)
    ratios_rows = [
        (po['excel_row'] - RATIO_ROW_OFFSET, ratio_labels[po['excel_row']], '%',
         blank if shock_ratios.get(po['excel_row']) is None
         else shock_ratios[po['excel_row']])
        for po in policy]
    ratios_rows.append((318, 'Z-score (C/A+ROA/stdev(ROA))', '%',
                        z_score(rows, wide, stdev)))
    parts_ratios = {po['excel_row'] - RATIO_ROW_OFFSET: po['group_name']
                    for po in policy}
    parts_ratios[318] = 'Other'

    # --- bank ratings (320-360) ---
    ratings = rating_series(shock_ratios, policy, regime)
    groups = group_ratings(ratings, policy, regime, index)
    # The pre-shock baseline, for the sheet's "change from pre-shock" rows.
    # The sheet reads a Data-sheet block that neither workbook carries, so
    # the platform computes the intended baseline (BOT_QUESTIONS B17).
    base_ratios = baseline_ratios(rows, wide, exposures, fx_loans,
                                  net_open_position)
    base_ratings = rating_series(base_ratios, policy, regime)
    base_groups = group_ratings(base_ratings, policy, regime, index)
    ratings_rows = [
        (323, 'CAEL Overall ', 'rating', groups[323]),
        (324, 'Change from preshock Overall Rating', 'rating',
         groups[323] - base_groups[323]),
        (325, 'CAEL - Capital Adequacy', 'rating', groups[325]),
        (326, 'CAEL - Asset Quality', 'rating', groups[326]),
        (327, 'CAEL - Earnings', 'rating', groups[327]),
        (328, 'CAEL - Liquidity', 'rating', groups[328]),
        (330, 'Core FSIs Overall', 'rating', groups[330]),
        (331, 'Change from preshock Overall Rating', 'rating',
         groups[330] - base_groups[330]),
    ]
    parts_ratings = {row: 'Overall'
                     for row in (323, 324, 325, 326, 327, 328, 330, 331)}
    for po in policy:
        row = po['excel_row']
        if row in ratings:
            ratings_rows.append((row + RATING_ROW_OFFSET, po['label'], '',
                                 ratings[row]))
            parts_ratings[row + RATING_ROW_OFFSET] = po['group_name']

    # --- probabilities of default (362-401) ---
    pds = {row: pd_for(series, scale) for row, series in ratings.items()}
    pd_groups = group_pds(pds, policy, regime, index)
    base_pds = {row: pd_for(series, scale) for row, series in base_ratings.items()}
    base_pd_groups = group_pds(base_pds, policy, regime, index)
    pd_rows = [
        (364, 'CAEL Overall', '%', pd_groups[364]),
        (365, 'Change from pre-shock Overall Prob', '%',
         pd_groups[364] - base_pd_groups[364]),
        (366, 'CAEL - Capital Adequacy', '%', pd_groups[366]),
        (367, 'CAEL - Asset Quality', '%', pd_groups[367]),
        (368, 'CAEL - Earnings', '%', pd_groups[368]),
        (369, 'CAEL - Liquidity', '%', pd_groups[369]),
        (371, 'Core FSI - Overall', '%', pd_groups[371]),
        (372, 'Change from pre-shock Overall Prob', '%',
         pd_groups[371] - base_pd_groups[371]),
    ]
    parts_pds = {row: 'Overall'
                 for row in (364, 365, 366, 367, 368, 369, 371, 372)}
    for po in policy:
        row = po['excel_row']
        if row in pds:
            pd_rows.append((row + PD_ROW_OFFSET, po['label'], '%', pds[row]))
            parts_pds[row + PD_ROW_OFFSET] = po['group_name']

    # The Bank's own counts ("No. of banks ranked"), over the institution
    # columns only: the sheet's COUNTIF range includes GOV and its two "do not
    # use" columns and excludes the aggregates, which is documented (B19).
    counts = {}
    if banks is not None:
        bank_set = set(banks)
        for row, series in ratings.items():
            counts[row + RATING_ROW_OFFSET] = {
                grade: int((series[series.index.isin(bank_set)] == grade).sum())
                for grade in GRADES}
        for row, series in groups.items():
            counts[row] = {
                grade: int((series[series.index.isin(bank_set)] == grade).sum())
                for grade in GRADES}

    return {
        'ratios': shock_ratios,
        'ratings': ratings,
        'rating_groups': groups,
        'pds': pds,
        'pd_groups': pd_groups,
        'base_ratios': base_ratios,
        'base_ratings': base_ratings,
        'base_groups': base_groups,
        'base_pds': base_pds,
        'base_pd_groups': base_pd_groups,
        'counts': counts,
        'blocks': [
            {'key': 'stats', 'title': 'Summary metrics after all shocks',
             'rows': stats_rows, 'parts': {}},
            {'key': 'ratios', 'title': 'Banking ratios after all shocks',
             'rows': ratios_rows, 'parts': parts_ratios},
            {'key': 'ratings', 'title': 'Bank ratings after all shocks',
             'rows': ratings_rows, 'parts': parts_ratings},
            {'key': 'pds', 'title': 'Probabilities of default after all shocks',
             'rows': pd_rows, 'parts': parts_pds},
        ],
    }




# --------------------------------------------------------------------------
# Part J - the Ratios sheet.  A pure restatement of the tail, per bank, as
# baseline / shocked / difference.  The sheet lays three sections side by side
# over shared rows: the selected ratios in columns C..AY, their ratings in
# BD..CZ and their probabilities of default in DL..FH, each in three row bands
# - baseline (rows 6-44), shocked (48-86, reading MF Scenario directly) and
# difference (90-128).  The baseline half reads the deleted Data block and the
# sections' last columns read MF Scenario's "do not use" columns; both are
# documented (BOT_QUESTIONS B17/B20) and not reproduced - the platform emits
# the 49 mapped columns and computes the intended baseline.
# --------------------------------------------------------------------------

# The 49 column keys the sections cover: the four aggregates and the first 45
# institutions of the grid, in the sheet's own left-to-right order.
J_KEYS = ['ALL', 'DOMESTIC', 'FOREIGN', 'EAC',
          'NMB', 'CRDB', 'NBC', 'STANCHART', 'STANBIC', 'DTB', 'EXIM',
          'CITIBANK', 'BBT', 'PBZ', 'TOP 5', 'TOP 10', 'FROM 11 TO 30',
          'FROM 31 TO 52', 'TIBD', 'TADB', 'KCB', 'EQUITY', 'AZANIA', 'TPB',
          'I&M', 'BOA', 'TIBC', 'CBA', 'ABC', 'FNB', 'HABIB', 'AMANA', 'ECO',
          'MCB', 'BARODA', 'NIC', 'BOI', 'AKIBA', 'DCB', 'ICB', 'ACCESS',
          'UBA', 'CHINAD', 'UBL', 'CANARA', 'FINCA', 'MAENDELEO', 'LETSHEGO',
          'VISION']

# (Part J baseline row, MF Scenario ratio row) for the 22 components; the
# shocked rows sit 42 lower and the difference rows 84 lower.
J_COMPONENTS = [
    (18, 290), (19, 291), (20, 292), (21, 293),
    (23, 295), (24, 296), (25, 297), (26, 298), (27, 299), (28, 300), (29, 301),
    (31, 303), (32, 304), (33, 305), (34, 306), (35, 307), (36, 308),
    (38, 310), (39, 311), (40, 312), (41, 313), (44, 316),
]
J_SHOCKED = 42
J_DIFF = 84

# (Part J baseline row, MF Scenario row) for the grouped rating/PD rows.
J_GROUPS = [(7, 323), (9, 325), (10, 326), (11, 327), (12, 328), (14, 330)]
J_GROUPS_PD = [(7, 364), (9, 366), (10, 367), (11, 368), (12, 369), (14, 371)]

J_GROUP_LABELS = {
    323: 'CAEL Overall', 325: 'CAEL - Capital Adequacy',
    326: 'CAEL - Asset Quality', 327: 'CAEL - Earnings',
    328: 'CAEL - Liquidity', 330: 'Core FSIs Overall',
}
J_PD_GROUP_LABELS = {
    364: 'CAEL Overall', 366: 'CAEL - Capital Adequacy',
    367: 'CAEL - Asset Quality', 368: 'CAEL - Earnings',
    369: 'CAEL - Liquidity', 371: 'Core FSI - Overall',
}

# The MF Scenario sheet's own labels for the ratio rows (Part J's own column B
# carries no labels), and the class each belongs to.
MF_RATIO_LABELS = {
    290: 'Reg Capital / RWA+OBS (CAR) *',
    291: 'Reg Core Capital / RWA+OBS *',
    292: '(NPLs-provisions)/ Reg Capital *',
    293: 'Reg Capital / Average On Bal Sheet Assets',
    295: 'NPLs (gross)/ Total Loans *',
    296: 'Sectoral Distrib of Loans / Total Loans *',
    297: '(NPLs-provisions)/ Reg Capital ',
    298: 'Large Exposures / Core Capital',
    299: 'Provisions/NPLs',
    300: 'FX loans/Total Loans',
    301: 'RWA/Total Assets',
    303: 'ROA (after-tax) *',
    304: 'ROE (after-tax) *',
    305: 'Interest Margin / Gross Income *',
    306: 'Non Interest Expense / Gross Income *',
    307: 'NII / Av Interest Earning Assets',
    308: 'Non Interest Exp / Av Assets',
    310: 'Liquid assets/total assets',
    311: 'Liquid assets/short-term liabilities*',
    312: 'Core Deposits to Total Funding',
    313: 'Gross Loans / Total Deposits',
    316: 'Net FX exposure / capital *',
}
J_GROUP_OF = {290: 'Capital Adequacy', 291: 'Capital Adequacy',
              292: 'Capital Adequacy', 293: 'Capital Adequacy',
              295: 'Asset Quality', 296: 'Asset Quality', 297: 'Asset Quality',
              298: 'Asset Quality', 299: 'Asset Quality', 300: 'Asset Quality',
              301: 'Asset Quality',
              303: 'Profitability', 304: 'Profitability', 305: 'Profitability',
              306: 'Profitability', 307: 'Profitability', 308: 'Profitability',
              310: 'Liquidity', 311: 'Liquidity', 312: 'Liquidity',
              313: 'Liquidity', 316: 'Sensitivity to Market Risk'}


def _letters(first, count):
    """The `count` column letters starting at `first` (e.g. 'BD')."""
    n = 0
    for ch in first:
        n = n * 26 + (ord(ch) - 64)
    out = []
    for i in range(count):
        m, rem = divmod(n - 1 + i, 26)
        out.append(chr(65 + rem) if m == 0 else chr(64 + m) + chr(65 + rem))
    return out


def _guarded_difference(shock, base, index):
    """The sheet's IF(AND(base<>0, shock=0), 0, shock - base)."""
    shock = pd.Series(shock, dtype='float64')
    base = pd.Series(base, dtype='float64').fillna(0.0)
    return pd.Series(np.where((base != 0) & (shock == 0), 0.0, shock - base),
                     index=index)


def build_part_j(tail, index):
    """The Ratios sheet's three sections, in payload-ready form.

    `tail` is build_tail's result, which carries the shocked and baseline
    ratios / ratings / PDs; this only re-maps them onto the sheet's rows and
    columns and forms the difference band.
    """
    blank = pd.Series(np.nan, index=index)

    def make_section(first, unit, offset, values, bases, group_pairs,
                     groups, base_groups, group_labels):
        columns = dict(zip(J_KEYS, _letters(first, len(J_KEYS))))
        rows, parts = [], {}
        for j_row, mf_row in group_pairs:
            label = group_labels[mf_row]
            base, shock = base_groups[mf_row], groups[mf_row]
            rows.append((j_row, label, unit, base))
            rows.append((j_row + J_SHOCKED, label, unit, shock))
            rows.append((j_row + J_DIFF, label, unit,
                         _guarded_difference(shock, base, index)))
            parts.update({j_row: 'Overall', j_row + J_SHOCKED: 'Overall',
                          j_row + J_DIFF: 'Overall'})
        for j_row, mf_row in J_COMPONENTS:
            label = MF_RATIO_LABELS[mf_row]
            base = bases.get(mf_row + offset)
            shock = values.get(mf_row + offset)
            base_series = blank if base is None else base
            shock_series = blank if shock is None else shock
            if base is None and shock is None:
                diff = blank
            else:
                diff = _guarded_difference(
                    pd.Series(0.0, index=index) if shock is None else shock,
                    base_series, index)
            rows.append((j_row, label, unit, base_series))
            rows.append((j_row + J_SHOCKED, label, unit, shock_series))
            rows.append((j_row + J_DIFF, label, unit, diff))
            part = J_GROUP_OF[mf_row]
            parts.update({j_row: part, j_row + J_SHOCKED: part,
                          j_row + J_DIFF: part})
        return {'rows': rows, 'parts': parts, 'column_letters': columns}

    return [
        {'key': 'part_j_ratios',
         'title': 'Ratios vs baseline (selected ratios)',
         **make_section('C', '%', RATIO_ROW_OFFSET,
                        tail['ratios'], tail['base_ratios'], J_GROUPS,
                        tail['rating_groups'], tail['base_groups'],
                        J_GROUP_LABELS)},
        {'key': 'part_j_ratings',
         'title': 'Ratings vs baseline',
         **make_section('BD', '', RATIO_ROW_OFFSET,
                        tail['ratings'], tail['base_ratings'], J_GROUPS,
                        tail['rating_groups'], tail['base_groups'],
                        J_GROUP_LABELS)},
        {'key': 'part_j_pds',
         'title': 'Probabilities of default vs baseline',
         **make_section('DL', '%', RATIO_ROW_OFFSET,
                        tail['pds'], tail['base_pds'], J_GROUPS_PD,
                        tail['pd_groups'], tail['base_pd_groups'],
                        J_PD_GROUP_LABELS)},
    ]
