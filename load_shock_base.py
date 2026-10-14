"""Build credit_risk_shock_base: the per-institution inputs every credit risk
shock is calculated from.

The four shocks used to be precomputed into credit_risk_shock1/3/4 with their
assumptions baked in, which meant editing an assumption in the web UI changed
nothing. This table holds the *inputs* instead, so the API can apply whatever
assumptions are current and recompute on the fly.

Derivation follows datapipeline.ipynb: loan classification and provisions held
come from the Schedule 2I returns ("Gross Loans, Advances and Overdrafts1" and
"Provision Amount" rows), capital and RWA from returns_balance_sheet.

Re-run whenever the underlying returns are reloaded.
"""
import pandas as pd
from database import engine

# Which institution prefixes live in which Schedule 2I table.
TABLE_INSTITUTIONS = {
    'st_form161_schedule_2i_va': ['access', 'abc', 'akiba', 'amana', 'azania', 'boa', 'baroda',
                                  'india', 'absa', 'canara', 'ccbl', 'dasheng', 'citibank', 'cba'],
    'st_form161_schedule_2i_vb': ['crdb', 'dcb', 'diamond', 'ecobank', 'efc', 'equity', 'exim',
                                  'finca', 'fnb', 'gtbank', 'habib', 'hakika', 'i_and_m', 'icb', 'kcb'],
    'st_form161_schedule_2i_vc': ['kcbl', 'letshego', 'maendeleo', 'mkombozi', 'mucoba', 'mwalimu',
                                  'mwanga', 'nbc', 'nic', 'nmb_plc', 'pbz', 'stanbic', 'stanchart',
                                  'tandahimba', 'tadb'],
    'st_form161_schedule_2i_vd': ['tmrc', 'tpb', 'tibc', 'tib', 'ubl', 'uchumi', 'uba',
                                  'visionfund', 'yetu'],
    'st_form161_schedule_2i_ve': ['bbt', 'tcb', 'ncba', 'm_hakika'],
}

INSTITUTION_MAP = {
    'access': 'A163', 'akiba': 'A141', 'amana': 'A183', 'azania': 'A155',
    'boa': 'A128', 'baroda': 'A167', 'india': 'A171', 'absa': 'A158',
    'canara': 'A196', 'ccbl': 'A192', 'dasheng': 'A201', 'citibank': 'A124',
    'cba': 'A162', 'crdb': 'A129', 'dcb': 'A160', 'diamond': 'A149',
    'ecobank': 'A177', 'efc': 'A181', 'equity': 'A184', 'exim': 'A136',
    'finca': 'A187', 'fnb': 'A180', 'gtbank': 'A199', 'hakika': 'A195',
    'i_and_m': 'A161', 'iandm': 'A161', 'icb': 'A152', 'kcb': 'A139',
    'letshego': 'A179', 'm_hakika': 'A159', 'maendeleo': 'A189',
    'mkombozi': 'A174', 'mucoba': 'A156', 'mwalimu': 'A197', 'mwanga': 'A159',
    'nbc': 'A151', 'ncba': 'A148', 'nmb_plc': 'A150', 'pbz': 'A140',
    'stanbic': 'A132', 'stanchart': 'A125', 'tadb': 'A194', 'tandahimba': 'A172',
    'tcb': 'A134', 'tib': 'A144', 'tibc': 'A193', 'tib_corporate': 'A193', 'tmrc': 'A185',
    'uba': 'A176', 'ubl': 'A188', 'uchumi': 'A168', 'visionfund': 'A190',
    'yetu': 'A198',
    'abc': None, 'bbt': None, 'habib': None, 'nic': None, 'tpb': None,
    'kcbl': None, 'kilimanjaro': None,
}

GROSS_LOANS_ROW = 'Gross Loans, Advances and Overdrafts1'
PROVISION_ROW = 'Provision Amount'

CATEGORIES = {
    'outstanding_local': '{p}_outstanding_local',
    'esm_local': '{p}_esm_local',
    'substandard_local': '{p}_substandard_local',
    'doubtful_local': '{p}_doubtful_local',
    'loss_local': '{p}_loss_local',
    'unclassified_local': '{p}_unclassfied_local',   # sic, as spelled in the returns
}


def reshape(table_name, prefixes):
    df = pd.read_sql(f"SELECT * FROM {table_name};", engine)
    out = []
    for prefix in prefixes:
        cols = {k: v.format(p=prefix) for k, v in CATEGORIES.items()}
        if not all(c in df.columns for c in cols.values()):
            continue
        temp = df[['reportingdate', 'particulars'] + list(cols.values())].copy()
        temp.columns = ['reportingdate', 'particulars'] + list(cols.keys())
        temp['institution_prefix'] = prefix
        out.append(temp)
    return pd.concat(out, ignore_index=True) if out else pd.DataFrame()


def main():
    frames = [reshape(t, p) for t, p in TABLE_INSTITUTIONS.items()]
    full = pd.concat([f for f in frames if not f.empty], ignore_index=True)
    full['particulars_clean'] = full['particulars'].str.strip()
    for col in CATEGORIES:
        full[col] = pd.to_numeric(full[col], errors='coerce')

    gross = full[full['particulars_clean'] == GROSS_LOANS_ROW]
    base = gross.groupby(['institution_prefix', 'reportingdate'], as_index=False).agg(
        total_outstanding=('outstanding_local', 'sum'),
        esm_loans=('esm_local', 'sum'),
        substandard_loans=('substandard_local', 'sum'),
        doubtful_loans=('doubtful_local', 'sum'),
        loss_loans=('loss_local', 'sum'),
    )

    # "Pass" is whatever is left after the classified buckets.
    base['pass_loans'] = (base['total_outstanding'] - base['esm_loans']
                          - base['substandard_loans'] - base['doubtful_loans']
                          - base['loss_loans'])
    # NPLs are substandard and worse; everything else performs.
    base['existing_npl'] = (base['substandard_loans'] + base['doubtful_loans']
                            + base['loss_loans'])
    base['performing_loans'] = base['total_outstanding'] - base['existing_npl']

    provisions = (full[full['particulars_clean'] == PROVISION_ROW]
                  [['institution_prefix', 'reportingdate', 'unclassified_local']]
                  .rename(columns={'unclassified_local': 'actual_provisions'}))
    base = base.merge(provisions, on=['institution_prefix', 'reportingdate'], how='left')
    base['actual_provisions'] = base['actual_provisions'].fillna(0)

    # Capital and RWA
    cap = pd.read_sql("""
        SELECT institution_code, bsheet_reportingdate AS reportingdate,
               bsheet_categories, bsheet_total_amt
        FROM returns_balance_sheet
        WHERE bsheet_categories IN ('TOTAL_CAP', 'RISK');
    """, engine)
    cap['bsheet_total_amt'] = pd.to_numeric(cap['bsheet_total_amt'], errors='coerce')
    cap = (cap.pivot_table(index=['institution_code', 'reportingdate'],
                           columns='bsheet_categories', values='bsheet_total_amt')
              .reset_index()
              .rename(columns={'TOTAL_CAP': 'total_capital', 'RISK': 'risk_weighted_assets'}))
    cap.columns.name = None

    names = pd.read_sql(
        "SELECT DISTINCT institution_code, institution_name FROM returns_balance_sheet;", engine)
    code_to_name = dict(zip(names['institution_code'], names['institution_name']))

    base['institution_code'] = base['institution_prefix'].map(INSTITUTION_MAP)
    base['display_name'] = (base['institution_code'].map(code_to_name)
                            .fillna(base['institution_prefix'].str.upper() + ' (unmapped)'))

    base['reportingdate'] = pd.to_datetime(base['reportingdate'])
    cap['reportingdate'] = pd.to_datetime(cap['reportingdate'])
    base = base.merge(cap, on=['institution_code', 'reportingdate'], how='left')

    cols = ['institution_code', 'institution_prefix', 'display_name', 'reportingdate',
            'total_outstanding', 'pass_loans', 'esm_loans', 'substandard_loans',
            'doubtful_loans', 'loss_loans', 'performing_loans', 'existing_npl',
            'actual_provisions', 'total_capital', 'risk_weighted_assets']
    result = base[cols].copy()
    result.to_sql('credit_risk_shock_base', engine, if_exists='replace', index=False)

    print(f"Saved credit_risk_shock_base: {len(result)} rows, "
          f"{result['institution_prefix'].nunique()} institutions, "
          f"{result['reportingdate'].nunique()} reporting dates")
    print(f"   with capital/RWA : {result['risk_weighted_assets'].notna().sum()}")
    print(f"   unmapped         : {result['institution_code'].isna().sum()}")


if __name__ == "__main__":
    main()
