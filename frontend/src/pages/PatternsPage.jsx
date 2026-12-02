import React, { useEffect, useState } from 'react';
import { useNavigate, useSearchParams } from 'react-router-dom';
import { api, compactINR, formatDate, pct, PATTERN_COLORS, PATTERN_LABEL, PATTERN_HELP } from '../api';

export default function PatternsPage() {
  const [params, setParams] = useSearchParams();
  const type = params.get('type') || '';
  const [sort, setSort] = useState('risk');
  const [data, setData] = useState(null);
  const [error, setError] = useState('');
  const navigate = useNavigate();
  useEffect(() => {
    api.patterns({ pattern_type: type, sort, limit: 60 }).then(setData).catch((e) => setError(e.message));
  }, [type, sort]);
  const v = data?.validation;
  return (
    <div className="page-stack">
      <header className="page-heading"><div>
        <h1>Transaction patterns</h1>
        <p>Structures found by the rule-based detectors around scored payments (rings, fans, scatter-gather, bursts …). Each detector was checked against the dataset’s ground-truth laundering pattern annotations.</p>
      </div></header>
      {error && <div className="rag-error">{error}</div>}

      {data && (
        <section className="pattern-type-grid">
          {data.counts.map((c) => (
            <button type="button" key={c.pattern_type} className={`panel pattern-type-card ${type === c.pattern_type ? 'on' : ''}`} onClick={() => setParams(type === c.pattern_type ? {} : { type: c.pattern_type })}>
              <span className="pattern-type-name"><span className="pattern-dot" style={{ background: PATTERN_COLORS[c.pattern_type] }} />{PATTERN_LABEL[c.pattern_type] || c.pattern_type}</span>
              <strong>{c.n.toLocaleString('en-IN')}</strong>
              <small>{PATTERN_HELP[c.pattern_type]}</small>
              <small>Mean max risk {pct(c.avg_risk, 1)} · {pct(c.gt_share, 0)} of its payments are labelled laundering</small>
              {v?.legit_fire_rate_by_detector?.[c.pattern_type] !== undefined && <small>Fires on {pct(v.legit_fire_rate_by_detector[c.pattern_type], 2)} of random legitimate payments</small>}
            </button>
          ))}
        </section>
      )}

      {v && (
        <section className="panel">
          <div className="section-heading"><div><h2>Detector validation against ground truth</h2><p>{v.method}</p></div></div>
          <div className="table-wrap"><table className="table">
            <thead><tr><th>Ground-truth type</th><th>Laundering attempts</th><th>Detected by matching detector</th><th>Any structure detected</th><th>Matching detectors</th></tr></thead>
            <tbody>{Object.entries(v.by_ground_truth_type).map(([k, r]) => (
              <tr key={k}><td>{k}</td><td>{r.attempts}</td><td><Bar v={r.attempt_detected_family} /></td><td><Bar v={r.attempt_any_structure} /></td><td><small>{(v.family_map[k] || []).map((d) => PATTERN_LABEL[d]).join(', ')}</small></td></tr>
            ))}</tbody>
          </table></div>
          <p className="source-note">Any structural detector fires on {pct(v.legit_any_structural_rate, 1)} of a random sample of {v.legit_sample_size?.toLocaleString('en-IN')} legitimate payments: patterns are evidence for an analyst, not a verdict. The risk score comes from the model.</p>
        </section>
      )}

      <section className="panel">
        <div className="section-heading"><h2>{type ? PATTERN_LABEL[type] : 'All'} instances</h2>
          <label>Sort <select className="select" value={sort} onChange={(e) => setSort(e.target.value)}><option value="risk">Highest risk</option><option value="size">Most payments</option><option value="amount">Largest amount</option><option value="time">Newest</option></select></label>
          <span className="count-chip">{data?.total?.toLocaleString('en-IN') ?? '—'}</span></div>
        <div className="table-wrap"><table className="table">
          <thead><tr><th>Pattern</th><th>Summary</th><th>Accounts</th><th>Payments</th><th>Amount</th><th>Time span</th><th>Max risk</th><th>Labelled laundering</th></tr></thead>
          <tbody>
            {(data?.patterns || []).map((p) => (
              <tr key={p.pattern_id} style={{ cursor: 'pointer' }} onClick={() => navigate(`/graph?pattern=${p.pattern_id}`)}>
                <td><span className="pattern-chip-inline"><span className="pattern-dot" style={{ background: PATTERN_COLORS[p.type] }} />{PATTERN_LABEL[p.type]}</span></td>
                <td><small>{p.summary}</small></td>
                <td>{p.n_accounts}</td><td>{p.n_edges}</td>
                <td>{compactINR(p.total_amount_inr)}</td>
                <td><small>{formatDate(p.first_ts)} → {formatDate(p.last_ts)}</small></td>
                <td>{pct(p.max_risk, 1)}</td>
                <td>{pct(p.laundering_edge_share, 0)}</td>
              </tr>
            ))}
          </tbody>
        </table></div>
      </section>
    </div>
  );
}

export function Bar({ v, max = 1 }) {
  const w = Math.max(0, Math.min(1, (v ?? 0) / max)) * 100;
  return <span className="inline-bar"><span className="inline-bar-track"><span className="inline-bar-fill" style={{ width: `${w}%` }} /></span><span className="mono">{pct(v, 1)}</span></span>;
}
