// One place for every number the platform puts on screen.
//
// The tabs used to carry six copies of this; a change to how a flag reads had
// to be made six times.  The conventions:
//   '%'        percentages, two decimals
//   ''         flag rows (label carries the meaning: "1 = No", "1=Yes"):
//              integers - 0/1 per bank, counts in aggregate columns, exactly
//              what the sheet's own cells show
//   'rating'   the 1..5 rating scale and its weighted group rows
//   anything   TZS billions, two decimals, en-GB thousands separators

export function formatUnit(num, unit) {
  if (num === null || num === undefined || Number.isNaN(num)) return '—';
  if (unit === '%') return `${num.toFixed(2)}%`;
  if (unit === '' || unit === '1=Yes') return Math.round(num).toLocaleString('en-GB');
  if (unit === 'rating') return num.toLocaleString('en-GB', { minimumFractionDigits: 2, maximumFractionDigits: 2 });
  return num.toLocaleString('en-GB', { minimumFractionDigits: 2, maximumFractionDigits: 2 });
}

export function formatDate(dateStr) {
  if (!dateStr) return '';
  const d = new Date(dateStr);
  if (Number.isNaN(d.getTime())) return String(dateStr);
  return d.toLocaleDateString('en-GB', { day: '2-digit', month: 'short', year: 'numeric' });
}

export function humanise(name) {
  return String(name || '').replace(/_/g, ' ');
}

// The institution picker's shared defaults.
export const DEFAULT_COLUMNS = ['ALL', 'DOMESTIC', 'FOREIGN', 'EAC'];

export const COLUMN_GROUP_LABELS = {
  aggregate: 'Aggregates',
  peer: 'Peer groups',
  bank: 'Individual banks',
};
