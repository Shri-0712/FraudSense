import React, { useEffect, useState } from 'react';
import { Link, useNavigate, useParams } from 'react-router-dom';
import { api, compactINR, formatDate, pct, PATTERN_COLORS, PATTERN_LABEL } from '../api';
import { TxTable } from './DashboardPage';

export default function AccountDetailPage() {
  const { id } = useParams();
  const navigate = useNavigate();
  const [d, setD] = useState(null);
  const [error, setError] = useState('');
  useEffect(() => { setD(null); api.account(id).then(setD).catch((e) => setError(e.message)); }, [id]);
  if (error) return <div className="page-stack"><div className="rag-error">{error}</div></div>;
  if (!d) return <div className="page-stack"><p className="quiet-line">Loading account…</p></div>;
  const a = d.account;
  const maxH = Math.max(1, ...d.activity_by_hour.map((h) => h.sent + h.received));
  return (
    <div className="page-stack">
      <header className="page-heading"><div>
        <span className="eyebrow">Account</span>
        <h1 className="mono">{a.account_id}</h1>
        <p>{a.entity_name || 'Entity not listed'} · {a.bank_name || `Bank ${a.bank_id}`} · first seen {formatDate(a.first_seen)} · last seen {formatDate(a.last_seen)}</p>
      </div>
      <Link className="button primary" to={`/graph?account=${encodeURIComponent(a.account_id)}`}>Show in graph</Link></header>
      <section className="metric-grid">
        <div className="metric"><span>Max payment risk</span><strong>{pct(a.max_risk, 1)}</strong></div>
        <div className="metric"><span>Held / challenged</span><strong>{a.held_count} / {a.challenged_count}</strong></div>
        <div className="metric"><span>Sent</span><strong>{a.tx_out}</strong><small>{compactINR(a.total_out_inr)} to {a.distinct_payees} payees</small></div>
        <div className="metric"><span>Received</span><strong>{a.tx_in}</strong><small>{compactINR(a.total_in_inr)} from {a.distinct_payers} payers</small></div>
        <div className="metric"><span>Graph embedding</span><strong>{d.graph_embedding_available ? 'Available' : 'Cold start'}</strong><small>{a.full_history_count} payments in full dataset</small></div>
      </section>
      {d.activity_by_hour.length > 1 && (
        <section className="panel">
          <h2>Payments per hour</h2>
          <div className="hour-strip" role="img" aria-label="Payments per hour">
            {d.activity_by_hour.map((h) => <span key={h.hour} title={`${h.hour}: ${h.sent} sent, ${h.received} received`} style={{ height: `${Math.max(4, ((h.sent + h.received) / maxH) * 100)}%` }} />)}
          </div>
          <p className="source-note">Only hours with activity are shown, in time order; spikes reveal bursts.</p>
        </section>
      )}
      {d.patterns.length > 0 && (
        <section className="panel"><h2>Patterns involving this account</h2>
          <ul className="side-list">{d.patterns.map((p) => <li key={p.pattern_id}><button type="button" className="text-button" onClick={() => navigate(`/graph?pattern=${p.pattern_id}`)}><span className="pattern-dot" style={{ background: PATTERN_COLORS[p.type] }} /> {PATTERN_LABEL[p.type]}</button> <small>{p.summary}</small></li>)}</ul>
        </section>
      )}
      <section className="panel"><h2>Payments</h2><TxTable rows={d.transactions} onRow={(t) => navigate(`/graph?tx=${t.event_id}`)} /></section>
      {d.cases.length > 0 && <section className="panel"><h2>Cases</h2><ul className="side-list">{d.cases.map((c) => <li key={c.case_id}><Link className="mono" to={`/cases/${c.case_id}`}>{c.case_id}</Link> · {c.state}</li>)}</ul></section>}
    </div>
  );
}
