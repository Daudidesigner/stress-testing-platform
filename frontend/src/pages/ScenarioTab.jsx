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

const DEFAULT_VIEW = 'step1';

function formatUnit(num, unit) {
  if (num === null || num === undefined) return '—';
  if (unit === '%') return `${num.toFixed(2)}%`;
  // Flag rows ('1 = No' / '1=Yes', read with the label) render as integers:
  // institution columns show 0/1, aggregate columns their count - exactly
  // what the sheet's own cells show.
  if (unit === '' || unit === '1=Yes') return num.toLocaleString('en-GB');
  return num.toLocaleString('en-GB', { minimumFractionDigits: 2, maximumFractionDigits: 2 });
}

function formatDate(dateStr) {
  if (!dateStr) return '';
  return new Date(dateStr).toLocaleDateString('en-GB');
}

function humanise(name) {
  return name.replace(/_/g, ' ');
}

function ScenarioTab() {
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
    axios.get(`${API_URL}/api/scenario/model-shocks`, { params: { columns: '*', round } })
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

  const activeBlock = useMemo(
    () => model?.groups?.find(g => g.shock === view) || model?.groups?.[0] || null,
    [model, view],
  );

  const rows = useMemo(() => {
    if (!activeBlock) return [];
    const needle = parameterQuery.trim().toLowerCase();
    return activeBlock.rows.filter(r => !needle || r.label.toLowerCase().includes(needle));
  }, [activeBlock, parameterQuery]);

  if (loading) return <p>Running the combined scenario...</p>;
  if (error) return <p>Error: {error}</p>;
  if (!model || !activeBlock) return <p>No scenario results.</p>;

  const minCar = model.minimum_capital_requirement_percent;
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

  // The blocks carry no part dividers, but keep the same rendering as the
  // other tabs so a divider appears if the engine ever sets one.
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
      <tr key={row.row_number} className="data-row"
          style={row.is_car ? { backgroundColor: '#dcfce7' } : undefined}>
        <td style={{ fontWeight: row.is_car ? 700 : 400 }}>
          {row.label}
        </td>
        {columns.map(key => {
          const value = row.values[key];
          const breach = row.is_car && value !== null && value !== undefined
            && value < minCar;
          return (
            <td key={key} style={{
              textAlign: 'right',
              fontWeight: row.is_car ? 700 : 400,
              color: breach ? '#c2540a' : (value < 0 ? '#c2540a' : undefined),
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
          <h2>Scenario</h2>
          <p>
            Every risk area's selected shock, added together. Minimum CAR {minCar}%.{' '}
            <Link to="/assumptions">Change assumptions</Link>
          </p>
        </div>
        <button className="btn-ghost" onClick={() => setRefreshKey(k => k + 1)}>Re-run stress test</button>
      </div>

      <div className="section-subtitle" style={{ marginBottom: '18px' }}>
        Combined scenario results as at {formatDate(model.reporting_date)},
        over a {' '}{activeBlock.month_count}-month reporting period.
        Values in TZS Billions unless shown as a percentage.
      </div>

      <div className="table-toolbar" style={{ marginBottom: '16px' }}>
        {model.groups.map(g => (
          <button key={g.shock} className="btn-ghost" onClick={() => setView(g.shock)}
                  style={view === g.shock ? activeTab : undefined}>
            {g.title}
          </button>
        ))}
      </div>

      {institutionPicker}

      <div className="banner note">
        <strong>Which shocks meet here.</strong> Each risk area contributes the
        shock selected for it on the Assumptions tab; the combined scenario adds
        them and reports the banking system after all of them together.
      </div>
      <div className="banner note">
        <strong>All four steps and the ratings.</strong> Each risk area
        contributes the shock selected for it on the{' '}
        <Link to="/assumptions">Assumptions tab</Link>; the scenario adds them
        up and reports the banking system after all of them together — the
        balance sheet, the post-shock liquidity test (step 3), the interbank
        contagion test (step 4), then the summary metrics, the banking ratios,
        the bank ratings and their probabilities of default. The contagion step
        pairs counterparties by name and iterates the rule itself.
      </div>

      <div className="section-title">
        Assumptions driving {activeBlock.title}
      </div>
      <div className="section-subtitle">
        Saved values from the Assumptions tab. The shock selections are the
        scenario rows there; every other number comes from the risk engines.
      </div>
      <div className="input-panel">
        <div className="assumption-grid">
          {Object.entries(activeBlock.assumptions_used).map(([name, value]) => (
            <div key={name} style={{ fontSize: '13px' }}>
              <div style={{ color: '#6b7280', fontSize: '11px', textTransform: 'uppercase', letterSpacing: '0.4px' }}>
                {humanise(name)}
              </div>
              <div style={{
                fontWeight: 700, fontSize: '16px',
                color: value === null ? '#9ca3af' : '#131b2e',
              }}>
                {value === null ? 'blank' : value}
              </div>
            </div>
          ))}
        </div>
      </div>

      <div className="section-title">{activeBlock.title}</div>
      <div className="section-subtitle">
        The highlighted rows are the post-shock CAR for this block.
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

export default ScenarioTab;
