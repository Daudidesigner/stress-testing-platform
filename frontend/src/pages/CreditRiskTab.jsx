import { Fragment, useEffect, useMemo, useState } from 'react';
import { Link } from 'react-router-dom';
import axios from 'axios';
import { useReportingRound } from '../RoundContext';

const API_URL = import.meta.env.VITE_API_URL;

const BASELINE = 'baseline';

const DEFAULT_COLUMNS = ['ALL', 'DOMESTIC', 'FOREIGN', 'EAC'];

const COLUMN_GROUP_LABELS = {
  aggregate: 'Aggregates',
  peer: 'Peer groups',
  bank: 'Individual banks',
};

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

function CreditRiskTab() {
  const [baseline, setBaseline] = useState(null);
  const [model, setModel] = useState(null);        // the model Credit Risk engine
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);

  const [modelView, setModelView] = useState(BASELINE);   // 'baseline' | 1..4

  // Column (institution) picker
  const [columns, setColumns] = useState(DEFAULT_COLUMNS);
  const [columnQuery, setColumnQuery] = useState('');
  const [parameterQuery, setParameterQuery] = useState('');
  const [activeSection, setActiveSection] = useState('__all__');

  const { round } = useReportingRound();
  const [refreshKey, setRefreshKey] = useState(0);

  useEffect(() => {
    if (!round) return undefined;
    // `live` stops a slow response for a previous round overwriting this one.
    let live = true;
    setLoading(true);
    setError(null);
    Promise.all([
      axios.get(`${API_URL}/api/credit-risk/baseline`, { params: { columns: '*', round } }),
      axios.get(`${API_URL}/api/credit-risk/model-shocks`, { params: { columns: '*', round } }),
    ])
      .then(([base, mdl]) => {
        if (!live) return;
        setBaseline(base.data);
        setModel(mdl.data);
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
    (baseline?.available_columns || []).forEach(c => {
      if (groups[c.column_group]) groups[c.column_group].push(c.column_key);
    });
    return groups;
  }, [baseline]);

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

  // ---- baseline rows, grouped into the sheet's sections ------------------
  const baselineSections = useMemo(() => {
    if (!baseline) return [];
    const needle = parameterQuery.trim().toLowerCase();
    const out = [];
    baseline.rows.forEach(row => {
      if (activeSection !== '__all__' && row.section !== activeSection) return;
      if (needle && !row.label.toLowerCase().includes(needle)
          && !row.section.toLowerCase().includes(needle)) return;
      const last = out[out.length - 1];
      if (!last || last.name !== row.section) out.push({ name: row.section, rows: [row] });
      else last.rows.push(row);
    });
    return out;
  }, [baseline, parameterQuery, activeSection]);

  const activeModelShock = useMemo(
    () => (modelView === BASELINE ? null : model?.shocks?.find(s => s.shock === modelView)),
    [model, modelView],
  );

  const modelRows = useMemo(() => {
    if (!activeModelShock) return [];
    const needle = parameterQuery.trim().toLowerCase();
    return activeModelShock.rows.filter(r => !needle || r.label.toLowerCase().includes(needle));
  }, [activeModelShock, parameterQuery]);

  // Shock 4 has no reported largest-exposure figures to work from, so the
  // engine assumes them. The API says which columns are assumed rather than
  // reported; without showing it, those numbers read as if they were filed.
  const assumedColumns = useMemo(
    () => (activeModelShock?.synthetic_exposure_columns || []).filter(k => columns.includes(k)),
    [activeModelShock, columns],
  );

  if (loading) return <p>Running credit risk stress test...</p>;
  if (error) return <p>Error: {error}</p>;
  if (!model) return <p>No stress test results.</p>;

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
          onClick={() => setColumns((baseline?.available_columns || []).map(c => c.column_key))}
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
                  <button
                    key={key}
                    onClick={() => toggleColumn(key)}
                    style={{
                      backgroundColor: active ? '#131b2e' : '#e5e7eb',
                      color: active ? 'white' : '#374151',
                      border: 'none', borderRadius: '6px', padding: '5px 11px',
                      cursor: 'pointer', fontSize: '12px', fontWeight: 600,
                    }}
                  >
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
          <h2>Credit Risk</h2>
          <p>
            Computed live from the saved assumptions. Minimum CAR {minCar}%.{' '}
            <Link to="/assumptions">Change assumptions</Link>
          </p>
        </div>
        <button className="btn-ghost" onClick={() => setRefreshKey(k => k + 1)}>Re-run stress test</button>
      </div>

      <div className="section-subtitle" style={{ marginBottom: '18px' }}>
        Credit Risk results as at {formatDate(model.reporting_date)}.
        Values in TZS Billions unless shown as a percentage.
      </div>

      <div className="table-toolbar" style={{ marginBottom: '16px' }}>
            <button className="btn-ghost" onClick={() => setModelView(BASELINE)}
                    style={modelView === BASELINE ? activeTab : undefined}>
              Baseline data
            </button>
            {model.shocks.map(s => (
              <button key={s.shock} className="btn-ghost" onClick={() => setModelView(s.shock)}
                      style={modelView === s.shock ? activeTab : undefined}>
                {s.title}
              </button>
            ))}
          </div>

          {institutionPicker}

          {modelView === BASELINE ? (
            <>
              <div className="table-toolbar">
                <select className="table-select" value={activeSection}
                        onChange={e => setActiveSection(e.target.value)}>
                  <option value="__all__">All parameters ({baseline?.rows.length})</option>
                  {(baseline?.sections || []).map(s => (
                    <option key={s.section} value={s.section}>
                      {s.section} ({s.line_items})
                    </option>
                  ))}
                </select>
                <input className="table-search" type="search" placeholder="Search a parameter..."
                       value={parameterQuery} onChange={e => setParameterQuery(e.target.value)} />
                <span className="toolbar-count">
                  {baselineSections.reduce((n, s) => n + s.rows.length, 0)} parameters
                  {' × '}{columns.length} institution{columns.length === 1 ? '' : 's'}
                </span>
              </div>

              <div className="data-table-wrapper sticky-table">
                <table>
                  <thead>
                    <tr>
                      <th style={{ minWidth: '300px' }}>Parameter</th>
                      {columns.map(key => (
                        <th key={key} style={{ textAlign: 'right' }}>{key}</th>
                      ))}
                    </tr>
                  </thead>
                  <tbody>
                    {baselineSections.map(section => (
                      <Fragment key={section.name}>
                        <tr className="section-row">
                          <td colSpan={columns.length + 1}>
                            <span className="section-row-label">{section.name}</span>
                          </td>
                        </tr>
                        {section.rows.map(row => (
                          <tr key={row.row_number} className="data-row">
                            <td style={{
                              paddingLeft: `${12 + row.indent * 18}px`,
                              fontWeight: row.is_total ? 700 : 400,
                            }}>
                              {row.label}
                            </td>
                            {columns.map(key => (
                              <td key={key} style={{
                                textAlign: 'right',
                                fontWeight: row.is_total ? 700 : 400,
                                color: row.values[key] < 0 ? '#c2540a' : undefined,
                              }}>
                                {formatUnit(row.values[key], row.unit)}
                              </td>
                            ))}
                          </tr>
                        ))}
                      </Fragment>
                    ))}
                  </tbody>
                </table>
              </div>
            </>
          ) : (
            <>
              <div className="section-title">Assumptions driving {activeModelShock.title}</div>
              <div className="section-subtitle">
                Saved values from the Assumptions tab. Change them there and re-run.
              </div>
              <div className="input-panel">
                <div className="assumption-grid">
                  {Object.entries(activeModelShock.assumptions_used).map(([name, value]) => (
                    <div key={name} style={{ fontSize: '13px' }}>
                      <div style={{ color: '#6b7280', fontSize: '11px', textTransform: 'uppercase', letterSpacing: '0.4px' }}>
                        {name.replace(/^shock\d_/, '').replace(/_/g, ' ')}
                      </div>
                      <div style={{
                        fontWeight: 700, fontSize: '16px',
                        color: value === null ? '#9ca3af' : '#131b2e',
                      }}>
                        {value === null
                          ? 'blank'
                          : name === 'shock2_basis'
                            ? (value === 1 ? 'Performing loans' : 'Existing NPLs')
                            : value}
                      </div>
                    </div>
                  ))}
                </div>
              </div>

              <div className="section-title">{activeModelShock.title}</div>
              <div className="section-subtitle">
                The highlighted row is CAR post-shock.
              </div>

              {activeModelShock.note && (
                <div className="banner note">
                  {assumedColumns.length > 0 && (
                    <>
                      <strong>Assumed inputs, not reported data.</strong>{' '}
                    </>
                  )}
                  {activeModelShock.note}
                  {assumedColumns.length > 0 && (
                    <div style={{ marginTop: '6px' }}>
                      Applies to {assumedColumns.length}
                      {assumedColumns.length < columns.length
                        ? ` of the ${columns.length} columns shown.`
                        : ` column${columns.length === 1 ? '' : 's'} shown.`}
                    </div>
                  )}
                </div>
              )}

              <div className="table-toolbar">
                <input className="table-search" type="search" placeholder="Search a line item..."
                       value={parameterQuery} onChange={e => setParameterQuery(e.target.value)} />
                <span className="toolbar-count">
                  {modelRows.length} line items × {columns.length} institution{columns.length === 1 ? '' : 's'}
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
                    {modelRows.map(row => (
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
            </>
          )}
    </div>
  );
}

export default CreditRiskTab;
