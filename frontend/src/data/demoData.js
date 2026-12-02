// Single deterministic source for every number and entity shown in the demo.
export const demoData = {
  seed: 42,
  caseId: 'CASE-2026-8801',
  paymentId: 'PAY-2026-1042',
  payer: { id: 'ACC_PRIYA_9021', name: 'Priya Sharma', riskScore: 0.88, reasons: ['New device used for a high-value transfer', 'Three rapid transfers in 10 minutes'] },
  payee: { id: 'ACC_MULE_4401', name: 'Recipient account', riskScore: 0.94, reasons: ['Previously linked to a confirmed mule account', 'Rapid onward transfers'] },
  cases: [
    { id: 'CASE-2026-8801', paymentId: 'PAY-2026-1042', payerId: 'ACC_PRIYA_9021', payeeId: 'ACC_MULE_4401', payerName: 'Priya Sharma', amount: 850000, channel: 'IMPS', score: 0.94, action: 'Hold', state: 'Open', owner: 'Anita Kumar', gate: true, supervisorReviewPending: false, supervisor: 'Rohan Verma', time: '10:42:18', description: 'High-value IMPS transfer to a recipient linked to rapid onward movement.', reasons: ['Recipient account is linked to a suspected mule network.', 'Funds moved rapidly through connected accounts.', 'New device and transfer value warrant review.'], previousState: 'Payment held; analyst review pending.', nextAction: 'Fraud analyst reviews evidence and records an outcome. If release is proposed, supervisor concurrence is required because the amount exceeds ₹5 lakh.', accountHistory: [{ time: '09:18:00', activity: 'New device linked to payer', amount: 0, ref: 'ACC_DEVICE_18' }, { time: '10:45:02', activity: 'Rapid onward payment from recipient', amount: 820000, ref: 'ACC_HUB_22' }, { time: '10:49:41', activity: 'Further transfer from connected account', amount: 790000, ref: 'ACC_MULE_9011' }], graphKey: 'priya' },
    { id: 'CASE-2026-8802', paymentId: 'PAY-2026-1043', payerId: 'ACC_IND_3312', payeeId: 'ACC_CRYPTO_99', payerName: 'R. Iyer', amount: 125000, channel: 'UPI', score: 0.62, action: 'Challenge', state: 'Open', owner: 'Anita Kumar', gate: false, supervisor: '', time: '10:36:02', description: 'UPI transfer requires payer verification before it can proceed.', reasons: ['Recipient is new to this payer.', 'Payment amount differs from the payer’s recent pattern.', 'No confirmed mule-network link is present in this scenario.'], previousState: 'Payment challenged; customer verification pending.', nextAction: 'Fraud analyst reviews the verification response and either releases the payment or opens an investigation.', accountHistory: [{ time: '10:21:11', activity: 'Device observed on payer account', amount: 0, ref: 'ACC_DEVICE_3312' }, { time: '10:36:02', activity: 'Payment challenged pending verification', amount: 125000, ref: 'ACC_CRYPTO_99' }], graphKey: 'verification' },
    { id: 'CASE-2026-8803', paymentId: 'PAY-2026-1044', payerId: 'ACC_CORP_102', payeeId: 'ACC_CORP_BEN_700', payerName: 'Northstar Ltd', amount: 640000, channel: 'RTGS', score: 0.92, action: 'Hold', state: 'Pending supervisor', owner: 'Anita Kumar', gate: true, supervisorReviewPending: true, supervisor: 'Rohan Verma', time: '10:32:44', description: 'RTGS payment held after a first-time high-value beneficiary transfer triggered verification.', reasons: ['First transfer to this beneficiary.', 'Corporate payment timing was unusual.', 'Authorized contact verification supports release; risk and amount thresholds require independent concurrence.'], previousState: 'Analyst reviewed the response and recommended release as legitimate.', nextAction: 'Supervisor reviews the analyst’s rationale and evidence, then approves release or returns the case for further review.', outcome: 'Analyst recommends legitimate · awaiting supervisor', accountHistory: [{ time: 'Yesterday 14:10', activity: 'Prior corporate transfer', amount: 210000, ref: 'ACC_VENDOR_54' }, { time: '10:32:44', activity: 'First high-value RTGS to beneficiary', amount: 640000, ref: 'ACC_CORP_BEN_700' }, { time: '10:38:12', activity: 'Authorized contact verification completed', amount: 0, ref: 'Corporate contact' }], graphKey: 'corporate' },
    { id: 'CASE-2026-8804', paymentId: 'PAY-2026-1045', payerId: 'ACC_IND_8192', payeeId: 'ACC_SHADOW_32', payerName: 'S. Patel', amount: 675000, channel: 'IMPS', score: 0.79, action: 'Hold', state: 'Open', owner: 'Anita Kumar', gate: true, supervisorReviewPending: false, supervisor: 'Rohan Verma', time: '10:18:26', description: 'High-value IMPS transfer to a newly observed account with unusual routing.', reasons: ['Recipient account has limited history.', 'Transfer path includes an intermediary account.', 'Amount exceeds the supervisor review threshold.'], previousState: 'Payment held; analyst review pending.', nextAction: 'Fraud analyst checks the account history. If release is proposed, Rohan Verma reviews the evidence before release.', accountHistory: [{ time: '09:56:41', activity: 'Transfer to intermediary account', amount: 180000, ref: 'ACC_ROUTE_74' }, { time: '10:03:18', activity: 'Intermediary routed funds to recipient', amount: 165000, ref: 'ACC_SHADOW_32' }, { time: '10:18:26', activity: 'High-value IMPS held for review', amount: 675000, ref: 'ACC_SHADOW_32' }], graphKey: 'patel' },
    { id: 'PAY-2026-1046', paymentId: 'PAY-2026-1046', payerId: 'ACC_SAL_4430', payeeId: 'ACC_RENT_110', payerName: 'M. Das', amount: 18500, channel: 'UPI', score: 0.08, action: 'Allow', state: 'Routed', owner: 'Payment decision service', gate: false, supervisor: '', time: '10:14:09', description: 'Routine recurring rent payment to an established beneficiary.', reasons: ['Established payer–beneficiary relationship.', 'Amount is consistent with prior payments.', 'No high-risk relationship signal was identified in this scenario.'], previousState: 'Payment passed routing checks.', nextAction: 'Payment proceeds. No case review is required unless a later monitoring signal is raised.', accountHistory: [{ time: 'Last month', activity: 'Recurring rent payment', amount: 18200, ref: 'ACC_RENT_110' }, { time: '10:14:09', activity: 'Routine rent payment allowed', amount: 18500, ref: 'ACC_RENT_110' }], graphKey: 'rent' },
  ],
  clauses: [
    { id: 'MD-3.4.2', paragraph: '3.4.2', summary: 'Monitor transactions in real time and watch unusual activity, especially in money mule accounts, to contain unauthorised or fraudulent transactions.', kind: 'Regulatory', verified: true },
    { id: 'MD-3.1.1', paragraph: '3.1.1', summary: 'Early warning signals should trigger deeper investigation and preventive measures through the bank’s red-flagging framework.', kind: 'Regulatory', verified: true },
    { id: 'FS-RULE-07', paragraph: 'Internal rule 07', summary: 'In this presentation workflow, a payment of ₹5 lakh or more with a risk indicator of 0.90 or higher is held. A proposed legitimate release requires independent supervisor review. This is an internal scenario rule, not an RBI threshold.', kind: 'Internal design rule', verified: true },
  ],
  graph: {
    nodes: [
      { id: 'ACC_PRIYA_9021', hop: 0, side: 'payer', risk: 0.88, ring: false, reasons: ['New device', 'Rapid transfer pattern'] },
      { id: 'ACC_PRIYA_9021B', hop: 1, risk: 0.31, ring: false, reasons: ['Shared device'] },
      { id: 'ACC_MULE_4401', hop: 0, side: 'payee', risk: 0.94, ring: true, reasons: ['Mule account link', 'Rapid onward transfers'] },
      { id: 'ACC_HUB_22', hop: 1, risk: 0.81, ring: true, reasons: ['Connected to mule accounts'] },
      { id: 'ACC_MULE_9011', hop: 2, risk: 0.79, ring: true, reasons: ['Mule account link'] },
      { id: 'ACC_LEGAL_1', hop: 1, risk: 0.12, ring: false, reasons: ['No notable risk signals'] },
      { id: 'ACC_DEVICE_18', hop: 1, risk: 0.55, ring: false, reasons: ['Shared device'] },
      { id: 'ACC_SHADOW_32', hop: 2, risk: 0.72, ring: true, reasons: ['Rapid onward transfers'] },
    ],
    edges: [
      { from: 'ACC_PRIYA_9021', to: 'ACC_MULE_4401', amount: 850000, time: '10:42:18', main: true },
      { from: 'ACC_MULE_4401', to: 'ACC_HUB_22', amount: 820000, time: '10:45:02' },
      { from: 'ACC_HUB_22', to: 'ACC_MULE_9011', amount: 790000, time: '10:49:41' },
      { from: 'ACC_HUB_22', to: 'ACC_SHADOW_32', amount: 250000, time: '10:51:10' },
      { from: 'ACC_DEVICE_18', to: 'ACC_PRIYA_9021', amount: 0, time: '09:18:00', type: 'Shared device' },
      { from: 'ACC_LEGAL_1', to: 'ACC_PRIYA_9021', amount: 25000, time: '08:02:16' },
      { from: 'ACC_PRIYA_9021B', to: 'ACC_MULE_4401', amount: 15000, time: 'Yesterday 16:24' },
    ],
  },
  graphVariants: {
    verification: { nodes: [
      { id: 'ACC_IND_3312', hop: 0, side: 'payer', risk: 0.61, reasons: ['New beneficiary', 'Verification pending'] },
      { id: 'ACC_DEVICE_3312', hop: 1, risk: 0.44, reasons: ['Device recently seen on this payer'] },
      { id: 'ACC_CRYPTO_99', hop: 0, side: 'payee', risk: 0.68, reasons: ['Beneficiary category requires confirmation'] },
    ], edges: [
      { from: 'ACC_IND_3312', to: 'ACC_CRYPTO_99', amount: 125000, time: '10:36:02', main: true },
      { from: 'ACC_DEVICE_3312', to: 'ACC_IND_3312', amount: 0, time: '10:21:11', type: 'Shared device' },
    ] },
    corporate: { nodes: [
      { id: 'ACC_CORP_102', hop: 0, side: 'payer', risk: 0.92, reasons: ['First-time beneficiary', 'Verification completed'] },
      { id: 'ACC_VENDOR_54', hop: 1, risk: 0.24, reasons: ['Established corporate beneficiary'] },
      { id: 'ACC_CORP_BEN_700', hop: 0, side: 'payee', risk: 0.46, reasons: ['No confirmed adverse link in this payment'] },
    ], edges: [
      { from: 'ACC_CORP_102', to: 'ACC_CORP_BEN_700', amount: 640000, time: '10:32:44', main: true },
      { from: 'ACC_VENDOR_54', to: 'ACC_CORP_102', amount: 210000, time: 'Yesterday 14:10' },
    ] },
    patel: { nodes: [
      { id: 'ACC_IND_8192', hop: 0, side: 'payer', risk: 0.73, reasons: ['High-value transfer', 'New route'] },
      { id: 'ACC_ROUTE_74', hop: 1, risk: 0.65, reasons: ['Intermediary in transfer path'] },
      { id: 'ACC_SHADOW_32', hop: 0, side: 'payee', risk: 0.72, ring: true, reasons: ['Limited account history', 'Unusual routing'] },
    ], edges: [
      { from: 'ACC_IND_8192', to: 'ACC_SHADOW_32', amount: 675000, time: '10:18:26', main: true },
      { from: 'ACC_IND_8192', to: 'ACC_ROUTE_74', amount: 180000, time: '09:56:41' },
      { from: 'ACC_ROUTE_74', to: 'ACC_SHADOW_32', amount: 165000, time: '10:03:18' },
    ] },
    rent: { nodes: [
      { id: 'ACC_SAL_4430', hop: 0, side: 'payer', risk: 0.08, reasons: ['Consistent recurring payment pattern'] },
      { id: 'ACC_RENT_HIST_05', hop: 1, risk: 0.06, reasons: ['Prior rent-payment relationship'] },
      { id: 'ACC_RENT_110', hop: 0, side: 'payee', risk: 0.04, reasons: ['Established beneficiary'] },
    ], edges: [
      { from: 'ACC_SAL_4430', to: 'ACC_RENT_110', amount: 18500, time: '10:14:09', main: true },
      { from: 'ACC_SAL_4430', to: 'ACC_RENT_HIST_05', amount: 18200, time: 'Last month' },
    ] },
  },
  audit: [
    { time: '10:14:09', actor: 'Payment decision service', action: 'Payment allowed', id: 'PAY-2026-1046', clauses: [], json: { payment_id: 'PAY-2026-1046', risk_score: 0.08, action: 'ALLOW', source: 'Scenario record' } },
    { time: '10:32:44', actor: 'Payment decision service', action: 'Payment held for verification', id: 'PAY-2026-1044', clauses: ['FS-RULE-07'], json: { payment_id: 'PAY-2026-1044', risk_score: 0.92, action: 'HOLD', source: 'Scenario record', clause_ids: ['FS-RULE-07'] } },
    { time: '10:38:12', actor: 'Anita Kumar · Fraud analyst', action: 'Verification reviewed; release recommended', id: 'CASE-2026-8803', clauses: [], json: { case_id: 'CASE-2026-8803', actor: 'Anita Kumar', role: 'Fraud analyst', prior_state: 'Payment held; verification complete', outcome: 'Legitimate · release recommended', next_state: 'Pending supervisor concurrence', clause_ids: [] } },
    { time: '10:38:13', actor: 'Case orchestration service', action: 'Supervisor review requested · amount exceeds ₹5 lakh threshold', id: 'CASE-2026-8803', clauses: ['FS-RULE-07'], json: { case_id: 'CASE-2026-8803', assigned_to: 'Rohan Verma', prior_state: 'Analyst recommended legitimate release', next_state: 'Pending supervisor concurrence', approval_threshold_inr: 500000, clause_ids: ['FS-RULE-07'] } },
    { time: '10:42:18', actor: 'Payment decision service', action: 'Payment held for review', id: 'PAY-2026-1042', clauses: ['MD-3.4.2', 'FS-RULE-07'], json: { payment_id: 'PAY-2026-1042', risk_score: 0.94, action: 'HOLD', source: 'Scenario record', clause_ids: ['MD-3.4.2', 'FS-RULE-07'] } },
    { time: '10:42:19', actor: 'Case orchestration service', action: 'Case opened and assigned to Anita Kumar', id: 'CASE-2026-8801', clauses: ['MD-3.4.2'], json: { case_id: 'CASE-2026-8801', payment_id: 'PAY-2026-1042', assigned_to: 'Anita Kumar', prior_state: 'Payment held', next_state: 'Analyst review pending' } },
    { time: '10:44:03', actor: 'Anita Kumar · Fraud analyst', action: 'Evidence review started', id: 'CASE-2026-8801', clauses: ['MD-3.4.2'], json: { case_id: 'CASE-2026-8801', actor: 'Anita Kumar', role: 'Fraud analyst', action: 'Evidence review started', state: 'Open' } },
  ],
  metrics: { holdRate: '3.2%', falseHoldRate: '0.4%', timeToDecision: '8m 12s', redFlags: 12 },
  redFlagChecklist: [
    { id: 'high-risk', label: 'Risk score is above the hold threshold' },
    { id: 'mule-link', label: 'Recipient is linked to a suspected mule account' },
    { id: 'rapid-movement', label: 'Funds moved rapidly through connected accounts' },
    { id: 'new-device', label: 'Payer used a new device' },
  ],
};

export const openCases = demoData.cases.filter((item) => item.state === 'Open');
export const graphEdgeCount = demoData.graph.edges.length;
export const formatINR = (amount) => new Intl.NumberFormat('en-IN', { style: 'currency', currency: 'INR', maximumFractionDigits: 0 }).format(amount);
