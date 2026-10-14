import { useEffect, useMemo, useState } from 'react';
import axios from 'axios';
import { useReportingRound } from '../RoundContext';
import { BarChart } from '../components/Charts';
import { Banner, KpiCard, KpiGrid, LoadingState } from '../components/Ui';
import { formatUnit } from '../lib/format';

const API_URL = import.meta.env.VITE_API_URL;
const DEFAULT_COLUMNS = ['ALL', 'DOMESTIC', 'FOREIGN', 'EAC'];

function ContagionTab() {
  const { round } = useReportingRound();
  const [model, setModel] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);
  const [columns, setColumns] = useState(DEFAULT_COLUMNS);
  const [columnQuery, setColumnQuery] = useState('');

  useEffect(() => {
    if (!round) return undefined;
    let live = true;
    setLoading(true);
    setError(null);
    axios.get(`${API_URL}/api/contagion/model-shocks`, { params: { columns: '*', round } })
      .then(res => { if (live) { setModel(res.data); setLoading(false); } })
      .catch(err => {
        if (!live) return;
        setError(err.response?.data?.error || err.message);
        setLoading(false);
      });
    return () => { live = false; };
  }, [round]);

  const groups = useMemo(() => {
    const by = {};
    (model?.groups || []).forEach(g => { by[g.shock] = g; });
    return by;
  }, [model]);

  const bankColumns = useMemo(
    () => (model?.available_columns || [])
      .filter(c => c.column_group === 'bank').map(c => c.column_key),
    [model]);

  const impact = model?.diagnostics?.impact_ratio;
  const iterations = model?.diagnostics?.iterations || [];

  const matrix = groups.contagion_matrix;
  const capital = groups.contagion_capital;
  const row = (block, n) => block?.rows?.find(r => r.row_number === n);
  const capRow = row(capital, 143);
  const carRow = row(capital, 145);
  const lowCarRow = row(capital, 215);

  const totalRow = row(matrix, 142);
  const lenderTotals = (totalRow && bankColumns.length)
    ? bankColumns
        .map(k => ({ label: k, value: totalRow.values?.[k] }))
        .filter(r => r.value !== null && r.value !== undefined && r.value !== 0)
        .sort((a, b) => a.value - b.value)
        .slice(0, 16)
    : [];

  if (loading) return <LoadingState message="Running the interbank test…" />;
  if (error) return <Banner kind="bad" title="Error:">{error}</Banner>;
  if (!model) return null;

  const choices = (model.available_columns || [])
    .filter(c => c.column_key.toLowerCase().includes(columnQuery.trim().toLowerCase()))
    .filter(c => c.column_group === 'bank' || c.column_group === 'aggregate')
    .slice(0, 24);

  const page = (block) => {
    if (!block) return null;
    const visibleRows = block.rows.filter(r => {
      const v = r.values?.[columns[0]];
      return v !== null && v !== undefined;
    });
    return (
      <div className="data-table-wrapper sticky-table" style={{ marginBottom: '24px' }}>
        <table>
          <caption className="sr-only">{block.title}</caption>
          <thead>
            <tr>
              <th style={{ minWidth: '240px' }}>Counterparty / line</th>
              {columns.map(k => <th key={k} style={{ textAlign: 'right' }}>{k}</th>)}
            </tr>
          </thead>
          <tbody>
            {visibleRows.map(r => (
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
      </div>
    );
  };

  return (
    <div>
      <div className="page-header">
        <div>
          <h2>Contagion Risk</h2>
          <p>
            The interbank test on the <strong>reported</strong> net
            large-exposure matrix — the same basis the Scenario tab's step 4
            runs on.
          </p>
        </div>
      </div>

      <Banner kind="note" title="How the test is run.">
        The cascade runs on each institution's reported net exposures.
        Counterparties are paired by name, so a bank is charged only against
        the institutions that actually owe it: banks unable to absorb their
        share fail in the first round, and each further round charges the
        survivors the losses on their failed counterparties until no new bank
        fails.
      </Banner>

      <KpiGrid>
        <KpiCard label="Banks already failed" value={iterations.length ? (iterations[0].failed_entering || []).length : 0}
                 sub="Entering the first iteration, before shocks" />
        <KpiCard label="Iterations run" value={iterations.length}
                 sub={model.diagnostics?.converged ? 'Settled — no new failures' : 'Stopped at the cap'} />
        <KpiCard label="Impact on RWA / capital" value={formatUnit(impact, '%')}
                 sub="Share of each round's loss that moves RWA" />
      </KpiGrid>

      <div className="section-title">Exposures charged to each lender</div>
      <div className="section-subtitle">
        Column totals of the reported matrix: what each bank would lose if
        every counterparty that owes it failed (negative = owed).
      </div>
      <BarChart title="Net amounts owed, by lender" rows={lenderTotals} unit=""
                height={340} />

      <div className="section-title">The reported matrix</div>
      <div className="section-subtitle">
        One row per counterparty; a negative cell is an amount it owes the
        column's bank.
      </div>
      {page(matrix)}

      <div className="section-title">Capital before the cascade</div>
      <div className="section-subtitle">
        Opening positions: reported capital, RWA and CAR, and the lowest
        capital after the first round of failures.
      </div>
      <div className="data-table-wrapper" style={{ marginBottom: '24px' }}>
        <table>
          <thead>
            <tr>
              <th style={{ minWidth: '240px' }}>Line</th>
              {columns.map(k => <th key={k} style={{ textAlign: 'right' }}>{k}</th>)}
            </tr>
          </thead>
          <tbody>
            {[capRow, row(capital, 144), carRow, row(capital, 213), row(capital, 214), lowCarRow]
              .filter(Boolean)
              .map(r => (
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
      </div>

      <div className="table-toolbar">
        <input className="table-search" type="search" placeholder="Add an institution…"
               value={columnQuery} onChange={e => setColumnQuery(e.target.value)} />
        <button className="btn-ghost" onClick={() => setColumns(DEFAULT_COLUMNS)}>Aggregates only</button>
        <span className="toolbar-count">{columns.length} shown</span>
      </div>
      <div style={{ display: 'flex', flexWrap: 'wrap', gap: '6px', marginBottom: '20px' }}>
        {choices.map(c => {
          const active = columns.includes(c.column_key);
          return (
            <button key={c.column_key} className="btn-ghost" aria-pressed={active}
                    onClick={() => setColumns(prev => prev.includes(c.column_key)
                      ? (prev.length === 1 ? prev : prev.filter(k => k !== c.column_key))
                      : [...prev, c.column_key])}>
              {c.column_key}
            </button>
          );
        })}
      </div>

      {iterations.length > 0 && (
        <>
          <div className="section-title">The cascade</div>
          <div className="section-subtitle">
            Each iteration writes off the newly failed counterparties' owed
            amounts and moves RWA by the impact ratio.
          </div>
          <div className="data-table-wrapper">
            <table>
              <thead>
                <tr>
                  <th>Iteration</th>
                  <th>New failures</th>
                  <th style={{ textAlign: 'right' }}>Capital after (ALL)</th>
                  <th style={{ textAlign: 'right' }}>CAR after (ALL)</th>
                </tr>
              </thead>
              <tbody>
                {iterations.map(it => (
                  <tr key={it.iteration} className="data-row">
                    <td>{it.iteration}</td>
                    <td>{it.new_failures?.length ? it.new_failures.join(', ') : '—'}</td>
                    <td style={{ textAlign: 'right' }}>{formatUnit(it.capital?.ALL, '')}</td>
                    <td style={{ textAlign: 'right' }}>{formatUnit(it.car?.ALL, '%')}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </>
      )}
      <p className="report-note" style={{ marginTop: '12px' }}>
        The cascade starts from banks that have already failed; before the
        macro shocks none have, so this run settles immediately. The combined
        scenario's step 4 shows the cascade from the post-shock position.
      </p>
    </div>
  );
}

export default ContagionTab;
