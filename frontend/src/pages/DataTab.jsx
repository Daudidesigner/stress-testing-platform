import { Fragment, useEffect, useMemo, useState } from 'react';
import axios from 'axios';
import { useReportingRound } from '../RoundContext';

const API_URL = import.meta.env.VITE_API_URL;

const DEFAULT_COLUMNS = ['ALL', 'DOMESTIC', 'FOREIGN', 'EAC'];

const ALL_PARTS = '__all__';

const GROUP_LABELS = {
  aggregate: 'Aggregates',
  peer: 'Peer groups',
  bank: 'Individual banks',
};

function formatValue(num) {
  if (num === null || num === undefined) return '—';
  return num.toLocaleString('en-GB', { minimumFractionDigits: 2, maximumFractionDigits: 2 });
}

function csvField(value) {
  const str = value === null || value === undefined ? '' : String(value);
  return /[",\r\n]/.test(str) ? `"${str.replace(/"/g, '""')}"` : str;
}

function DataTab() {
  const [data, setData] = useState(null);
  const [selected, setSelected] = useState(DEFAULT_COLUMNS);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);
  const [query, setQuery] = useState('');
  const [collapsed, setCollapsed] = useState(() => new Set());
  const [activePart, setActivePart] = useState(ALL_PARTS);

  const { round } = useReportingRound();

  useEffect(() => {
    if (!round) return undefined;
    // `live` stops a slow response for a previous round overwriting this one.
    let live = true;
    setLoading(true);
    setError(null);
    // The whole sheet is fetched once; narrowing by part is done client-side so
    // that switching blocks is instant and search can span the entire file.
    axios.get(`${API_URL}/api/data/sheet`, {
      params: { columns: selected.join(','), round },
    })
      .then(res => {
        if (!live) return;
        setData(res.data);
        setLoading(false);
      })
      .catch(err => {
        if (!live) return;
        setError(err.response?.data?.error || err.message);
        setLoading(false);
      });
    return () => { live = false; };
  }, [selected, round]);

  const groupedColumns = useMemo(() => {
    const groups = { aggregate: [], peer: [], bank: [] };
    (data?.available_columns || []).forEach(c => {
      if (groups[c.column_group]) groups[c.column_group].push(c.column_key);
    });
    return groups;
  }, [data]);

  // rows -> [{ name, sections: [{ name, rows }] }], preserving sheet order.
  const parts = useMemo(() => {
    const out = [];
    (data?.rows || []).forEach(row => {
      let part = out[out.length - 1];
      if (!part || part.name !== row.part) {
        part = { name: row.part, sections: [] };
        out.push(part);
      }
      let section = part.sections[part.sections.length - 1];
      if (!section || section.name !== row.section) {
        section = { name: row.section, rows: [] };
        part.sections.push(section);
      }
      section.rows.push(row);
    });
    return out;
  }, [data]);

  const searching = query.trim().length > 0;

  // Part filter first, then the search filter. While searching we show every
  // match, ignoring the collapsed state.
  const visibleParts = useMemo(() => {
    const byPart = activePart === ALL_PARTS
      ? parts
      : parts.filter(p => p.name === activePart);
    if (!searching) return byPart;

    const needle = query.trim().toLowerCase();
    return byPart
      .map(part => {
        const partMatches = part.name.toLowerCase().includes(needle);
        const sections = part.sections
          .map(section => {
            if (partMatches || section.name.toLowerCase().includes(needle)) return section;
            const rows = section.rows.filter(r => r.label.toLowerCase().includes(needle));
            return rows.length ? { ...section, rows } : null;
          })
          .filter(Boolean);
        return sections.length ? { ...part, sections } : null;
      })
      .filter(Boolean);
  }, [parts, activePart, query, searching]);

  const countRows = (list) =>
    list.reduce((n, p) => n + p.sections.reduce((m, s) => m + s.rows.length, 0), 0);

  const scopedTotal = useMemo(
    () => countRows(activePart === ALL_PARTS ? parts : parts.filter(p => p.name === activePart)),
    [parts, activePart],
  );
  const matchedRows = useMemo(() => countRows(visibleParts), [visibleParts]);

  // Sections are keyed by part too, because section names repeat across
  // blocks ("Assets" appears under three different parts).
  const sectionKey = (part, section) => `${part}||${section}`;

  const allSectionKeys = useMemo(() => {
    const keys = [];
    (activePart === ALL_PARTS ? parts : parts.filter(p => p.name === activePart))
      .forEach(p => p.sections.forEach(s => keys.push(sectionKey(p.name, s.name))));
    return keys;
  }, [parts, activePart]);

  // Offer "Expand all" as soon as anything is folded, so restoring the full
  // table is always one click rather than collapse-then-expand.
  const anyCollapsed = allSectionKeys.some(k => collapsed.has(k));

  const toggleSection = (key) => {
    setCollapsed(prev => {
      const next = new Set(prev);
      if (next.has(key)) next.delete(key);
      else next.add(key);
      return next;
    });
  };

  const toggleAllSections = () => {
    setCollapsed(prev => {
      if (anyCollapsed) {
        const next = new Set(prev);
        allSectionKeys.forEach(k => next.delete(k));
        return next;
      }
      return new Set([...prev, ...allSectionKeys]);
    });
  };

  const toggleColumn = (key) => {
    setSelected(prev => {
      if (prev.includes(key)) {
        // Never allow an empty selection — the API rejects it.
        return prev.length === 1 ? prev : prev.filter(k => k !== key);
      }
      return [...prev, key];
    });
  };

  const columns = data?.columns || selected;

  // Exports exactly what the table is showing: current columns, part and filter.
  const exportCsv = () => {
    const lines = [['Block', 'Section', 'Line item', ...columns].map(csvField).join(',')];
    visibleParts.forEach(part => {
      part.sections.forEach(section => {
        section.rows.forEach(row => {
          lines.push([
            part.name,
            section.name,
            row.label,
            ...columns.map(key => {
              const value = row.values[key];
              return value === null || value === undefined ? '' : value;
            }),
          ].map(csvField).join(','));
        });
      });
    });

    const date = data?.reporting_date ? `-${data.reporting_date.slice(0, 10)}` : '';
    const scope = activePart === ALL_PARTS
      ? 'all'
      : activePart.toLowerCase().replace(/[^a-z0-9]+/g, '-').replace(/^-|-$/g, '');
    // BOM so Excel opens the file as UTF-8.
    const blob = new Blob([`﻿${lines.join('\r\n')}`], { type: 'text/csv;charset=utf-8;' });
    const url = URL.createObjectURL(blob);
    const link = document.createElement('a');
    link.href = url;
    link.download = `data-${scope}${date}.csv`;
    link.click();
    URL.revokeObjectURL(url);
  };

  return (
    <div>
      <div className="page-header">
        <div>
          <h2>Data</h2>
        </div>
      </div>

      <div className="section-title">Reporting columns</div>
      <div className="section-subtitle">Select which aggregates, peer groups or banks to show.</div>

      <div style={{ marginBottom: '24px' }}>
        {Object.entries(GROUP_LABELS).map(([group, label]) => (
          groupedColumns[group]?.length ? (
            <div key={group} style={{ marginBottom: '10px' }}>
              <div style={{ fontSize: '11px', fontWeight: 700, textTransform: 'uppercase', color: '#6b7280', marginBottom: '6px' }}>
                {label}
              </div>
              <div style={{ display: 'flex', flexWrap: 'wrap', gap: '6px' }}>
                {groupedColumns[group].map(key => {
                  const active = selected.includes(key);
                  return (
                    <button
                      key={key}
                      onClick={() => toggleColumn(key)}
                      style={{
                        backgroundColor: active ? '#131b2e' : '#e5e7eb',
                        color: active ? 'white' : '#374151',
                        border: 'none',
                        borderRadius: '6px',
                        padding: '5px 11px',
                        cursor: 'pointer',
                        fontSize: '12px',
                        fontWeight: 600,
                      }}
                    >
                      {key}
                    </button>
                  );
                })}
              </div>
            </div>
          ) : null
        ))}
      </div>

      {loading && <p>Loading data...</p>}
      {error && <p>Error: {error}</p>}

      {!loading && !error && data && (
        <>
          <div className="table-toolbar">
            <select
              className="table-select"
              value={activePart}
              onChange={e => setActivePart(e.target.value)}
            >
              <option value={ALL_PARTS}>
                All blocks ({data.parts?.reduce((n, p) => n + p.line_items, 0)} line items)
              </option>
              {(data.parts || []).map(p => (
                <option key={p.part} value={p.part}>
                  {p.part} ({p.line_items})
                </option>
              ))}
            </select>
            <input
              className="table-search"
              type="search"
              placeholder="Search line items..."
              value={query}
              onChange={e => setQuery(e.target.value)}
            />
            <button className="btn-ghost" onClick={toggleAllSections} disabled={searching}>
              {anyCollapsed ? 'Expand all' : 'Collapse all'}
            </button>
            <button className="btn-ghost" onClick={exportCsv} disabled={matchedRows === 0}>
              Export CSV
            </button>
            <span className="toolbar-count">
              {searching
                ? `${matchedRows} of ${scopedTotal} line items`
                : `${scopedTotal} line items`}
            </span>
          </div>

          {visibleParts.length === 0 ? (
            <div className="data-table-wrapper" style={{ padding: '24px', color: '#6b7280', fontSize: '13px' }}>
              No line items match “{query.trim()}”.
            </div>
          ) : (
            <div className="data-table-wrapper sticky-table">
              <table>
                <thead>
                  <tr>
                    <th style={{ minWidth: '320px' }}>Line item</th>
                    {columns.map(key => (
                      <th key={key} style={{ textAlign: 'right' }}>{key}</th>
                    ))}
                  </tr>
                </thead>
                <tbody>
                  {visibleParts.map(part => {
                    // When a block has a single section named after itself,
                    // the part bar is the only header worth showing.
                    const solo = part.sections.length === 1
                      && part.sections[0].name === part.name;
                    const partItems = part.sections.reduce((n, s) => n + s.rows.length, 0);
                    const soloKey = solo ? sectionKey(part.name, part.sections[0].name) : null;
                    const soloCollapsed = solo && !searching && collapsed.has(soloKey);

                    return (
                      <Fragment key={part.name}>
                        <tr
                          className={`part-row${solo && !searching ? ' clickable' : ''}`}
                          onClick={() => solo && !searching && toggleSection(soloKey)}
                        >
                          <td colSpan={columns.length + 1}>
                            <span className="part-row-label">
                              {solo && !searching && <span>{soloCollapsed ? '▸' : '▾'}</span>}
                              {part.name}
                              <span className="part-row-count">
                                {soloCollapsed ? `(${partItems} rows hidden)` : `(${partItems})`}
                              </span>
                            </span>
                          </td>
                        </tr>

                        {part.sections.map(section => {
                          const key = sectionKey(part.name, section.name);
                          const isCollapsed = !searching && collapsed.has(key);
                          return (
                            <Fragment key={key}>
                              {!solo && (
                                <tr
                                  className="section-row"
                                  onClick={() => !searching && toggleSection(key)}
                                >
                                  <td colSpan={columns.length + 1}>
                                    <span className="section-row-label">
                                      {!searching && <span>{isCollapsed ? '▸' : '▾'}</span>}
                                      {section.name}
                                      {isCollapsed && (
                                        <span className="section-row-count">
                                          ({section.rows.length} rows hidden)
                                        </span>
                                      )}
                                    </span>
                                  </td>
                                </tr>
                              )}

                              {!isCollapsed && section.rows.map(row => (
                                row.is_note ? (
                                  // Commentary in the sheet, not reported figures.
                                  <tr key={row.row_number} className="note-row">
                                    <td
                                      colSpan={columns.length + 1}
                                      style={{ paddingLeft: `${12 + row.indent * 18}px` }}
                                    >
                                      {row.label}
                                    </td>
                                  </tr>
                                ) : (
                                  <tr key={row.row_number} className="data-row">
                                    <td
                                      style={{
                                        paddingLeft: `${12 + row.indent * 18}px`,
                                        fontWeight: row.is_total ? 700 : 400,
                                      }}
                                    >
                                      {row.label}
                                    </td>
                                    {columns.map(colKey => (
                                      <td
                                        key={colKey}
                                        style={{
                                          textAlign: 'right',
                                          fontWeight: row.is_total ? 700 : 400,
                                          color: row.values[colKey] < 0 ? '#c2540a' : undefined,
                                        }}
                                      >
                                        {formatValue(row.values[colKey])}
                                      </td>
                                    ))}
                                  </tr>
                                )
                              ))}
                            </Fragment>
                          );
                        })}
                      </Fragment>
                    );
                  })}
                </tbody>
              </table>
            </div>
          )}
        </>
      )}
    </div>
  );
}

export default DataTab;
