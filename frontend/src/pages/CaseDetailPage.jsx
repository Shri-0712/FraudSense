import React, { useCallback, useEffect, useState } from 'react';
import { Link, useParams } from 'react-router-dom';
import { api, formatINR, formatDate, pct, ACTION_LABEL, actionClass } from '../api';
import { useRole } from '../context/RoleContext';
import { useThresholds } from '../context/ModelContext';
import GraphExplorer, { GraphLegend } from '../components/GraphExplorer';
import ReasonPanel from '../components/ReasonPanel';
import DecisionFlow from '../components/DecisionFlow';
import { RagSteps } from '../components/RagFlow';
import { Answer } from '../components/ChatPanel';
import { TxTable } from './DashboardPage';
import { STATE_LABEL } from './CasesPage';

const OUTCOMES = [
  ['CONFIRM_FRAUD', 'Confirm laundering / fraud'],
  ['ATTEMPTED_FRAUD', 'Attempted fraud (stopped)'],
  ['FALSE_POSITIVE', 'Legitimate · release payment'],
  ['NEED_INFO', 'Need more information'],
];

export default function CaseDetailPage() {
  const { id } = useParams();
  const { role, isSupervisor, setSelectedCaseId } = useRole();
  const thresholds = useThresholds();
  const [data, setData] = useState(null);
  const [error, setError] = useState('');
  const [tab, setTab] = useState('graph');
  const [highlight, setHighlight] = useState(null);
  const [selNode, setSelNode] = useState(null);
  const [selEdge, setSelEdge] = useState(null);

  const load = useCallback(() => {
    api.caseDetail(id).then((d) => { setData(d); setError(''); setHighlight(d.patterns?.[0]?.pattern_id ?? null); }).catch((e) => setError(e.message));
  }, [id]);
  useEffect(() => { setSelectedCaseId(id); load(); }, [id, load, setSelectedCaseId]);

  if (error) return <div className="page-stack"><div className="rag-error">{error}</div><Link to="/cases" className="text-button">← Back to cases</Link></div>;
  if (!data) return <div className="page-stack"><p className="quiet-line">Loading case…</p></div>;
  const { case: c, transaction: t, reasons, graph } = data;
  const edge = selEdge && graph.edges.find((e) => e.event_id === selEdge.event_id);
  return (
    <div className="page-stack">
      <header className="page-heading">
        <div>
          <span className="eyebrow"><Link to="/cases">Cases</Link> / {c.case_id}</span>
          <h1>{formatINR(c.amount)} {t.channel} payment held</h1>
          <p className="mono">{t.event_id} · {t.payer_id} → {t.payee_id} · {formatDate(t.ts)} · paid as {t.amount_paid?.toLocaleString('en-IN')} {t.currency}</p>
        </div>
        <div className="case-status">
          <span className="count-chip">{STATE_LABEL[c.state] || c.state}</span>
          <span className={`status-pill ${actionClass(c.action)}`}>{ACTION_LABEL[c.action]}</span>
          <strong>{pct(c.p_fraud, 2)} risk</strong>
          {c.requires_supervisor ? <small className="quiet-line">≥ ₹50,000: release needs supervisor</small> : null}
        </div>
      </header>

      <div className="case-layout">
        <section className="panel">
          <h2>Why this payment was held</h2>
          <ReasonPanel reasons={reasons} onPattern={(pid) => { setHighlight(pid); setTab('graph'); }} activePattern={highlight} />
          <details className="reason-summary"><summary>Full reasoning as recorded</summary><ul>{(reasons?.summary || []).map((l, i) => <li key={i}>{l}</li>)}</ul></details>
          <p className="source-note">Ground truth (evaluation only, hidden from the model): {t.label === 1 ? `laundering${t.pattern_type ? ` · ${t.pattern_type}` : ''}` : 'legitimate'}.</p>
        </section>

        <section className="panel">
          <div className="tab-row" role="tablist">
            {[['graph', 'Account graph'], ['flow', 'Decision flow'], ['payer', 'Payer history'], ['payee', 'Payee history'], ['policy', 'Policy'], ['audit', 'Audit']].map(([k, l]) => (
              <button key={k} role="tab" aria-selected={tab === k} className={tab === k ? 'active' : ''} onClick={() => setTab(k)}>{l}</button>
            ))}
          </div>
          {tab === 'graph' && (
            <>
              <GraphExplorer graph={graph} thresholds={thresholds} highlight={highlight} patternLayout height={440}
                selectedNode={selNode?.id} selectedEdge={selEdge?.event_id}
                onSelectNode={(n) => { setSelNode(n); setSelEdge(null); }} onSelectEdge={(e) => { setSelEdge(e); setSelNode(null); }} />
              <GraphLegend patterns={graph.patterns || []} highlight={highlight} onHighlight={setHighlight} />
              {edge && <p className="source-note"><span className="mono">{edge.event_id}</span> · {formatINR(edge.amount)} · {formatDate(edge.ts)} · risk {pct(edge.p_fraud, 1)} {edge.action && <span className={`status-pill ${actionClass(edge.action)}`}>{ACTION_LABEL[edge.action]}</span>}</p>}
              {selNode && <p className="source-note"><span className="mono">{selNode.id}</span> · {selNode.entity_name || ''} · sent {selNode.tx_out ?? 0} / received {selNode.tx_in ?? 0} · max risk {pct(selNode.max_risk, 1)}</p>}
              <Link className="text-button" to={`/graph?tx=${t.event_id}`}>Open in graph explorer (playback, expand, 2 hops) →</Link>
            </>
          )}
          {tab === 'flow' && <><DecisionFlow eventId={t.event_id} height={520} compact /><Link className="text-button" to={`/flow?tx=${t.event_id}`}>Open full screen →</Link></>}
          {tab === 'payer' && <TxTable rows={data.payer_history} />}
          {tab === 'payee' && <TxTable rows={data.payee_history} />}
          {tab === 'policy' && <PolicyTab rag={data.rag_check} clauses={reasons?.policy_clauses || []} />}
          {tab === 'audit' && <ul className="side-list">{(data.audit_trail || []).map((a, i) => <li key={i}><b>{a.action}</b> · {formatDate(a.timestamp, true)} <small className="mono">{JSON.stringify(a.details)}</small></li>)}{!data.audit_trail?.length && <li className="quiet-line">No audit events.</li>}</ul>}
        </section>
      </div>

      {isSupervisor
        ? <SupervisorForm c={c} onDone={load} />
        : <DecisionForm c={c} role={role} suggested={reasons?.policy_clauses || []} onDone={load} />}
    </div>
  );
}

function PolicyTab({ rag, clauses }) {
  const [showSteps, setShowSteps] = useState(false);
  const [picked, setPicked] = useState(null);
  if (!rag) return null;
  if (rag.error) return <p className="rag-error">Policy retrieval unavailable: {rag.error}</p>;
  return (
    <div>
      <p className="source-note">Automatic question: {rag.auto_query}</p>
      <Answer text={rag.answer} citations={(rag.clauses || []).map((c) => ({ cite: c.id, title: c.id, text: c.summary }))} />
      {rag.steps?.length > 0 && <button type="button" className="text-button" onClick={() => setShowSteps((v) => !v)}>{showSteps ? 'Hide' : 'Show'} how the assistant retrieved this ({rag.steps.length} steps)</button>}
      {showSteps && <RagSteps steps={rag.steps} picked={picked} onPick={setPicked} />}
      <div className="clause-grid">{rag.clauses.map((cl) => <article className="clause-card" key={cl.id}><div className="clause-meta"><strong>{cl.id}</strong><span>{(cl.topic || '').replace(/_/g, ' ')}</span></div><p>{cl.summary}</p></article>)}</div>
      {clauses.length > 0 && <p className="reason-clauses">Clauses attached by the reasoning: {clauses.map((x) => <span key={x} className="clause-tag mono">{x}</span>)}</p>}
    </div>
  );
}

function DecisionForm({ c, role, suggested, onDone }) {
  const [clauses, setClauses] = useState([]);
  const [outcome, setOutcome] = useState('CONFIRM_FRAUD');
  const [clause, setClause] = useState('');
  const [reason, setReason] = useState('');
  const [msg, setMsg] = useState('');
  const [err, setErr] = useState('');
  useEffect(() => { api.clauses().then((r) => { setClauses(r.clauses); setClause(suggested[0] || r.clauses[0]?.id || ''); }).catch(() => {}); }, [suggested]);
  const decided = c.state.startsWith('DECIDED') || c.state === 'PENDING_SUPERVISOR';
  const submit = async (e) => {
    e.preventDefault(); setErr(''); setMsg('');
    try { const r = await api.decide(c.case_id, { outcome, reason, clause_id: clause, role }); setMsg(`Recorded. Case is now ${STATE_LABEL[r.new_state] || r.new_state}.`); onDone(); }
    catch (x) { setErr(x.message); }
  };
  return (
    <section className="panel decision-form">
      <h2>Record decision</h2>
      {decided && <p className="quiet-line">This case is {STATE_LABEL[c.state] || c.state}. A new decision is appended to the audit trail.</p>}
      <form onSubmit={submit} className="form-grid">
        <label>Outcome<select className="select" value={outcome} onChange={(e) => setOutcome(e.target.value)}>{OUTCOMES.map(([v, l]) => <option key={v} value={v}>{l}</option>)}</select></label>
        <label>Policy clause relied on<select className="select" value={clause} onChange={(e) => setClause(e.target.value)}>{clauses.map((cl) => <option key={cl.id} value={cl.id}>{cl.id}{suggested.includes(cl.id) ? ' (suggested)' : ''} · {(cl.topic || '').replace(/_/g, ' ')}</option>)}</select></label>
        <label className="span-2">Reason<textarea className="input" required rows={3} value={reason} onChange={(e) => setReason(e.target.value)} placeholder="What in the reasoning, graph or histories supports this outcome?" /></label>
        <button className="button primary" type="submit">Submit decision</button>
      </form>
      {outcome === 'FALSE_POSITIVE' && c.requires_supervisor ? <p className="source-note">This hold is ₹50,000 or more, so releasing it goes to a supervisor first (FS-RULE-SUP-01).</p> : null}
      {msg && <p className="success-message">{msg}</p>}
      {err && <p className="rag-error">{err}</p>}
    </section>
  );
}

function SupervisorForm({ c, onDone }) {
  const [note, setNote] = useState('');
  const [msg, setMsg] = useState('');
  const [err, setErr] = useState('');
  if (c.state !== 'PENDING_SUPERVISOR') return <section className="panel"><p className="quiet-line">No release is waiting for supervisor approval on this case ({STATE_LABEL[c.state] || c.state}).</p></section>;
  const act = async (approved) => {
    setErr('');
    try { const r = await api.supervise(c.case_id, { approved, note }); setMsg(`Recorded. Case is now ${STATE_LABEL[r.new_state] || r.new_state}.`); onDone(); }
    catch (x) { setErr(x.message); }
  };
  return (
    <section className="panel decision-form">
      <h2>Supervisor review</h2>
      <p>The analyst proposed releasing this {formatINR(c.amount)} payment.</p>
      <label>Note<textarea className="input" rows={2} value={note} onChange={(e) => setNote(e.target.value)} /></label>
      <div className="button-row"><button className="button primary" onClick={() => act(true)}>Approve release</button><button className="button secondary" onClick={() => act(false)}>Return to analyst</button></div>
      {msg && <p className="success-message">{msg}</p>}
      {err && <p className="rag-error">{err}</p>}
    </section>
  );
}
