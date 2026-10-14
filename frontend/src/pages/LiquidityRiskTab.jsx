import { useEffect, useMemo, useState } from 'react';
import { Link } from 'react-router-dom';
import axios from 'axios';
import { useReportingRound } from '../RoundContext';

const API_URL = import.meta.env.VITE_API_URL;

const DEFAULT_COLUMNS = ['ALL', 'DOMESTIC', 'FOREIGN', 'EAC'];

const COLUMN_GROUP_LABELS = {
  aggregate: 'Aggregates',
  peer: 'Peer groups',
  bank: 'Individual banks',
};

const DEFAULT_VIEW = 'simple';

// The engines label the two tests by their table numbers; the screens name
// them by what they test.
const TEST_TITLES = {
  simple: 'Simple liquidity test (run on all banks)',
  selective: 'Flight to safety / selective liquidity test',
};

function formatUnit(num, unit) {
  if (num === null || num === undefined) return '—';
  if (unit === '%') return `${num.toFixed(2)}%`;
  if (unit === '') return num === 1 ? 'No' : 'Yes';
  return num.toLocaleString('en-GB', { minimumFractionDigits: 2, maximumFractionDigits: 2 });
}

function formatDate(dateStr) {
  if (!dateStr) return '';
  return new Date(dateStr).toLocaleDateString('en-GB');
}

function LiquidityRiskTab() {
  const [model, setModel] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);

  const [view, setView] = useState(DEFAULT_VIEW);

  const [columns, setColumns] = useState(DEFAULT_COLUMNS);
  const [columnQuery, setColumnQuery] = useState('');
  const [parameterQuery, setParameterQuery] = useState('');

  const { round } = useReportingRound();
  const [refreshKey, setRefreshKey] = useState(0);

  useEffect(() => {
    if (!round) return undefined;
    // `live` stops a slow response for a previous round overwriting this one.
    let live = true;
    setLoading(true);
    setError(null);
    axios.get(`${API_URL}/api/liquidity-risk/model-shocks`, { params: { columns: '*', round } })
      .then(res => {
        if (!live) return;
        setModel(res.data);
        setLoading(false);
      })
      .catch(err => {
        if (!live) return;
        setError(err.response?.data?.error || err.message);
        setLoading(false);
      });
    return () => { live = false; };
  }, [round, refreshKey]);

  const groupedColumns = useMemo(() => {
    const groups = { aggregate: [], peer: [], bank: [] };
    (model?.available_columns || []).forEach(c => {
      if (groups[c.column_group]) groups[c.column_group].push(c.column_key);
    });
    return groups;
  }, [model]);

  const visibleColumnChoices = useMemo(() => {
    const needle = columnQuery.trim().toLowerCase();
    if (!needle) return groupedColumns;
    const filtered = {};
    Object.entries(groupedColumns).forEach(([group, keys]) => {
      filtered[group] = keys.filter(k => k.toLowerCase().includes(needle));
    });
    return filtered;
  }, [groupedColumns, columnQuery]);

  const toggleColumn = (key) => {
    setColumns(prev => (
      prev.includes(key)
        ? (prev.length === 1 ? prev : prev.filter(k => k !== key))
        : [...prev, key]
    ));
  };

  const activeGroup = useMemo(
    () => model?.groups?.find(g => g.shock === view) || model?.groups?.[0] || null,
    [model, view],
  );

  const rows = useMemo(() => {
    if (!activeGroup) return [];
    const needle = parameterQuery.trim().toLowerCase();
    return activeGroup.rows.filter(r => !needle || r.label.toLowerCase().includes(needle));
  }, [activeGroup, parameterQuery]);

  // The six columns that read the next bank's Data rows are logged workbook
  // defects; their figures on the sheet belong to a different bank.
  const shifted = useMemo(
    () => ['MUCOBA', 'YETU', 'CHINAC', 'KCBL', 'TCB', 'HAKIKA'].filter(k => columns.includes(k)),
    [columns],
  );

  if (loading) return <p>Running liquidity stress test...</p>;
  if (error) return <p>Error: {error}</p>;
  if (!model || !activeGroup) return <p>No stress test results.</p>;

  const activeTab = { backgroundColor: '#131b2e', color: 'white', borderColor: '#131b2e' };

  const institutionPicker = (
    <div className="input-panel" style={{ marginBottom: '20px' }}>
      <div style={{ fontSize: '12px', fontWeight: 700, textTransform: 'uppercase', color: '#6b7280', marginBottom: '10px' }}>
        Choose institutions
      </div>
      <div className="table-toolbar">
        <input
          className="table-search"
          type="search"
          placeholder="Find an institution..."
          value={columnQuery}
          onChange={e => setColumnQuery(e.target.value)}
        />
        <button className="btn-ghost" onClick={() => setColumns(DEFAULT_COLUMNS)}>
          Aggregates only
        </button>
        <button
          className="btn-ghost"
          onClick={() => setColumns((model?.available_columns || []).map(c => c.column_key))}
        >
          Select all
        </button>
        <span className="toolbar-count">{columns.length} selected</span>
      </div>
      {Object.entries(COLUMN_GROUP_LABELS).map(([group, label]) => (
        visibleColumnChoices[group]?.length ? (
          <div key={group} style={{ marginTop: '12px' }}>
            <div style={{ fontSize: '11px', fontWeight: 700, textTransform: 'uppercase', color: '#6b7280', marginBottom: '6px' }}>
              {label}
            </div>
            <div style={{ display: 'flex', flexWrap: 'wrap', gap: '6px' }}>
              {visibleColumnChoices[group].map(key => {
                const active = columns.includes(key);
                return (
                  <button key={key} className="btn-ghost" onClick={() => toggleColumn(key)}
                          style={active ? activeTab : undefined}>
                    {key}
                  </button>
                );
              })}
            </div>
          </div>
        ) : null
      ))}
    </div>
  );

  const tableRows = [];
  let lastPart = null;
  rows.forEach(row => {
    if (row.part && row.part !== lastPart) {
      lastPart = row.part;
      tableRows.push(
        <tr key={`part-${row.part}`} className="section-row">
          <td colSpan={columns.length + 1}>
            <span className="section-row-label">{row.part}</span>
          </td>
        </tr>
      );
    }
    tableRows.push(
      <tr key={`${row.part}-${row.row_number}`} className="data-row">
        <td>{row.label}</td>
        {columns.map(key => {
          const value = row.values[key];
          return (
            <td key={key} style={{
              textAlign: 'right',
              color: value < 0 ? '#c2540a' : undefined,
            }}>
              {formatUnit(value, row.unit)}
            </td>
          );
        })}
      </tr>
    );
  });

  return (
    <div>
      <div className="page-header">
        <div>
          <h2>Liquidity Risk</h2>
          <p>
            Computed live from the saved assumptions.{' '}
            <Link to="/assumptions">Change assumptions</Link>
          </p>
        </div>
        <button className="btn-ghost" onClick={() => setRefreshKey(k => k + 1)}>Re-run stress test</button>
      </div>

      <div className="section-subtitle" style={{ marginBottom: '18px' }}>
        Liquidity Risk results as at {formatDate(model.reporting_date)}, over a
        five-day test from each bank's opening position.
        Values in TZS Billions unless shown as a percentage.
      </div>

      <div className="table-toolbar" style={{ marginBottom: '16px' }}>
        {model.groups.map(g => (
          <button key={g.shock} className="btn-ghost" onClick={() => setView(g.shock)}
                  style={view === g.shock ? activeTab : undefined}>
            {TEST_TITLES[g.shock] || g.title}
          </button>
        ))}
      </div>

      {institutionPicker}

      {shifted.length > 0 && (
        <div className="banner note">
          <strong>Six institutions are computed from their own figures.</strong>{' '}
          MUCOBA, YETU, CHINAC, KCBL, TCB and HAKIKA have customer-deposit and
          asset series that do not align with their own columns in the source
          returns; the platform reads each bank's own reported figures rather
          than a neighbouring institution's.
          <div style={{ marginTop: '6px' }}>
            Applies to {shifted.length} of the {columns.length} columns shown.
          </div>
        </div>
      )}

      <div className="banner note">
        <strong>This is the pre-shock test.</strong> The post-shock variant runs
        the same test from the balance sheet the macro shocks leave behind; it
        feeds the Scenario tab's step 3, where its selected-day figures are
        shown.
      </div>

      <div className="section-title">{TEST_TITLES[activeGroup.shock] || activeGroup.title}</div>
      <div className="section-subtitle">
        Five days from the opening position. "Able to meet current day
        withdrawals" reads No where the day's cash goes negative.
      </div>

      <div className="table-toolbar">
        <input className="table-search" type="search" placeholder="Search a line item..."
               value={parameterQuery} onChange={e => setParameterQuery(e.target.value)} />
        <span className="toolbar-count">
          {rows.length} line items × {columns.length} institution{columns.length === 1 ? '' : 's'}
        </span>
      </div>

      <div className="data-table-wrapper sticky-table">
        <table>
          <thead>
            <tr>
              <th style={{ minWidth: '320px' }}>Line item</th>
              {columns.map(key => (
                <th key={key} style={{ textAlign: 'right' }}>{key}</th>
              ))}
            </tr>
          </thead>
          <tbody>{tableRows}</tbody>
        </table>
      </div>
    </div>
  );
}

export default LiquidityRiskTab;
