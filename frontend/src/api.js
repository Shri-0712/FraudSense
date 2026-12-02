// FraudSense API Client

const BASE_URL = import.meta.env.VITE_API_URL || 'http://localhost:8000';
export const WS_URL = import.meta.env.VITE_WS_URL || 'ws://localhost:8000/ws/live-feed';

// Currency & Date Formatting Helpers
export function formatINR(val) {
  if (val === null || val === undefined || isNaN(val)) return '₹0.00';
  const num = Number(val);
  return new Intl.NumberFormat('en-IN', {
    style: 'currency',
    currency: 'INR',
    maximumFractionDigits: 2,
  }).format(num);
}

export function formatDate(dateStr) {
  if (!dateStr) return '—';
  try {
    const d = new Date(dateStr);
    if (isNaN(d.getTime())) return String(dateStr);
    const months = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'];
    const pad = (n) => String(n).padStart(2, '0');
    return `${pad(d.getDate())} ${months[d.getMonth()]} ${d.getFullYear()} ${pad(d.getHours())}:${pad(d.getMinutes())}:${pad(d.getSeconds())}`;
  } catch (e) {
    return String(dateStr);
  }
}

// Fallback Mock Data in case backend is warming up or not yet running
const MOCK_STATS = {
  cases_total: 148,
  cases_open: 23,
  cases_fraud: 38,
  fraud_rate_pct: 25.68,
  avg_case_amount: 142580.5,
  events_today: 4892,
  graph_edge_count: 1420,
};

const MOCK_CASES = [
  {
    case_id: 'CASE-2026-8801',
    state: 'PENDING_SUPERVISOR',
    amount: 850000.0,
    payer_id: 'ACC_IND_9021',
    payee_id: 'ACC_MULE_4401',
    channel: 'IMPS',
    assigned_analyst: 'A_KUMAR',
    requires_supervisor: true,
    created_at: new Date(Date.now() - 1000 * 60 * 18).toISOString(),
  },
  {
    case_id: 'CASE-2026-8802',
    state: 'OPENED',
    amount: 125000.0,
    payer_id: 'ACC_IND_3312',
    payee_id: 'ACC_CRYPTO_99',
    channel: 'UPI',
    assigned_analyst: 'UNASSIGNED',
    requires_supervisor: false,
    created_at: new Date(Date.now() - 1000 * 60 * 35).toISOString(),
  },
  {
    case_id: 'CASE-2026-8803',
    state: 'ENRICHED',
    amount: 340000.0,
    payer_id: 'ACC_CORP_102',
    payee_id: 'ACC_SHELL_771',
    channel: 'RTGS',
    assigned_analyst: 'R_VERMA',
    requires_supervisor: true,
    created_at: new Date(Date.now() - 1000 * 60 * 85).toISOString(),
  },
  {
    case_id: 'CASE-2026-8804',
    state: 'DECIDED_FRAUD',
    amount: 920000.0,
    payer_id: 'ACC_IND_7720',
    payee_id: 'ACC_MULE_9011',
    channel: 'NEFT',
    assigned_analyst: 'A_KUMAR',
    requires_supervisor: true,
    created_at: new Date(Date.now() - 1000 * 60 * 180).toISOString(),
  },
  {
    case_id: 'CASE-2026-8805',
    state: 'DECIDED_LEGITIMATE',
    amount: 45000.0,
    payer_id: 'ACC_RETAIL_12',
    payee_id: 'ACC_MERCH_501',
    channel: 'UPI',
    assigned_analyst: 'S_PATEL',
    requires_supervisor: false,
    created_at: new Date(Date.now() - 1000 * 60 * 240).toISOString(),
  },
  {
    case_id: 'CASE-2026-8806',
    state: 'ASSIGNED',
    amount: 675000.0,
    payer_id: 'ACC_IND_8192',
    payee_id: 'ACC_SHADOW_32',
    channel: 'IMPS',
    assigned_analyst: 'R_VERMA',
    requires_supervisor: true,
    created_at: new Date(Date.now() - 1000 * 60 * 310).toISOString(),
  },
];

async function handleRequest(endpoint, options = {}, fallbackData = null) {
  try {
    const res = await fetch(`${BASE_URL}${endpoint}`, {
      headers: {
        'Content-Type': 'application/json',
        ...(options.headers || {}),
      },
      ...options,
    });
    if (!res.ok) {
      throw new Error(`HTTP error! status: ${res.status}`);
    }
    return await res.json();
  } catch (err) {
    console.warn(`API call failed for ${endpoint}:`, err.message);
    if (fallbackData !== null) {
      return fallbackData;
    }
    throw err;
  }
}

// 1. Health
export async function getHealth() {
  return handleRequest('/api/health', {}, { status: 'healthy', version: '1.0.0-simulated' });
}

// 2. Stats
export async function getStats() {
  return handleRequest('/api/stats', {}, MOCK_STATS);
}

// 3. Cases List
export async function getCases({ state = '', min_amount = '', page = 1, limit = 20 } = {}) {
  const query = new URLSearchParams();
  if (state && state !== 'All') query.set('state', state);
  if (min_amount) query.set('min_amount', min_amount);
  query.set('page', page);
  query.set('limit', limit);

  return handleRequest(
    `/api/cases?${query.toString()}`,
    {},
    {
      cases: MOCK_CASES.filter((c) => {
        if (state && state !== 'All' && c.state !== state) return false;
        if (min_amount && c.amount < Number(min_amount)) return false;
        return true;
      }),
      total: MOCK_CASES.length,
      page: Number(page),
      limit: Number(limit),
    }
  );
}

// 4. Case Detail (with Triple Check data)
export async function getCaseDetail(caseId) {
  const mockDetail = {
    case: {
      case_id: caseId,
      state: 'PENDING_SUPERVISOR',
      amount: 850000.0,
      payer_id: 'ACC_IND_9021',
      payee_id: 'ACC_MULE_4401',
      channel: 'IMPS',
      assigned_analyst: 'A_KUMAR',
      requires_supervisor: true,
      created_at: new Date(Date.now() - 1000 * 60 * 18).toISOString(),
      decision_id: 'DEC-8801',
      reason: 'Unusual spike in velocity and multi-device hops linked to syndicate hub',
      action: 'HOLD_FOR_REVIEW',
    },
    graph_check: {
      ego_nodes: [
        { id: 'ACC_IND_9021', risk_score: 0.88, degree: 7, risk_level: 'HIGH', in_ring: true },
        { id: 'ACC_MULE_4401', risk_score: 0.94, degree: 14, risk_level: 'HIGH', in_ring: true },
        { id: 'ACC_HUB_22', risk_score: 0.82, degree: 9, risk_level: 'HIGH', in_ring: true },
        { id: 'ACC_LEGAL_1', risk_score: 0.12, degree: 2, risk_level: 'LOW', in_ring: false },
        { id: 'ACC_LEGAL_2', risk_score: 0.25, degree: 3, risk_level: 'LOW', in_ring: false },
        { id: 'ACC_INTER_9', risk_score: 0.55, degree: 5, risk_level: 'MEDIUM', in_ring: false },
      ],
      ego_edges: [
        { src_account: 'ACC_IND_9021', dst_account: 'ACC_MULE_4401', amount: 850000.0, edge_type: 'PAYMENT' },
        { src_account: 'ACC_MULE_4401', dst_account: 'ACC_HUB_22', amount: 820000.0, edge_type: 'PAYMENT' },
        { src_account: 'ACC_IND_9021', dst_account: 'ACC_HUB_22', amount: 0, edge_type: 'SHARED_DEVICE' },
        { src_account: 'ACC_LEGAL_1', dst_account: 'ACC_IND_9021', amount: 25000.0, edge_type: 'PAYMENT' },
        { src_account: 'ACC_INTER_9', dst_account: 'ACC_MULE_4401', amount: 150000.0, edge_type: 'REPEAT_COUNTERPARTY' },
      ],
      features: {
        in_degree: 3,
        out_degree: 4,
        pagerank: 0.0421,
        ring_score: 0.87,
        community_id: 14,
      },
      risk_level: 'HIGH',
      anomaly_flags: ['MULE_RING_COMMUNITY', 'CIRCULAR_ROUTING', 'DEVICE_COLLUSION'],
    },
    rag_check: {\n      auto_query: 'Grounding not available in the legacy fallback',\n      passed_confidence_gate: false,\n      confidence_score: 0,\n      result: { text: 'No grounded policy answer is available from this fallback. Open the RAG page and use the backend retrieval flow.', clauses: [] },\n    },\n    db_check: {
      payer_id: 'ACC_IND_9021',
      velocity_30d: 48,
      avg_daily_spend: 28400.0,
      device_count: 5,
      failed_challenges_30d: 3,
      open_cases: 2,
      anomaly_flags: ['HIGH_VELOCITY', 'MULTI_DEVICE', 'REPEATED_CHALLENGES', 'HIGH_VALUE', 'MULTIPLE_OPEN_CASES'],
    },
    audit_trail: [
      {
        action: 'PAYMENT_SCORED',
        timestamp: new Date(Date.now() - 1000 * 60 * 20).toISOString(),
        details: { model: 'GAT+ConformalRisk_v2', score: 0.89, route: 'HOLD_FOR_REVIEW' },
      },
      {
        action: 'CASE_OPENED',
        timestamp: new Date(Date.now() - 1000 * 60 * 18).toISOString(),
        details: { case_id: caseId, initial_state: 'OPENED', assigned_to: 'A_KUMAR' },
      },
      {
        action: 'POLICY_RETRIEVED',
        timestamp: new Date(Date.now() - 1000 * 60 * 17).toISOString(),
        details: { clauses: [], confidence: 0, note: 'Legacy fallback is not a grounded retrieval result' },
      },
      {
        action: 'SUPERVISOR_ESCALATED',
        timestamp: new Date(Date.now() - 1000 * 60 * 15).toISOString(),
        details: { reason: 'Amount ₹8,50,000.00 exceeds threshold ₹5,00,000.00 Maker-Checker gate' },
      },
    ],
  };

  return handleRequest(`/api/cases/${caseId}`, {}, mockDetail);
}

// 5. Post Decision
export async function submitDecision(caseId, { outcome, reason, clause_id, role }) {
  return handleRequest(
    `/api/cases/${caseId}/decision`,
    {
      method: 'POST',
      body: JSON.stringify({ outcome, reason, clause_id, role }),
    },
    { success: true, case_id: caseId, outcome, status: 'RECORDED_SIMULATED' }
  );
}

// 6. Supervise Case
export async function superviseCase(caseId, { approved, note }) {
  return handleRequest(
    `/api/cases/${caseId}/supervise`,
    {
      method: 'POST',
      body: JSON.stringify({ approved, note }),
    },
    { success: true, case_id: caseId, approved, status: approved ? 'SUPERVISOR_APPROVED' : 'SUPERVISOR_REJECTED' }
  );
}

// 7. Graph Full
export async function getFullGraph() {
  const mockGraph = {
    nodes: [
      { id: 'ACC_IND_9021', risk_score: 0.88, degree: 8, risk_level: 'HIGH', in_ring: true },
      { id: 'ACC_MULE_4401', risk_score: 0.94, degree: 14, risk_level: 'HIGH', in_ring: true },
      { id: 'ACC_HUB_22', risk_score: 0.85, degree: 10, risk_level: 'HIGH', in_ring: true },
      { id: 'ACC_MULE_9011', risk_score: 0.79, degree: 7, risk_level: 'HIGH', in_ring: true },
      { id: 'ACC_SHADOW_32', risk_score: 0.72, degree: 6, risk_level: 'HIGH', in_ring: false },
      { id: 'ACC_CRYPTO_99', risk_score: 0.65, degree: 5, risk_level: 'HIGH', in_ring: false },
      { id: 'ACC_IND_3312', risk_score: 0.58, degree: 4, risk_level: 'MEDIUM', in_ring: false },
      { id: 'ACC_INTER_9', risk_score: 0.52, degree: 4, risk_level: 'MEDIUM', in_ring: false },
      { id: 'ACC_IND_8192', risk_score: 0.48, degree: 4, risk_level: 'MEDIUM', in_ring: false },
      { id: 'ACC_CORP_102', risk_score: 0.42, degree: 5, risk_level: 'MEDIUM', in_ring: false },
      { id: 'ACC_RETAIL_12', risk_score: 0.15, degree: 3, risk_level: 'LOW', in_ring: false },
      { id: 'ACC_MERCH_501', risk_score: 0.11, degree: 3, risk_level: 'LOW', in_ring: false },
      { id: 'ACC_LEGAL_1', risk_score: 0.08, degree: 2, risk_level: 'LOW', in_ring: false },
      { id: 'ACC_LEGAL_2', risk_score: 0.18, degree: 3, risk_level: 'LOW', in_ring: false },
      { id: 'ACC_SAVINGS_77', risk_score: 0.22, degree: 2, risk_level: 'LOW', in_ring: false },
    ],
    edges: [
      { src_account: 'ACC_IND_9021', dst_account: 'ACC_MULE_4401', amount: 850000.0, edge_type: 'PAYMENT', ts: '2026-10-28 10:15:00' },
      { src_account: 'ACC_MULE_4401', dst_account: 'ACC_HUB_22', amount: 820000.0, edge_type: 'PAYMENT', ts: '2026-10-28 10:25:00' },
      { src_account: 'ACC_HUB_22', dst_account: 'ACC_MULE_9011', amount: 790000.0, edge_type: 'PAYMENT', ts: '2026-10-28 10:40:00' },
      { src_account: 'ACC_MULE_9011', dst_account: 'ACC_IND_9021', amount: 750000.0, edge_type: 'PAYMENT', ts: '2026-10-28 11:00:00' },
      { src_account: 'ACC_IND_9021', dst_account: 'ACC_HUB_22', amount: 0, edge_type: 'SHARED_DEVICE', ts: '2026-10-28 09:30:00' },
      { src_account: 'ACC_MULE_4401', dst_account: 'ACC_SHADOW_32', amount: 250000.0, edge_type: 'PAYMENT', ts: '2026-10-28 11:10:00' },
      { src_account: 'ACC_SHADOW_32', dst_account: 'ACC_CRYPTO_99', amount: 240000.0, edge_type: 'PAYMENT', ts: '2026-10-28 11:15:00' },
      { src_account: 'ACC_IND_3312', dst_account: 'ACC_CRYPTO_99', amount: 125000.0, edge_type: 'REPEAT_COUNTERPARTY', ts: '2026-10-28 08:45:00' },
      { src_account: 'ACC_CORP_102', dst_account: 'ACC_HUB_22', amount: 340000.0, edge_type: 'PAYMENT', ts: '2026-10-28 07:20:00' },
      { src_account: 'ACC_INTER_9', dst_account: 'ACC_MULE_4401', amount: 150000.0, edge_type: 'REPEAT_COUNTERPARTY', ts: '2026-10-28 06:10:00' },
      { src_account: 'ACC_IND_8192', dst_account: 'ACC_SHADOW_32', amount: 675000.0, edge_type: 'PAYMENT', ts: '2026-10-28 09:12:00' },
      { src_account: 'ACC_RETAIL_12', dst_account: 'ACC_MERCH_501', amount: 45000.0, edge_type: 'PAYMENT', ts: '2026-10-28 05:00:00' },
      { src_account: 'ACC_LEGAL_1', dst_account: 'ACC_IND_9021', amount: 25000.0, edge_type: 'PAYMENT', ts: '2026-10-28 04:30:00' },
      { src_account: 'ACC_LEGAL_2', dst_account: 'ACC_SAVINGS_77', amount: 18000.0, edge_type: 'PAYMENT', ts: '2026-10-28 03:20:00' },
    ],
  };

  return handleRequest('/api/graph/full', {}, mockGraph);
}

// 8. Graph Account Ego
export async function getAccountGraph(accountId) {
  return handleRequest(
    `/api/graph/account/${accountId}`,
    {},
    {
      nodes: [
        { id: accountId, risk_score: 0.88, degree: 4, risk_level: 'HIGH', in_ring: true },
        { id: 'ACC_MULE_4401', risk_score: 0.94, degree: 7, risk_level: 'HIGH', in_ring: true },
        { id: 'ACC_HUB_22', risk_score: 0.82, degree: 5, risk_level: 'HIGH', in_ring: true },
        { id: 'ACC_LEGAL_1', risk_score: 0.12, degree: 2, risk_level: 'LOW', in_ring: false },
      ],
      edges: [
        { src_account: accountId, dst_account: 'ACC_MULE_4401', amount: 850000.0, edge_type: 'PAYMENT' },
        { src_account: 'ACC_MULE_4401', dst_account: 'ACC_HUB_22', amount: 820000.0, edge_type: 'PAYMENT' },
        { src_account: accountId, dst_account: 'ACC_HUB_22', amount: 0, edge_type: 'SHARED_DEVICE' },
        { src_account: 'ACC_LEGAL_1', dst_account: accountId, amount: 25000.0, edge_type: 'PAYMENT' },
      ],
      features: { in_degree: 2, out_degree: 3, pagerank: 0.038, ring_score: 0.84 },
    }
  );
}

// 9. Accounts List
export async function getAccounts({ search = '', page = 1, limit = 20 } = {}) {
  const query = new URLSearchParams();
  if (search) query.set('search', search);
  query.set('page', page);
  query.set('limit', limit);

  const mockAccounts = [
    { account_id: 'ACC_IND_9021', tx_count: 54, total_amount: 3840000.0, avg_amount: 71111.1, device_count: 5, risk_score: 0.88, risk_level: 'HIGH', ring_score: 0.87 },
    { account_id: 'ACC_MULE_4401', tx_count: 92, total_amount: 8900000.0, avg_amount: 96739.1, device_count: 8, risk_score: 0.94, risk_level: 'HIGH', ring_score: 0.96 },
    { account_id: 'ACC_HUB_22', tx_count: 120, total_amount: 14500000.0, avg_amount: 120833.3, device_count: 12, risk_score: 0.85, risk_level: 'HIGH', ring_score: 0.91 },
    { account_id: 'ACC_MULE_9011', tx_count: 41, total_amount: 2750000.0, avg_amount: 67073.1, device_count: 4, risk_score: 0.79, risk_level: 'HIGH', ring_score: 0.82 },
    { account_id: 'ACC_SHADOW_32', tx_count: 38, total_amount: 1950000.0, avg_amount: 51315.7, device_count: 3, risk_score: 0.72, risk_level: 'HIGH', ring_score: 0.45 },
    { account_id: 'ACC_CRYPTO_99', tx_count: 67, total_amount: 5100000.0, avg_amount: 76119.4, device_count: 4, risk_score: 0.65, risk_level: 'HIGH', ring_score: 0.32 },
    { account_id: 'ACC_IND_3312', tx_count: 22, total_amount: 680000.0, avg_amount: 30909.0, device_count: 2, risk_score: 0.58, risk_level: 'MEDIUM', ring_score: 0.24 },
    { account_id: 'ACC_INTER_9', tx_count: 19, total_amount: 490000.0, avg_amount: 25789.4, device_count: 2, risk_score: 0.52, risk_level: 'MEDIUM', ring_score: 0.20 },
    { account_id: 'ACC_IND_8192', tx_count: 28, total_amount: 1240000.0, avg_amount: 44285.7, device_count: 3, risk_score: 0.48, risk_level: 'MEDIUM', ring_score: 0.15 },
    { account_id: 'ACC_CORP_102', tx_count: 85, total_amount: 4200000.0, avg_amount: 49411.7, device_count: 4, risk_score: 0.42, risk_level: 'MEDIUM', ring_score: 0.18 },
    { account_id: 'ACC_RETAIL_12', tx_count: 15, total_amount: 120000.0, avg_amount: 8000.0, device_count: 1, risk_score: 0.15, risk_level: 'LOW', ring_score: 0.02 },
    { account_id: 'ACC_MERCH_501', tx_count: 240, total_amount: 3100000.0, avg_amount: 12916.6, device_count: 2, risk_score: 0.11, risk_level: 'LOW', ring_score: 0.01 },
    { account_id: 'ACC_LEGAL_1', tx_count: 9, total_amount: 85000.0, avg_amount: 9444.4, device_count: 1, risk_score: 0.08, risk_level: 'LOW', ring_score: 0.00 },
  ];

  return handleRequest(
    `/api/accounts?${query.toString()}`,
    {},
    {
      accounts: mockAccounts.filter((a) => !search || a.account_id.toLowerCase().includes(search.toLowerCase())),
      total: mockAccounts.length,
    }
  );
}

// 10. Account Detail
export async function getAccountDetail(accountId) {
  const mockAccount = {
    account: {
      account_id: accountId,
      tx_count: 54,
      total_amount: 3840000.0,
      avg_amount: 71111.1,
      device_count: 5,
      risk_score: 0.88,
      risk_level: 'HIGH',
      ring_score: 0.87,
      created_at: '2025-06-12 14:22:00',
      status: 'UNDER_INVESTIGATION',
    },
    graph_features: {
      in_degree: 3,
      out_degree: 4,
      pagerank: 0.0421,
      ring_score: 0.87,
      community_id: 14,
      is_cut_vertex: false,
    },
    risk_level: 'HIGH',
    transaction_history: [
      { event_id: 'EVT-9001', ts: '2026-10-28 10:15:00', counterparty: 'ACC_MULE_4401', direction: 'OUT', amount: 850000.0, channel: 'IMPS', status: 'HOLD' },
      { event_id: 'EVT-8942', ts: '2026-10-27 19:40:00', counterparty: 'ACC_HUB_22', direction: 'OUT', amount: 450000.0, channel: 'UPI', status: 'COMPLETED' },
      { event_id: 'EVT-8901', ts: '2026-10-27 12:10:00', counterparty: 'ACC_LEGAL_1', direction: 'IN', amount: 25000.0, channel: 'NEFT', status: 'COMPLETED' },
      { event_id: 'EVT-8822', ts: '2026-10-26 21:05:00', counterparty: 'ACC_SHADOW_32', direction: 'OUT', amount: 320000.0, channel: 'IMPS', status: 'CHALLENGED' },
      { event_id: 'EVT-8799', ts: '2026-10-25 14:18:00', counterparty: 'ACC_UNKNOWN_10', direction: 'IN', amount: 500000.0, channel: 'RTGS', status: 'COMPLETED' },
    ],
    cases: [
      { case_id: 'CASE-2026-8801', state: 'PENDING_SUPERVISOR', amount: 850000.0, created_at: '2026-10-28 10:16:00' },
      { case_id: 'CASE-2026-7241', state: 'DECIDED_FRAUD', amount: 450000.0, created_at: '2026-10-27 19:42:00' },
    ],
    audit_trail: [
      { action: 'CHALLENGE_SENT', timestamp: '2026-10-28 10:15:30', details: { channel: 'SMS_OTP', timeout: '60s' } },
      { action: 'CHALLENGE_TIMEOUT', timestamp: '2026-10-28 10:16:30', details: { reason: 'No OTP received in SLA window' } },
      { action: 'CASE_OPENED', timestamp: '2026-10-28 10:16:35', details: { case_id: 'CASE-2026-8801' } },
    ],
  };

  return handleRequest(`/api/accounts/${accountId}`, {}, mockAccount);
}

// 11. Audit Events for Entity
export async function getAuditEvents(entityId) {
  const fallback = {
    entity_id: entityId || 'ALL',
    count: 6,
    events: [
      { log_id: 'LOG-991', timestamp: new Date(Date.now() - 1000 * 60 * 5).toISOString(), entity_type: 'CASE', entity_id: entityId || 'CASE-2026-8801', action: 'SUPERVISOR_ESCALATED', model_version: 'FraudSense-v2.1', details: { supervisor: 'checker_master', threshold: 500000 } },
      { log_id: 'LOG-990', timestamp: new Date(Date.now() - 1000 * 60 * 12).toISOString(), entity_type: 'CASE', entity_id: entityId || 'CASE-2026-8801', action: 'POLICY_RETRIEVED', model_version: 'Legacy fallback', details: { clauses: [], confidence: 0, note: 'Legacy fallback is not a grounded retrieval result' } },
      { log_id: 'LOG-989', timestamp: new Date(Date.now() - 1000 * 60 * 18).toISOString(), entity_type: 'CASE', entity_id: entityId || 'CASE-2026-8801', action: 'CASE_OPENED', model_version: 'StateMachine-v1', details: { analyst: 'A_KUMAR', route: 'HOLD_FOR_REVIEW' } },
      { log_id: 'LOG-988', timestamp: new Date(Date.now() - 1000 * 60 * 20).toISOString(), entity_type: 'PAYMENT', entity_id: 'EVT-9001', action: 'PAYMENT_SCORED', model_version: 'GAT+ConformalRisk_v2', details: { p_fraud: 0.89, action: 'HOLD_FOR_REVIEW' } },
      { log_id: 'LOG-987', timestamp: new Date(Date.now() - 1000 * 60 * 45).toISOString(), entity_type: 'ACCOUNT', entity_id: 'ACC_IND_9021', action: 'CHALLENGE_TIMEOUT', model_version: 'AuthGateway-v1', details: { challenge_type: 'BIOMETRIC_PUSH' } },
      { log_id: 'LOG-986', timestamp: new Date(Date.now() - 1000 * 60 * 90).toISOString(), entity_type: 'ACCOUNT', entity_id: 'ACC_MULE_4401', action: 'RING_SCORE_UPDATED', model_version: 'LouvainDetector-v3', details: { ring_score: 0.96, community: 14 } },
    ],
  };

  return handleRequest(`/api/audit/${entityId || 'recent'}`, {}, fallback);
}

// 12. RAG Policy Query\nexport async function queryRAG(question) {\n  const fallback = {\n    question,\n    result: {\n      text: 'Grounded policy retrieval is unavailable from this fallback. Connect to the backend RAG endpoint to retrieve and validate clauses.',\n      clauses: [],\n      passed_confidence_gate: false,\n      confidence_score: 0,\n    },\n  };\n\n  return handleRequest(\n    '/api/rag/query',\n    { method: 'POST', body: JSON.stringify({ question }) },\n    fallback,\n  );\n}\n

