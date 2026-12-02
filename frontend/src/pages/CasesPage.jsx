import React, { useEffect, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { api, formatINR, formatDate, pct, PATTERN_LABEL, PATTERN_COLORS } from '../api';
import { useRole } from '../context/RoleContext';

const STATES = ['All', 'OPENED', 'ASSIGNED', 'PENDING_SUPERVISOR', 'DECIDED_FRAUD', 'DECIDED_LEGITIMATE'];
const STATE_LABEL = { OPENED: 'Open', ENRICHED: 'Open', ASSIGNED: 'Needs info', PENDING_SUPERVISOR: 'Awaiting supervisor', DECIDED_FRAUD: 'Decided · fraud', DECIDED_LEGITIMATE: 'Decided · legitimate' };

export default function CasesPage() {
  const { isSupervisor, setSelectedCaseId } = useRole();
  const navigate = useNavigate();
  const [state, setState] = useState(isSupervisor ? 'PENDING_SUPERVISOR' : 'OPENED');
  const [pattern, setPattern] = useState('');
  const [sort, setSort] = useState('risk');
  const [page, setPage] = useState(1);
  const [data, setData] = useState({ cases: [], total: 0 });
  const [error, setError] = useState('');
  useEffect(() => { setState(isSupervisor ? 'PENDING_SUPERVISOR' : 'OPENED'); }, [isSupervisor]);
  useEffect(() => {
    api.cases({ state, pattern_type: pattern, sort, page, limit: 25 }).then((d) => { setData(d); setError(''); }).catch((e) => setError(e.message));
  }, [state, pattern, sort, page]);
  const pages = Math.max(1, Math.ceil(data.total / 25));
  return (
    <div className="page-stack">
      <header className="page-heading"><div>
        <h1>{isSupervisor ? 'Approval queue' : 'Cases'}</h1>
        <p>{isSupervisor ? 'Proposed releases of held payments of ₹50,000 or more need your approval (internal rule FS-RULE-SUP-01).' : 'Every payment the router held opens a case. Review the reasoning and graph, then record a decision with a policy clause.'}</p>
      </div></header>
      <section className="panel filter-row">
        <label>State<select className="select" value={state} onChange={(e) => { setState(e.target.value); setPage(1); }}>{STATES.map((s) => <option key={s} value={s}>{STATE_LABEL[s] || s}</option>)}</select></label>
        <label>Pattern<select className="select" value={pattern} onChange={(e) => { setPattern(e.target.value); setPage(1); }}><option value="">Any</option>{Object.keys(PATTERN_LABEL).map((p) => <option key={p} value={p}>{PATTERN_LABEL[p]}</option>)}</select></label>
        <label>Sort<select className="select" value={sort} onChange={(e) => setSort(e.target.value)}><option value="risk">Highest risk</option><option value="amount">Largest amount</option><option value="time">Newest</option></select></label>
        <span className="count-chip">{data.total.toLocaleString('en-IN')} cases</span>
      </section>
      {error && <div className="rag-error">{error}</div>}
      <section className="panel">
        <div className="table-wrap"><table className="table">
          <thead><tr><th>Case</th><th>Opened</th><th>Amount</th><th>Format</th><th>Risk</th><th>Main reasons</th><th>Patterns</th><th>State</th></tr></thead>
          <tbody>
            {data.cases.map((c) => (
              <tr key={c.case_id} style={{ cursor: 'pointer' }} onClick={() => { setSelectedCaseId(c.case_id); navigate(`/cases/${c.case_id}`); }}>
                <td className="mono">{c.case_id}</td>
                <td>{formatDate(c.created_at)}</td>
                <td>{formatINR(c.amount)}{c.requires_supervisor ? <small className="quiet-line"> · supervisor gate</small> : null}</td>
                <td>{c.channel}</td>
                <td>{pct(c.p_fraud, 1)}</td>
                <td><small>{c.headline_reasons.join(' · ') || '—'}</small></td>
                <td>{c.pattern_types.map((t) => <span key={t} className="pattern-chip-inline"><span className="pattern-dot" style={{ background: PATTERN_COLORS[t] }} />{PATTERN_LABEL[t]}</span>)}</td>
                <td><span className="count-chip">{STATE_LABEL[c.state] || c.state}</span></td>
              </tr>
            ))}
            {data.cases.length === 0 && <tr><td colSpan={8} className="quiet-line">No cases match these filters.</td></tr>}
          </tbody>
        </table></div>
        <div className="pager"><button className="button secondary" disabled={page <= 1} onClick={() => setPage(page - 1)}>Previous</button><span>Page {page} of {pages}</span><button className="button secondary" disabled={page >= pages} onClick={() => setPage(page + 1)}>Next</button></div>
      </section>
    </div>
  );
}

export { STATE_LABEL };
