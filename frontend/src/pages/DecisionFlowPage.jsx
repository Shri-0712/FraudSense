import React, { useEffect, useState } from 'react';
import { useSearchParams } from 'react-router-dom';
import DecisionFlow from '../components/DecisionFlow';
import { api, compactINR, pct, ACTION_LABEL, actionClass } from '../api';

export default function DecisionFlowPage() {
  const [params, setParams] = useSearchParams();
  const tx = params.get('tx') || '';
  const [input, setInput] = useState(tx);
  const [examples, setExamples] = useState({});
  useEffect(() => { setInput(tx); }, [tx]);
  useEffect(() => {
    Promise.all(['HOLD_FOR_REVIEW', 'CHALLENGE', 'ALLOW'].map((a) => api.transactions({ action: a, sort: a === 'ALLOW' ? 'time' : 'risk', limit: 4 })))
      .then(([h, c, a]) => setExamples({ HOLD_FOR_REVIEW: h.transactions, CHALLENGE: c.transactions, ALLOW: a.transactions })).catch(() => {});
  }, []);
  return (
    <div className="page-stack">
      <header className="page-heading"><div>
        <h1>Decision flow</h1>
        <p>How a payment travels through every FraudSense module, with the values each one produced. The path is red for a hold, amber for a challenge and green for an allow; branches it did not take are dimmed.</p>
      </div></header>
      <section className="panel gx-controls">
        <form className="gx-seed-form" onSubmit={(e) => { e.preventDefault(); setParams(input.trim() ? { tx: input.trim().toUpperCase() } : {}); }}>
          <label>Payment ID<input className="input mono" value={input} onChange={(e) => setInput(e.target.value)} placeholder="TX4981122 (empty = pipeline overview)" /></label>
          <button className="button primary" type="submit">Show flow</button>
          {tx && <button className="button secondary" type="button" onClick={() => setParams({})}>Overview</button>}
        </form>
        <div className="flow-examples">
          {Object.entries(examples).map(([a, rows]) => (
            <div key={a}><span className={`status-pill ${actionClass(a)}`}>{ACTION_LABEL[a]}</span>
              {rows.map((t) => <button type="button" key={t.event_id} className="text-button mono" onClick={() => setParams({ tx: t.event_id })}>{t.event_id} <small>{compactINR(t.amount)} · {pct(t.p_fraud, 1)}</small></button>)}
            </div>
          ))}
        </div>
      </section>
      <section className="panel"><DecisionFlow eventId={tx || null} height={620} /></section>
    </div>
  );
}
