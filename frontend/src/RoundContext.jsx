import { createContext, useContext, useEffect, useMemo, useState } from 'react';
import axios from 'axios';

const API_URL = import.meta.env.VITE_API_URL;
const STORAGE_KEY = 'st.round';

const RoundContext = createContext(null);

/**
 * The reporting round every tab is looking at. The backend serves two (or
 * more) rounds side by side - the Bank's 2023 model and the 2024 verification
 * round - and each response is scoped by the one selected here.
 *
 * The list comes from the API; the selection starts from localStorage when it
 * still names a loaded round, otherwise the server's default (the 2023 round).
 */
export function ReportingRoundProvider({ children }) {
  const [rounds, setRounds] = useState([]);
  const [round, setRoundState] = useState(null);
  const [error, setError] = useState(null);

  useEffect(() => {
    let live = true;
    axios.get(`${API_URL}/api/rounds`)
      .then(res => {
        if (!live) return;
        const list = res.data?.rounds || [];
        setRounds(list);
        let stored = null;
        try {
          stored = window.localStorage.getItem(STORAGE_KEY);
        } catch {
          stored = null;   // private mode / storage disabled
        }
        const chosen = list.find(r => r.reporting_date === stored)
          || list.find(r => r.is_default)
          || list[0];
        setRoundState(chosen ? chosen.reporting_date : null);
      })
      .catch(err => {
        if (live) setError(err.response?.data?.error || err.message);
      });
    return () => { live = false; };
  }, []);

  const value = useMemo(() => ({
    round,
    rounds,
    current: rounds.find(r => r.reporting_date === round) || null,
    loading: round === null && !error,
    error,
    setRound: (date) => {
      setRoundState(date);
      try {
        window.localStorage.setItem(STORAGE_KEY, date);
      } catch {
        // Storage is a convenience, not the source of truth.
      }
    },
  }), [round, rounds, error]);

  return <RoundContext.Provider value={value}>{children}</RoundContext.Provider>;
}

export function useReportingRound() {
  const ctx = useContext(RoundContext);
  if (!ctx) {
    throw new Error('useReportingRound must be used inside ReportingRoundProvider');
  }
  return ctx;
}
