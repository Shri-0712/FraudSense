import React, { useEffect, useMemo, useState } from 'react';
import { Link } from 'react-router-dom';
import FlowCanvas from './FlowCanvas';
import { api, compactINR, formatINR, formatDate, pct, ACTION_LABEL, OUTCOME_COLORS } from '../api';

// Every module of the scoring pipeline, laid out left -> right. col/row are grid positions.
const MODULES = {
  payment: { col: 0, row: 1, icon: '₹', title: 'Payment received', about: 'A payment between two accounts arrives for scoring.' },
  features: { col: 1, row: 1, icon: '▤', title: 'Feature store', about: '30 causal features from the payment and strictly earlier payments: payer history, payee fan-in, pass-through, new relationships.' },
  graph: { col: 2, row: 0, icon: '◎', title: 'Graph snapshot', about: 'Hourly snapshot of the account graph: accounts are nodes, payments are edges.' },
  gat: { col: 3, row: 0, icon: '⌘', title: 'GAT encoder', about: '2-layer, 4-head graph attention network: 64-d embeddings for payer and payee, scored by an edge head.' },
  gbdt: { col: 3, row: 2, icon: '♣', title: 'Gradient-boosted head', about: 'Tree model over the 30 features (graph-aware). The no-graph baseline is shown for reference.' },
  ensemble: { col: 4, row: 1, icon: '⊕', title: 'Ensemble', about: 'Weighted combination of the GAT and tree logits (weight chosen on 7 Sept). Cold-start accounts use the trees only.' },
  calibration: { col: 5, row: 1, icon: '∿', title: 'Calibration', about: 'Platt scaling turns the combined score into a probability of laundering.' },
  conformal: { col: 6, row: 1, icon: '{ }', title: 'Conformal set', about: 'Class-conditional split conformal at 90% coverage: {LEGIT}, {FRAUD}, both or empty.' },
  router: { col: 7, row: 1, icon: '⇶', title: 'Cost-aware router', about: 'ALLOW only if the set is {LEGIT}; otherwise CHALLENGE, upgraded to HOLD when risk ≥ hold threshold and holding has the higher expected payoff.' },
  policy: { col: 8, row: 1, icon: '§', title: 'Policy gate', about: 'Internal rules: a hold needs a case (FS-RULE-CASE-01); releasing a hold ≥ ₹50,000 needs a supervisor (FS-RULE-SUP-01).' },
  ALLOW: { col: 9, row: 0, icon: '✓', title: 'Allow', about: 'Payment goes through with no friction.' },
  CHALLENGE: { col: 9, row: 1, icon: '?', title: 'Challenge', about: 'Step-up verification is sent to the payer.' },
  HOLD_FOR_REVIEW: { col: 9, row: 2, icon: '■', title: 'Hold for review', about: 'Payment is stopped and a case is opened.' },
  settle: { col: 10, row: 0, icon: '→', title: 'Payment settles', about: 'Allowed payments settle immediately.' },
  challenge: { col: 10, row: 1, icon: '⏱', title: 'Customer verification', about: 'Simulated. No answer within 5 minutes escalates to HOLD (FS-RULE-FAILSAFE-01).' },
  case: { col: 10, row: 2, icon: '▣', title: 'Case & analyst review', about: 'Analyst reviews reasons, graph, histories and policy, then decides.' },
  patterns: { col: 3, row: 3, icon: '◈', title: 'Pattern detectors', about: 'Rings, fans, scatter-gather, bursts, pass-through around the payment (72 h window).' },
  explain: { col: 6, row: 3, icon: '≋', title: 'Explainer', about: 'Occlusion on the deployed model: how much each signal moved the calibrated risk.' },
  rag: { col: 10, row: 3, icon: '❝', title: 'Policy retrieval (RAG)', about: 'Slow path: retrieves the policy clauses for the analyst; never delays the decision.' },
};

const EDGES = [
  ['payment', 'features'], ['features', 'graph'], ['graph', 'gat'], ['features', 'gbdt'], ['gat', 'ensemble'], ['gbdt', 'ensemble'],
  ['ensemble', 'calibration'], ['calibration', 'conformal'], ['conformal', 'router'], ['router', 'policy'],
  ['policy', 'ALLOW'], ['policy', 'CHALLENGE'], ['policy', 'HOLD_FOR_REVIEW'],
  ['ALLOW', 'settle'], ['CHALLENGE', 'challenge'], ['HOLD_FOR_REVIEW', 'case'], ['challenge', 'HOLD_FOR_REVIEW', 'timeout'],
  ['graph', 'patterns', null, true], ['calibration', 'explain', null, true], ['patterns', 'case', null, true], ['explain', 'case', null, true], ['case', 'rag', null, true],
];
const TAIL = { ALLOW: 'settle', CHALLENGE: 'challenge', HOLD_FOR_REVIEW: 'case' };

function fmt(label, v) {
  if (v === null || v === undefined) return '—';
  if (Array.isArray(v)) return v.length ? v.map((x) => String(x).split(':')[0]).join(', ') : 'none';
  if (typeof v === 'number') {
    if (/payoff|amount/i.test(label)) return compactINR(v);
    if (/risk|threshold|LEGIT in set|FRAUD in set|baseline/i.test(label)) return v < 0.001 && v > 0 ? v.toExponential(2) : pct(v, v < 0.01 ? 3 : 1);
    if (/weight/i.test(label)) return v.toFixed(2);
    return Number.isInteger(v) ? v.toLocaleString('en-IN') : v.toFixed(3);
  }
  if (/time/i.test(label)) return formatDate(v);
  return String(v);
}

export function buildFlow(trace) {
  const action = trace?.action;
  const tone = action ? OUTCOME_COLORS[action] : '#8dd3e5';
  const stages = trace?.stages || {};
  const takenSet = new Set(['payment', 'features', 'graph', 'gat', 'gbdt', 'ensemble', 'calibration', 'conformal', 'router', 'policy',
    'patterns', 'explain', ...(action ? [action, TAIL[action]] : []), ...(action === 'HOLD_FOR_REVIEW' ? ['rag'] : [])]);
  if (trace && !trace.scored) ['gat', 'gbdt', 'ensemble', 'calibration', 'conformal', 'router', 'policy', 'patterns', 'explain'].forEach((k) => takenSet.delete(k));
  const cold = stages.gat?.values?.Status?.startsWith('skipped');
  if (cold) takenSet.delete('gat');

  const nodes = Object.entries(MODULES).map(([id, m]) => {
    const st = stages[id] || (id === action ? { values: {} } : null);
    let rows = st ? Object.entries(st.values || {}).map(([k, v]) => [k, fmt(k, v)]) : [];
    let badge;
    if (id === 'payment' && st) rows = [['Amount', compactINR(st.values.Amount)], ['Format', st.values.Format], ['Payer', st.values.Payer], ['Payee', st.values.Payee]];
    if (id === 'calibration' && st) badge = pct(st.values['Calibrated risk'], 1);
    if (id === 'router' && st) {
      const ev = st.values;
      rows = [['Allow', compactINR(ev['Expected payoff · Allow'])], ['Challenge', compactINR(ev['Expected payoff · Challenge'])],
        ['Hold', compactINR(ev['Expected payoff · Hold'])], ['Hold threshold', pct(ev['Hold threshold'], 2)]];
      badge = ACTION_LABEL[action];
    }
    if (['ALLOW', 'CHALLENGE', 'HOLD_FOR_REVIEW'].includes(id)) {
      rows = id === action ? [['Decision', 'taken'], ['Risk', pct(trace?.p_fraud, 1)]] : [['Decision', 'not taken']];
    }
    if (id === 'patterns' && st) rows = (st.values.Detected || []).slice(0, 4).map((x) => { const [t, ...rest] = String(x).split(':'); return [t.replace(/_/g, ' ').toLowerCase(), rest.length ? 'found' : '']; });
    const taken = takenSet.has(id) && (st || ['ALLOW', 'CHALLENGE', 'HOLD_FOR_REVIEW'].includes(id));
    const nodeTone = ['ALLOW', 'CHALLENGE', 'HOLD_FOR_REVIEW'].includes(id) ? OUTCOME_COLORS[id] : tone;
    return { id, col: m.col, row: m.row, icon: m.icon, title: st?.title || m.title, subtitle: rows.length ? null : m.about, rows,
      state: trace ? (taken ? 'taken' : 'idle') : 'idle', tone: nodeTone, badge, note: `${m.about}${st?.note ? `\n${st.note}` : ''}`,
      kind: ['ALLOW', 'CHALLENGE', 'HOLD_FOR_REVIEW'].includes(id) ? 'action' : 'module' };
  });
  const edges = EDGES.map(([from, to, label, dashed]) => ({
    from, to, label: label || undefined, dashed: !!dashed, tone,
    state: trace && takenSet.has(from) && takenSet.has(to) && !(from === 'challenge' && to === 'HOLD_FOR_REVIEW') ? 'taken' : 'idle',
  }));
  const order = ['payment', 'features', 'graph', 'gat', 'gbdt', 'patterns', 'ensemble', 'calibration', 'explain', 'conformal', 'router', 'policy',
    action, action && TAIL[action], action === 'HOLD_FOR_REVIEW' ? 'rag' : null].filter((x) => x && takenSet.has(x));
  return { nodes, edges, order };
}

/** Per-payment decision flow (with stage details) or, without a payment, the overall pipeline with branch volumes. */
export default function DecisionFlow({ eventId, height = 600, compact = false }) {
  const [trace, setTrace] = useState(null);
  const [summary, setSummary] = useState(null);
  const [error, setError] = useState('');
  const [sel, setSel] = useState(null);

  useEffect(() => {
    setTrace(null); setError(''); setSel(null);
    if (eventId) api.trace(eventId).then(setTrace).catch((e) => setError(e.message));
    else api.flowSummary().then(setSummary).catch((e) => setError(e.message));
  }, [eventId]);

  const flow = useMemo(() => {
    if (eventId) return trace ? buildFlow(trace) : null;
    const f = buildFlow(null);
    if (summary) {
      f.nodes.forEach((n) => {
        if (n.kind === 'action') {
          const r = summary.test_rates?.[n.id]; const b = summary.by_action_in_db?.[n.id];
          n.rows = [['Share of test payments', pct(r, 2)], ['Test-split payments', b?.n?.toLocaleString('en-IN')], ['…of which laundering', b?.laundering?.toLocaleString('en-IN')]];
          n.subtitle = null; n.state = 'taken';
        }
      });
      f.edges.forEach((e) => { if (['ALLOW', 'CHALLENGE', 'HOLD_FOR_REVIEW'].includes(e.to) && e.from === 'policy') { e.state = 'taken'; e.tone = OUTCOME_COLORS[e.to]; e.label = pct(summary.test_rates?.[e.to], 1); } });
    }
    return f;
  }, [eventId, trace, summary]);

  if (error) return <p className="rag-error">{error}</p>;
  if (!flow) return <p className="quiet-line">Loading the decision flow…</p>;
  const stage = sel && trace?.stages?.[sel];
  const action = trace?.action;
  return (
    <div className="dflow">
      {trace && (
        <div className="dflow-head">
          <span className={`outcome-chip o-${(action || 'none').toLowerCase()}`}>{action ? ACTION_LABEL[action] : 'Not scored'}</span>
          {trace.scored && <span><b>{pct(trace.p_fraud, 2)}</b> calibrated risk</span>}
          <span className="quiet-line">{compactINR(trace.stages.payment.values.Amount)} {trace.stages.payment.values.Format} · {formatDate(trace.stages.payment.values.Time)}</span>
          {trace.scored && <span className="quiet-line">Score reconstructed from components to within {trace.reconstruction_error?.toExponential(1)}</span>}
          {trace.ground_truth === 1 && <span className="count-chip">Ground truth: laundering{trace.pattern_type ? ` · ${trace.pattern_type}` : ''}</span>}
        </div>
      )}
      {!eventId && <p className="source-note">Overview: every payment follows this pipeline. Edge labels show the share of held-out test payments routed to each block; counts are for the test split only (the assistant's database counts also include the two validation splits). Open a payment to see its own path.</p>}
      <FlowCanvas nodes={flow.nodes} edges={flow.edges} order={flow.order} height={height} selected={sel} onSelect={setSel} playKey={eventId}
        nodeWidth={178} colPitch={206} rowPitch={138} minScale={0.6} />
      <div className="dflow-legend">
        {Object.entries(OUTCOME_COLORS).map(([k, c]) => <span key={k}><i style={{ background: c }} />{ACTION_LABEL[k]} path</span>)}
        <span><i className="dim" />Not taken</span><span><i className="dash" />Evidence (side branch)</span>
        <span className="quiet-line">Click a node for its values · drag to pan · ctrl+scroll to zoom</span>
      </div>
      {sel && (
        <div className="dflow-detail">
          <div className="section-heading"><h3>{MODULES[sel]?.title}</h3><button type="button" className="text-button" onClick={() => setSel(null)}>Close</button></div>
          <p className="source-note">{MODULES[sel]?.about}</p>
          {stage?.note && <p>{stage.note}</p>}
          {stage && (
            <table className="kv-table"><tbody>
              {Object.entries(sel === 'features' && stage.all ? stage.all : stage.values).map(([k, v]) => (
                <tr key={k}><th>{k}</th><td className="mono">{Array.isArray(v) ? v.map((x, i) => <div key={i}>{String(x)}</div>) : typeof v === 'number' && /payoff|amount/i.test(k) ? formatINR(v) : fmt(k, v)}</td></tr>
              ))}
            </tbody></table>
          )}
          {!stage && trace && <p className="quiet-line">This module was not on this payment’s path.</p>}
          {sel === 'case' && trace?.stages?.case?.values?.Case && !compact && <Link className="text-button" to={`/cases/${trace.stages.case.values.Case}`}>Open case →</Link>}
        </div>
      )}
    </div>
  );
}
