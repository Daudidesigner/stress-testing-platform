import { useEffect, useMemo, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import axios from 'axios';
import { useReportingRound } from '../RoundContext';

const API_URL = import.meta.env.VITE_API_URL;

const GROUP_ORDER = ['Capital', 'Shock 1', 'Shock 2', 'Shock 3', 'Shock 4',
  'Reporting', 'Interest Rate', 'Interest Rate 1', 'Interest Rate 2',
  'FX Risk', 'FX Risk 1', 'FX Risk 2', 'FX Risk 3', 'Income Risk',
  'Liquidity', 'Contagion', 'Ratings', 'Scenario'];

const GROUP_TITLES = {
  'Capital': 'Capital Assumptions (apply to all shocks)',
  'Shock 1': 'Shock 1 — Underprovisioning',
  'Shock 2': 'Shock 2 — Proportional Increase in NPLs',
  'Shock 3': 'Shock 3 — Sectoral Shocks to NPLs',
  'Shock 4': 'Shock 4 — Large Exposures',
  'Reporting': 'Reporting — Part-Period Factor',
  'Interest Rate': 'Interest Rate Risk — Shared',
  'Interest Rate 1': 'Interest Rate Shock 1 — Parallel Shift',
  'Interest Rate 2': 'Interest Rate Shock 2 — Change in Curve Shape',
  'FX Risk': 'FX Risk — Scenario Selection',
  'FX Risk 1': 'FX Risk Shock 1 — Depreciation of the Shilling',
  'FX Risk 2': 'FX Risk Shock 2 — Appreciation of the Shilling',
  'FX Risk 3': 'FX Risk Shock 3 — Mixed FX Rate Move',
  'Income Risk': 'Income Risk — Lost Income on New NPLs',
  'Liquidity': 'Liquidity Risk — Withdrawals and Asset Availability',
  'Contagion': 'Contagion — Interbank Test',
  'Ratings': 'Ratings — Regime and Probability-of-Default Scale',
  'Scenario': 'Scenario — Which Shocks Are Carried Over',
};

const GROUP_SUBTITLES = {
  'Capital': 'Applied to every shock scenario.',
  'Shock 1': 'Tests whether provisions held reach the regulatory minimum.',
  'Shock 2': 'A flat percentage increase in NPLs.',
  'Shock 3': 'Per-sector percentages of performing loans becoming non-performing.',
  'Shock 4': 'The largest exposures default, net of realised credit support.',
  'Interest Rate': 'Weighted average rates and bond parameters, used by both interest rate shocks.',
  'Interest Rate 1': 'A parallel shift in Tz rates, applied to every repricing bucket.',
  'Interest Rate 2': 'A change in the shape of the yield curve. The engine interpolates the buckets between these three.',
  'FX Risk': 'Which FX shock is carried into the combined scenario. The platform shows all three.',
  'FX Risk 1': 'A depreciation applied to each net open position, with the indirect effect through foreign-currency loans.',
  'FX Risk 2': 'Direct effects only — an appreciation is assumed to have no credit-quality effect.',
  'FX Risk 3': 'Depreciation in some currencies, appreciation in others. Negative values are allowed.',
  'Income Risk': 'The rate the income lost on new NPLs is valued at. The NPLs themselves come from the credit, interest rate and FX shocks.',
  'Liquidity': 'The share of each deposit class withdrawn per day, and how much of the asset base can be raised in a day. The selective run scales its rate between the minimum (safest bank) and maximum (least safe).',
  'Contagion': 'In the interbank contagion test, each iteration’s capital loss moves RWA by this share of it.',
  'Ratings': 'Which indicator set grades the banks, and the probability of default each 1–5 grade maps to. The thresholds and weights that turn ratios into grades are on the Ratings & PDs page.',
  'Scenario': 'The one shock from each risk area that is carried into the combined scenario. The platform shows every shock and marks the selected ones; the Income Risk tab consumes them.',
};

// Assumptions that must carry a value; everything else may be left blank.
const MANDATORY = new Set([
  'minimum_capital_requirement',
  'shock2_basis',
  'shock4_num_exposures',
]);

function parseOptions(options) {
  if (!options) return null;
  return options.split(';').map(part => {
    const [value, ...rest] = part.split('=');
    return { value: Number(value), label: rest.join('=') };
  });
}

function AssumptionsTab() {
  const navigate = useNavigate();
  const [assumptions, setAssumptions] = useState([]);
  const [saved, setSaved] = useState({});
  const [values, setValues] = useState({});
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);
  const [saveState, setSaveState] = useState(null);   // 'saving' | 'saved' | 'error'
  const [problems, setProblems] = useState([]);

  const { round, current } = useReportingRound();

  useEffect(() => {
    if (!round) return undefined;
    // `live` stops a slow response for a previous round overwriting this one.
    let live = true;
    setLoading(true);
    setError(null);
    setSaveState(null);
    setProblems([]);
    axios.get(`${API_URL}/api/assumptions`, { params: { round } })
      .then(res => {
        if (!live) return;
        const data = Array.isArray(res.data) ? res.data : [];
        const initial = {};
        // A blank cell in the source is null, not 0, and must stay empty here.
        data.forEach(a => {
          initial[a.assumption_name] =
            a.assumption_value === null || a.assumption_value === undefined
              ? '' : String(a.assumption_value);
        });
        setAssumptions(data);
        setSaved(initial);
        setValues(initial);
        setLoading(false);
      })
      .catch(err => {
        if (!live) return;
        setError(err.response?.data?.error || err.message);
        setLoading(false);
      });
    return () => { live = false; };
  }, [round]);

  const handleChange = (name, value) => {
    setValues(prev => ({ ...prev, [name]: value }));
    setSaveState(null);
  };

  const dirtyNames = useMemo(
    () => Object.keys(values).filter(k => values[k] !== saved[k]),
    [values, saved],
  );

  // Client-side bounds check, so obvious mistakes are caught before the round trip.
  const fieldErrors = useMemo(() => {
    const errors = {};
    assumptions.forEach(a => {
      const raw = values[a.assumption_name];
      if (raw === undefined || raw.trim() === '') {
        // Blank is a legitimate value for a percentage, as in the source sheet.
        if (MANDATORY.has(a.assumption_name)) {
          errors[a.assumption_name] = 'Cannot be blank';
        }
        return;
      }
      const num = Number(raw);
      if (Number.isNaN(num)) errors[a.assumption_name] = 'Must be a number';
      else if (num < a.min_value || num > a.max_value) {
        errors[a.assumption_name] = `Must be between ${a.min_value} and ${a.max_value}`;
      }
    });
    return errors;
  }, [assumptions, values]);

  const hasErrors = Object.keys(fieldErrors).length > 0;

  const handleSave = async () => {
    setSaveState('saving');
    setProblems([]);
    // Send only what changed, so a save cannot rewrite untouched assumptions.
    const payload = {};
    dirtyNames.forEach(name => {
      const raw = values[name];
      // Send null, not 0, so an emptied cell is stored as blank.
      payload[name] = raw === undefined || raw.trim() === '' ? null : Number(raw);
    });
    if (Object.keys(payload).length === 0) {
      setSaveState(null);
      return;
    }
    try {
      // The round travels as a query param: the body is the flat name->value
      // map the API validates against assumption names.
      await axios.post(`${API_URL}/api/assumptions`, payload, { params: { round } });
      setSaved(prev => ({ ...prev, ...Object.fromEntries(
        dirtyNames.map(n => [n, values[n]])) }));
      setSaveState('saved');
    } catch (e) {
      setProblems(e.response?.data?.problems || [e.response?.data?.error || e.message]);
      setSaveState('error');
    }
  };

  const handleReset = () => {
    setValues(saved);
    setSaveState(null);
    setProblems([]);
  };

  if (loading) return <p>Loading assumptions...</p>;
  if (error) return <p>Error: {error}</p>;

  return (
    <div>
      <div className="page-header">
        <div>
          <h2>Assumptions</h2>
          <p>
            Bank of Tanzania credit risk shock parameters. Edit and save, then run the
            stress test to see the effect.
          </p>
        </div>
        <div style={{ display: 'flex', gap: '10px' }}>
          <button className="btn-ghost" onClick={handleReset} disabled={dirtyNames.length === 0}>
            Reset
          </button>
          <button
            className="btn-primary"
            onClick={handleSave}
            disabled={saveState === 'saving' || hasErrors || dirtyNames.length === 0}
          >
            {saveState === 'saving'
              ? 'Saving...'
              : dirtyNames.length
                ? `Save ${dirtyNames.length} change${dirtyNames.length > 1 ? 's' : ''}`
                : 'Saved'}
          </button>
        </div>
      </div>

      {saveState === 'saved' && (
        <div className="banner ok">
          ✓ Assumptions saved for the {current?.label || 'selected round'}. The stress test now uses these values.
          <button
            className="btn-ghost"
            style={{ marginLeft: '12px', padding: '4px 10px' }}
            onClick={() => navigate('/credit-risk')}
          >
            Run stress test →
          </button>
        </div>
      )}

      {saveState === 'error' && (
        <div className="banner bad">
          Nothing was saved:
          <ul>{problems.map((p, i) => <li key={i}>{p}</li>)}</ul>
        </div>
      )}

      {hasErrors && (
        <div className="banner bad">
          Fix the highlighted fields before saving.
        </div>
      )}

      {GROUP_ORDER.map(group => {
        const items = assumptions
          .filter(a => a.shock_group === group)
          .sort((a, b) => a.display_order - b.display_order);
        if (!items.length) return null;

        return (
          <div key={group}>
            <div className="section-title">{GROUP_TITLES[group]}</div>
            <div className="section-subtitle">{GROUP_SUBTITLES[group]}</div>
            <div className="input-panel">
              <div className="assumption-grid">
                {items.map(a => {
                  const name = a.assumption_name;
                  const options = parseOptions(a.options);
                  const fieldError = fieldErrors[name];
                  const isDirty = dirtyNames.includes(name);

                  return (
                    <div
                      key={name}
                      className={`assumption-field${isDirty ? ' dirty' : ''}`
                        + `${fieldError ? ' invalid' : ''}`}
                    >
                      <label htmlFor={name}>{a.description}</label>
                      <div className="assumption-input">
                        {options ? (
                          <select
                            id={name}
                            value={values[name] ?? ''}
                            onChange={e => handleChange(name, e.target.value)}
                          >
                            {options.map(o => (
                              <option key={o.value} value={String(o.value)}>
                                {o.value} — {o.label}
                              </option>
                            ))}
                          </select>
                        ) : (
                          <input
                            id={name}
                            type="number"
                            step="0.1"
                            min={a.min_value}
                            max={a.max_value}
                            value={values[name] ?? ''}
                            onChange={e => handleChange(name, e.target.value)}
                          />
                        )}
                        <span className="assumption-unit">{a.unit}</span>
                      </div>
                      {fieldError ? (
                        <div className="assumption-hint error">{fieldError}</div>
                      ) : (
                        <div className="assumption-hint">
                          Allowed {a.min_value}–{a.max_value}
                          {isDirty ? ` · was ${saved[name] === '' ? 'blank' : saved[name]}` : ''}
                        </div>
                      )}
                    </div>
                  );
                })}
              </div>
            </div>
          </div>
        );
      })}

    </div>
  );
}

export default AssumptionsTab;
