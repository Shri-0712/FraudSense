import assert from 'node:assert/strict';
import { demoData, openCases, graphEdgeCount } from '../src/data/demoData.js';

const rowsShownOnCasesPage = openCases.filter((item) => item.owner === 'Anita Kumar');
assert.equal(demoData.cases.filter((item) => item.state === 'Open').length, rowsShownOnCasesPage.length, 'Dashboard open case count must equal open case rows.');
assert.equal(openCases.length, 3, 'Dashboard open cases and analyst queue must agree.');
assert.equal(graphEdgeCount, demoData.graph.edges.length, 'Dashboard edge count must equal the graph page.');

const primaryCase = demoData.cases.find((item) => item.id === demoData.caseId);
assert.ok(primaryCase, 'The featured case must exist in the cases fixture.');
assert.equal(primaryCase.amount, demoData.graph.edges.find((edge) => edge.main).amount, 'Featured payment amount must match its graph edge.');
assert.equal(primaryCase.score, demoData.payee.riskScore, 'Featured account risk score must match across payment and account views.');
assert.equal(demoData.graph.nodes.find((node) => node.id === demoData.payer.id).risk, demoData.payer.riskScore, 'Payer risk score must be consistent.');
for (const item of demoData.cases) {
  assert.ok(item.description && item.reasons.length > 0, `${item.id} must have case-specific description and reasons.`);
  assert.ok(item.accountHistory.length > 0, `${item.id} must show its own account history.`);
  const graph = item.graphKey === 'priya' ? demoData.graph : demoData.graphVariants[item.graphKey];
  assert.ok(graph, `${item.id} must have a graph view.`);
  assert.ok(graph.nodes.some((node) => node.id === item.payerId), `${item.id} graph must include its payer.`);
  assert.ok(graph.nodes.some((node) => node.id === item.payeeId), `${item.id} graph must include its payee.`);
  const mainPayment = graph.edges.find((edge) => edge.main);
  assert.ok(mainPayment, `${item.id} graph must label its payment edge.`);
  assert.equal(mainPayment.amount, item.amount, `${item.id} payment amount must match its graph edge.`);
  if (item.gate) assert.ok(item.amount >= 500000, `${item.id} supervisor eligibility requires the ₹5 lakh threshold.`);
  if (item.supervisorReviewPending) {
    assert.ok(item.gate, `${item.id} cannot await supervisor review unless the gate applies.`);
    assert.ok(item.supervisor, `${item.id} must identify the assigned supervisor.`);
    assert.match(item.previousState, /recommended release/i, `${item.id} supervisor review follows an analyst release recommendation.`);
  }
  if (item.state === 'Decided' && item.gate) assert.ok(item.supervisor, `${item.id} must show its supervisor when concurrence was required.`);
  if (item.state === 'Decided' && !item.gate) assert.equal(item.supervisor, '', `${item.id} must not imply supervisor concurrence without a gate.`);
}
const accountScores = new Map();
for (const graph of [demoData.graph, ...Object.values(demoData.graphVariants)]) {
  for (const node of graph.nodes) {
    if (accountScores.has(node.id)) assert.equal(node.risk, accountScores.get(node.id), `${node.id} account risk indicator must be consistent across screens.`);
    else accountScores.set(node.id, node.risk);
  }
}
assert.ok(demoData.cases.some((item) => item.action === 'Allow'), 'Recent payments must include an allowed payment outcome.');
assert.equal(new Set(demoData.cases.map((item) => item.description)).size, demoData.cases.length, 'Each payment must have a distinct description.');
console.log('Consistency check passed: cases, graph, risk scores, amounts, and supervisor gates agree.');
