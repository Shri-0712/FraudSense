import React from 'react';
import { useNavigate } from 'react-router-dom';
import { useRole } from '../context/RoleContext';
import { demoData, formatINR } from '../data/demoData';

function CaseRows({ records, openCase, supervisor = false }) {
  return <div className="table-wrap"><table><thead><tr><th>Case / payment</th><th>Payer</th><th>Amount</th><th>Risk</th><th>Prior state</th><th>Next step</th><th /></tr></thead><tbody>{records.map((item) => <tr key={item.id} onClick={() => openCase(item)}><td><span className="mono">{item.id}</span>{item.id !== item.paymentId && <small>{item.paymentId}</small>}</td><td>{item.payerName}<small>{item.payerId}</small></td><td>{formatINR(item.amount)}<small>{item.channel}</small></td><td>{item.score.toFixed(2)}</td><td>{item.previousState}</td><td>{supervisor ? `Review by ${item.supervisor}` : item.nextAction}</td><td><button className="button secondary" onClick={(event) => { event.stopPropagation(); openCase(item); }}>{supervisor ? 'Review case' : 'Open case'}</button></td></tr>)}</tbody></table></div>;
}

export default function CasesPage() {
  const navigate = useNavigate();
  const { isSupervisor, setSelectedCaseId } = useRole();
  const openCase = (item) => { setSelectedCaseId(item.id); navigate(`/cases/${item.id}`); };
  const queue = isSupervisor
    ? demoData.cases.filter((item) => item.supervisorReviewPending)
    : demoData.cases.filter((item) => item.state === 'Open' && item.owner === 'Anita Kumar');
  const history = isSupervisor ? [] : demoData.cases.filter((item) => item.state !== 'Open');
  const title = isSupervisor ? 'Approval queue' : 'Cases';
  return <div className="page-stack">
    <header className="page-heading"><div><h1>{title}</h1><p>{isSupervisor ? 'Review analyst recommendations that meet the supervisor approval gate.' : 'Held and uncertain payments assigned for analyst review.'}</p></div><span className="count-chip">{queue.length} awaiting {isSupervisor ? 'supervisor review' : 'analyst review'}</span></header>
    {isSupervisor && <section className="workflow-summary"><span className="eyebrow">Supervisor responsibility</span><h2>Independent release review</h2><p><b>Previous state:</b> the analyst reviewed the evidence and recommended a legitimate outcome.</p><p><b>Your task:</b> inspect the evidence and cited rules in Case detail. Decide whether release is supported or the case should return for investigation. The approval control is not enabled in this presentation.</p><p><b>Gate:</b> payment amount is at or above ₹5 lakh and analyst recommends release.</p></section>}
    <section className="panel"><div className="section-heading"><div><h2>{isSupervisor ? 'Awaiting your review' : 'Active analyst queue'}</h2><p>{isSupervisor ? 'The hold remains in place until the independent review is complete.' : 'Open a case to review its own reasons, history, and connected-account evidence.'}</p></div></div>{queue.length ? <CaseRows records={queue} openCase={openCase} supervisor={isSupervisor} /> : <p className="quiet-line">No cases currently require this role’s review.</p>}</section>
    {!isSupervisor && <section className="panel"><div className="section-heading"><div><h2>Other routed outcomes</h2><p>Challenge and allow outcomes remain visible here for context; only held or uncertain payments enter the analyst queue.</p></div></div><CaseRows records={history} openCase={openCase} /></section>}
    <section className="workflow-strip"><strong>Role handoff</strong><span>Analyst investigates</span><b>→</b><span>Supervisor reviews only gated release recommendations</span><b>→</b><span>Compliance prepares reports for reportable incidents</span></section>
  </div>;
}
