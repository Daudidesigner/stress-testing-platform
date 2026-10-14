import { useCallback, useEffect, useMemo, useState } from 'react';
import axios from 'axios';
import { useReportingRound } from '../RoundContext';
import { Banner, LoadingState } from '../components/Ui';
import { formatUnit } from '../lib/format';

const API_URL = import.meta.env.VITE_API_URL;
const DEFAULT_COLUMNS = ['ALL', 'DOMESTIC', 'FOREIGN', 'EAC'];

const VIEWS = [
  ['part_j_ratios', 'Selected ratios'],
  ['part_j_ratings', 'Ratings'],
  ['part_j_pds', 'Probabilities of default'],
];

const WEIGHT_FIELDS = [
  ['w_cael_class', 'CAEL cl.'],
  ['w_cael_overall', 'CAEL ovr.'],
  ['w_fsi_class', 'FSI cl.'],
  ['w_fsi_overall', 'FSI ovr.'],
];

const REGIMES = [[0, 'BOT CAEL'], [1, 'Core FSI'], [2, 'Both']];
const GRADE_LABELS = { 5: '5 (riskiest)', 4: '4', 3: '3', 2: '2', 1: '1 (safest)' };

function RatingsTab() {
  const { round } = useReportingRound();
  const [model, setModel] = useState(null);
  const [policy, setPolicy] = useState(null);
  const [draft, setDraft] = useState(null);
  const [dirty, setDirty] = useState(() => new Set());
  const [saveState, setSaveState] = useState({ busy: false, problems: [], warnings: [], saved: false });
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);
  const [view, setView] = useState('part_j_ratios');
  const [columns, setColumns] = useState(DEFAULT_COLUMNS);

  const applyPolicy = useCallback((pol) => {
    setPolicy(pol);
    setDraft({
      regime: pol.regime_key ?? 0,
      pd_scale: Object.fromEntries(
        [5, 4, 3, 2, 1].map(g => [g, String(pol.pd_scale?.[g] ?? '')])),
      rows: Object.fromEntries(pol.rows.map(r => [r.excel_row, {
        t1: r.t1 ?? '', t2: r.t2 ?? '', t3: r.t3 ?? '', t4: r.t4 ?? '',
        w_cael_class: r.w_cael_class ?? '',
        w_cael_overall: r.w_cael_overall ?? '',
        w_fsi_class: r.w_fsi_class ?? '',
        w_fsi_overall: r.w_fsi_overall ?? '',
        applies_cael: r.applies_cael, applies_fsi: r.applies_fsi,
        applies_both: r.applies_both,
      }])),
    });
    setDirty(new Set());
    // Keep a "Saved" confirmation visible through the reload a save triggers;
    // the next edit clears it.
    setSaveState(s => ({ busy: false, problems: [], warnings: [], saved: s.saved }));
  }, []);

  const load = useCallback(() => {
    if (!round) return undefined;
    let live = true;
    setLoading(true);
    setError(null);
    Promise.all([
      axios.get(`${API_URL}/api/scenario/model-shocks`, { params: { columns: '*', round } }),
      axios.get(`${API_URL}/api/ratings-policy`, { params: { round } }),
    ])
      .then(([scenario, pol]) => {
        if (!live) return;
        setModel(scenario.data);
        applyPolicy(pol.data);
        setLoading(false);
      })
      .catch(err => {
        if (!live) return;
        setError(err.response?.data?.error || err.message);
        setLoading(false);
      });
    return () => { live = false; };
  }, [round, applyPolicy]);

  useEffect(() => load(), [load]);

  const setField = (excelRow, field, value) => {
    setDraft(d => ({ ...d, rows: { ...d.rows, [excelRow]: { ...d.rows[excelRow], [field]: value } } }));
    setDirty(prev => new Set(prev).add(`${excelRow}:${field}`));
    setSaveState(s => ({ ...s, saved: false }));
  };

  const setScalar = (key, value) => {
    setDraft(d => ({ ...d, [key]: value }));
    setDirty(prev => new Set(prev).add(key));
    setSaveState(s => ({ ...s, saved: false }));
  };

  const setPd = (grade, value) => {
    setDraft(d => ({ ...d, pd_scale: { ...d.pd_scale, [grade]: value } }));
    setDirty(prev => new Set(prev).add(`pd:${grade}`));
    setSaveState(s => ({ ...s, saved: false }));
  };

  const totals = useMemo(() => {
    if (!draft || !policy) return { cael: 0, fsi: 0 };
    const number = v => (v === '' || v === null || v === undefined ? 0 : Number(v) || 0);
    let cael = 0, fsi = 0;
    policy.rows.forEach(r => {
      const row = draft.rows[r.excel_row];
      cael += number(row.w_cael_overall);
      fsi += number(row.w_fsi_overall);
    });
    return { cael, fsi };
  }, [draft, policy]);

  const save = () => {
    if (!policy) return;
    const rows = policy.rows
      .filter(r => [...dirty].some(k => k.startsWith(`${r.excel_row}:`)))
      .map(r => {
        const row = draft.rows[r.excel_row];
        const out = { excel_row: r.excel_row };
        ['t1', 't2', 't3', 't4'].forEach(f => {
          if (dirty.has(`${r.excel_row}:${f}`)) out[f] = row[f] === '' ? null : Number(row[f]);
        });
        WEIGHT_FIELDS.forEach(([f]) => {
          if (dirty.has(`${r.excel_row}:${f}`)) out[f] = row[f] === '' ? null : Number(row[f]);
        });
        ['applies_cael', 'applies_fsi', 'applies_both'].forEach(f => {
          if (dirty.has(`${r.excel_row}:${f}`)) out[f] = row[f];
        });
        return out;
      });
    const payload = { rows };
    if (dirty.has('regime')) payload.regime = draft.regime;
    if ([...dirty].some(k => k.startsWith('pd:'))) {
      payload.pd_scale = Object.fromEntries(
        [5, 4, 3, 2, 1].map(g => [String(g), Number(draft.pd_scale[g]) || 0]));
    }
    setSaveState({ busy: true, problems: [], warnings: [], saved: false });
    axios.put(`${API_URL}/api/ratings-policy`, payload, { params: { round } })
      .then(res => {
        setSaveState({ busy: false, problems: [], warnings: res.data.warnings || [], saved: true });
        load();
      })
      .catch(err => {
        const data = err.response?.data || {};
        setSaveState({
          busy: false,
          problems: data.problems || [data.error || err.message],
          warnings: data.warnings || [],
          saved: false,
        });
      });
  };

  const block = useMemo(
    () => model?.groups?.find(g => g.shock === view) || null, [model, view]);
  const bankChoices = useMemo(
    () => (model?.available_columns || []).map(c => c.column_key), [model]);

  if (loading) return <LoadingState message="Running the ratings chain…" />;
  if (error) return <Banner kind="bad" title="Error:">{error}</Banner>;
  if (!model || !policy || !draft) return null;

  const weightOk = Math.abs(totals.cael - 100) < 0.01 && Math.abs(totals.fsi - 100) < 0.01;

  let lastPart = null;
  const tableRows = [];
  (block?.rows || []).forEach(r => {
    if (r.part && r.part !== lastPart) {
      lastPart = r.part;
      tableRows.push(
        <tr key={`part-${r.part}`} className="section-row">
          <td colSpan={columns.length + 1}>
            <span className="section-row-label">{r.part}</span>
          </td>
        </tr>
      );
    }
    tableRows.push(
      <tr key={r.row_number} className="data-row">
        <td>{r.label}</td>
        {columns.map(k => (
          <td key={k} style={{ textAlign: 'right' }}>
            {formatUnit(r.values?.[k], r.unit)}
          </td>
        ))}
      </tr>
    );
  });

  return (
    <div>
      <div className="page-header">
        <div>
          <h2>Ratings &amp; probabilities of default</h2>
          <p>
            Every ratio, its 1–5 grade and its probability of default —
            before the shocks, after them, and the change.
          </p>
        </div>
        <div style={{ display: 'flex', gap: '10px', alignItems: 'center' }}>
          {dirty.size > 0 && (
            <span className="toolbar-count">{dirty.size} unsaved change{dirty.size === 1 ? '' : 's'}</span>
          )}
          <button className="btn-ghost" disabled={!dirty.size || saveState.busy}
                  onClick={() => applyPolicy(policy)}>
            Discard
          </button>
          <button className="btn-primary" disabled={!dirty.size || saveState.busy}
                  onClick={save}>
            {saveState.busy ? 'Saving…' : 'Save policy'}
          </button>
        </div>
      </div>

      {saveState.problems.length > 0 && (
        <div className="banner bad">
          <strong>Nothing was saved.</strong>
          <ul>{saveState.problems.map((p, i) => <li key={i}>{p}</li>)}</ul>
        </div>
      )}
      {saveState.saved && (
        <div className="banner ok">
          <strong>Saved.</strong> The engines pick the new policy up on their
          next run — reopen a tab or re-run the stress test.
          {saveState.warnings.length > 0 && (
            <ul>{saveState.warnings.map((w, i) => <li key={i}>{w}</li>)}</ul>
          )}
        </div>
      )}

      <div className="section-title">The ratings policy</div>
      <div className="section-subtitle">
        Each ratio's four thresholds, its CAEL and Core-FSI weights, and the
        regimes it applies under. The rating direction is fixed by the
        methodology and is not edited here. The two <em>overall</em> weight
        sets must total 100.
      </div>

      <div className="input-panel">
        <div className="input-row" style={{ marginBottom: '14px' }}>
          <label className="input-field">
            <span style={{ fontSize: '12px', fontWeight: 600, color: '#374151' }}>Regime</span>
            <select className="table-select" value={draft.regime}
                    onChange={e => setScalar('regime', Number(e.target.value))}>
              {REGIMES.map(([value, label]) => (
                <option key={value} value={value}>{label}</option>
              ))}
            </select>
          </label>
          {[5, 4, 3, 2, 1].map(g => (
            <label key={g} className="input-field">
              <span style={{ fontSize: '12px', fontWeight: 600, color: '#374151' }}>
                PD {GRADE_LABELS[g]} %
              </span>
              <input className="table-search" style={{ width: '96px' }} type="number"
                     step="0.1" min="0" max="100"
                     value={draft.pd_scale[g]}
                     onChange={e => setPd(g, e.target.value)} />
            </label>
          ))}
          <span className={`status-pill ${weightOk ? 'pass' : 'blocked'}`}
                style={{ alignSelf: 'flex-end', marginBottom: '6px' }}>
            CAEL {totals.cael.toFixed(1)} · FSI {totals.fsi.toFixed(1)}
          </span>
        </div>

        <div style={{ overflowX: 'auto' }}>
          <table>
            <thead>
              <tr>
                <th style={{ minWidth: '260px' }}>Ratio</th>
                <th>Class</th>
                <th style={{ textAlign: 'right' }}>Beyond 5</th>
                <th style={{ textAlign: 'right' }}>Btwn 4</th>
                <th style={{ textAlign: 'right' }}>Btwn 3</th>
                <th style={{ textAlign: 'right' }}>Btwn 2</th>
                {WEIGHT_FIELDS.map(([f, label]) => (
                  <th key={f} style={{ textAlign: 'right' }}>{label}</th>
                ))}
                <th title="Applies under BOT CAEL">C</th>
                <th title="Applies under Core FSI">F</th>
                <th title="Applies under Both">B</th>
                <th>Direction</th>
              </tr>
            </thead>
            <tbody>
              {policy.rows.map(r => {
                const row = draft.rows[r.excel_row] || {};
                const cellDirty = f => dirty.has(`${r.excel_row}:${f}`);
                return (
                  <tr key={r.excel_row} className="data-row">
                    <td style={{ fontWeight: r.higher_is_better === null ? 400 : 500 }}>
                      {r.label}
                    </td>
                    <td style={{ color: '#6b7280', fontSize: '12px' }}>{r.group_name}</td>
                    {['t1', 't2', 't3', 't4'].map(f => (
                      <td key={f} style={{ textAlign: 'right' }}>
                        <input type="number" step="any"
                               className={cellDirty(f) ? 'table-search dirty' : 'table-search'}
                               style={{ width: '72px', padding: '4px 6px', textAlign: 'right',
                                        borderColor: cellDirty(f) ? '#b45309' : undefined }}
                               value={row[f] ?? ''}
                               onChange={e => setField(r.excel_row, f, e.target.value)} />
                      </td>
                    ))}
                    {WEIGHT_FIELDS.map(([f]) => (
                      <td key={f} style={{ textAlign: 'right' }}>
                        <input type="number" step="any" min="0" max="100"
                               className="table-search"
                               style={{ width: '64px', padding: '4px 6px', textAlign: 'right',
                                        borderColor: cellDirty(f) ? '#b45309' : undefined }}
                               value={row[f] ?? ''}
                               onChange={e => setField(r.excel_row, f, e.target.value)} />
                      </td>
                    ))}
                    {['applies_cael', 'applies_fsi', 'applies_both'].map(f => (
                      <td key={f} style={{ textAlign: 'center' }}>
                        <input type="checkbox" checked={!!row[f]}
                               aria-label={`${r.label} applies under ${f}`}
                               onChange={e => setField(r.excel_row, f, e.target.checked)} />
                      </td>
                    ))}
                    <td style={{ fontSize: '12px', color: '#6b7280' }}>
                      {r.higher_is_better === null ? 'not implemented'
                        : r.higher_is_better ? 'higher is better' : 'lower is better'}
                    </td>
                  </tr>
                );
              })}
            </tbody>
            <tfoot>
              <tr className="part-row">
                <td colSpan={2}>Weights must total 100 (overall sets)</td>
                <td colSpan={4} />
                <td style={{ textAlign: 'right' }}>Σ {totals.cael.toFixed(1)}</td>
                <td style={{ textAlign: 'right' }}>Σ {totals.fsi.toFixed(1)}</td>
                <td colSpan={5} />
              </tr>
            </tfoot>
          </table>
        </div>
      </div>

      <Banner kind="note" title="The baseline half is computed, not read.">
        Pre-shock figures are computed from each institution's reported data
        rather than stored, so the comparison column is always consistent with
        the round's own figures. The rating mechanics are verified separately
        against the Bank's own grades and probabilities of default
        (<code>verification/verify_ratings_logic.py</code>).
      </Banner>

      <div className="table-toolbar" style={{ marginBottom: '16px' }}>
        {VIEWS.map(([key, label]) => (
          <button key={key} className="btn-ghost" aria-pressed={view === key}
                  onClick={() => setView(key)}
                  style={view === key ? { backgroundColor: '#131b2e', color: 'white', borderColor: '#131b2e' } : undefined}>
            {label}
          </button>
        ))}
      </div>

      <div className="table-toolbar">
        <button className="btn-ghost" onClick={() => setColumns(DEFAULT_COLUMNS)}>Aggregates only</button>
        <button className="btn-ghost"
                onClick={() => setColumns(bankChoices.length ? bankChoices : DEFAULT_COLUMNS)}>
          Select all
        </button>
        <span className="toolbar-count">
          {block?.rows?.length || 0} line items × {columns.length} institutions
        </span>
      </div>

      <div className="table-toolbar">
        {bankChoices.slice(0, 40).map(k => {
          const active = columns.includes(k);
          return (
            <button key={k} className="btn-ghost" aria-pressed={active}
                    onClick={() => setColumns(prev => prev.includes(k)
                      ? (prev.length === 1 ? prev : prev.filter(x => x !== k))
                      : [...prev, k])}>
              {k}
            </button>
          );
        })}
      </div>

      <div className="data-table-wrapper sticky-table">
        <table>
          <caption className="sr-only">{block?.title}</caption>
          <thead>
            <tr>
              <th style={{ minWidth: '340px' }}>Line item</th>
              {columns.map(k => <th key={k} style={{ textAlign: 'right' }}>{k}</th>)}
            </tr>
          </thead>
          <tbody>{tableRows}</tbody>
        </table>
      </div>
    </div>
  );
}

export default RatingsTab;
