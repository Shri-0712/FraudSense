import React, { useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { useRole } from '../context/RoleContext';
import { demoData, openCases, graphEdgeCount, formatINR } from '../data/demoData';

export default function DashboardPage() {
  const navigate = useNavigate();
  const { isHead, setDemoStep, setDemoDecisionRecorded, demoStep } = useRole();
  const pageTitle = isHead ? 'Dashboard' : 'Live payments';
  const purpose = isHead ? 'Review hold outcomes, decision quality, and emerging red flags.' : 'Payments are routed to allow, challenge, or hold based on the recorded risk indicators.';
  const startDemo = () => { setDemoDecisionRecorded(false); setDemoStep(0); navigate('/dashboard'); };
  return <div className="page-stack">
    <header className="page-heading"><div><h1>{pageTitle}</h1><p>{purpose}</p></div>{!isHead && demoStep < 0 && <button className="button primary" onClick={startDemo}>Start demo</button>}</header>
    {isHead ? <><p className="source-note">Presentation metrics for this workspace; not calculated from a live payment stream.</p><div className="metric-grid">{[['Hold rate', demoData.metrics.holdRate], ['False-hold rate', demoData.metrics.falseHoldRate], ['Time to decision', demoData.metrics.timeToDecision], ['Red-flag counts', demoData.metrics.redFlags]].map(([label, value]) => <article className="panel metric" key={label}><span>{label}</span><strong>{value}</strong></article>)}</div><RedFlagChecklist /></> : <>
      <section className="panel payment-focus"><div><span className="eyebrow">Latest routed payment · {demoData.cases[0].time}</span><h2>{demoData.cases[0].payerName} to a recipient under review</h2><p className="mono">{demoData.paymentId} · {demoData.payer.id} → {demoData.payee.id}</p><p>{demoData.cases[0].description}</p><p className="source-note">Presentation records · this workspace is not connected to a live payment rail or active GAT/DQN scoring.</p></div><div className="payment-number"><strong>{formatINR(demoData.cases[0].amount)}</strong><span>{demoData.cases[0].channel} · risk indicator {demoData.cases[0].score.toFixed(2)}</span></div></section>
      <section className="payment-decision"><div><span className="status-dot" /> Held for analyst review</div><p>{demoData.cases[0].reasons[0]} {demoData.cases[0].reasons[1]}</p><button className="button secondary" onClick={() => navigate(`/cases/${demoData.caseId}`)}>Open case</button></section>
      <section className="workflow-summary"><span className="eyebrow">How work moves</span><div className="workflow-strip"><span><b>1 · Payment routing</b><small>Allow proceeds · Challenge waits for verification · Hold opens a case</small></span><b>→</b><span><b>2 · Fraud analyst</b><small>Reviews held and uncertain payments, then records an outcome</small></span><b>→</b><span><b>3 · Supervisor</b><small>Reviews only gated release recommendations of ₹5 lakh or more</small></span><b>→</b><span><b>4 · Compliance</b><small>Prepares applicable reports after a suspected or confirmed reportable incident</small></span></div><p className="quiet-line">Fraud head oversight is ongoing and uses the dashboard; roles do not all handle every payment.</p></section>
      <section className="panel"><div className="section-heading"><div><h2>Recent payments</h2><p>Recent records across allow, challenge, and hold outcomes.</p></div><button className="text-button" onClick={() => navigate('/cases')}>Open case queues →</button></div><div className="table-wrap"><table><thead><tr><th>Payment / payer</th><th>Payee</th><th>Amount</th><th>Risk</th><th>Route</th><th>What happens next</th></tr></thead><tbody>{demoData.cases.map((item) => <tr key={item.paymentId} onClick={() => navigate(`/cases/${item.id}`)}><td className="mono">{item.paymentId}<small>{item.payerName} · {item.payerId}</small></td><td className="mono">{item.payeeId}</td><td>{formatINR(item.amount)}</td><td>{item.score.toFixed(2)}</td><td><span className={`status-pill route-${item.action.toLowerCase()}`}>{item.action}</span></td><td>{item.nextAction}</td></tr>)}</tbody></table></div></section>
      <p className="quiet-line">{openCases.length} cases await analyst review · {graphEdgeCount} relationship links in the Priya case graph.</p>
    </>}
  </div>;
}

function RedFlagChecklist() {
  const [checked, setChecked] = useState(() => { try { return JSON.parse(localStorage.getItem('fraudsense_redflag_checks') || '{}'); } catch { return {}; } });
  const toggle = (id) => setChecked((previous) => { const next = { ...previous, [id]: !previous[id] }; localStorage.setItem('fraudsense_redflag_checks', JSON.stringify(next)); return next; });
  const reviewed = demoData.redFlagChecklist.filter((item) => checked[item.id]).length;
  return <section className="panel redflag-checklist"><div className="section-heading"><div><h2>Red-flag review checklist</h2><p>Select signals reviewed in the featured case. This checklist supports review and does not change the risk indicator.</p></div><span className="count-chip">{reviewed} of {demoData.redFlagChecklist.length} checked</span></div>{demoData.redFlagChecklist.map((item) => <label className="check-row" key={item.id}><input type="checkbox" checked={Boolean(checked[item.id])} onChange={() => toggle(item.id)} /><span>{item.label}</span></label>)}</section>;
}
