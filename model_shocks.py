"""The model's Credit Risk sheet (PART C) shock calculations, by institution.

This reproduces the model's own post-shock chains - CAR post-shock at Credit
Risk rows 132, 148, 289 and 308 - driven by the assumptions block at rows 7-52.
Inputs come from the model's Data sheet (loaded into data_sheet_official) rather
than from the Credit Risk sheet's own cached figures.

This is a *second* engine, separate from the per-institution one in app.py:
    app.py         rows = institutions, from the 2019 supervisory returns
    this module    rows = line items, columns = the 64 reporting entities of
                   the Data sheet (aggregates, peer groups and banks)

Formulas below are transcribed from the Credit Risk sheet; the sheet row each
one comes from is given in the comments and carried through to the API.
"""
import numpy as np
import pandas as pd

# --- Data sheet source rows ---------------------------------------------
D_TOTAL_CAPITAL = 74
D_RWA = 86
D_GROSS_LOANS = 89
D_PERFORMING = 90
D_PASS = 91
D_SPECIAL_MENTION = 92
D_NPL = 93
D_SUBSTANDARD = 94
D_DOUBTFUL = 95
D_LOSS = 96
D_PROV_TOTAL = 99
D_PROV_PASS = 101
D_PROV_SM = 102
D_PROV_SUB = 104
D_PROV_DOUBTFUL = 105
D_PROV_LOSS = 106
D_TIER1 = 75
D_CASH_BACKED = 133
D_GOVT_GUARANTEED = 134
D_INTL_GUARANTEE = 135
D_EXPOSURES = [212, 213, 214, 215, 216]        # largest exposures #1..#5
D_SECURITY_COVER = [219, 220, 221, 222, 223]   # security cover #1..#5

# The Data sheet's rows 211-230 are empty for every institution, so Shock 4 has nothing
# to act on. BoT agreed to assume inputs rather than leave the shock dead. The
# five largest exposures are taken at these shares of Tier 1 (core) capital -
# the largest sitting at a single-obligor-limit style ceiling - and security
# cover is assumed equal to the exposure, so the credit-support-realised
# assumption does the work. Real figures override this the moment they arrive.
SYNTHETIC_EXPOSURE_LADDER = (0.25, 0.20, 0.15, 0.10, 0.05)


def apply_capital_basis(wide, assumptions):
    """Feed the engine's capital row from the basis Assumptions S!C9 selects.

    The sheet's formulas always read Tier 1 (row 75) whatever C9 says, so the
    workbook contradicts its own switch (BOT_QUESTIONS A1). The platform makes
    the switch real: `capital_basis_tier1_and_2` = 0 means Tier 1, and the
    engine's capital row (D_TOTAL_CAPITAL) is filled from D_TIER1 before the
    shocks run. Anything else - including a round seeded before this switch
    existed - keeps Tier 1 & 2, the platform's default.
    """
    basis = assumptions.get('capital_basis_tier1_and_2')
    if basis is None or float(basis) != 0:
        return wide
    if D_TIER1 in wide.columns:
        wide = wide.copy()
        wide[D_TOTAL_CAPITAL] = wide[D_TIER1]
    return wide

# Sector assumption -> (sectoral lending row, NPLs-by-sector row).
# Order follows the Credit Risk sheet rows 28-38.
SECTORS = [
    ('shock3_agriculture', 147, 163),
    ('shock3_mining', 148, 164),
    ('shock3_manufacturing', 149, 165),
    ('shock3_construction', 150, 166),
    ('shock3_trade', 151, 167),
    ('shock3_tourism', 152, 168),
    ('shock3_nbfi', 153, 169),
    ('shock3_transport_communication', 154, 170),
    ('shock3_personal', 155, 171),
    ('shock3_electricity_gas', 156, 172),
    ('shock3_other', 157, 173),
]

TZS = 'TZS Billions'
PCT = '%'


def pct(assumptions, name):
    """A percentage assumption, where a blank cell counts as zero.

    The assumptions sheet leaves six of these blank rather than writing 0, and the
    two are stored differently. Excel evaluates an empty cell as zero inside a
    formula, so the arithmetic matches; only the display differs.
    """
    value = assumptions.get(name)
    if value is None or (isinstance(value, float) and pd.isna(value)):
        return 0.0
    return float(value)


def car(capital, rwa):
    """The Credit Risk sheet guards every CAR with IF(rwa=0, 0, capital/rwa*100)."""
    return np.where(pd.isna(rwa), np.nan,
                    np.where(rwa == 0, 0.0, capital / rwa.replace(0, np.nan) * 100))


def ratio(numerator, denominator):
    """A percentage ratio, guarded the way the sheet guards every one.

    The Credit Risk sheet writes these as IF(denominator=0, 0, ...), so a bank that
    reported no loans shows 0%, not a blank - the sheet's own answer, not a
    missing one. Returning NaN there was the only place a per-institution cell
    disagreed with the workbook. A genuinely absent denominator still comes
    back as NaN, which the caller renders as a dash.
    """
    result = numerator / denominator.replace(0, np.nan) * 100
    return pd.Series(np.where(denominator == 0, 0.0, result), index=denominator.index)


def minimum_capital_rows(capital_post, rwa_post, min_car, rows, first_row):
    """Sheet rows 135-138 / 151-154 / 292-295 / 311-314, identical in each block."""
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


def shock1(w, a, min_car):
    """Sheet rows 111-138. Provisions held minus the regulatory minimum."""
    haircut = 1 - pct(a, 'shock1_collateral_haircut') / 100
    cash_backed = w[D_CASH_BACKED] * haircut            # row 113
    govt_guaranteed = w[D_GOVT_GUARANTEED] * haircut    # row 114

    # Rows 119-124: provisions held on each grade, less the minimum required.
    # A positive total means the bank is over-provisioned.
    excess_pass = w[D_PROV_PASS] - w[D_PASS] * pct(a, 'shock1_pass_provisioning') / 100
    excess_sm = w[D_PROV_SM] - w[D_SPECIAL_MENTION] * pct(a, 'shock1_special_mention_provisioning') / 100
    excess_sub = w[D_PROV_SUB] - w[D_SUBSTANDARD] * pct(a, 'shock1_substandard_provisioning') / 100
    excess_doubtful = w[D_PROV_DOUBTFUL] - w[D_DOUBTFUL] * pct(a, 'shock1_doubtful_provisioning') / 100
    # Row 124 is the only place collateral bites: loss loans are reduced by the
    # (haircut) cash and government-guaranteed cover before the rate is applied.
    excess_loss = w[D_PROV_LOSS] - ((w[D_LOSS] - (cash_backed + govt_guaranteed))
                                    * pct(a, 'shock1_loss_provisioning') / 100)

    on_performing = excess_pass + excess_sm                       # row 118
    on_npl = excess_sub + excess_doubtful + excess_loss           # row 121
    recomputed = on_performing + on_npl                           # row 117
    # Row 127: only a negative total (under-provisioning) costs capital.
    new_provisions = (-recomputed).clip(lower=0)

    impact = pct(a, 'shock1_impact_on_rwa_capital') / 100
    capital_post = w[D_TOTAL_CAPITAL] - new_provisions            # row 130
    rwa_post = (w[D_RWA] - new_provisions) * impact               # row 131
    car_post = pd.Series(car(capital_post, rwa_post), index=w.index)   # row 132

    rows = [
        (117, 'Recomputed Provisioning in relation to Min Requirements', TZS, recomputed),
        (118, 'On Performing Loans', TZS, on_performing),
        (121, 'On Non performing loans (NPLs), gross', TZS, on_npl),
        (127, 'New provisions required to meet minimum', TZS, new_provisions),
        (130, 'Capital post Minimum Prov calc (Shock 1)', TZS, capital_post),
        (131, 'RWA post Prov top up (Shock 1)', TZS, rwa_post),
        (132, 'CAR post-shock', PCT, car_post),
        (133, 'Change in CAR', PCT, car_post - pd.Series(car(w[D_TOTAL_CAPITAL], w[D_RWA]), index=w.index)),
    ]
    minimum_capital_rows(capital_post, rwa_post, min_car, rows, 135)
    return rows


def shock2(w, a, min_car):
    """Sheet rows 142-159. A flat percentage increase in NPLs."""
    basis = w[D_PERFORMING] if round(a['shock2_basis']) == 1 else w[D_NPL]
    new_npl = basis * pct(a, 'shock2_npl_increase') / 100                     # row 142
    additional = new_npl * pct(a, 'shock2_provisioning_rate') / 100           # row 143

    impact = pct(a, 'shock2_impact_on_rwa_capital') / 100
    capital_post = w[D_TOTAL_CAPITAL] - additional                       # row 146
    rwa_post = (w[D_RWA] - additional) * impact                          # row 147
    car_post = pd.Series(car(capital_post, rwa_post), index=w.index)     # row 148

    post_npl = w[D_NPL] + new_npl                                        # row 157
    rows = [
        (142, 'Assumed increase in NPLs (Tz)', TZS, new_npl),
        (143, 'Additional provisions (Tz)', TZS, additional),
        (146, 'Capital post-shock 2', TZS, capital_post),
        (147, 'RWA post-shock 2', TZS, rwa_post),
        (148, 'CAR post shock 2', PCT, car_post),
        (149, 'CAR change due to increase in NPLs', PCT,
         car_post - pd.Series(car(w[D_TOTAL_CAPITAL], w[D_RWA]), index=w.index)),
    ]
    minimum_capital_rows(capital_post, rwa_post, min_car, rows, 151)
    rows += [
        (157, 'Post-shock NPLs', TZS, post_npl),
        (158, 'Post-shock NPL/total loans %', PCT, ratio(post_npl, w[D_GROSS_LOANS])),
        (159, 'Post-shock provisions/NPLs %', PCT,
         ratio(w[D_PROV_TOTAL] + additional, post_npl)),
    ]
    return rows


def shock3(w, a, min_car):
    """Sheet rows 283-295. Sector rates applied to performing loans by sector."""
    # Row 178-188: performing loans per sector = sector lending - sector NPLs.
    new_npl = None
    for key, loan_row, npl_row in SECTORS:
        performing = w[loan_row] - w[npl_row]
        contribution = performing * pct(a, key) / 100
        new_npl = contribution if new_npl is None else new_npl + contribution

    additional = new_npl * pct(a, 'shock3_provisioning_rate') / 100           # row 284
    impact = pct(a, 'shock3_impact_on_rwa_capital') / 100
    capital_post = w[D_TOTAL_CAPITAL] - additional                       # row 287
    rwa_post = (w[D_RWA] - additional) * impact                          # row 288
    car_post = pd.Series(car(capital_post, rwa_post), index=w.index)     # row 289

    rows = [
        (283, 'New NPLs (from the affected sectors)', TZS, new_npl),
        (284, 'Additional provisions', TZS, additional),
        (287, 'Capital post-shock 3', TZS, capital_post),
        (288, 'RWA post-shock 3', TZS, rwa_post),
        (289, 'CAR post shock 3', PCT, car_post),
        (290, 'CAR change', PCT,
         car_post - pd.Series(car(w[D_TOTAL_CAPITAL], w[D_RWA]), index=w.index)),
    ]
    minimum_capital_rows(capital_post, rwa_post, min_car, rows, 292)
    return rows


def shock4(w, a, min_car):
    """Sheet rows 299-314. The N largest exposures default."""
    n = int(round(a['shock4_num_exposures']))
    additional_npl = sum(w[r] for r in D_EXPOSURES[:n])                  # row 299
    security_cover = sum(w[r] for r in D_SECURITY_COVER[:n])             # row 300
    discounted = security_cover * pct(a, 'shock4_credit_support_recovery') / 100   # row 301
    adjusted = (additional_npl - discounted).clip(lower=0)               # row 302
    additional = adjusted * pct(a, 'shock4_provisioning_rate') / 100          # row 303

    impact = pct(a, 'shock4_impact_on_rwa_capital') / 100
    capital_post = w[D_TOTAL_CAPITAL] - additional                       # row 306
    rwa_post = (w[D_RWA] - additional) * impact                          # row 307
    car_post = pd.Series(car(capital_post, rwa_post), index=w.index)     # row 308

    rows = [
        (299, 'Additional NPLs (defaulted large exposures)', TZS, additional_npl),
        (300, 'Security Cover', TZS, security_cover),
        (301, 'Discounted Security Cover', TZS, discounted),
        (302, 'Adjusted additional NPLs', TZS, adjusted),
        (303, 'Additional provisions required on net exposure', TZS, additional),
        (306, 'Capital post-shock 4', TZS, capital_post),
        (307, 'RWA post-shock 4', TZS, rwa_post),
        (308, 'CAR post shock 4', PCT, car_post),
        (309, 'CAR change', PCT,
         car_post - pd.Series(car(w[D_TOTAL_CAPITAL], w[D_RWA]), index=w.index)),
    ]
    minimum_capital_rows(capital_post, rwa_post, min_car, rows, 311)
    return rows


def carryover(w, a, min_car):
    """Sheet rows 317-320. What the selected credit shock hands the Scenario sheet.

    The selection mirrors the sheet's own: the large-exposure shock is added to
    shock 2 or 3 when the Bank has switched that on, and shock 4 stands alone.

    The frame goes through `prepare` exactly as the Credit Risk tab's does, so
    the Scenario and Income sheets carry the same shock the tab shows. Without
    it the exposure ladder never reaches here and the large-exposure add-on
    silently reports as zero (the Credit Risk tab would show it live).
    """
    w = prepare(w, a)[0]
    rows = {n: {r[0]: r[3] for r in FUNCTIONS[n](w, a, min_car)} for n in (2, 3, 4)}
    npls = {2: rows[2][142], 3: rows[3][283], 4: rows[4][302]}
    provisions = {2: rows[2][143], 3: rows[3][284], 4: rows[4][303]}
    impact = {n: pct(a, f'shock{n}_impact_on_rwa_capital') / 100 for n in (2, 3, 4)}

    choice = int(pct(a, 'cr_scenario_shock')) or 2
    if choice not in (2, 3, 4):
        choice = 2
    add_large = pct(a, 'cr_add_large_exposure') != 0

    new_npls = npls[choice]
    new_prov = provisions[choice]
    rwa_change = provisions[choice] * impact[choice]
    if add_large and choice in (2, 3):
        new_npls = new_npls + npls[4]
        new_prov = new_prov + provisions[4]
        rwa_change = rwa_change + provisions[4] * impact[4]

    capital_pre = w[D_TOTAL_CAPITAL]
    rwa_pre = w[D_RWA]
    car_pre = pd.Series(car(capital_pre, rwa_pre), index=w.index)
    car_change = ratio(capital_pre - new_prov - rwa_pre + rwa_change, rwa_pre - rwa_change) \
        - car_pre

    return [
        (317, 'Credit 2, 3 or 4 - New NPLs', TZS, new_npls),
        (318, 'Credit 2, 3 or 4 - New Provisioning', TZS, new_prov),
        (319, 'Credit 2, 3 or 4 - Change in RWA', TZS, rwa_change),
        (320, 'Credit 2, 3 or 4 - Change in CAR', PCT, car_change),
    ]


FUNCTIONS = {1: shock1, 2: shock2, 3: shock3, 4: shock4}

TITLES = {
    1: 'Shock 1. Underprovisioning',
    2: 'Shock 2. Proportional increase in NPLs',
    3: 'Shock 3. Sectoral shocks to NPLs',
    4: 'Shock 4. Large exposures',
}

CAR_ROW = {1: 132, 2: 148, 3: 289, 4: 308}

ASSUMPTIONS_USED = {
    1: ['shock1_pass_provisioning', 'shock1_special_mention_provisioning',
        'shock1_substandard_provisioning', 'shock1_doubtful_provisioning',
        'shock1_loss_provisioning', 'shock1_collateral_haircut',
        'shock1_impact_on_rwa_capital'],
    2: ['shock2_npl_increase', 'shock2_basis', 'shock2_provisioning_rate',
        'shock2_impact_on_rwa_capital'],
    3: [key for key, _, _ in SECTORS] + ['shock3_provisioning_rate',
                                         'shock3_impact_on_rwa_capital'],
    4: ['shock4_num_exposures', 'shock4_credit_support_recovery',
        'shock4_provisioning_rate', 'shock4_impact_on_rwa_capital',
        'shock4_synthetic_exposures'],
}

SYNTHETIC_EXPOSURE_NOTE = (
    "The Data sheet's largest-exposure rows (211-230) are empty for every "
    "institution, so on BoT's instruction the five largest exposures are "
    "assumed at 25%, 20%, 15%, 10% and 5% of Tier 1 (core) capital, with "
    "security cover equal to the exposure. Reported figures replace these "
    "automatically the moment rows 211-230 carry them.")

SHOCK4_NO_DATA_NOTE = (
    "The model reports no largest-exposure figures (the Data sheet's rows "
    "211-230 are empty), so Shock 4 is shown as having no data, as the sheet "
    "does, rather than assumed. Turn the assumption back on to compute it "
    "from the agreed 25/20/15/10/5% of Tier 1, or supply the reported "
    "figures - they are used automatically.")


def prepare(wide, assumptions):
    """The frame every credit shock computed here is entitled to assume.

    Turns the raw Data sheet into what the shocks read.  Returns
    `(wide, no_data, synthetic_columns, assume_missing)`: the prepared frame,
    the institutions whose figures would be artefacts of substituting blanks
    (the caller blanks them back out), the columns whose largest exposures
    were assumed, and whether the ladder was in force.

    Every route that runs a credit shock must go through this - `build` for
    the Credit Risk tab, `carryover` for the Scenario and Income sheets - or
    the two disagree about what a shock means: the exposure ladder below is
    the platform's documented Shock 4 substitution (C2), and skipping it
    silently reports the shock as zero.

    Blank source cells are read as zero, which is what Excel does inside a
    formula and therefore what the model's Credit Risk sheet does.
    Propagating nulls instead would make every line downstream of a blank
    input incomparable with the model.
    """
    wide = apply_capital_basis(wide, assumptions)

    # A row can be missing outright: the pivot in app.py drops a row_number
    # whose every value is null, which is what rows 212-223 would become if a
    # refresh blanked the handful of columns still holding zeros. This has to
    # come before the no-data test, which indexes the same rows.
    for row in D_EXPOSURES + D_SECURITY_COVER + [D_TIER1, D_TOTAL_CAPITAL, D_RWA]:
        if row not in wide.columns:
            wide[row] = 0.0

    no_data = sorted(wide.index[wide[D_TOTAL_CAPITAL].isna()
                                | wide[D_RWA].isna()].tolist())

    wide = wide.fillna(0)

    # Decided per column, so a refresh that brings real figures for some
    # institutions leaves those alone. Exposures and cover are tested together:
    # if one is reported and the other is not, the column is left untouched
    # rather than half-fabricated. All five slots are tested regardless of
    # shock4_num_exposures, so changing that assumption cannot change which
    # columns get synthesised.
    reported = wide[D_EXPOSURES + D_SECURITY_COVER].abs().sum(axis=1) > 0
    synthetic = ~reported
    synthetic_columns = sorted(wide.index[synthetic].tolist())

    # Assume the missing exposures (the agreed ladder) or report Shock 4 as
    # having no data, as the sheet does. A round seeded before this switch
    # existed keeps the assumption that was already agreed.
    setting = assumptions.get('shock4_synthetic_exposures')
    assume_missing = setting is None or float(setting) != 0

    if synthetic_columns and assume_missing:
        tier1 = wide[D_TIER1]
        for i, share in enumerate(SYNTHETIC_EXPOSURE_LADDER):
            wide[D_EXPOSURES[i]] = np.where(
                synthetic, tier1 * share, wide[D_EXPOSURES[i]])
            # Cover is derived from the exposure just written, so the
            # "cover = 100% of the exposure" invariant holds by construction.
            wide[D_SECURITY_COVER[i]] = np.where(
                synthetic, wide[D_EXPOSURES[i]], wide[D_SECURITY_COVER[i]])

    # With the assumption off, nothing is fabricated: Shock 4 computes from
    # the inputs the model actually reports - empty rows and all - exactly as
    # the sheet does.
    return wide, no_data, synthetic_columns, assume_missing


def build(wide, assumptions, min_car, shocks):
    """Run the requested shocks and return API-shaped payloads.

    See `prepare` for what the shock inputs are made of.  Institutions that
    reported no capital and no RWA have every figure blanked at the end, so
    the UI shows a dash rather than an artefact.
    """
    wide, no_data, synthetic_columns, assume_missing = prepare(wide, assumptions)

    def emit(series):
        """Values for one line, with the no-data institutions left blank."""
        return {k: (None if k in no_data or pd.isna(v) else float(v))
                for k, v in series.items()}

    out = []
    for number in shocks:
        rows = FUNCTIONS[number](wide, assumptions, min_car)
        baseline_car = pd.Series(car(wide[D_TOTAL_CAPITAL], wide[D_RWA]), index=wide.index)

        line_items = [{
            "row_number": 59,
            "label": "Capital adequacy ratio (CAR) % - baseline",
            "unit": PCT,
            "is_car": False,
            "values": emit(baseline_car),
        }]
        for row_number, label, unit, series in rows:
            line_items.append({
                "row_number": int(row_number),
                "label": label,
                "unit": unit,
                "is_car": row_number == CAR_ROW[number],
                "values": emit(pd.Series(series, index=wide.index)),
            })

        payload = {
            "shock": number,
            "title": TITLES[number],
            "car_row": CAR_ROW[number],
            "no_capital_data": no_data,
            "assumptions_used": {k: assumptions[k] for k in ASSUMPTIONS_USED[number]
                                 if k in assumptions},
            "rows": line_items,
        }
        if number == 4 and synthetic_columns:
            # "note", not "warning": neither an agreed methodology nor a data
            # gap is a fault, and the UI styles the two differently.
            if assume_missing:
                payload["note"] = SYNTHETIC_EXPOSURE_NOTE
                payload["synthetic_exposure_columns"] = synthetic_columns
            else:
                payload["note"] = SHOCK4_NO_DATA_NOTE
        out.append(payload)
    return out
