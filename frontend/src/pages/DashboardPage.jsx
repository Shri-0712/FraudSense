import React, { useEffect, useRef, useState } from 'react';
import { Link, useNavigate } from 'react-router-dom';
import { api, WS_URL, compactINR, formatINR, formatDate, pct, ACTION_LABEL, actionClass, PATTERN_LABEL, PATTERN_COLORS } from '../api';
import { useModel } from '../context/ModelContext';
import ReasonPanel from '../components/ReasonPanel';

export default function DashboardPage() {
  const { status, error: modelError } = useModel();
  const [stats, setStats] = useState(null);
  const [error, setError] = useState('');
  const [queue, setQueue] = useState([]);
  const navigate = useNavigate();

  const load = () => {
    api.stats().then(setStats).catch((e) => setError(e.message));
    api.transactions({ action: 'HOLD_FOR_REVIEW', sort: 'risk', limit: 12 }).then((r) => setQueue(r.transactions)).catch(() => {});
  };
  useEffect(() => { load(); }, []);

  const fs = stats?.headline_metrics?.models?.fraudsense || {};
  const router = stats?.headline_metrics?.router || {};
  return (
    <div className="page-stack">
      <header className="page-heading">
        <div>
          <h1>Live payments</h1>
          <p>Held-out IBM AMLworld payments (9–10 Sept) replayed in time order with the deployed model’s real decisions, plus any payment you score below.</p>
          {status && <span className="role-description">{status.message}</span>}
        </div>
      </header>
      {(error || modelError) && <div className="rag-error" role="alert">{error || modelError}</div>}

      {stats && (
        <section className="metric-grid" aria-label="Key figures">
          <Metric label="Payments in database" value={stats.payments_in_db.toLocaleString('en-IN')} note={`${compactINR(stats.amount_in_db_inr)} total`} />
          <Metric label="Held for review" value={(stats.actions.HOLD_FOR_REVIEW || 0).toLocaleString('en-IN')} note={`scored 7–10 Sept · ${(stats.actions.CHALLENGE || 0).toLocaleString('en-IN')} challenged`} />
          <Metric label="Open cases" value={stats.cases_open.toLocaleString('en-IN')} note={`one per hold on 9–10 Sept or scored live · ${stats.cases_total.toLocaleString('en-IN')} in total`} />
          <Metric label="Test ROC-AUC / PR-AUC" value={`${fs.roc_auc ?? '—'} / ${fs.pr_auc ?? '—'}`} note="held-out 9–10 Sept" />
          <Metric label="Laundering held (test)" value={pct(router.fraud_held, 1)} note={`${pct(router.fraud_challenged_or_held, 1)} held or challenged · legit held ${pct(router.legit_hold_rate, 2)}`} />
          <Metric label="Pattern instances" value={stats.pattern_instances.toLocaleString('en-IN')} note={`${Object.keys(stats.patterns_by_type).length} pattern types`} />
        </section>
      )}

      <div className="dash-grid">
        <LiveFeed onOpen={(id) => navigate(`/graph?tx=${id}`)} />
        <ScoreForm onScored={load} />
      </div>

      <section className="panel">
        <div className="section-heading"><div><h2>Highest-risk held payments</h2><p>Test window, sorted by calibrated risk. Click a row to see the payment in the graph.</p></div>
          <Link className="text-button" to="/cases">All cases →</Link></div>
        <TxTable rows={queue} onRow={(t) => navigate(`/graph?tx=${t.event_id}`)} />
      </section>

      {stats && (
        <section className="panel">
          <div className="section-heading"><h2>Detected money-movement patterns</h2><Link className="text-button" to="/patterns">Patterns →</Link></div>
          <div className="pattern-count-row">
            {Object.entries(stats.patterns_by_type).sort((a, b) => b[1] - a[1]).map(([t, n]) => (
              <Link key={t} className="pattern-count" to={`/patterns?type=${t}`}><span className="pattern-dot" style={{ background: PATTERN_COLORS[t] }} /><span>{PATTERN_LABEL[t] || t}</span><b>{n.toLocaleString('en-IN')}</b></Link>
            ))}
          </div>
        </section>
      )}
    </div>
  );
}

function Metric({ label, value, note }) {
  return <div className="metric"><span>{label}</span><strong>{value}</strong>{note && <small>{note}</small>}</div>;
}

export function TxTable({ rows, onRow }) {
  return (
    <div className="table-wrap"><table className="table">
      <thead><tr><th>Payment</th><th>Time</th><th>Payer → payee</th><th>Amount</th><th>Format</th><th>Risk</th><th>Route</th><th>Ground truth</th></tr></thead>
      <tbody>
        {rows.map((t) => (
          <tr key={t.event_id} onClick={() => onRow?.(t)} style={{ cursor: onRow ? 'pointer' : 'default' }}>
            <td className="mono">{t.event_id}</td>
            <td>{formatDate(t.ts)}</td>
            <td className="mono small">{t.payer_id} → {t.payee_id}</td>
            <td>{compactINR(t.amount)}</td>
            <td>{t.channel}</td>
            <td>{pct(t.p_fraud, 1)}</td>
            <td>{t.action ? <span className={`status-pill ${actionClass(t.action)}`}>{ACTION_LABEL[t.action]}</span> : '—'}</td>
            <td>{t.label === 1 ? 'Laundering' : t.label === 0 ? 'Legitimate' : 'Unknown'}</td>
          </tr>
        ))}
        {rows.length === 0 && <tr><td colSpan={8} className="quiet-line">No payments.</td></tr>}
      </tbody>
    </table></div>
  );
}

function LiveFeed({ onOpen }) {
  const [items, setItems] = useState([]);
  const [state, setState] = useState('connecting');
  const wsRef = useRef(null);
  useEffect(() => {
    let closed = false; let retry;
    const connect = () => {
      const ws = new WebSocket(WS_URL);
      wsRef.current = ws;
      ws.onopen = () => setState('live');
      ws.onmessage = (m) => {
        try { const d = JSON.parse(m.data); if (d.type === 'TRANSACTION') setItems((cur) => [d, ...cur].slice(0, 14)); } catch { /* ignore */ }
      };
      ws.onclose = () => { setState('offline'); if (!closed) retry = setTimeout(connect, 4000); };
      ws.onerror = () => ws.close();
    };
    connect();
    return () => { closed = true; clearTimeout(retry); wsRef.current?.close(); };
  }, []);
  return (
    <section className="panel live-feed">
      <div className="section-heading"><h2>Payment stream</h2><span className={`count-chip ${state === 'live' ? 'live' : ''}`}><span className={`live-dot ${state === 'live' ? '' : 'live-dot-red'}`} />{state === 'live' ? 'Replaying test window' : state === 'offline' ? 'Disconnected · retrying' : 'Connecting'}</span></div>
      <ul className="feed-list">
        {items.map((t) => (
          <li key={`${t.event_id}-${t.source}`} className={`feed-item ${t.action === 'HOLD_FOR_REVIEW' ? 'is-hold' : ''}`}>
            <button type="button" className="feed-btn" onClick={() => onOpen(t.event_id)}>
              <span className="mono">{t.event_id}</span>
              <span>{compactINR(t.amount)} · {t.channel}{t.source === 'live' ? ' · scored now' : ''}</span>
              <span>risk {pct(t.p_fraud, 1)}</span>
              <span className={`status-pill ${actionClass(t.action)}`}>{ACTION_LABEL[t.action]}</span>
            </button>
          </li>
        ))}
        {items.length === 0 && <li className="quiet-line">Waiting for the next payment…</li>}
      </ul>
    </section>
  );
}

function ScoreForm({ onScored }) {
  const [opts, setOpts] = useState(null);
  const [form, setForm] = useState({ payer_id: '', payee_id: '', amount: 75000, currency: 'Rupee', payment_format: 'ACH', commit: true });
  const [res, setRes] = useState(null);
  const [err, setErr] = useState('');
  const [busy, setBusy] = useState(false);
  const navigate = useNavigate();
  useEffect(() => { api.scoreOptions().then(setOpts).catch(() => {}); }, []);
  const set = (k) => (e) => setForm((f) => ({ ...f, [k]: e.target.type === 'checkbox' ? e.target.checked : e.target.value }));
  const submit = async (e) => {
    e.preventDefault(); setBusy(true); setErr(''); setRes(null);
    try { const r = await api.score({ ...form, amount: Number(form.amount) }); setRes(r); if (r.committed) onScored?.(); }
    catch (x) { setErr(x.message); } finally { setBusy(false); }
  };
  const useExample = (x) => setForm((f) => ({ ...f, payer_id: x.payer_id, payee_id: x.payee_id, amount: x.amount_paid, currency: x.currency, payment_format: x.channel }));
  return (
    <section className="panel score-form">
      <div className="section-heading"><div><h2>Score a payment</h2><p>Features are computed live from the account history in the database, then the GAT + GBDT ensemble, calibration, conformal set and router run.</p></div></div>
      <form onSubmit={submit} className="form-grid">
        <label>Payer account<input className="input mono" required value={form.payer_id} onChange={set('payer_id')} placeholder="bank-account e.g. 70-100428660" /></label>
        <label>Payee account<input className="input mono" required value={form.payee_id} onChange={set('payee_id')} placeholder="bank-account" /></label>
        <label>Amount<input className="input" type="number" min="1" step="any" required value={form.amount} onChange={set('amount')} /></label>
        <label>Currency<select className="select" value={form.currency} onChange={set('currency')}>{(opts?.currencies || ['Rupee']).map((c) => <option key={c}>{c}</option>)}</select></label>
        <label>Format<select className="select" value={form.payment_format} onChange={set('payment_format')}>{(opts?.payment_formats || ['ACH']).map((c) => <option key={c}>{c}</option>)}</select></label>
        <label className="check-row"><input type="checkbox" checked={form.commit} onChange={set('commit')} />Save to database and stream</label>
        <button className="button primary" disabled={busy} type="submit">{busy ? 'Scoring…' : 'Score payment'}</button>
      </form>
      {opts?.examples?.length > 0 && <p className="source-note">Try accounts from held payments: {opts.examples.slice(0, 3).map((x, i) => <button key={i} type="button" className="text-button mono" onClick={() => useExample(x)}>{x.payer_id} → {x.payee_id}</button>)}</p>}
      {err && <p className="rag-error">{err}</p>}
      {res && (
        <div className="score-result">
          <div className="score-result-head">
            <span className={`status-pill ${actionClass(res.score.action)}`}>{ACTION_LABEL[res.score.action]}</span>
            <strong>{pct(res.score.p_fraud, 2)} risk</strong>
            <span className="quiet-line">{formatINR(res.amount_inr)} · {res.event_id} · {res.score.cold_start_fallback ? 'cold start (no graph embedding)' : 'graph embedding used'} · {(res.feature_latency_ms + (res.score.latency_ms || 0)).toFixed(1)} ms</span>
            {res.committed && <button type="button" className="text-button" onClick={() => navigate(`/graph?tx=${res.event_id}`)}>Open in graph →</button>}
            {res.case_id && <Link className="text-button" to={`/cases/${res.case_id}`}>Case {res.case_id} →</Link>}
          </div>
          <ReasonPanel reasons={res.reasons} compact />
        </div>
      )}
    </section>
  );
}
