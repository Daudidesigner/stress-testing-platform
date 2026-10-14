// The small shared pieces every page uses: KPI cards, banners, loading and
// empty states.

export function KpiCard({ label, value, sub, tone }) {
  return (
    <div className="kpi-card">
      <div className="kpi-label">{label}</div>
      <div className="kpi-value">{value}</div>
      {sub ? <div className={`kpi-sub ${tone || 'neutral'}`}>{sub}</div> : null}
    </div>
  );
}

export function KpiGrid({ children }) {
  return <div className="kpi-grid">{children}</div>;
}

export function Banner({ kind = 'note', title, children }) {
  return (
    <div className={`banner ${kind}`}>
      {title ? <strong>{title}</strong> : null}
      {title ? ' ' : null}
      {children}
    </div>
  );
}

export function LoadingState({ message = 'Running the model…' }) {
  return (
    <div className="loading-state" role="status">
      <div className="loading-bar" />
      <p>{message}</p>
    </div>
  );
}

export function EmptyState({ message }) {
  return <p className="empty-state">{message}</p>;
}
