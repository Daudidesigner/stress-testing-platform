"""Build credit_risk_baseline: the Baseline Data block the stress test runs against.

The model's Credit Risk sheet (PART C, rows 55-99) holds the baseline figures.
Its labels, sections and ordering are reproduced here exactly, but the values
are taken from the Data sheet rather than from the Credit Risk sheet's own
cells, so that everything the platform shows comes from one source.

The mapping below is written out row by row rather than derived, because the
earlier workbooks (CREDIT_RISK.xlsx and BOT_ST_Model.xlsm) wired their external
references two rows too low: "Performing loans" read the Data sheet's "Special
mention loans", "Pass loans" read "NPLs, gross", and the ALL column reported a
CAR of 11,562%. ST_Model.xlsm corrected that wiring, and the row numbers here
are the corrected ones. Ratio rows are computed with the model's own formulas.

Takes the round's reporting date (defaulting to the most recent round in
data_sheet_official) and replaces exactly that round's rows, leaving any other
round untouched. Re-run after load_data_sheet.py.
"""
import pandas as pd
from sqlalchemy import text

from database import engine

# Source rows on the model's Data sheet, already loaded by load_data_sheet.py.
D_TOTAL_ASSETS = 19
D_TOTAL_CAPITAL = 74
D_RWA = 86
D_GROSS_LOANS = 89
D_NPL_GROSS = 93
D_PROVISIONS_TOTAL = 99
D_PROVISIONS_ON_NPL = 103

# (credit_risk_row, section, label, indent, is_total, unit, source)
#   source: ("data", data_row)  -> copied straight from the Data sheet
#           ("calc", key)       -> computed below
#           ("ratio", npl_row, provision_row) -> provisions as % of NPLs
SECTION_CAPITAL = 'Capital and asset quality'
SECTION_CLASS = 'Loan classification'
SECTION_BACKED = 'GL&A backed by cash and guarantees'
SECTION_PROVISIONS = 'Loss provisions (by loan category)'
SECTION_SECTOR = 'Provisions as % of non performing loans'

SPEC = [
    (57, SECTION_CAPITAL, 'Regulatory capital', 0, True, 'TZS Billions', ('data', D_TOTAL_CAPITAL)),
    (58, SECTION_CAPITAL, 'Risk-weighted assets (RWA)', 0, True, 'TZS Billions', ('data', D_RWA)),
    (59, SECTION_CAPITAL, 'Capital adequacy ratio (CAR) %', 0, True, '%', ('calc', 'car')),
    (60, SECTION_CAPITAL, 'NPLs (gross)/total loans (gross) %', 0, False, '%', ('calc', 'npl_ratio')),
    (61, SECTION_CAPITAL, '(NPLs-provisions)/capital %', 0, False, '%', ('calc', 'npl_net_capital')),
    (63, SECTION_CAPITAL, 'Total loans (gross)', 0, True, 'TZS Billions', ('data', D_GROSS_LOANS)),
    (64, SECTION_CAPITAL, 'Gross Loans as a % of Total Assets', 0, False, '%', ('calc', 'loans_to_assets')),

    (66, SECTION_CLASS, 'Performing loans', 0, True, 'TZS Billions', ('data', 90)),
    (67, SECTION_CLASS, 'Pass loans', 1, False, 'TZS Billions', ('data', 91)),
    (68, SECTION_CLASS, 'Special mention loans', 1, False, 'TZS Billions', ('data', 92)),
    (69, SECTION_CLASS, 'Non performing loans (NPLs)', 0, True, 'TZS Billions', ('data', 93)),
    (70, SECTION_CLASS, 'Substandard loans', 1, False, 'TZS Billions', ('data', 94)),
    (71, SECTION_CLASS, 'Doubtful loans', 1, False, 'TZS Billions', ('data', 95)),
    (72, SECTION_CLASS, 'Loss loans', 1, False, 'TZS Billions', ('data', 96)),

    (75, SECTION_BACKED, 'Cash Deposit and Treasury Bills/Bond backed', 1, False, 'TZS Billions', ('data', 133)),
    (76, SECTION_BACKED, 'Government Guaranteed Loans', 1, False, 'TZS Billions', ('data', 134)),
    (77, SECTION_BACKED, 'First Clss International Bank Guarantee', 1, False, 'TZS Billions', ('data', 135)),

    (79, SECTION_PROVISIONS, 'Loss Provisions (by Loan Category)', 0, True, 'TZS Billions', ('data', 99)),
    (80, SECTION_PROVISIONS, 'On Performing Loans', 0, True, 'TZS Billions', ('data', 100)),
    (81, SECTION_PROVISIONS, 'Pass loans', 1, False, 'TZS Billions', ('data', 101)),
    (82, SECTION_PROVISIONS, 'Special mention loans', 1, False, 'TZS Billions', ('data', 102)),
    (83, SECTION_PROVISIONS, 'On Non performing loans (NPLs), gross', 0, True, 'TZS Billions', ('data', 103)),
    (84, SECTION_PROVISIONS, 'Substandard loans', 1, False, 'TZS Billions', ('data', 104)),
    (85, SECTION_PROVISIONS, 'Doubtful loans', 1, False, 'TZS Billions', ('data', 105)),
    (86, SECTION_PROVISIONS, 'Loss loans', 1, False, 'TZS Billions', ('data', 106)),

    # Provisions on a sector / NPLs in that sector. The Data sheet holds NPLs by
    # sector at rows 163-173 and provisions by sector at rows 180-190.
    (89, SECTION_SECTOR, 'Agriculture', 1, False, '%', ('ratio', 163, 180)),
    (90, SECTION_SECTOR, 'Mining', 1, False, '%', ('ratio', 164, 181)),
    (91, SECTION_SECTOR, 'Manufacturing', 1, False, '%', ('ratio', 165, 182)),
    (92, SECTION_SECTOR, 'Real Estate & Construction', 1, False, '%', ('ratio', 166, 183)),
    (93, SECTION_SECTOR, 'Trade', 1, False, '%', ('ratio', 167, 184)),
    (94, SECTION_SECTOR, 'Tourism (incl Hotels & Restaurants)', 1, False, '%', ('ratio', 168, 185)),
    (95, SECTION_SECTOR, 'Non Bank Financial Institutions', 1, False, '%', ('ratio', 169, 186)),
    (96, SECTION_SECTOR, 'Transport & Communication', 1, False, '%', ('ratio', 170, 187)),
    (97, SECTION_SECTOR, 'Personal (Private)', 1, False, '%', ('ratio', 171, 188)),
    (98, SECTION_SECTOR, 'Electricity & Gas', 1, False, '%', ('ratio', 172, 189)),
    (99, SECTION_SECTOR, 'Other', 1, False, '%', ('ratio', 173, 190)),
]


def safe_ratio(numerator, denominator):
    """The model guards every ratio with IF(denominator=0, ...)."""
    return (numerator / denominator.replace(0, pd.NA)) * 100


def load(reporting_date=None):
    """Build one round's baseline. Idempotent per reporting date."""
    with engine.connect() as conn:
        if reporting_date is None:
            reporting_date = conn.execute(
                text("SELECT max(reporting_date) FROM data_sheet_official")).scalar()
    if reporting_date is None:
        raise SystemExit("data_sheet_official is empty - run load_data_sheet.py first")

    df = pd.read_sql(
        text("SELECT row_number, column_key, column_group, value, reporting_date "
             "FROM data_sheet_official WHERE reporting_date = :d"),
        engine, params={"d": reporting_date})
    if df.empty:
        raise SystemExit(f"no Data sheet rows for round {reporting_date} - "
                         f"run load_data_sheet.py for it first")
    df['value'] = pd.to_numeric(df['value'], errors='coerce')

    wide = df.pivot_table(index='column_key', columns='row_number',
                          values='value', aggfunc='first')
    groups = dict(zip(df['column_key'], df['column_group']))

    def data_row(row):
        return wide[row] if row in wide.columns else pd.Series(index=wide.index, dtype=float)

    computed = {
        'car': safe_ratio(data_row(D_TOTAL_CAPITAL), data_row(D_RWA)),
        'npl_ratio': safe_ratio(data_row(D_NPL_GROSS), data_row(D_GROSS_LOANS)),
        'npl_net_capital': safe_ratio(
            data_row(D_NPL_GROSS) - data_row(D_PROVISIONS_ON_NPL), data_row(D_TOTAL_CAPITAL)),
        'loans_to_assets': safe_ratio(data_row(D_GROSS_LOANS), data_row(D_TOTAL_ASSETS)),
    }

    records = []
    for cr_row, section, label, indent, is_total, unit, source in SPEC:
        kind = source[0]
        if kind == 'data':
            series = data_row(source[1])
        elif kind == 'calc':
            series = computed[source[1]]
        else:
            series = safe_ratio(data_row(source[2]), data_row(source[1]))

        for column_key, value in series.items():
            records.append({
                "row_number": cr_row,
                "section": section,
                "label": label,
                "indent": indent,
                "is_total": is_total,
                "unit": unit,
                "column_key": column_key,
                "column_group": groups.get(column_key),
                "value": None if pd.isna(value) else float(value),
                "reporting_date": reporting_date,
            })

    out = pd.DataFrame(records)
    with engine.begin() as conn:
        replaced = conn.execute(
            text("DELETE FROM credit_risk_baseline WHERE reporting_date = :d"),
            {"d": reporting_date}).rowcount
        out.to_sql('credit_risk_baseline', conn, if_exists='append', index=False)

    print(f"Saved credit_risk_baseline: {len(out)} records for round "
          f"{reporting_date}, {out['row_number'].nunique()} line items x "
          f"{out['column_key'].nunique()} columns"
          + (f" (replaced {replaced} rows)" if replaced else ""))
    for section in dict.fromkeys(s for _, s, *_ in SPEC):
        items = [r for r in SPEC if r[1] == section]
        print(f"   {section:42} {len(items):2} line items")
    return {"reporting_date": reporting_date, "rows": len(out),
            "replaced": int(replaced)}


def main():
    load()


if __name__ == "__main__":
    main()
