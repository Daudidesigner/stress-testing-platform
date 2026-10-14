// Hand-rolled SVG charts: no dependency, fully themed by the CSS tokens, and
// accessible (each chart carries a title and a text alternative).

import { formatUnit } from '../lib/format';

export function BarChart({ title, rows, unit = '%', max, height = 220,
                          marker, markerLabel }) {
  // rows: [{label, value}] - horizontal bars, one per row.
  const data = (rows || []).filter(r => r && r.value !== null && r.value !== undefined);
  if (!data.length) return <p className="chart-empty">No data to chart.</p>;
  const width = 640;
  const left = 120;
  const right = 56;
  const barH = Math.min(22, Math.max(10, Math.floor((height - 24) / data.length) - 4));
  const plotW = width - left - right;
  const hi = max ?? Math.max(...data.map(d => Math.abs(d.value)), 0.0001);
  const chartH = data.length * (barH + 6) + 24;
  const zeroX = left;

  return (
    <figure className="chart">
      <figcaption>{title}</figcaption>
      <svg viewBox={`0 0 ${width} ${chartH}`} role="img"
           aria-label={`${title}. Values in ${unit === '%' ? 'percent' : 'the table unit'}.`}>
        <title>{title}</title>
        {marker !== undefined && marker !== null && (
          <g>
            <line x1={zeroX + (marker / hi) * plotW} x2={zeroX + (marker / hi) * plotW}
                  y1="16" y2={chartH - 4} className="chart-marker" />
            <text x={zeroX + (marker / hi) * plotW + 4} y="13" className="chart-marker-label">
              {markerLabel || formatUnit(marker, unit)}
            </text>
          </g>
        )}
        {data.map((d, i) => {
          const y = 18 + i * (barH + 6);
          const w = Math.max(1, (Math.abs(d.value) / hi) * plotW);
          const breach = marker !== undefined && marker !== null && d.value < marker;
          return (
            <g key={d.label}>
              <text x="0" y={y + barH * 0.72} className="chart-label">{d.label}</text>
              <rect x={zeroX} y={y} width={w} height={barH} rx="3"
                    className={breach ? 'chart-bar breach' : 'chart-bar'} />
              <text x={zeroX + w + 5} y={y + barH * 0.72} className="chart-value">
                {formatUnit(d.value, unit)}
              </text>
            </g>
          );
        })}
      </svg>
    </figure>
  );
}

export function Sparkline({ values, width = 120, height = 28, label }) {
  const data = (values || []).filter(v => v !== null && v !== undefined);
  if (data.length < 2) return null;
  const lo = Math.min(...data);
  const hi = Math.max(...data);
  const span = hi - lo || 1;
  const points = data.map((v, i) =>
    `${(i / (data.length - 1)) * (width - 2) + 1},${height - 2 - ((v - lo) / span) * (height - 6)}`
  ).join(' ');
  return (
    <svg viewBox={`0 0 ${width} ${height}`} className="sparkline" role="img"
         aria-label={label || 'Trend'}>
      <polyline points={points} />
    </svg>
  );
}
