import React, { useEffect, useState } from 'react';
import { api, pct, formatINR } from '../api';
import { useModel } from '../context/ModelContext';
import { Bar } from './PatternsPage';

const MODEL_NAMES = { gbdt_baseline: 'Baseline (no graph features)', gbdt_graph: 'GBDT + relational features', gat: 'GAT alone', fraudsense: 'FraudSense ensemble (deployed)' };
const ROUTER_NAMES = { fraudsense_router: 'FraudSense router', always_allow: 'Allow everything', gbdt_baseline_same_volume: 'Baseline, same hold volume', gbdt_graph_same_volume: 'GBDT + relational, same volume', gat_same_volume: 'GAT alone, same volume' };

export default function ModelPage() {
  const { status } = useModel();
  const [m, setM] = useState(null);
  const [error, setError] = useState('');
  useEffect(() => { api.metrics().then((d) => setM(d.model)).catch((e) => setError(e.message)); }, []);
  if (error) return <div className="page-stack"><div className="rag-error">{error}</div></div>;
  if (!m) return <div className="page-stack"><p className="quiet-line">Loading metrics…</p></div>;
  const d = m.dataset; const c = m.conformal; const r = m.router;
  return (
    <div className="page-stack">
      <header className="page-heading"><div>
        <h1>Model and evaluation</h1>
        <p>{status?.message}</p>
        <span className="role-description mono">{m.model_version} · trained in {m.runtime_minutes} min</span>
      </div></header>

      <section className="panel">
        <h2>Data</h2>
        <p>{d.name} ({d.citation}). {d.rows_used.toLocaleString('en-IN')} payments between {d.accounts.toLocaleString('en-IN')} accounts; {d.laundering_rows.toLocaleString('en-IN')} labelled laundering ({pct(d.laundering_rate, 3)}).</p>
        <div className="table-wrap"><table className="table"><thead><tr><th>Split</th><th>Dates</th><th>Payments</th><th>Laundering</th><th>Used for</th></tr></thead>
          <tbody>{Object.entries(d.splits).map(([k, s]) => <tr key={k}><td>{k}</td><td>{String(s.from).slice(0, 10)} → {String(s.to).slice(0, 10)}</td><td>{s.rows.toLocaleString('en-IN')}</td><td>{s.laundering}</td>
            <td>{{ train: 'Model fitting', val_a: 'Early stopping, ensemble weight, calibration', val_b: 'Conformal calibration, hold threshold', test: 'Reported results only' }[k]}</td></tr>)}</tbody></table></div>
      </section>

      <section className="panel">
        <h2>Ranking quality on the held-out test days</h2>
        <p className="source-note">PR-AUC is the meaningful number at a {pct(d.laundering_rate, 2)} base rate (a random model scores ≈ {d.laundering_rate.toFixed(4)}). Recall at a fixed false-positive rate is what an operations team can afford.</p>
        <div className="table-wrap"><table className="table">
          <thead><tr><th>Model</th><th>ROC-AUC</th><th>PR-AUC</th><th>Recall @ 0.1% FPR</th><th>Recall @ 1% FPR</th><th>Brier</th></tr></thead>
          <tbody>{Object.entries(m.models).map(([k, s]) => (
            <tr key={k} className={k === 'fraudsense' ? 'row-strong' : ''}><td>{MODEL_NAMES[k] || k}<br /><small className="quiet-line">{m.model_notes?.[k]}</small></td>
              <td className="mono">{s.roc_auc}</td><td><Bar v={s.pr_auc} /></td><td><Bar v={s['recall_at_0.1pct_fpr']} /></td><td><Bar v={s['recall_at_1pct_fpr']} /></td><td className="mono">{s.brier}</td></tr>
          ))}</tbody>
        </table></div>
      </section>

      <section className="panel">
        <h2>Uncertainty: conformal prediction sets</h2>
        <p>{c.method}. Target coverage {pct(c.target_coverage, 0)}.</p>
        <div className="metric-grid">
          <div className="metric"><span>Laundering coverage (test)</span><strong>{pct(c.test_fraud_coverage, 1)}</strong><small>laundering payments whose set contains FRAUD</small></div>
          <div className="metric"><span>Legitimate coverage (test)</span><strong>{pct(c.test_legit_coverage, 1)}</strong></div>
          <div className="metric"><span>Single-label sets</span><strong>{pct(c.singleton_rate, 1)}</strong><small>accuracy {pct(c.singleton_accuracy, 1)}</small></div>
          <div className="metric"><span>Ambiguous / empty sets</span><strong>{pct(c.ambiguous_set_rate, 1)} / {pct(c.empty_set_rate, 1)}</strong><small>both routed to Challenge</small></div>
        </div>
      </section>

      <section className="panel">
        <h2>Routing decisions on the test days</h2>
        <p>{r.rule}</p>
        <p className="source-note">Hold threshold {r.theta_hold} chosen on 8 Sept to maximise expected payoff with at most 0.5% of legitimate payments held. Comparisons hold the same number of payments using each model’s own ranking.</p>
        <div className="table-wrap"><table className="table">
          <thead><tr><th>Policy</th><th>Laundering held</th><th>Held or challenged</th><th>Missed (allowed)</th><th>Legit held</th><th>Legit challenged</th><th>Hold precision</th><th>Laundered value held</th><th>Net payoff / 10k payments</th></tr></thead>
          <tbody>{Object.entries(r.results).map(([k, s]) => (
            <tr key={k} className={k === 'fraudsense_router' ? 'row-strong' : ''}><td>{ROUTER_NAMES[k] || k}</td><td>{pct(s.fraud_held, 1)}</td><td>{pct(s.fraud_challenged_or_held, 1)}</td><td>{pct(s.fraud_missed_allowed, 1)}</td>
              <td>{pct(s.legit_hold_rate, 2)}</td><td>{pct(s.legit_challenge_rate, 2)}</td><td>{pct(s.hold_precision, 1)}</td><td>{pct(s.fraud_amount_stopped_pct, 1)}</td><td>{formatINR(s.net_payoff_inr_per_10k_tx)}</td></tr>
          ))}</tbody>
        </table></div>
      </section>

      {m.by_pattern_type_test && (
        <section className="panel">
          <h2>Laundering caught by ground-truth pattern type (test)</h2>
          <div className="table-wrap"><table className="table"><thead><tr><th>Pattern type</th><th>Laundering payments</th><th>Held</th><th>Held or challenged</th></tr></thead>
            <tbody>{Object.entries(m.by_pattern_type_test).map(([k, s]) => <tr key={k}><td>{k.replace('_', ' ')}</td><td>{s.tx}</td><td><Bar v={s.held} /></td><td><Bar v={s.held_or_challenged} /></td></tr>)}</tbody></table></div>
        </section>
      )}

      <section className="panel">
        <h2>Latency</h2>
        <p>p50 {m.latency_ms_single_tx.p50} ms, p99 {m.latency_ms_single_tx.p99} ms per payment. {m.latency_ms_single_tx.note}</p>
      </section>
    </div>
  );
}
