import math
import os

import numpy as np
import pandas as pd
from flask import Flask, jsonify, request
from flask_cors import CORS
from sqlalchemy import text
from werkzeug.exceptions import HTTPException

import model_contagion
import model_fx
import model_income
import model_ir
import model_liquidity
import model_ratios
import model_reports
import model_scenario
import model_shocks
import rounds
from database import engine

app = Flask(__name__)

# Locked to the dev server origins by default. Set CORS_ORIGINS (comma
# separated) to open this up deliberately rather than by accident.
CORS(app, origins=[o.strip() for o in os.environ.get(
    "CORS_ORIGINS", "http://localhost:5173,http://127.0.0.1:5173").split(",") if o.strip()])


class ApiError(Exception):
    """A client-side problem: reported as JSON with a 4xx, not a traceback."""

    def __init__(self, message, status=400, **extra):
        super().__init__(message)
        self.message = message
        self.status = status
        self.extra = extra


@app.errorhandler(ApiError)
def handle_api_error(err):
    return jsonify({"error": err.message, **err.extra}), err.status


@app.errorhandler(HTTPException)
def handle_http_error(err):
    return jsonify({"error": err.description}), err.code


@app.errorhandler(Exception)
def handle_unexpected_error(err):
    # Never leak a stack trace (or the Werkzeug console) to the client.
    app.logger.exception("Unhandled error on %s", request.path)
    return jsonify({"error": "Internal server error"}), 500


def clean_nans(records):
    for record in records:
        for key, value in record.items():
            if isinstance(value, float) and math.isnan(value):
                record[key] = None
    return records


def numeric(df, columns):
    for col in columns:
        df[col] = pd.to_numeric(df[col], errors='coerce')
    return df


def active_round():
    """The round a request is about: ?round=YYYY-MM-DD, else the default.

    Validated against reporting_rounds, so a typo is a 400 rather than an
    empty answer, and a round that was never loaded cannot be requested.
    """
    try:
        wanted = rounds.parse_round(request.args.get('round'))
    except ValueError as err:
        raise ApiError(str(err), available_rounds=round_dates())
    meta = rounds.round_meta(wanted)
    if meta is None:
        raise ApiError(f"Round {wanted} is not loaded",
                       available_rounds=round_dates())
    return meta


def round_dates():
    return [str(r['reporting_date']) for r in rounds.available_rounds()]


def load_wide(round_date):
    """One round's Data sheet as a row_number x column_key grid, as reported.

    The pivot feeds every model engine, so it must be scoped to a single round:
    unscoped, aggfunc='first' would silently merge rounds.
    """
    df = pd.read_sql(
        text("SELECT row_number, column_key, column_group, value, reporting_date "
             "FROM data_sheet_official WHERE reporting_date = :d"),
        engine, params={"d": round_date})
    numeric(df, ['value'])
    wide = df.pivot_table(index='column_key', columns='row_number',
                          values='value', aggfunc='first')
    return wide, df


# --------------------------------------------------------------------------
# Assumptions
# --------------------------------------------------------------------------

def load_assumptions(round_date):
    """One round's assumptions, with their bounds, ordered for display."""
    df = pd.read_sql(
        text("SELECT * FROM credit_risk_assumptions "
             "WHERE reporting_date = :d ORDER BY display_order;"),
        engine, params={"d": round_date})
    numeric(df, ['assumption_value', 'min_value', 'max_value'])
    return df


def assumption_values(df):
    """Name -> value, with a blank (NULL) assumption coming back as None.

    Deliberately not NaN: NaN is not valid JSON and would break the browser's
    JSON.parse when echoed back in "assumptions_used".
    """
    return {name: (None if pd.isna(value) else float(value))
            for name, value in zip(df['assumption_name'], df['assumption_value'])}


def resolve_assumptions(df):
    """Stored assumptions, with any ?name=value query overrides applied.

    Overrides let the UI preview a scenario without saving it. Unknown names
    and out-of-range values are rejected rather than silently ignored.
    """
    values = assumption_values(df)
    bounds = {r.assumption_name: (float(r.min_value), float(r.max_value))
              for r in df.itertuples(index=False)}

    reserved = {'shocks', 'date', 'columns', 'part', 'round', 'groups'}
    problems = []
    for key, raw in request.args.items():
        if key in reserved:
            continue
        if key not in bounds:
            problems.append(f"unknown assumption '{key}'")
            continue
        if raw.strip() == '':
            values[key] = None      # ?shock3_mining= previews a blank cell
            continue
        try:
            value = float(raw)
        except (TypeError, ValueError):
            problems.append(f"'{key}' must be a number (got {raw!r})")
            continue
        low, high = bounds[key]
        if not (low <= value <= high):
            problems.append(f"'{key}' must be between {low} and {high} (got {value})")
            continue
        values[key] = value

    if problems:
        raise ApiError("Invalid assumptions", problems=problems)
    return values


def require(values, name):
    """A structural assumption that must have a value (a basis, a count, a limit)."""
    if name not in values:
        raise ApiError(f"Assumption '{name}' is missing from credit_risk_assumptions. "
                       f"Re-run seed_assumptions.py.", status=500)
    value = values[name]
    if value is None or (isinstance(value, float) and math.isnan(value)):
        raise ApiError(f"Assumption '{name}' cannot be left blank.", status=400)
    return float(value)


def rate(values, name):
    """A percentage assumption, where blank means the same as zero.

    The sheet distinguishes a blank cell from a 0 - six of the credit risk
    assumptions are blank - but Excel evaluates an empty cell as zero inside a
    formula, so the arithmetic here does the same. The difference is preserved
    in the stored value and shown in the UI, not in the result.
    """
    value = values.get(name)
    if value is None or (isinstance(value, float) and math.isnan(value)):
        return 0.0
    return float(value)


@app.route('/api/assumptions', methods=['GET'])
def get_assumptions():
    rnd = active_round()
    df = load_assumptions(rnd['reporting_date'])
    return jsonify(clean_nans(df.to_dict(orient='records')))


@app.route('/api/ratings-policy')
def ratings_policy():
    """The round's ratings policy (Assumptions S rows 296-334).

    One row per ratio: the four thresholds, the CAEL/Core-FSI weights and the
    applicability flags, plus the regime selector and the probability-of-
    default scale from the assumptions.  The `Q` mask the sheets multiply by
    is derived from the regime and the flags in model_ratios, exactly as the
    sheet's HLOOKUP does.
    """
    rnd = active_round()
    assumptions_df = load_assumptions(rnd['reporting_date'])
    values = resolve_assumptions(assumptions_df)
    return jsonify({
        'reporting_date': str(rnd['reporting_date']),
        'regime': model_ratios.regime_label(model_ratios.regime_key(values)),
        'regime_key': model_ratios.regime_key(values),
        'pd_scale': {str(grade): value
                     for grade, value in model_ratios.pd_scale(values).items()},
        'rows': model_ratios.load_policy(rnd['reporting_date']),
    })


@app.route('/api/ratings-policy', methods=['PUT'])
def update_ratings_policy():
    """Save the round's ratings policy: the 22 ratio rows, the regime and the
    PD scale, in one transaction so the editor's single Save cannot half-apply.

    The rating *direction* is never edited here: it is read from the
    workbook's own formulas (the `<=`/`>=` chain), and the round's files are
    the arbiter.  Validation: thresholds must be numbers; each ratio's four
    weights sit in [0,100] and the two overall weight sets must total 100;
    ordering and the non-increasing PD scale are reported as warnings, because
    the Bank's own table breaks both (row 319's thresholds leave grades 4-2
    unreachable) and a save must not be blocked by the workbook's own state.
    """
    payload = request.get_json(silent=True)
    if not isinstance(payload, dict) or not payload:
        raise ApiError("Expected a JSON object with rows and/or scalars")

    rnd = active_round()
    current = {p['excel_row']: p for p in
               model_ratios.load_policy(rnd['reporting_date'])}
    if not current:
        raise ApiError(f"No ratings policy is seeded for round "
                       f"{rnd['reporting_date']}")

    editable = ('t1', 't2', 't3', 't4', 'w_cael_class', 'w_cael_overall',
                'w_fsi_class', 'w_fsi_overall')
    flags = ('applies_cael', 'applies_fsi', 'applies_both')

    problems, warnings = [], []
    merged = {row: dict(po) for row, po in current.items()}
    touched_rows = set()

    for item in payload.get('rows', []) or []:
        if not isinstance(item, dict) or item.get('excel_row') not in merged:
            problems.append(f"unknown policy row {item.get('excel_row')!r}")
            continue
        touched_rows.add(item['excel_row'])
        target = merged[item['excel_row']]
        code = target['code']
        for field in editable:
            if field not in item:
                continue
            raw = item[field]
            if raw is None or (isinstance(raw, str) and not raw.strip()):
                if field.startswith('t'):
                    problems.append(f"{code}: threshold '{field}' cannot be blank")
                    continue
                target[field] = None
                continue
            try:
                value = float(raw)
            except (TypeError, ValueError):
                problems.append(f"{code}: '{field}' must be a number (got {raw!r})")
                continue
            if math.isnan(value) or math.isinf(value):
                problems.append(f"{code}: '{field}' must be a finite number")
                continue
            if field.startswith('w_') and not (0 <= value <= 100):
                problems.append(f"{code}: '{field}' must be between 0 and 100 "
                                f"(got {value})")
                continue
            target[field] = value
        for field in flags:
            if field in item:
                target[field] = bool(item[field])

    # The two overall weight sets are budgets: each must spend exactly 100.
    for set_key, label in (('w_cael_overall', 'CAEL overall'),
                           ('w_fsi_overall', 'Core FSI overall')):
        total = sum(po[set_key] or 0.0 for po in merged.values())
        if abs(total - 100) > 0.01:
            problems.append(f"the {label} weights total {total:.2f}, not 100")

    # Ordering per direction, and the PD scale - warnings, not blocks.  Only
    # the rows being saved are reported: the workbook's own table carries a
    # non-monotonic row (319) and re-warning it on every unrelated save would
    # be noise.
    for row in touched_rows:
        po = merged[row]
        thresholds = [po['t1'], po['t2'], po['t3'], po['t4']]
        if po['higher_is_better'] is None or any(t is None for t in thresholds):
            continue
        ordered = (all(a <= b for a, b in zip(thresholds, thresholds[1:]))
                   if po['higher_is_better']
                   else all(a >= b for a, b in zip(thresholds, thresholds[1:])))
        if not ordered:
            warnings.append(f"{po['code']}: thresholds {thresholds} are not "
                            f"ordered for its rating direction - some grades "
                            f"are unreachable")

    scalars = {}
    regime = payload.get('regime')
    if regime is not None:
        try:
            regime_value = float(regime)
        except (TypeError, ValueError):
            problems.append(f"regime must be 0 (BOT CAEL), 1 (Core FSI) or 2 (Both)")
            regime_value = None
        if regime_value is not None:
            if int(regime_value) not in model_ratios.REGIME_LABELS:
                problems.append("regime must be 0 (BOT CAEL), 1 (Core FSI) or 2 (Both)")
            else:
                scalars['ratings_regime'] = float(int(regime_value))
    pd_scale = payload.get('pd_scale')
    if pd_scale is not None:
        values = []
        for grade in model_ratios.GRADES:
            raw = pd_scale.get(str(grade), pd_scale.get(grade))
            try:
                value = float(raw)
            except (TypeError, ValueError):
                problems.append(f"PD for grade {grade} must be a number (got {raw!r})")
                continue
            if not (0 <= value <= 100):
                problems.append(f"PD for grade {grade} must be between 0 and 100")
                continue
            scalars[f'ratings_pd_rating_{grade}'] = value
            values.append(value)
        if len(values) == len(model_ratios.GRADES) and \
                any(a < b for a, b in zip(values, values[1:])):
            warnings.append("the PD scale rises with the rating - risky grades "
                            "would carry a lower probability of default than "
                            "safe ones")

    if problems:
        raise ApiError("Nothing was saved", problems=problems,
                       warnings=warnings)

    with engine.begin() as conn:
        for row in touched_rows:
            po = merged[row]
            conn.execute(text("""
                UPDATE ratings_policy SET
                    t1 = :t1, t2 = :t2, t3 = :t3, t4 = :t4,
                    w_cael_class = :w_cael_class,
                    w_cael_overall = :w_cael_overall,
                    w_fsi_class = :w_fsi_class,
                    w_fsi_overall = :w_fsi_overall,
                    applies_cael = :applies_cael,
                    applies_fsi = :applies_fsi,
                    applies_both = :applies_both
                WHERE reporting_date = :d AND excel_row = :row
            """), {**{k: po[k] for k in editable + flags},
                   'd': rnd['reporting_date'], 'row': row})
        for name, value in scalars.items():
            conn.execute(
                text("UPDATE credit_risk_assumptions SET assumption_value = :val "
                     "WHERE assumption_name = :name AND reporting_date = :d"),
                {"val": value, "name": name, "d": rnd['reporting_date']})

    return jsonify({
        "status": "saved",
        "rows": len(payload.get('rows', []) or []),
        "scalars": scalars,
        "warnings": warnings,
    })


@app.route('/api/assumptions', methods=['POST'])
def update_assumptions():
    """Save assumption values. Validates names and bounds before writing."""
    payload = request.get_json(silent=True)
    if not isinstance(payload, dict) or not payload:
        raise ApiError("Expected a JSON object of {assumption_name: value}")

    rnd = active_round()
    df = load_assumptions(rnd['reporting_date'])
    bounds = {r.assumption_name: (float(r.min_value), float(r.max_value))
              for r in df.itertuples(index=False)}

    # A structural assumption has to have a value; a percentage may be blank.
    mandatory = {'minimum_capital_requirement', 'capital_basis_tier1_and_2',
                 'shock2_basis', 'shock4_num_exposures'}

    updates, problems = {}, []
    for name, raw in payload.items():
        if name not in bounds:
            problems.append(f"unknown assumption '{name}'")
            continue
        # null or "" clears the cell back to blank, which is not the same as 0.
        if raw is None or (isinstance(raw, str) and raw.strip() == ''):
            if name in mandatory:
                problems.append(f"'{name}' cannot be left blank")
                continue
            updates[name] = None
            continue
        try:
            value = float(raw)
        except (TypeError, ValueError):
            problems.append(f"'{name}' must be a number (got {raw!r})")
            continue
        if math.isnan(value) or math.isinf(value):
            problems.append(f"'{name}' must be a finite number")
            continue
        low, high = bounds[name]
        if not (low <= value <= high):
            problems.append(f"'{name}' must be between {low} and {high} (got {value})")
            continue
        updates[name] = value

    if problems:
        raise ApiError("Nothing was saved", problems=problems)

    with engine.begin() as conn:
        for name, value in updates.items():
            conn.execute(
                text("UPDATE credit_risk_assumptions SET assumption_value = :val "
                     "WHERE assumption_name = :name AND reporting_date = :d"),
                {"val": value, "name": name, "d": rnd['reporting_date']})

    return jsonify({"status": "saved", "updated": len(updates),
                    "assumptions": updates})


# --------------------------------------------------------------------------
# Credit risk shocks
# --------------------------------------------------------------------------

# Maps the sector names in npl_by_sector onto the eleven sector assumptions at
# rows 120-130 of the model's Assumptions sheet. Anything unlisted falls to
# 'shock3_other', which is 0% by default, so the defaults reproduce the
# original results.
SECTOR_ASSUMPTION = {
    'Agriculture': 'shock3_agriculture',
    'Mining and quarrying': 'shock3_mining',
    'Manufacturing': 'shock3_manufacturing',
    # The model's bucket is "Real Estate & Construction" (Data sheet row 150),
    # but the returns file the two separately, so both belong here.
    'Building & construction': 'shock3_construction',
    'Real Estate': 'shock3_construction',
    'Trade': 'shock3_trade',
    'Tourism': 'shock3_tourism',
    'Hotels and Restaurants': 'shock3_tourism',
    'Financial Intermediaries': 'shock3_nbfi',
    'Transport and communication': 'shock3_transport_communication',
    'Personal (Private)': 'shock3_personal',
    'Electicity': 'shock3_electricity_gas',      # sic, as spelled in the returns
    'Gas': 'shock3_electricity_gas',
}

SHOCK_TITLES = {
    1: 'Shock 1. Underprovisioning',
    2: 'Shock 2. Proportional increase in NPLs',
    3: 'Shock 3. Sectoral shocks to NPLs',
    4: 'Shock 4. Large exposures',
}

BASE_COLUMNS = ['institution_code', 'display_name', 'reportingdate',
                'total_outstanding', 'pass_loans', 'esm_loans', 'substandard_loans',
                'doubtful_loans', 'loss_loans', 'performing_loans', 'existing_npl',
                'actual_provisions', 'total_capital', 'risk_weighted_assets']


def load_base():
    df = pd.read_sql(
        "SELECT * FROM credit_risk_shock_base ORDER BY display_name, reportingdate;", engine)
    numeric(df, [c for c in BASE_COLUMNS if c not in
                 ('institution_code', 'display_name', 'reportingdate')])
    df['reportingdate'] = pd.to_datetime(df['reportingdate'])
    return df


def apply_capital_impact(df, impact, min_capital):
    """Turn a capital impact into baseline/stressed CAR and a breach flag.

    Both capital and RWA absorb the impact, following the shock 1/3/4
    treatment in datapipeline.ipynb.
    """
    df = df.copy()
    df['capital_impact'] = impact
    df['stressed_capital'] = df['total_capital'] - impact
    df['stressed_rwa'] = df['risk_weighted_assets'] - impact

    df['baseline_car_percent'] = np.where(
        df['risk_weighted_assets'] > 0,
        (df['total_capital'] / df['risk_weighted_assets'] * 100).round(2), np.nan)
    df['stressed_car_percent'] = np.where(
        df['stressed_rwa'] > 0,
        (df['stressed_capital'] / df['stressed_rwa'] * 100).round(2), np.nan)

    # An institution with no CAR cannot be judged. NaN < x is False in pandas,
    # which would have silently reported these as passing.
    df['breaches_minimum'] = np.where(
        pd.isna(df['stressed_car_percent']), None,
        df['stressed_car_percent'] < min_capital)
    return df


def shock1(base, values, min_capital):
    """Underprovisioning: required regulatory provisions vs provisions held."""
    required = (
        base['pass_loans'] * rate(values, 'shock1_pass_provisioning') / 100
        + base['esm_loans'] * rate(values, 'shock1_special_mention_provisioning') / 100
        + base['substandard_loans'] * rate(values, 'shock1_substandard_provisioning') / 100
        + base['doubtful_loans'] * rate(values, 'shock1_doubtful_provisioning') / 100
        + base['loss_loans'] * rate(values, 'shock1_loss_provisioning') / 100
    )
    df = base.copy()
    df['required_provisions'] = required
    # Over-provisioning is not a shock, so the shortfall floors at zero.
    df['provisioning_shortfall'] = (required - df['actual_provisions']).clip(lower=0)
    impact = df['provisioning_shortfall'] * rate(values, 'shock1_impact_on_rwa_capital') / 100
    df = apply_capital_impact(df, impact, min_capital)
    return df, ['required_provisions', 'actual_provisions', 'provisioning_shortfall']


def shock2(base, values, min_capital):
    """A flat percentage increase in NPLs, on performing loans or on NPLs."""
    basis_choice = require(values, 'shock2_basis')
    basis_column = 'performing_loans' if round(basis_choice) == 1 else 'existing_npl'

    df = base.copy()
    df['shock_basis'] = basis_column
    df['new_npl_amount'] = df[basis_column] * rate(values, 'shock2_npl_increase') / 100
    df['provisioning_expense'] = (df['new_npl_amount']
                                  * rate(values, 'shock2_provisioning_rate') / 100)
    impact = df['provisioning_expense'] * rate(values, 'shock2_impact_on_rwa_capital') / 100
    df = apply_capital_impact(df, impact, min_capital)
    return df, ['shock_basis', 'new_npl_amount', 'provisioning_expense']


def shock3(base, values, min_capital):
    """Sector-specific percentages of performing loans turning non-performing."""
    sectors = pd.read_sql(
        "SELECT institution_code, reportingdate, sector, outstanding FROM npl_by_sector;", engine)
    numeric(sectors, ['outstanding'])
    sectors['reportingdate'] = pd.to_datetime(sectors['reportingdate'])

    rates = {s: rate(values, key) / 100 for s, key in SECTOR_ASSUMPTION.items()}
    other = rate(values, 'shock3_other') / 100
    sectors['shock_rate'] = sectors['sector'].map(rates).fillna(other)
    sectors['new_npl'] = sectors['outstanding'] * sectors['shock_rate']

    totals = (sectors.groupby(['institution_code', 'reportingdate'], as_index=False)
                     .agg(total_new_npl=('new_npl', 'sum')))

    df = base.merge(totals, on=['institution_code', 'reportingdate'], how='left')
    df['total_new_npl'] = df['total_new_npl'].fillna(0)
    df['provisioning_expense'] = (df['total_new_npl']
                                  * rate(values, 'shock3_provisioning_rate') / 100)
    impact = df['provisioning_expense'] * rate(values, 'shock3_impact_on_rwa_capital') / 100
    df = apply_capital_impact(df, impact, min_capital)
    return df, ['total_new_npl', 'provisioning_expense']


def shock4(base, values, min_capital):
    """The N largest exposures default, net of realised credit support."""
    top_n = int(round(require(values, 'shock4_num_exposures')))
    exposures = pd.read_sql(
        "SELECT institution_code, reportingdate, exposure_amount FROM largest_exposures_top5;",
        engine)
    numeric(exposures, ['exposure_amount'])
    exposures['reportingdate'] = pd.to_datetime(exposures['reportingdate'])

    ranked = (exposures.sort_values('exposure_amount', ascending=False)
                       .groupby(['institution_code', 'reportingdate'], as_index=False)
                       .head(top_n))
    totals = (ranked.groupby(['institution_code', 'reportingdate'], as_index=False)
                    .agg(total_exposure=('exposure_amount', 'sum')))

    df = base.merge(totals, on=['institution_code', 'reportingdate'], how='left')
    df['total_exposure'] = df['total_exposure'].fillna(0)
    recovery = rate(values, 'shock4_credit_support_recovery') / 100
    df['total_loss_given_default'] = df['total_exposure'] * (1 - recovery)
    df['provisioning_expense'] = (df['total_loss_given_default']
                                  * rate(values, 'shock4_provisioning_rate') / 100)
    impact = df['provisioning_expense'] * rate(values, 'shock4_impact_on_rwa_capital') / 100
    df = apply_capital_impact(df, impact, min_capital)
    return df, ['total_exposure', 'total_loss_given_default', 'provisioning_expense']


SHOCK_FUNCTIONS = {1: shock1, 2: shock2, 3: shock3, 4: shock4}

# Which assumptions each shock consumes, for the "assumptions used" block.
SHOCK_ASSUMPTIONS = {
    1: ['shock1_pass_provisioning', 'shock1_special_mention_provisioning',
        'shock1_substandard_provisioning', 'shock1_doubtful_provisioning',
        'shock1_loss_provisioning', 'shock1_impact_on_rwa_capital'],
    2: ['shock2_npl_increase', 'shock2_basis', 'shock2_provisioning_rate',
        'shock2_impact_on_rwa_capital'],
    3: [k for k in SECTOR_ASSUMPTION.values()] + ['shock3_other',
        'shock3_provisioning_rate', 'shock3_impact_on_rwa_capital'],
    4: ['shock4_num_exposures', 'shock4_credit_support_recovery',
        'shock4_provisioning_rate', 'shock4_impact_on_rwa_capital'],
}

RESULT_COLUMNS = ['institution_code', 'display_name', 'reportingdate',
                  'total_capital', 'risk_weighted_assets', 'capital_impact',
                  'stressed_capital', 'stressed_rwa',
                  'baseline_car_percent', 'stressed_car_percent', 'breaches_minimum']


def run_shocks(requested):
    """Compute the requested shocks from current assumptions plus overrides.

    This is the legacy supervisory-return view: its data is the 2019
    credit_risk_shock_base, while the assumptions follow the selected round.
    """
    rnd = active_round()
    assumptions_df = load_assumptions(rnd['reporting_date'])
    values = resolve_assumptions(assumptions_df)
    min_capital = require(values, 'minimum_capital_requirement')
    base = load_base()

    latest = base['reportingdate'].max()
    requested_date = request.args.get('date')
    if requested_date:
        try:
            latest = pd.to_datetime(requested_date)
        except (ValueError, TypeError):
            raise ApiError(f"Invalid date: {requested_date!r}")
        if latest not in set(base['reportingdate']):
            raise ApiError(
                f"No data for {requested_date}",
                available_dates=sorted(d.strftime('%Y-%m-%d')
                                       for d in base['reportingdate'].unique()))

    out = []
    for number in requested:
        df, detail = SHOCK_FUNCTIONS[number](base, values, min_capital)
        df = df[df['reportingdate'] == latest]
        records = df[RESULT_COLUMNS + detail].copy()
        records['reportingdate'] = records['reportingdate'].dt.strftime('%Y-%m-%d')
        records = clean_nans(records.to_dict(orient='records'))
        # numpy bool / None -> JSON true / false / null
        for row in records:
            flag = row.get('breaches_minimum')
            row['breaches_minimum'] = None if flag is None else bool(flag)

        judged = [r for r in records if r['breaches_minimum'] is not None]
        out.append({
            "shock": number,
            "title": SHOCK_TITLES[number],
            "assumptions_used": {k: values[k] for k in SHOCK_ASSUMPTIONS[number]
                                 if k in values},
            "detail_columns": detail,
            "summary": {
                "institutions": len(records),
                "assessed": len(judged),
                "not_assessed": len(records) - len(judged),
                "breaching": sum(1 for r in judged if r['breaches_minimum']),
                "passing": sum(1 for r in judged if not r['breaches_minimum']),
            },
            "results": records,
        })

    return {
        "reporting_date": latest.strftime('%Y-%m-%d'),
        "available_dates": sorted(pd.to_datetime(base['reportingdate'].unique())
                                  .strftime('%Y-%m-%d').tolist()),
        "minimum_capital_requirement_percent": min_capital,
        "overrides_applied": {k: v for k, v in values.items()
                              if k in request.args},
        "shocks": out,
    }


@app.route('/api/credit-risk-shocks')
def credit_risk_shocks():
    """All four credit risk shocks, computed live from the current assumptions.

    ?shocks=1,3 selects shocks; ?date=YYYY-MM-DD picks a reporting date; any
    assumption name can be passed as a query parameter to preview a value
    without saving it (e.g. ?shock2_npl_increase=30).
    """
    raw = request.args.get('shocks', '1,2,3,4')
    requested = []
    for token in raw.split(','):
        token = token.strip()
        if not token:
            continue
        if not token.isdigit() or int(token) not in SHOCK_FUNCTIONS:
            raise ApiError(f"Unknown shock {token!r}", valid_shocks=[1, 2, 3, 4])
        if int(token) not in requested:
            requested.append(int(token))
    if not requested:
        raise ApiError("No shocks requested")

    return jsonify(run_shocks(requested))


@app.route('/api/credit-risk/baseline')
def credit_risk_baseline():
    """The Baseline Data block the stress test runs against.

    Labels, sections and ordering follow the model's Credit Risk sheet (PART C,
    rows 55-99); values come from its Data sheet. See
    load_credit_risk_baseline.py for the row mapping.

    ?columns=ALL,NMB picks institutions; ?section=... picks one block;
    ?labels=a,b filters to particular parameters.
    """
    rnd = active_round()
    available = pd.read_sql(
        text("SELECT DISTINCT column_key, column_group FROM credit_risk_baseline "
             "WHERE reporting_date = :d"),
        engine, params={"d": rnd['reporting_date']}).to_dict(orient='records')
    valid = {c['column_key'] for c in available}

    requested = request.args.get('columns')
    if requested == '*':
        # The whole block is small (36 line items), so the tab can fetch every
        # institution once and filter without a round trip.
        wanted = [c['column_key'] for c in available]
    elif requested:
        wanted = [c.strip() for c in requested.split(',') if c.strip() in valid]
    else:
        wanted = [c for c in ['ALL', 'DOMESTIC', 'FOREIGN', 'EAC'] if c in valid]
    if not wanted:
        raise ApiError("No valid columns requested", available_columns=available)

    sql = ["SELECT * FROM credit_risk_baseline WHERE column_key = ANY(:columns)",
           "AND reporting_date = :round"]
    params = {"columns": wanted, "round": rnd['reporting_date']}

    section = request.args.get('section')
    if section:
        sections = set(pd.read_sql(
            text("SELECT DISTINCT section FROM credit_risk_baseline "
                 "WHERE reporting_date = :d"),
            engine, params={"d": rnd['reporting_date']})['section'])
        if section not in sections:
            raise ApiError(f"Unknown section: {section}", status=404,
                           available_sections=sorted(sections))
        sql.append("AND section = :section")
        params["section"] = section

    sql.append("ORDER BY row_number")
    df = pd.read_sql(text(" ".join(sql)), engine, params=params)
    numeric(df, ['value'])

    label_filter = request.args.get('labels')
    if label_filter:
        keep = {s.strip().lower() for s in label_filter.split(',') if s.strip()}
        df = df[df['label'].str.lower().isin(keep)]

    rows = []
    for row_number, group in df.groupby('row_number', sort=True):
        first = group.iloc[0]
        rows.append({
            "row_number": int(row_number),
            "section": first['section'],
            "label": first['label'],
            "indent": int(first['indent']),
            "is_total": bool(first['is_total']),
            "unit": first['unit'],
            "values": {key: (None if pd.isna(value) else float(value))
                       for key, value in zip(group['column_key'], group['value'])},
        })

    sections_payload = pd.read_sql(text("""
        SELECT section, COUNT(DISTINCT row_number) AS line_items, MIN(row_number) AS first_row
        FROM credit_risk_baseline WHERE reporting_date = :d
        GROUP BY section ORDER BY first_row;
    """), engine, params={"d": rnd['reporting_date']})

    return jsonify({
        "reporting_date": str(rnd['reporting_date']),
        "source": f"{rnd['source_workbook']} - Credit Risk sheet rows 55-99 "
                  f"(values from the Data sheet)",
        "available_columns": available,
        "sections": [{"section": r.section, "line_items": int(r.line_items)}
                     for r in sections_payload.itertuples(index=False)],
        "columns": wanted,
        "rows": rows,
    })


@app.route('/api/credit-risk/model-shocks')
def credit_risk_model_shocks():
    """The model's own post-shock chains, by institution column.

    Reproduces the Credit Risk sheet's CAR post-shock rows (132, 148, 289, 308)
    with the assumptions block (sheet rows 7-52) applied. Inputs come from the
    Data sheet.

    ?shocks=1,3 selects shocks; ?columns=ALL,NMB picks institutions (or '*');
    any assumption name can be passed to preview a value without saving it.
    """
    raw = request.args.get('shocks', '1,2,3,4')
    requested = []
    for token in raw.split(','):
        token = token.strip()
        if not token:
            continue
        if not token.isdigit() or int(token) not in model_shocks.FUNCTIONS:
            raise ApiError(f"Unknown shock {token!r}", valid_shocks=[1, 2, 3, 4])
        if int(token) not in requested:
            requested.append(int(token))
    if not requested:
        raise ApiError("No shocks requested")

    rnd = active_round()
    assumptions_df = load_assumptions(rnd['reporting_date'])
    values = resolve_assumptions(assumptions_df)
    min_car = require(values, 'minimum_capital_requirement')

    wide, df = load_wide(rnd['reporting_date'])

    available = (df[['column_key', 'column_group']].drop_duplicates()
                 .to_dict(orient='records'))
    valid = {c['column_key'] for c in available}
    requested_columns = request.args.get('columns')
    if requested_columns == '*':
        wanted = sorted(valid)
    elif requested_columns:
        wanted = [c.strip() for c in requested_columns.split(',') if c.strip() in valid]
    else:
        wanted = [c for c in ['ALL', 'DOMESTIC', 'FOREIGN', 'EAC'] if c in valid]
    if not wanted:
        raise ApiError("No valid columns requested", available_columns=available)

    shocks = model_shocks.build(wide, values, min_car, requested)
    for shock in shocks:
        for row in shock['rows']:
            row['values'] = {k: v for k, v in row['values'].items() if k in wanted}

    return jsonify({
        "reporting_date": str(rnd['reporting_date']),
        "source": f"{rnd['source_workbook']} - Credit Risk sheet (values from the Data sheet)",
        "units": "TZS Billions unless shown as a percentage",
        "minimum_capital_requirement_percent": min_car,
        "available_columns": available,
        "columns": wanted,
        "overrides_applied": {k: v for k, v in values.items() if k in request.args},
        "shocks": shocks,
    })


@app.route('/api/interest-rate/model-shocks')
def interest_rate_model_shocks():
    """The model's Interest Rate Risk sheet (PART D) shocks, by institution.

    Reproduces the sheet's own post-shock chains - the parallel shift (Shock 1)
    and the change in the shape of the yield curve (Shock 2), each with its
    direct, indirect and combined blocks. Inputs come from the Data sheet.

    ?shocks=1,2 selects shocks; ?columns=ALL,NMB picks institutions (or '*');
    any assumption name can be passed to preview a value without saving it.
    """
    raw = request.args.get('shocks', '1,2')
    requested = []
    for token in raw.split(','):
        token = token.strip()
        if not token:
            continue
        if not token.isdigit() or int(token) not in model_ir.FUNCTIONS:
            raise ApiError(f"Unknown shock {token!r}", valid_shocks=[1, 2])
        if int(token) not in requested:
            requested.append(int(token))
    if not requested:
        raise ApiError("No shocks requested")

    rnd = active_round()
    assumptions_df = load_assumptions(rnd['reporting_date'])
    values = resolve_assumptions(assumptions_df)
    min_car = require(values, 'minimum_capital_requirement')

    wide, df = load_wide(rnd['reporting_date'])

    available = (df[['column_key', 'column_group']].drop_duplicates()
                 .to_dict(orient='records'))
    valid = {c['column_key'] for c in available}
    requested_columns = request.args.get('columns')
    if requested_columns == '*':
        wanted = sorted(valid)
    elif requested_columns:
        wanted = [c.strip() for c in requested_columns.split(',') if c.strip() in valid]
    else:
        wanted = [c for c in ['ALL', 'DOMESTIC', 'FOREIGN', 'EAC'] if c in valid]
    if not wanted:
        raise ApiError("No valid columns requested", available_columns=available)

    shocks = model_ir.build(wide, values, min_car, requested,
                            months=rounds.effective_months(rnd['month_count'], values))
    for shock in shocks:
        for row in shock['rows']:
            row['values'] = {k: v for k, v in row['values'].items() if k in wanted}

    return jsonify({
        "reporting_date": str(rnd['reporting_date']),
        "source": f"{rnd['source_workbook']} - Interest Rate Risk sheet (values from the Data sheet)",
        "units": "TZS Billions unless shown as a percentage",
        "minimum_capital_requirement_percent": min_car,
        "available_columns": available,
        "columns": wanted,
        "overrides_applied": {k: v for k, v in values.items() if k in request.args},
        "shocks": shocks,
    })


@app.route('/api/fx-risk/model-shocks')
def fx_risk_model_shocks():
    """The model's FX Risk sheet (PART E) shocks, by institution.

    Reproduces the sheet's own post-shock chains - a depreciation of the local
    currency (Shock 1), an appreciation (Shock 2, direct effects only) and a
    mixed move (Shock 3), each with its direct, indirect and combined blocks.
    Inputs come from the Data sheet's exchange rate risk rows (346-353).

    The reply also carries the sheet's carry-over block - what the selected
    shock hands to the Scenario sheet, chosen by the fx_scenario_shock
    assumption (Assumptions S!C270).

    ?shocks=1,2,3 selects shocks; ?columns=ALL,NMB picks institutions (or '*');
    any assumption name can be passed to preview a value without saving it.
    """
    raw = request.args.get('shocks', '1,2,3')
    requested = []
    for token in raw.split(','):
        token = token.strip()
        if not token:
            continue
        if not token.isdigit() or int(token) not in model_fx.FUNCTIONS:
            raise ApiError(f"Unknown shock {token!r}",
                           valid_shocks=sorted(model_fx.FUNCTIONS))
        if int(token) not in requested:
            requested.append(int(token))
    if not requested:
        raise ApiError("No shocks requested")

    rnd = active_round()
    assumptions_df = load_assumptions(rnd['reporting_date'])
    values = resolve_assumptions(assumptions_df)
    min_car = require(values, 'minimum_capital_requirement')

    wide, df = load_wide(rnd['reporting_date'])

    available = (df[['column_key', 'column_group']].drop_duplicates()
                 .to_dict(orient='records'))
    valid = {c['column_key'] for c in available}
    requested_columns = request.args.get('columns')
    if requested_columns == '*':
        wanted = sorted(valid)
    elif requested_columns:
        wanted = [c.strip() for c in requested_columns.split(',') if c.strip() in valid]
    else:
        wanted = [c for c in ['ALL', 'DOMESTIC', 'FOREIGN', 'EAC'] if c in valid]
    if not wanted:
        raise ApiError("No valid columns requested", available_columns=available)

    shocks, carryover = model_fx.build(wide, values, min_car, requested)
    for payload in ([carryover] if carryover else []) + shocks:
        for row in payload['rows']:
            row['values'] = {k: v for k, v in row['values'].items() if k in wanted}

    return jsonify({
        "reporting_date": str(rnd['reporting_date']),
        "source": f"{rnd['source_workbook']} - FX Risk sheet (values from the Data sheet)",
        "units": "TZS Billions unless shown as a percentage",
        "minimum_capital_requirement_percent": min_car,
        "available_columns": available,
        "columns": wanted,
        "overrides_applied": {k: v for k, v in values.items() if k in request.args},
        "carryover": carryover,
        "shocks": shocks,
    })


@app.route('/api/income-risk/model-shocks')
def income_risk_model_shocks():
    """The model's Income Risk sheet (PART F), by institution.

    The sheet values the income that the new NPLs from the other three sheets
    would have earned, charges it against capital and RWA, and carries the
    selected shocks into the Scenario sheet. Its inputs are the new-NPL rows
    of the Credit Risk, Interest Rate Risk and FX Risk engines, so those
    engines run first and this one reads their results.

    ?groups=credit,interest,fx,carryover selects the tables; ?columns=ALL,NMB
    picks institutions (or '*'); any assumption name can be passed to preview
    a value without saving it.
    """
    valid_groups = ['credit', 'interest', 'fx', 'carryover']
    raw = request.args.get('groups', ','.join(valid_groups))
    requested = []
    for token in raw.split(','):
        token = token.strip().lower()
        if not token:
            continue
        if token not in valid_groups:
            raise ApiError(f"Unknown group {token!r}", valid_groups=valid_groups)
        if token not in requested:
            requested.append(token)
    if not requested:
        raise ApiError("No groups requested")

    rnd = active_round()
    assumptions_df = load_assumptions(rnd['reporting_date'])
    values = resolve_assumptions(assumptions_df)
    min_car = require(values, 'minimum_capital_requirement')
    # Structural: every lost income is valued at this rate, so a blank would
    # silently zero the whole sheet.
    require(values, 'income_average_lending_rate')

    wide, df = load_wide(rnd['reporting_date'])

    available = (df[['column_key', 'column_group']].drop_duplicates()
                 .to_dict(orient='records'))
    valid = {c['column_key'] for c in available}
    requested_columns = request.args.get('columns')
    if requested_columns == '*':
        wanted = sorted(valid)
    elif requested_columns:
        wanted = [c.strip() for c in requested_columns.split(',') if c.strip() in valid]
    else:
        wanted = [c for c in ['ALL', 'DOMESTIC', 'FOREIGN', 'EAC'] if c in valid]
    if not wanted:
        raise ApiError("No valid columns requested", available_columns=available)

    groups = model_income.build(wide, values, min_car, requested,
                                months=rounds.effective_months(rnd['month_count'], values))
    for payload in groups:
        for row in payload['rows']:
            row['values'] = {k: v for k, v in row['values'].items() if k in wanted}

    return jsonify({
        "reporting_date": str(rnd['reporting_date']),
        "source": f"{rnd['source_workbook']} - Income Risk sheet (new NPLs from the other risk sheets)",
        "units": "TZS Billions unless shown as a percentage",
        "minimum_capital_requirement_percent": min_car,
        "available_columns": available,
        "columns": wanted,
        "overrides_applied": {k: v for k, v in values.items() if k in request.args},
        "groups": groups,
    })


@app.route('/api/liquidity-risk/model-shocks')
def liquidity_risk_model_shocks():
    """The model's Liquidity Risk sheet (PART G), by institution.

    Runs the five-day test from each bank's opening position, twice: a simple
    non-selective drain (Table G1) and a flight-to-safety run whose rates are
    scaled by each bank's comparative safety index (Table G2). The Post-shock
    variant of the sheet runs the same test from the balance sheet the macro
    shocks leave behind; it lives in model_liquidity's post build and surfaces
    through the Scenario tab's step 3, not here.

    ?groups=simple,selective selects the tables; ?columns=ALL,NMB picks
    institutions (or '*'); any assumption name can be passed to preview a
    value without saving it.
    """
    valid_groups = ['simple', 'selective']
    raw = request.args.get('groups', ','.join(valid_groups))
    requested = []
    for token in raw.split(','):
        token = token.strip().lower()
        if not token:
            continue
        if token not in valid_groups:
            raise ApiError(f"Unknown group {token!r}", valid_groups=valid_groups)
        if token not in requested:
            requested.append(token)
    if not requested:
        raise ApiError("No groups requested")

    rnd = active_round()
    assumptions_df = load_assumptions(rnd['reporting_date'])
    values = resolve_assumptions(assumptions_df)

    wide, df = load_wide(rnd['reporting_date'])

    available = (df[['column_key', 'column_group']].drop_duplicates()
                 .to_dict(orient='records'))
    valid = {c['column_key'] for c in available}
    requested_columns = request.args.get('columns')
    if requested_columns == '*':
        wanted = sorted(valid)
    elif requested_columns:
        wanted = [c.strip() for c in requested_columns.split(',') if c.strip() in valid]
    else:
        wanted = [c for c in ['ALL', 'DOMESTIC', 'FOREIGN', 'EAC'] if c in valid]
    if not wanted:
        raise ApiError("No valid columns requested", available_columns=available)

    # The safety index is scaled over individual banks, which is the range the
    # sheet's own min/max uses - see model_liquidity's DEVIATIONS.
    banks = sorted(c['column_key'] for c in available if c['column_group'] == 'bank')
    groups = model_liquidity.build(wide, values, requested, banks=banks)
    for payload in groups:
        for row in payload['rows']:
            row['values'] = {k: v for k, v in row['values'].items() if k in wanted}

    return jsonify({
        "reporting_date": str(rnd['reporting_date']),
        "source": f"{rnd['source_workbook']} - Liquidity Risk (Pre) sheet (values from the Data sheet)",
        "units": "TZS Billions unless shown as a percentage",
        "available_columns": available,
        "columns": wanted,
        "overrides_applied": {k: v for k, v in values.items() if k in request.args},
        "groups": groups,
    })


@app.route('/api/scenario/model-shocks')
def scenario_model_shocks():
    """The model's MF Scenario sheet (PART I) - the combined scenario result.

    Every risk sheet's selected shock meets here, in the sheet's own blocks:
    the capital/RWA/CAR impact of the macro shocks; the combined P&L; the
    balance sheet; regulatory capital after every adjustment with the top-up;
    the liquidity test re-run from the post-shock balance sheet (step 3); and
    the interbank contagion test (step 4). Which shock each risk contributes
    is set by the scenario assumptions (Assumptions S rows 265-270), so the
    Scenario tab follows whatever the other risk tabs have selected.

    ?columns=ALL,NMB picks institutions (or '*'); any assumption name can be
    passed to preview a value without saving it.
    """
    rnd = active_round()
    assumptions_df = load_assumptions(rnd['reporting_date'])
    values = resolve_assumptions(assumptions_df)
    min_car = require(values, 'minimum_capital_requirement')

    wide, df = load_wide(rnd['reporting_date'])

    available = (df[['column_key', 'column_group']].drop_duplicates()
                 .to_dict(orient='records'))
    valid = {c['column_key'] for c in available}
    requested_columns = request.args.get('columns')
    if requested_columns == '*':
        wanted = sorted(valid)
    elif requested_columns:
        wanted = [c.strip() for c in requested_columns.split(',') if c.strip() in valid]
    else:
        wanted = [c for c in ['ALL', 'DOMESTIC', 'FOREIGN', 'EAC'] if c in valid]
    if not wanted:
        raise ApiError("No valid columns requested", available_columns=available)

    blocks, part_j = model_scenario.build_blocks(
        wide, values, min_car,
        months=rounds.effective_months(rnd['month_count'], values),
        period_months=rnd['month_count'],
        # The post-shock liquidity test inside step 3 scales its safety index
        # over individual banks, as the Liquidity tab does.
        banks=sorted(c['column_key'] for c in available
                     if c['column_group'] == 'bank'),
        # The ratings policy drives the tail's grades and PDs.
        policy=model_ratios.load_policy(rnd['reporting_date']))
    # The Ratios sheet (Part J) is the same tail restated per bank; its keys
    # come section-qualified, and its columns carry their own letters.
    blocks = blocks + part_j
    for block in blocks:
        for row in block['rows']:
            row['values'] = {k: v for k, v in row['values'].items()
                             if k.rsplit('/', 1)[-1] in wanted}

    return jsonify({
        "reporting_date": str(rnd['reporting_date']),
        "source": f"{rnd['source_workbook']} - MF Scenario sheet (PART I, combined shocks)",
        "units": "TZS Billions unless shown as a percentage",
        "minimum_capital_requirement_percent": min_car,
        "available_columns": available,
        "columns": wanted,
        "overrides_applied": {k: v for k, v in values.items() if k in request.args},
        "groups": blocks,
    })


@app.route('/api/contagion/model-shocks')
def contagion_model_shocks():
    """The Contagion Risk sheet (PART H) - the interbank contagion test.

    The sheet owns the model's net large-exposure matrix, which in the
    workbook is hand-typed and a different dataset from the Data sheet's
    reported block (BOT_QUESTIONS B18).  The Bank's ruled source is the
    reported matrix, so this runs the sheet's rule on Data rows 379-438 - the
    same matrix MF Scenario's step 4 uses - and publishes the iteration
    history as `diagnostics` for the tab to render (the sheet's own iteration
    blocks are typed values whose cached results contradict them, B14).

    ?columns=ALL,NMB picks institutions (or '*'); any assumption name can be
    passed to preview a value without saving it.
    """
    rnd = active_round()
    assumptions_df = load_assumptions(rnd['reporting_date'])
    values = resolve_assumptions(assumptions_df)

    wide, df = load_wide(rnd['reporting_date'])

    available = (df[['column_key', 'column_group']].drop_duplicates()
                 .to_dict(orient='records'))
    valid = {c['column_key'] for c in available}
    requested_columns = request.args.get('columns')
    if requested_columns == '*':
        wanted = sorted(valid)
    elif requested_columns:
        wanted = [c.strip() for c in requested_columns.split(',') if c.strip() in valid]
    else:
        wanted = [c for c in ['ALL', 'DOMESTIC', 'FOREIGN', 'EAC'] if c in valid]
    if not wanted:
        raise ApiError("No valid columns requested", available_columns=available)

    groups, diagnostics = model_contagion.payloads(
        wide, values,
        banks=sorted(c['column_key'] for c in available
                     if c['column_group'] == 'bank'))
    for block in groups:
        for row in block['rows']:
            row['values'] = {k: v for k, v in row['values'].items() if k in wanted}

    return jsonify({
        "reporting_date": str(rnd['reporting_date']),
        "source": f"{rnd['source_workbook']} - Contagion Risk sheet (PART H)",
        "units": "TZS Billions unless shown as a percentage",
        "available_columns": available,
        "columns": wanted,
        "overrides_applied": {k: v for k, v in values.items() if k in request.args},
        "groups": groups,
        "diagnostics": diagnostics,
    })


@app.route('/api/reports/model-shocks')
def reports_model_shocks():
    """The Reports sheet (PART K) as live tables - the presentation layer.

    The workbook's Reports sheet re-draws numbers computed elsewhere (11,847
    formulas, no new modelling), so the platform publishes the same tables
    live from the engines rather than cloning the static slide grid.  Each
    table names its source sheet; the verification harness spot-checks the
    numbers against the workbook's own cached Reports cells.

    ?columns=ALL,NMB picks institutions (or '*').
    """
    rnd = active_round()
    assumptions_df = load_assumptions(rnd['reporting_date'])
    values = resolve_assumptions(assumptions_df)
    min_car = require(values, 'minimum_capital_requirement')

    wide, df = load_wide(rnd['reporting_date'])

    available = (df[['column_key', 'column_group']].drop_duplicates()
                 .to_dict(orient='records'))
    valid = {c['column_key'] for c in available}
    requested_columns = request.args.get('columns')
    if requested_columns == '*':
        wanted = sorted(valid)
    elif requested_columns:
        wanted = [c.strip() for c in requested_columns.split(',') if c.strip() in valid]
    else:
        wanted = [c for c in ['ALL', 'DOMESTIC', 'FOREIGN', 'EAC'] if c in valid]
    if not wanted:
        raise ApiError("No valid columns requested", available_columns=available)

    built = model_reports.build(
        wide, values, min_car,
        months=rounds.effective_months(rnd['month_count'], values),
        period_months=rnd['month_count'],
        policy=model_ratios.load_policy(rnd['reporting_date']),
        banks=sorted(c['column_key'] for c in available
                     if c['column_group'] == 'bank'))
    for block in built['groups']:
        for row in block['rows']:
            row['values'] = {k: v for k, v in row['values'].items()
                             if k.rsplit('/', 1)[-1] in wanted}

    return jsonify({
        "reporting_date": str(rnd['reporting_date']),
        "source": f"{rnd['source_workbook']} - Reports sheet (PART K)",
        "units": "TZS Billions unless shown as a percentage",
        "available_columns": available,
        "columns": wanted,
        "overrides_applied": {k: v for k, v in values.items() if k in request.args},
        "sources": built['sources'],
        "groups": built['groups'],
    })


@app.route('/api/credit-risk-stress-test')
def credit_risk_stress_test():
    """Shock 2 only, in the shape the Credit Risk tab originally consumed."""
    payload = run_shocks([2])
    shock = payload['shocks'][0]
    return jsonify({
        "reporting_date": payload['reporting_date'],
        "assumptions_used": {
            "npl_shock_percent": shock['assumptions_used']['shock2_npl_increase'],
            "provisioning_rate_percent": shock['assumptions_used']['shock2_provisioning_rate'],
            "minimum_capital_requirement_percent": payload['minimum_capital_requirement_percent'],
        },
        "summary": shock['summary'],
        "results": shock['results'],
    })


# --------------------------------------------------------------------------
# Reference data
# --------------------------------------------------------------------------

@app.route('/api/rounds')
def get_rounds():
    """The loaded reporting rounds, for the UI's round picker.

    Rounds are loaded from the model workbooks by load_round.py; each one is a
    reporting date with its own data, assumptions and 3- or 6-month period.
    """
    return jsonify({
        "default": str(rounds.DEFAULT_ROUND),
        "rounds": [{
            "reporting_date": str(r["reporting_date"]),
            "label": r["label"],
            "source_workbook": r["source_workbook"],
            "month_count": r["month_count"],
            "loaded_at": r["loaded_at"].isoformat() if r["loaded_at"] else None,
            "data_rows": r["data_rows"],
            "assumptions": r["assumptions"],
            "baseline_rows": r["baseline_rows"],
            "is_default": r["is_default"],
        } for r in rounds.available_rounds()],
    })


@app.route('/')
def home():
    return jsonify({
        "message": "Stress Testing Platform API",
        "status": "running",
        "endpoints": [
            "/api/rounds",
            "/api/institutions",
            "/api/assumptions",
            "/api/credit-risk-shocks",
            "/api/credit-risk-stress-test",
            "/api/data/sheet",
            "/api/data/raw",
            "/api/data/npl-by-sector",
            "/api/data/fx-position",
            "/api/data/largest-exposures",
        ],
    })


@app.route('/api/institutions')
def get_institutions():
    df = pd.read_sql("""
        SELECT DISTINCT institution_code, institution_name, institution_type, institution_status
        FROM returns_balance_sheet
        ORDER BY institution_name;
    """, engine)
    return jsonify(clean_nans(df.to_dict(orient='records')))


@app.route('/api/data/raw')
def get_raw_data():
    """Per-institution shock inputs, for validation against the xlsm."""
    df = pd.read_sql(
        "SELECT * FROM credit_risk_shock_base ORDER BY display_name, reportingdate;", engine)
    numeric(df, [c for c in df.columns
                 if c not in ('institution_code', 'institution_prefix',
                              'display_name', 'reportingdate')])
    return jsonify(clean_nans(df.to_dict(orient='records')))


@app.route('/api/data/npl-by-sector')
def get_npl_by_sector():
    df = pd.read_sql(
        "SELECT * FROM npl_by_sector ORDER BY display_name, reportingdate, sector;", engine)
    return jsonify(clean_nans(numeric(df, ['outstanding', 'npl_amount'])
                              .to_dict(orient='records')))


@app.route('/api/data/fx-position')
def get_fx_position():
    df = pd.read_sql(
        "SELECT * FROM fx_net_position ORDER BY display_name, reportingdate;", engine)
    return jsonify(clean_nans(numeric(df, [
        'usd_position', 'gbp_position', 'eur_position',
        'chf_position', 'zar_position', 'other_position']).to_dict(orient='records')))


@app.route('/api/data/largest-exposures')
def get_largest_exposures():
    df = pd.read_sql("""
        SELECT * FROM largest_exposures_top5
        ORDER BY display_name, reportingdate, exposure_amount DESC;
    """, engine)
    return jsonify(clean_nans(numeric(df, ['exposure_amount']).to_dict(orient='records')))


@app.route('/api/data/table-a1-official')
def get_table_a1_official():
    df = pd.read_sql("SELECT * FROM table_a1_official ORDER BY row_number;", engine)
    return jsonify(clean_nans(numeric(df, [
        'all_value', 'domestic_value', 'foreign_value', 'eac_value'])
        .to_dict(orient='records')))


# The web names blocks by what they hold, not by the workbook's table numbers.
# The database keeps the source names; only the API response is renamed.
PART_DISPLAY_NAMES = {
    "Table A1 - Balance sheet": "Balance sheet",
    "Table A2 - Other input data": "Other input data",
}
PART_SOURCE_NAMES = {v: k for k, v in PART_DISPLAY_NAMES.items()}

# Commentary about the Excel model itself rather than reported figures.
HIDDEN_DATA_LABELS = [
    "(Profits are curently applied only in the Scenario sheet)",
]


def display_part(part):
    return PART_DISPLAY_NAMES.get(part, part)


@app.route('/api/data/sheet')
def get_data_sheet():
    """The whole of the model's Data sheet, as reported.

    Every reporting block of the sheet: balance sheet, income statement,
    capital, credit risk, funding, interest rate risk, the bond portfolio,
    weighted average rates, liquidity, FX, historic profitability and the
    interbank exposure matrix.

    ?columns=ALL,NMB,CRDB picks reporting columns (defaults to the four
    aggregates); ?part=... fetches a single block.
    """
    rnd = active_round()
    # Small lookups first; the row query is then filtered in SQL rather than
    # reading all 24k rows into pandas on every request.
    available = pd.read_sql(
        text("SELECT DISTINCT column_key, column_group FROM data_sheet_official "
             "WHERE reporting_date = :d"),
        engine, params={"d": rnd['reporting_date']}).to_dict(orient='records')

    parts = pd.read_sql(text("""
        SELECT part,
               COUNT(DISTINCT row_number) AS line_items,
               MIN(row_number) AS first_row,
               MAX(row_number) AS last_row
        FROM data_sheet_official
        WHERE TRIM(label) <> ALL(:hidden)
          AND reporting_date = :round
        GROUP BY part
        ORDER BY first_row;
    """), engine, params={"hidden": HIDDEN_DATA_LABELS,
                          "round": rnd['reporting_date']})
    parts_payload = [{"part": display_part(r.part), "line_items": int(r.line_items),
                      "first_row": int(r.first_row), "last_row": int(r.last_row)}
                     for r in parts.itertuples(index=False)]

    # Accept either the display name or the source name.
    requested_part = request.args.get('part')
    if requested_part:
        requested_part = PART_SOURCE_NAMES.get(requested_part, requested_part)
    if requested_part and requested_part not in set(parts['part']):
        raise ApiError(f"Unknown part: {request.args.get('part')}", status=404,
                       available_parts=[p['part'] for p in parts_payload])

    requested = request.args.get('columns')
    valid = {c['column_key'] for c in available}
    if requested:
        wanted = [c.strip() for c in requested.split(',') if c.strip() in valid]
    else:
        wanted = [c for c in ['ALL', 'DOMESTIC', 'FOREIGN', 'EAC'] if c in valid]
    if not wanted:
        raise ApiError("No valid columns requested", available_columns=available)

    sql = ["SELECT * FROM data_sheet_official WHERE column_key = ANY(:columns)",
           "AND TRIM(label) <> ALL(:hidden)", "AND reporting_date = :round"]
    params = {"columns": wanted, "hidden": HIDDEN_DATA_LABELS,
              "round": rnd['reporting_date']}
    if requested_part:
        sql.append("AND part = :part")
        params["part"] = requested_part
    sql.append("ORDER BY row_number")

    df = pd.read_sql(text(" ".join(sql)), engine, params=params)
    numeric(df, ['value'])

    rows = []
    for row_number, group in df.groupby('row_number', sort=True):
        first = group.iloc[0]
        rows.append({
            "row_number": int(row_number),
            "part": display_part(first['part']),
            "section": first['section'],
            "label": first['label'],
            "indent": int(first['indent']),
            "is_total": bool(first['is_total']),
            "is_note": bool(first['is_note']),
            "values": {key: (None if pd.isna(value) else float(value))
                       for key, value in zip(group['column_key'], group['value'])},
        })

    return jsonify({
        "reporting_date": str(rnd['reporting_date']),
        "units": "TZS Billions",
        "source": f"{rnd['source_workbook']} - Data sheet (all reporting blocks)",
        "available_columns": available,
        "parts": parts_payload,
        "columns": wanted,
        "rows": rows,
    })


@app.route('/api/data/credit-risk-official')
def get_credit_risk_official():
    """Kept for compatibility; the Data tab now uses /api/data/sheet."""
    rnd = active_round()
    df = pd.read_sql(
        text("SELECT * FROM data_sheet_official WHERE part = 'Credit risk data' "
             "AND reporting_date = :d ORDER BY row_number;"),
        engine, params={"d": rnd['reporting_date']})
    numeric(df, ['value'])

    available = df[['column_key', 'column_group']].drop_duplicates().to_dict(orient='records')
    requested = request.args.get('columns')
    valid = {c['column_key'] for c in available}
    wanted = ([c.strip() for c in requested.split(',') if c.strip() in valid]
              if requested else ['ALL', 'DOMESTIC', 'FOREIGN', 'EAC'])
    if not wanted:
        raise ApiError("No valid columns requested", available_columns=available)

    subset = df[df['column_key'].isin(wanted)]
    rows = []
    for row_number, group in subset.groupby('row_number', sort=True):
        first = group.iloc[0]
        rows.append({
            "row_number": int(row_number),
            "section": first['section'],
            "label": first['label'],
            "indent": int(first['indent']),
            "is_total": bool(first['is_total']),
            "values": {key: (None if pd.isna(value) else float(value))
                       for key, value in zip(group['column_key'], group['value'])},
        })

    return jsonify({
        "reporting_date": str(rnd['reporting_date']),
        "units": "TZS Billions",
        "source": f"{rnd['source_workbook']} - Data sheet rows 88-230 (Credit risk data)",
        "available_columns": available,
        "columns": wanted,
        "rows": rows,
    })


if __name__ == '__main__':
    # Debug (and the Werkzeug console it exposes) is opt-in, not the default.
    app.run(debug=os.environ.get("FLASK_DEBUG", "0") == "1")
