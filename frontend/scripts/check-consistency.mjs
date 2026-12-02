// Cross-checks that the numbers different pages show come from one consistent database.
// Requires the API to be running:  uvicorn app.api_server:app --port 8000
import assert from 'node:assert/strict';

const BASE = process.env.VITE_API_URL || 'http://127.0.0.1:8000';
const get = async (p) => { const r = await fetch(BASE + p); assert.ok(r.ok, `${p} -> ${r.status}`); return r.json(); };

const stats = await get('/api/stats');
const cases = await get('/api/cases?state=All&limit=1');
assert.equal(cases.total, stats.cases_total, 'Dashboard case total must equal the cases list total.');

const heldAll = await get('/api/transactions?action=HOLD_FOR_REVIEW&split=&limit=1');
assert.equal(heldAll.total, stats.actions.HOLD_FOR_REVIEW, 'Held count must equal the held transactions list.');
const heldTest = await get('/api/transactions?action=HOLD_FOR_REVIEW&split=test&limit=1');
const live = await get('/api/transactions?action=HOLD_FOR_REVIEW&split=live&limit=1');
assert.equal(heldTest.total + live.total, stats.cases_total, 'Every held test-window or live payment must have exactly one case.');

const pats = await get('/api/patterns?limit=1');
assert.equal(pats.total, stats.pattern_instances, 'Pattern instance counts must agree.');

const top = (await get('/api/transactions?action=HOLD_FOR_REVIEW&limit=3')).transactions;
for (const t of top) {
  const g = await get(`/api/graph/transactions?ids=${t.event_id}`);
  const e = g.edges.find((x) => x.event_id === t.event_id);
  assert.ok(e, `${t.event_id} must appear in its own graph.`);
  assert.equal(e.p_fraud, t.p_fraud, `${t.event_id} risk must match between list and graph.`);
  assert.ok(g.nodes.some((n) => n.id === t.payer_id) && g.nodes.some((n) => n.id === t.payee_id), 'Graph must contain payer and payee.');
  const d = await get(`/api/transactions/${t.event_id}`);
  assert.ok(d.reasons && d.reasons.headline, `${t.event_id} must have reasoning.`);
}
console.log(`Consistency checks passed (${stats.payments_in_db} payments, ${stats.cases_total} cases, ${stats.pattern_instances} patterns).`);
