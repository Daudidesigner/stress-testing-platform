import { useCallback, useEffect, useState } from 'react';
import { BrowserRouter, Routes, Route } from 'react-router-dom';
import Overview from './pages/Overview';
import DataTab from './pages/DataTab';
import AssumptionsTab from './pages/AssumptionsTab';
import CreditRiskTab from './pages/CreditRiskTab';
import InterestRateTab from './pages/InterestRateTab';
import FxRiskTab from './pages/FxRiskTab';
import IncomeRiskTab from './pages/IncomeRiskTab';
import LiquidityRiskTab from './pages/LiquidityRiskTab';
import ContagionTab from './pages/ContagionTab';
import ScenarioTab from './pages/ScenarioTab';
import RatingsTab from './pages/RatingsTab';
import ReportsTab from './pages/ReportsTab';
import { ReportingRoundProvider } from './RoundContext';
import { Sidebar, SidebarToggle } from './components/Sidebar';
import './App.css';

const SIDEBAR_KEY = 'st.sidebar';

// The rail's collapsed state is a preference, so it is read back on load.
// Storage is a convenience, never the source of truth - a private window or a
// cleared profile just means the sidebar starts expanded.
function readCollapsed() {
  try {
    return window.localStorage.getItem(SIDEBAR_KEY) === 'collapsed';
  } catch {
    return false;
  }
}

function AppShell() {
  const [collapsed, setCollapsed] = useState(readCollapsed);
  const [mobileOpen, setMobileOpen] = useState(false);

  const toggle = useCallback(() => setCollapsed(c => !c), []);
  const closeDrawer = useCallback(() => setMobileOpen(false), []);

  useEffect(() => {
    try {
      window.localStorage.setItem(SIDEBAR_KEY, collapsed ? 'collapsed' : 'open');
    } catch {
      // Not being able to remember the choice is not worth failing over.
    }
  }, [collapsed]);

  return (
    <div className="app-layout">
      {/* Narrow screens only: the rail is off-canvas there, so the menu needs
          a handle that stays in the flow. */}
      <header className="topbar">
        <SidebarToggle open={mobileOpen} onClick={() => setMobileOpen(o => !o)}
                       label={mobileOpen ? 'Close the menu' : 'Open the menu'} />
        <span className="topbar-title">Stress Testing</span>
      </header>

      <Sidebar collapsed={collapsed} onToggle={toggle}
               mobileOpen={mobileOpen} onClose={closeDrawer} />

      {mobileOpen ? (
        <div className="scrim" onClick={closeDrawer} aria-hidden="true" />
      ) : null}

      <main className="main-content">
        <Routes>
          <Route path="/" element={<Overview />} />
          <Route path="/data" element={<DataTab />} />
          <Route path="/assumptions" element={<AssumptionsTab />} />
          <Route path="/credit-risk" element={<CreditRiskTab />} />
          <Route path="/interest-rate" element={<InterestRateTab />} />
          <Route path="/fx-risk" element={<FxRiskTab />} />
          <Route path="/income-risk" element={<IncomeRiskTab />} />
          <Route path="/liquidity-risk" element={<LiquidityRiskTab />} />
          <Route path="/contagion-risk" element={<ContagionTab />} />
          <Route path="/scenario" element={<ScenarioTab />} />
          <Route path="/ratings" element={<RatingsTab />} />
          <Route path="/reports" element={<ReportsTab />} />
        </Routes>
      </main>
    </div>
  );
}

function App() {
  return (
    <ReportingRoundProvider>
      <BrowserRouter>
        <AppShell />
      </BrowserRouter>
    </ReportingRoundProvider>
  );
}

export default App;
