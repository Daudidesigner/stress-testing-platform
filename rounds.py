"""Reporting rounds: which workbook's data the platform is serving.

A round is one workbook's dataset - its reporting date (the Data sheet's
banner, cell B2), the reporting period it covers (Data!D2: 6 months in the
2024 round, 3 in the 2023 one) and the workbook it was loaded from. The
loaders register a round before writing its data, and the API resolves its
`?round=` parameter through here.

Two rounds are loaded:

    2023-03-31  BOT_ST_Model (1).xlsm  the Bank's original model - the one the
                                       platform modernises, and the default.
    2024-03-30  ST_Model.xlsm          the verification case: its data and
                                       assumptions must reproduce its results.

GDP (MF Scenario D30) is identical in both rounds (107,657.40), so it stays a
module constant in model_scenario.py rather than living here.
"""
import os
from datetime import date, datetime

from sqlalchemy import text

from database import engine

DEFAULT_ROUND = "2023-03-31"

# The sheets multiply their part-period terms by Data!$P$1 - a helper row of
# column numbers that is always 16, not a period (BOT_QUESTIONS A2). A round
# with `sheet_period_factor` on uses it, so the platform can be compared with
# the sheets as they compute.
SHEET_PERIOD_FACTOR = 16


def effective_months(month_count, assumptions):
    """The period factor the engines should use for a round."""
    if assumptions.get('sheet_period_factor'):
        return SHEET_PERIOD_FACTOR
    return month_count

# One-off migration that turns the single-round tables into round-scoped ones,
# plus idempotency guards. Every statement is safe to re-run.
_MIGRATIONS = [
    # The assumptions table gains its round. Everything in it today came from
    # ST_Model.xlsm, so the existing rows are backfilled to 2024-03-30 before
    # the column is made NOT NULL.
    "ALTER TABLE credit_risk_assumptions ADD COLUMN IF NOT EXISTS reporting_date DATE",
    "UPDATE credit_risk_assumptions SET reporting_date = DATE '2024-03-30' "
    "WHERE reporting_date IS NULL",
    "ALTER TABLE credit_risk_assumptions ALTER COLUMN reporting_date SET NOT NULL",
    "ALTER TABLE credit_risk_assumptions "
    "DROP CONSTRAINT IF EXISTS credit_risk_assumptions_assumption_name_key",
    "CREATE UNIQUE INDEX IF NOT EXISTS uq_assumptions_round_name "
    "ON credit_risk_assumptions (assumption_name, reporting_date)",
    # The data tables already carry a reporting date; make it a real date and
    # stop a half-finished load from silently doubling the pivot.
    "ALTER TABLE data_sheet_official ALTER COLUMN reporting_date TYPE DATE "
    "USING reporting_date::date",
    "ALTER TABLE credit_risk_baseline ALTER COLUMN reporting_date TYPE DATE "
    "USING reporting_date::date",
    "CREATE UNIQUE INDEX IF NOT EXISTS uq_data_sheet_round_cell "
    "ON data_sheet_official (reporting_date, row_number, column_key)",
    "CREATE UNIQUE INDEX IF NOT EXISTS uq_baseline_round_cell "
    "ON credit_risk_baseline (reporting_date, row_number, column_key)",
    "CREATE INDEX IF NOT EXISTS ix_data_sheet_round "
    "ON data_sheet_official (reporting_date)",
    "CREATE INDEX IF NOT EXISTS ix_baseline_round "
    "ON credit_risk_baseline (reporting_date)",
]

ROUNDS_TABLE = """
CREATE TABLE IF NOT EXISTS reporting_rounds (
    reporting_date  DATE PRIMARY KEY,
    label           VARCHAR(80) NOT NULL,
    source_workbook TEXT NOT NULL,
    month_count     INT NOT NULL CHECK (month_count BETWEEN 1 AND 12),
    source_mtime    TIMESTAMPTZ,
    loaded_at       TIMESTAMPTZ NOT NULL DEFAULT now()
);
"""

# The ratings policy - the Bank's CAEL / Core-FSI table on Assumptions S rows
# 296-334, which grades every ratio 5 (riskiest) to 1 (safest) and maps the
# grade to a probability of default. One row per ratio per round; the regime
# selector and the PD scale are ordinary assumptions in the `Ratings` group.
# The three applicability flags are stored as the sheet has them (they are
# independent, not a partition); the `Q` mask the sheets multiply by is
# derived from them per regime in model_ratios.
RATINGS_POLICY_TABLE = """
CREATE TABLE IF NOT EXISTS ratings_policy (
    reporting_date   DATE NOT NULL REFERENCES reporting_rounds (reporting_date)
                          ON DELETE CASCADE,
    excel_row        INT NOT NULL,
    code             VARCHAR(60) NOT NULL,
    display_order    INT NOT NULL,
    group_name       VARCHAR(40) NOT NULL,
    label            TEXT NOT NULL,
    higher_is_better BOOLEAN,          -- NULL: the sheet never implemented
                                       -- this ratio's rating (see the seeder)
    t1 NUMERIC, t2 NUMERIC, t3 NUMERIC, t4 NUMERIC,
    w_cael_class   NUMERIC, w_cael_overall NUMERIC,
    w_fsi_class    NUMERIC, w_fsi_overall NUMERIC,
    applies_cael   BOOLEAN NOT NULL DEFAULT FALSE,
    applies_fsi    BOOLEAN NOT NULL DEFAULT FALSE,
    applies_both   BOOLEAN NOT NULL DEFAULT FALSE,
    PRIMARY KEY (reporting_date, excel_row)
);
"""


def ensure_schema():
    """Create reporting_rounds and bring the round-scoped tables up to date."""
    with engine.begin() as conn:
        conn.execute(text(ROUNDS_TABLE))
        conn.execute(text(RATINGS_POLICY_TABLE))
        for statement in _MIGRATIONS:
            conn.execute(text(statement))


def register_round(workbook_path, reporting_date, month_count, label=None):
    """Record (or refresh) the round a workbook load is about to write.

    `reporting_date` is a `datetime.date`; `month_count` comes from Data!D2.
    The workbook's mtime is kept so a stale cached-value load is auditable.
    """
    label = label or f"{reporting_date.year} round"
    mtime = datetime.fromtimestamp(os.path.getmtime(workbook_path))
    with engine.begin() as conn:
        conn.execute(text("""
            INSERT INTO reporting_rounds
                (reporting_date, label, source_workbook, month_count, source_mtime)
            VALUES (:d, :label, :book, :months, :mtime)
            ON CONFLICT (reporting_date) DO UPDATE SET
                label = EXCLUDED.label,
                source_workbook = EXCLUDED.source_workbook,
                month_count = EXCLUDED.month_count,
                source_mtime = EXCLUDED.source_mtime,
                loaded_at = now()
        """), {"d": reporting_date, "label": label,
               "book": os.path.basename(workbook_path),
               "months": int(month_count), "mtime": mtime})
    return {"reporting_date": reporting_date, "label": label,
            "source_workbook": os.path.basename(workbook_path),
            "month_count": int(month_count)}


def round_meta(reporting_date):
    """The registered round as a dict, or None if it was never loaded."""
    with engine.connect() as conn:
        row = conn.execute(text(
            "SELECT reporting_date, label, source_workbook, month_count, "
            "source_mtime, loaded_at FROM reporting_rounds "
            "WHERE reporting_date = :d"), {"d": reporting_date}).fetchone()
    if row is None:
        return None
    return {"reporting_date": row[0], "label": row[1],
            "source_workbook": row[2], "month_count": row[3],
            "source_mtime": row[4], "loaded_at": row[5]}


def available_rounds():
    """Every registered round with its loaded row counts, oldest first."""
    with engine.connect() as conn:
        rows = conn.execute(text("""
            SELECT r.reporting_date, r.label, r.source_workbook, r.month_count,
                   r.source_mtime, r.loaded_at,
                   (SELECT count(*) FROM data_sheet_official d
                     WHERE d.reporting_date = r.reporting_date) AS data_rows,
                   (SELECT count(*) FROM credit_risk_assumptions a
                     WHERE a.reporting_date = r.reporting_date) AS assumptions,
                   (SELECT count(*) FROM credit_risk_baseline b
                     WHERE b.reporting_date = r.reporting_date) AS baseline_rows
            FROM reporting_rounds r ORDER BY r.reporting_date
        """)).fetchall()
    return [{"reporting_date": r[0], "label": r[1], "source_workbook": r[2],
             "month_count": r[3], "source_mtime": r[4], "loaded_at": r[5],
             "data_rows": r[6], "assumptions": r[7], "baseline_rows": r[8],
             "is_default": str(r[0]) == DEFAULT_ROUND} for r in rows]


def parse_round(raw, default=DEFAULT_ROUND):
    """A `?round=` value (or the default) as a date. ValueError if malformed."""
    if raw is None or not str(raw).strip():
        raw = default
    try:
        return date.fromisoformat(str(raw).strip())
    except ValueError:
        raise ValueError(f"round must be YYYY-MM-DD (got {raw!r})")


if __name__ == "__main__":
    ensure_schema()
    print(f"Schema ready. Default round: {DEFAULT_ROUND}")
    for r in available_rounds():
        flag = " (default)" if r["is_default"] else ""
        print(f"  {r['reporting_date']}  {r['label']:12} {r['source_workbook']:26} "
              f"{r['month_count']} months  data={r['data_rows']} "
              f"assumptions={r['assumptions']} baseline={r['baseline_rows']}{flag}")
