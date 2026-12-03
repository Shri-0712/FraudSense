// FraudSense API client. Every value shown in the UI comes from the backend
// (SQLite database built from the IBM AMLworld dataset + trained model bundle).
// There are no mock fallbacks: if the API is down the UI says so.

// Served by the API itself (port 8000) -> same origin; Vite dev server -> the API on port 8000.
export const API_BASE = import.meta.env.VITE_API_URL
  || (import.meta.env.DEV ? `${window.location.protocol}//${window.location.hostname}:8000` : window.location.origin);
export const WS_URL = import.meta.env.VITE_WS_URL || API_BASE.replace(/^http/, 'ws') + '/ws/live-feed';

async function request(path, options = {}) {
  const res = await fetch(`${API_BASE}${path}`, {
    headers: { 'Content-Type': 'application/json', ...(options.headers || {}) },
    ...options,
  });
  if (!res.ok) {
    let detail = `${res.status}`;
    try { detail = (await res.json()).detail || detail; } catch { /* keep status */ }
    throw new Error(typeof detail === 'string' ? detail : JSON.stringify(detail));
  }
  return res.json();
}

const qs = (params) => {
  const q = new URLSearchParams();
  Object.entries(params || {}).forEach(([k, v]) => { if (v !== undefined && v !== null && v !== '') q.set(k, v); });
  const s = q.toString();
  return s ? `?${s}` : '';
};

export const api = {
  health: () => request('/api/health'),
  stats: () => request('/api/stats'),
  metrics: () => request('/api/metrics'),
  modelStatus: () => request('/api/model-status'),
  transactions: (p) => request(`/api/transactions${qs(p)}`),
  transaction: (id) => request(`/api/transactions/${encodeURIComponent(id)}`),
  graphForTransactions: (ids, p) => request(`/api/graph/transactions${qs({ ids: ids.join(','), ...p })}`),
  graphForAccount: (id, p) => request(`/api/graph/account/${encodeURIComponent(id)}${qs(p)}`),
  graphForPattern: (id) => request(`/api/graph/pattern/${encodeURIComponent(id)}`),
  patterns: (p) => request(`/api/patterns${qs(p)}`),
  accounts: (p) => request(`/api/accounts${qs(p)}`),
  account: (id) => request(`/api/accounts/${encodeURIComponent(id)}`),
  cases: (p) => request(`/api/cases${qs(p)}`),
  caseDetail: (id) => request(`/api/cases/${encodeURIComponent(id)}`),
  decide: (id, body) => request(`/api/cases/${encodeURIComponent(id)}/decision`, { method: 'POST', body: JSON.stringify(body) }),
  supervise: (id, body) => request(`/api/cases/${encodeURIComponent(id)}/supervise`, { method: 'POST', body: JSON.stringify(body) }),
  score: (body) => request('/api/score', { method: 'POST', body: JSON.stringify(body) }),
  scoreOptions: () => request('/api/score/options'),
  audit: (p) => request(`/api/audit${qs(p)}`),
  clauses: () => request('/api/policy/clauses'),
  trace: (id) => request(`/api/transactions/${encodeURIComponent(id)}/trace`),
  flowSummary: () => request('/api/flow/summary'),
  assistantStatus: () => request('/api/assistant/status'),
  chat: (question, context) => request('/api/assistant/chat', { method: 'POST', body: JSON.stringify({ question, context }) }),
};

// Decision outcome colours (status, always shown with a label): allow = green, challenge = amber, hold = red.
export const OUTCOME_COLORS = { ALLOW: '#4fb38a', CHALLENGE: '#f2a33a', HOLD_FOR_REVIEW: '#ff5d6c' };

// ---------------------------------------------------------------- formatting
export function formatINR(val, digits = 0) {
  if (val === null || val === undefined || Number.isNaN(Number(val))) return '—';
  return new Intl.NumberFormat('en-IN', { style: 'currency', currency: 'INR', maximumFractionDigits: digits }).format(Number(val));
}

export function compactINR(val) {
  const n = Number(val);
  if (!Number.isFinite(n)) return '—';
  if (Math.abs(n) >= 1e7) return `₹${(n / 1e7).toLocaleString('en-IN', { maximumFractionDigits: n >= 1e9 ? 0 : 2 })} Cr`;
  if (Math.abs(n) >= 1e5) return `₹${(n / 1e5).toFixed(2)} L`;
  return formatINR(n);
}

export function formatDate(s, withSeconds = false) {
  if (!s) return '—';
  const d = new Date(String(s).replace(' ', 'T'));
  if (Number.isNaN(d.getTime())) return String(s);
  return d.toLocaleString('en-IN', { day: '2-digit', month: 'short', year: 'numeric', hour: '2-digit', minute: '2-digit', ...(withSeconds ? { second: '2-digit' } : {}), hour12: false });
}

export const pct = (v, d = 1) => (v === null || v === undefined || Number.isNaN(Number(v)) ? '—' : `${(Number(v) * 100).toFixed(d)}%`);

export const ACTION_LABEL = { ALLOW: 'Allow', CHALLENGE: 'Challenge', HOLD_FOR_REVIEW: 'Hold' };
export const actionClass = (a) => ({ ALLOW: 'route-allow', CHALLENGE: 'route-challenge', HOLD_FOR_REVIEW: 'route-hold' }[a] || '');

// Pattern-type colours: validated 8-slot categorical palette (dark surface), fixed order.
export const PATTERN_COLORS = {
  CYCLE: '#338ced',
  FAN_OUT: '#e76624',
  FAN_IN: '#00a888',
  SCATTER_GATHER: '#d28e05',
  GATHER_SCATTER: '#e24d8b',
  LAYERING_CHAIN: '#0aac23',
  BURST: '#9887ef',
  RAPID_PASS_THROUGH: '#eb6263',
};
export const PATTERN_LABEL = {
  CYCLE: 'Cycle / ring', FAN_OUT: 'Fan-out', FAN_IN: 'Fan-in', SCATTER_GATHER: 'Scatter-gather',
  GATHER_SCATTER: 'Gather-scatter', LAYERING_CHAIN: 'Layering chain', BURST: 'Burst', RAPID_PASS_THROUGH: 'Rapid pass-through',
};
export const PATTERN_HELP = {
  CYCLE: 'Funds leave an account and return to it through a time-ordered ring of accounts.',
  FAN_OUT: 'One account pays many distinct, one-off recipients (dispersal).',
  FAN_IN: 'Many distinct one-off senders pay into one account (collection / mule).',
  SCATTER_GATHER: 'A source splits funds across intermediaries that all pay one common sink.',
  GATHER_SCATTER: 'A hub collects from many senders and then redistributes to many recipients.',
  LAYERING_CHAIN: 'Funds hop through a time-ordered chain of low-activity accounts.',
  BURST: 'An account’s payment rate spikes far above its own previous-day baseline.',
  RAPID_PASS_THROUGH: 'An account forwards almost the same amount onward within hours of receiving it.',
};

// Risk is a status (low / elevated / high), always shown with its label.
export const riskBand = (p, thresholds) => {
  if (p === null || p === undefined) return 'UNSCORED';
  if (thresholds) {
    if (p >= thresholds.hold) return 'HIGH';
    if (p >= thresholds.challenge) return 'ELEVATED';
    return 'LOW';
  }
  return p >= 0.5 ? 'HIGH' : p >= 0.01 ? 'ELEVATED' : 'LOW';
};
export const RISK_COLORS = { HIGH: '#ff5d6c', ELEVATED: '#f2a33a', LOW: '#4fb38a', UNSCORED: '#5c6b78' };
