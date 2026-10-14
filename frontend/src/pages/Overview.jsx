import { useEffect, useMemo, useState } from 'react';
import { Link } from 'react-router-dom';
import axios from 'axios';
import { useReportingRound } from '../RoundContext';
import { BarChart } from '../components/Charts';
import { KpiCard, KpiGrid, Banner, LoadingState } from '../components/Ui';
import { formatDate, formatUnit } from '../lib/format';

const API_URL = import.meta.env.VITE_API_URL;

const LINKS = [
  ['/credit-risk', 'Credit Risk', 'Four asset-quality shocks, per bank'],
  ['/interest-rate', 'Interest Rate Risk', 'Repricing-gap and bond impacts'],
  ['/fx-risk', 'FX Risk', 'Depreciation, appreciation and mixed moves'],
  ['/income-risk', 'Income Risk', 'Lost income on the new NPLs'],
  ['/liquidity-risk', 'Liquidity Risk', 'Five-day simple and flight-to-safety tests'],
  ['/contagion-risk', 'Contagion Risk', 'Interbank exposures and the failure cascade'],
  ['/scenario', 'Scenario', 'Every selected shock combined, with the ratings chain'],
  ['/ratings', 'Ratings & PDs', 'Selected ratios, CAEL grades and probabilities of default'],
  ['/reports', 'Reports', 'The presentation tables, live from the engines'],
];

function block(model, key) {
  return model?.groups?.find(g => g.shock === key) || null;
}

function row(blockData, rowNumber) {
  return blockData?.rows?.find(r => r.row_number === rowNumber) || null;
}

function Overview() {
  const { round, current } = useReportingRound();
  const [model, setModel] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);

  useEffect(() => {
    if (!round) return undefined;
    let live = true;
    setLoading(true);
    setError(null);
    axios.get(`${API_URL}/api/scenario/model-shocks`, { params: { columns: '*', round } })
      .then(res => { if (live) { setModel(res.data); setLoading(false); } })
      .catch(err => {
        if (!live) return;
        setError(err.response?.data?.error || err.message);
        setLoading(false);
      });
    return () => { live = false; };
  }, [round]);

  const banks = useMemo(() => {
    const list = (model?.available_columns || [])
      .filter(c => c.column_group === 'bank')
      .map(c => c.column_key);
    return list;
  }, [model]);

  if (loading) return <LoadingState message="Running the combined scenario…" />;
  if (error) return <Banner kind="bad" title="Error:">{error}</Banner>;
  if (!model) return null;

  const minCar = model.minimum_capital_requirement_percent;
  const step1 = block(model, 'step1');
  const regcap = block(model, 'regcap');
  const step4 = block(model, 'step4');
  const carPre = row(step1, 94)?.values?.ALL;
  const carPost = row(step1, 95)?.values?.ALL;
  const carAll = row(regcap, 198)?.values?.ALL;
  const shortfall = row(regcap, 203)?.values?.ALL;
  const failed = row(step4, 244)?.values?.ALL;
  const carRow = row(regcap, 198);

  const carByBank = banks
    .map(k => ({ label: k, value: carRow?.values?.[k] }))
    .filter(r => r.value !== null && r.value !== undefined)
    .sort((a, b) => a.value - b.value)
    .slice(0, 18);

  return (
    <div>
      <div className="page-header">
        <div>
          <h2>Overview</h2>
          <p>
            {current ? `${current.label} — as at ${formatDate(model.reporting_date)}` : formatDate(model.reporting_date)},
            over a {step1?.month_count}-month reporting period.
          </p>
        </div>
      </div>

      <KpiGrid>
        <KpiCard label="System CAR, pre-shock" value={formatUnit(carPre, '%')}
                 sub={`Minimum ${minCar}%`}
                 tone={carPre !== null && carPre !== undefined && carPre < minCar ? 'breach' : 'neutral'} />
        <KpiCard label="System CAR, post-shock" value={formatUnit(carPost, '%')}
                 sub={`After every adjustment: ${formatUnit(carAll, '%')}`}
                 tone={carAll !== null && carAll !== undefined && carAll < minCar ? 'breach' : 'pass'} />
        <KpiCard label="Banks failing the shocks" value={failed === null || failed === undefined ? '—' : Math.round(failed)}
                 sub="Capital below zero after all adjustments" />
        <KpiCard label="Capital shortfall" value={shortfall === null || shortfall === undefined ? '—' : `${formatUnit(shortfall, '')} bn`}
                 sub="Top-up needed to meet the minimum" />
      </KpiGrid>

      <Banner kind="note" title="Every number comes from the engines.">
        Every figure is computed by the platform's own engines — the charts
        and cards here read the same results the risk tabs show, so nothing on
        this page can disagree with them.
      </Banner>

      <div className="section-title">Post-shock CAR, weakest banks first</div>
      <div className="section-subtitle">
        Capital after every adjustment over RWA, against the {minCar}% minimum.
      </div>
      <BarChart title="Capital adequacy ratio after all adjustments" rows={carByBank}
                unit="%" marker={minCar} markerLabel={`Minimum ${minCar}%`} />

      <div className="section-title">The model, area by area</div>
      <div className="section-subtitle">
        Each tab covers one area of the assessment; the reports assemble them.
      </div>
      <div className="overview-links">
        {LINKS.map(([to, title, sub]) => (
          <Link key={to} to={to} className="link-card">
            <div className="link-card-title">{title}</div>
            <div className="link-card-sub">{sub}</div>
          </Link>
        ))}
      </div>
    </div>
  );
}

export default Overview;
