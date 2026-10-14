import { Fragment, useEffect, useMemo, useState } from 'react';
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

// The payload carries every line of a shock, baseline block included, so the
// view is always a shock rather than a separate baseline tab as in Credit Risk.
const DEFAULT_VIEW = 1;

function formatUnit(num, unit) {
  if (num === null || num === undefined) return '—';
  return unit === '%'
    ? `${num.toFixed(2)}%`
    : num.toLocaleString('en-GB', { minimumFractionDigits: 2, maximumFractionDigits: 2 });
}

function formatDate(dateStr) {
  if (!dateStr) return '';
  return new Date(dateStr).toLocaleDateString('en-GB');
}

function humanise(name) {
  return name.replace(/^ir_/, '').replace(/_/g, ' ');
}

function InterestRateTab() {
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
    axios.get(`${API_URL}/api/interest-rate/model-shocks`, { params: { columns: '*', round } })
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

  const activeShock = useMemo(
    () => model?.shocks?.find(s => s.shock === view) || model?.shocks?.[0] || null,
    [model, view],
  );

  const rows = useMemo(() => {
    if (!activeShock) return [];
    const needle = parameterQuery.trim().toLowerCase();
    return activeShock.rows.filter(r => !needle || r.label.toLowerCase().includes(needle));
  }, [activeShock, parameterQuery]);

  // Institutions that reported no repricing buckets get a zero direct impact,
  // exactly as the sheet gives them - the UI should say so rather than let a
  // zero read as a real result.
  const assumedColumns = useMemo(
    () => (activeShock?.no_bucket_data || []).filter(k => columns.includes(k)),
    [activeShock, columns],
  );

  if (loading) return <p>Running interest rate stress test...</p>;
  if (error) return <p>Error: {error}</p>;
  if (!model || !activeShock) return <p>No stress test results.</p>;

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

  return (
    <div>
      <div className="page-header">
        <div>
          <h2>Interest Rate Risk</h2>
          <p>
            Computed live from the saved assumptions. Minimum CAR {minCar}%.{' '}
            <Link to="/assumptions">Change assumptions</Link>
          </p>
        </div>
        <button className="btn-ghost" onClick={() => setRefreshKey(k => k + 1)}>Re-run stress test</button>
      </div>

      <div className="section-subtitle" style={{ marginBottom: '18px' }}>
        Interest Rate Risk results as at {formatDate(model.reporting_date)}, over a
        {' '}{activeShock.month_count}-month reporting period.
        Values in TZS Billions unless shown as a percentage.
      </div>

      <div className="table-toolbar" style={{ marginBottom: '16px' }}>
        {model.shocks.map(s => (
          <button key={s.shock} className="btn-ghost" onClick={() => setView(s.shock)}
                  style={view === s.shock ? activeTab : undefined}>
            {s.title}
          </button>
        ))}
      </div>

      {institutionPicker}

      {assumedColumns.length > 0 && (
        <div className="banner note">
          <strong>Some institutions report no repricing buckets.</strong>{' '}
          {activeShock.note}
          <div style={{ marginTop: '6px' }}>
            Applies to {assumedColumns.length}
            {assumedColumns.length < columns.length
              ? ` of the ${columns.length} columns shown`
              : ` column${columns.length === 1 ? '' : 's'} shown`}
            .
          </div>
        </div>
      )}

      {activeShock.bond_note && (
        <div className="banner note">
          <strong>Bond repricing is switched off.</strong> {activeShock.bond_note}
        </div>
      )}


      <div className="section-title">
        Assumptions driving {activeShock.title}
      </div>
      <div className="section-subtitle">
        Saved values from the Assumptions tab. Change them there and re-run.
      </div>
      <div className="input-panel">
        <div className="assumption-grid">
          {Object.entries(activeShock.assumptions_used).map(([name, value]) => (
            <div key={name} style={{ fontSize: '13px' }}>
              <div style={{ color: '#6b7280', fontSize: '11px', textTransform: 'uppercase', letterSpacing: '0.4px' }}>
                {humanise(name)}
              </div>
              <div style={{
                fontWeight: 700, fontSize: '16px',
                color: value === null ? '#9ca3af' : '#131b2e',
              }}>
                {value === null
                  ? 'blank'
                  : name === 'ir_include_bond_revaluation'
                    ? (value === 1 ? 'Yes' : 'No')
                    : value}
              </div>
            </div>
          ))}
        </div>
      </div>

      <div className="section-title">{activeShock.title}</div>
      <div className="section-subtitle">
        The highlighted row is the post-shock CAR for the whole shock.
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
          <tbody>
            {rows.map(row => (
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
            ))}
          </tbody>
        </table>
      </div>
    </div>
  );
}

export default InterestRateTab;
