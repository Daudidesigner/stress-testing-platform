// The app shell's navigation: the sidebar rail, its three-line collapse
// toggle, and the off-canvas drawer it becomes on a narrow screen.
//
// Two states, because they are two different things. `collapsed` is the
// desktop rail - persisted, so the choice survives a reload. `mobileOpen` is
// the drawer - never persisted, because it must not reopen on load and it
// closes itself the moment you navigate.
//
// The icons are hand-rolled inline SVG for the same reason the charts are:
// twelve paths are not worth a dependency, and currentColor keeps them in step
// with the link's own hover and active colours.

import { useEffect, useState } from 'react';
import { NavLink } from 'react-router-dom';
import { useReportingRound } from '../RoundContext';

const NAV = [
  ['Overview', [['/', 'Overview', 'overview', true]]],
  ['Inputs', [
    ['/data', 'Data', 'data'],
    ['/assumptions', 'Assumptions', 'assumptions'],
  ]],
  ['Risk tests', [
    ['/credit-risk', 'Credit Risk', 'credit'],
    ['/interest-rate', 'Interest Rate Risk', 'rate'],
    ['/fx-risk', 'FX Risk', 'fx'],
    ['/income-risk', 'Income Risk', 'income'],
    ['/liquidity-risk', 'Liquidity Risk', 'liquidity'],
    ['/contagion-risk', 'Contagion Risk', 'contagion'],
  ]],
  ['Results', [
    ['/scenario', 'Scenario', 'scenario'],
    ['/ratings', 'Ratings & PDs', 'ratings'],
    ['/reports', 'Reports', 'reports'],
  ]],
];

const ICONS = {
  overview: (
    <>
      <rect x="3" y="3" width="7.5" height="7.5" rx="2" />
      <rect x="13.5" y="3" width="7.5" height="7.5" rx="2" />
      <rect x="3" y="13.5" width="7.5" height="7.5" rx="2" />
      <rect x="13.5" y="13.5" width="7.5" height="7.5" rx="2" />
    </>
  ),
  data: (
    <>
      <rect x="3" y="4" width="18" height="16" rx="2.5" />
      <path d="M3 9.5h18M3 15h18M9.5 9.5V20" />
    </>
  ),
  assumptions: (
    <>
      <path d="M4 7.5h7M15 7.5h5M4 16.5h4M12 16.5h8" />
      <circle cx="13" cy="7.5" r="2.2" />
      <circle cx="10" cy="16.5" r="2.2" />
    </>
  ),
  credit: (
    <>
      <path d="M12 3.2l7 2.8v5.6c0 4.3-2.9 7.9-7 9.2-4.1-1.3-7-4.9-7-9.2V6z" />
      <path d="M9.3 12.1l2 2 3.4-3.9" />
    </>
  ),
  rate: (
    <>
      <path d="M6.5 17.5L17.5 6.5" />
      <circle cx="8" cy="8" r="2.6" />
      <circle cx="16" cy="16" r="2.6" />
    </>
  ),
  fx: (
    <>
      <path d="M4 8.5h13.5l-3.2-3.2M20 15.5H6.5l3.2 3.2" />
    </>
  ),
  income: (
    <>
      <rect x="2.8" y="6" width="18.4" height="12" rx="2.5" />
      <circle cx="12" cy="12" r="2.6" />
      <path d="M6.2 9.6v4.8M17.8 9.6v4.8" />
    </>
  ),
  liquidity: (
    <>
      <path d="M12 3.4s5.6 5.8 5.6 9.7a5.6 5.6 0 0 1-11.2 0C6.4 9.2 12 3.4 12 3.4z" />
      <path d="M9.4 13.6c.3 1.4 1.3 2.3 2.6 2.5" />
    </>
  ),
  contagion: (
    <>
      <circle cx="12" cy="4.8" r="2.3" />
      <circle cx="4.8" cy="18.4" r="2.3" />
      <circle cx="19.2" cy="18.4" r="2.3" />
      <path d="M10.7 6.7L6.1 16.5M13.3 6.7l4.6 9.8M7.2 18.4h9.6" />
    </>
  ),
  scenario: (
    <>
      <path d="M12 3.2l8.6 4.6L12 12.4 3.4 7.8z" />
      <path d="M3.4 12.2l8.6 4.6 8.6-4.6M3.4 16.4l8.6 4.6 8.6-4.6" />
    </>
  ),
  ratings: (
    <>
      <circle cx="12" cy="9" r="5.4" />
      <path d="M8.4 13.4L7 21l5-2.6L17 21l-1.4-7.6" />
    </>
  ),
  reports: (
    <>
      <path d="M13.8 3H7.4A2.4 2.4 0 0 0 5 5.4v13.2A2.4 2.4 0 0 0 7.4 21h9.2a2.4 2.4 0 0 0 2.4-2.4V8.2z" />
      <path d="M13.6 3.2v5h5.2M9 13h6M9 16.8h4" />
    </>
  ),
};

function Icon({ name }) {
  return (
    <svg className="sidebar-icon" viewBox="0 0 24 24" width="19" height="19"
         fill="none" stroke="currentColor" strokeWidth="1.7"
         strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
      {ICONS[name]}
    </svg>
  );
}

/** The three-line menu button. Used twice: collapsing the rail on a wide
 *  screen, and opening the drawer on a narrow one. */
export function SidebarToggle({ open, onClick, label, controls, className = '' }) {
  return (
    <button type="button" className={`sidebar-toggle ${className}`.trim()}
            onClick={onClick} aria-label={label} aria-expanded={open}
            aria-controls={controls}>
      <span className="sidebar-toggle-bar" />
      <span className="sidebar-toggle-bar" />
      <span className="sidebar-toggle-bar" />
    </button>
  );
}

export function Sidebar({ collapsed, onToggle, mobileOpen, onClose }) {
  const { round, rounds, current, setRound } = useReportingRound();
  const [mobile, setMobile] = useState(false);

  // The drawer is a narrow-screen idea; the CSS only acts on it below the
  // breakpoint, but the scroll lock and the Escape key must not fire on a
  // desktop where the sidebar is merely collapsed.
  useEffect(() => {
    const mq = window.matchMedia('(max-width: 900px)');
    const sync = () => setMobile(mq.matches);
    sync();
    mq.addEventListener('change', sync);
    return () => mq.removeEventListener('change', sync);
  }, []);

  useEffect(() => {
    if (!mobile || !mobileOpen) return undefined;
    const onKey = (e) => { if (e.key === 'Escape') onClose(); };
    window.addEventListener('keydown', onKey);
    const previous = document.body.style.overflow;
    document.body.style.overflow = 'hidden';
    return () => {
      window.removeEventListener('keydown', onKey);
      document.body.style.overflow = previous;
    };
  }, [mobile, mobileOpen, onClose]);

  const year = round ? String(round).slice(0, 4) : '—';

  return (
    <aside className="sidebar" data-collapsed={collapsed} data-mobile-open={mobileOpen}>
      <div className="sidebar-head">
        <div className="sidebar-brand">
          <span className="sidebar-badge">BOT</span>
          {/* The app's one h1. The top bar repeats the name on a narrow
              screen, but as a label - this is the document heading. */}
          <h1 className="sidebar-title">Stress Testing</h1>
        </div>
        {/* One button, two jobs: it collapses the rail on a wide screen, and
            closes the drawer on a narrow one, where the rail's idea of
            "collapsed" does not exist. */}
        {mobile ? (
          <SidebarToggle open={mobileOpen} onClick={onClose} label="Close the menu"
                         controls="sidebar-nav" className="sidebar-toggle--close" />
        ) : (
          <SidebarToggle
            open={!collapsed}
            onClick={onToggle}
            label={collapsed ? 'Expand the menu' : 'Collapse the menu'}
            controls="sidebar-nav"
            className="sidebar-toggle--rail"
          />
        )}
      </div>

      <div className="sidebar-round">
        {collapsed && !mobile ? (
          <button type="button" className="sidebar-round-chip" onClick={onToggle}
                  title={`Reporting round: ${current?.label || year}. Expand to change it.`}>
            {year}
          </button>
        ) : (
          <>
            <div className="sidebar-round-label" id="round-label">Reporting round</div>
            <select value={round ?? ''} onChange={e => setRound(e.target.value)}
                    aria-labelledby="round-label" disabled={!rounds.length}>
              {rounds.map(r => (
                <option key={r.reporting_date} value={r.reporting_date}
                        disabled={!r.data_rows}>
                  {r.label} · {r.reporting_date}
                </option>
              ))}
            </select>
          </>
        )}
      </div>

      <nav className="sidebar-nav" id="sidebar-nav" aria-label="Sections">
        {NAV.map(([section, links]) => (
          <div className="sidebar-group" key={section}>
            <div className="sidebar-section">{section}</div>
            {links.map(([to, label, icon, end]) => (
              <NavLink key={to} to={to} end={end}
                       onClick={onClose}
                       title={collapsed ? label : undefined}
                       className={({ isActive }) =>
                         `sidebar-link${isActive ? ' active' : ''}`}>
                <Icon name={icon} />
                <span className="sidebar-link-text">{label}</span>
              </NavLink>
            ))}
          </div>
        ))}
      </nav>

      {current ? (
        <div className="sidebar-foot" title={`${current.label} — as reported`}>
          <div className="sidebar-foot-line">{current.month_count}-month period</div>
          <div className="sidebar-foot-source">{current.label}</div>
        </div>
      ) : null}
    </aside>
  );
}
