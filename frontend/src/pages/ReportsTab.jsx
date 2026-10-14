import { useEffect, useMemo, useState } from 'react';
import axios from 'axios';
import { useReportingRound } from '../RoundContext';
import { BarChart } from '../components/Charts';
import { Banner, LoadingState } from '../components/Ui';
import { formatUnit } from '../lib/format';

const API_URL = import.meta.env.VITE_API_URL;

// The engines name the table each report is built from; the screens say it in
// the words the tabs use rather than the model's own component names.
const SOURCE_LABELS = {
  'MF Scenario': 'the combined scenario engines',
  'Liquidity Risk (Pre)': 'the pre-shock liquidity test',
  'Credit / Interest Rate / FX risk sheets': 'the credit, interest-rate and FX tests',
};
const DEFAULT_COLUMNS = ['ALL', 'DOMESTIC', 'FOREIGN', 'EAC'];

function ReportsTab() {
  const { round, current } = useReportingRound();
  const [model, setModel] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);
  const [columns, setColumns] = useState(DEFAULT_COLUMNS);

  useEffect(() => {
    if (!round) return undefined;
    let live = true;
    setLoading(true);
    setError(null);
    axios.get(`${API_URL}/api/reports/model-shocks`, { params: { columns: '*', round } })
      .then(res => { if (live) { setModel(res.data); setLoading(false); } })
      .catch(err => {
        if (!live) return;
        setError(err.response?.data?.error || err.message);
        setLoading(false);
      });
    return () => { live = false; };
  }, [round]);

  const choices = useMemo(
    () => (model?.available_columns || [])
      .filter(c => c.column_group === 'bank' || c.column_group === 'aggregate')
      .map(c => c.column_key),
    [model]);

  if (loading) return <LoadingState message="Assembling the report tables…" />;
  if (error) return <Banner kind="bad" title="Error:">{error}</Banner>;
  if (!model) return null;

  const table = (block) => (
    <div key={block.key} className="data-table-wrapper" style={{ marginBottom: '24px' }}>
      <table>
        <caption className="sr-only">{block.title}</caption>
        <thead>
          <tr>
            <th style={{ minWidth: '320px' }}>{block.title}</th>
            {columns.map(k => <th key={k} style={{ textAlign: 'right' }}>{k}</th>)}
          </tr>
        </thead>
        <tbody>
          {block.rows.map(r => (
            <tr key={r.row_number} className="data-row">
              <td>{r.label}</td>
              {columns.map(k => (
                <td key={k} style={{ textAlign: 'right' }}>
                  {formatUnit(r.values?.[k], r.unit)}
                </td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
      <div className="report-note" style={{ padding: '8px 16px' }}>
        Calculated live from {SOURCE_LABELS[model.sources?.[block.key]]
                              || 'the model engines'}.
      </div>
    </div>
  );

  const perShock = model.groups.find(g => g.key === 'per_shock_car');
  const carChart = perShock
    ? perShock.rows.map(r => ({ label: r.label.replace(' - post-shock CAR', ''), value: r.values?.ALL }))
    : [];

  return (
    <div>
      <div className="page-header">
        <div>
          <h2>Reports</h2>
          <p>
            {current ? current.label : ''} — the reporting tables, assembled
            live from the engines.
          </p>
        </div>
      </div>

      <Banner kind="note" title="Built live, not re-entered.">
        These tables are assembled from the same engines the risk tabs read, so
        a figure here can never disagree with the tab it came from.
      </Banner>

      <div className="table-toolbar">
        <button className="btn-ghost" onClick={() => setColumns(DEFAULT_COLUMNS)}>Aggregates only</button>
        <button className="btn-ghost" onClick={() => setColumns(choices)}>Select all</button>
        <span className="toolbar-count">{columns.length} institutions shown</span>
      </div>

      {carChart.length > 0 && (
        <BarChart title="Post-shock CAR under each single shock (system)"
                  rows={carChart} unit="%"
                  marker={model.minimum_capital_requirement_percent}
                  markerLabel={`Minimum ${model.minimum_capital_requirement_percent}%`}
                  height={280} />
      )}

      {model.groups.map(table)}
    </div>
  );
}

export default ReportsTab;
