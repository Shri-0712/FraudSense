import React, { useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import { api, formatINR, formatDate } from '../api';

export default function ReportsPage() {
  const [cases, setCases] = useState([]);
  const [clauses, setClauses] = useState([]);
  const [error, setError] = useState('');
  useEffect(() => {
    api.cases({ state: 'DECIDED_FRAUD', limit: 50, sort: 'time' }).then((r) => setCases(r.cases)).catch((e) => setError(e.message));
    api.clauses().then((r) => setClauses(r.clauses.filter((c) => ['reporting', 'fmr', 'cpfir'].some((k) => (c.topic || '').toLowerCase().includes(k)) || c.id.startsWith('MD-6')))).catch(() => {});
  }, []);
  return (
    <div className="page-stack">
      <header className="page-heading"><div><h1>Reporting checklists</h1><p>Cases an analyst decided as fraud, ready for compliance to prepare the reporting records.</p></div><span className="status-pill">Draft · not submitted</span></header>
      {error && <div className="rag-error">{error}</div>}
      <section className="panel">
        <div className="section-heading"><h2>Cases decided as fraud</h2><span className="count-chip">{cases.length}</span></div>
        {cases.length === 0 ? <p className="quiet-line">No case has been decided as fraud yet. Decisions recorded on a case appear here.</p> : (
          <div className="table-wrap"><table className="table"><thead><tr><th>Case</th><th>Payment</th><th>Amount</th><th>Patterns</th><th>Updated</th></tr></thead>
            <tbody>{cases.map((c) => <tr key={c.case_id}><td><Link className="mono" to={`/cases/${c.case_id}`}>{c.case_id}</Link></td><td className="mono">{c.event_id}</td><td>{formatINR(c.amount)}</td><td>{c.pattern_types.join(', ') || '—'}</td><td>{formatDate(c.updated_at)}</td></tr>)}</tbody></table></div>
        )}
      </section>
      <div className="report-grid">
        {['CPFIR draft checklist', 'FMR draft checklist'].map((name) => (
          <section className="panel report-card" key={name}>
            <span className="eyebrow">Template preview · Review required</span><h2>{name}</h2>
            <ul>
              <li>Payment and account identifiers recorded</li>
              <li>Incident summary, model reasoning and investigator rationale attached</li>
              <li>Relevant clause IDs: {clauses.map((c) => c.id).join(', ') || '—'}</li>
              <li>Compliance officer confirms eligibility, details, and deadlines before any filing</li>
            </ul>
          </section>
        ))}
      </div>
      <p className="source-note">These checklists organise case information. They do not submit reports to a regulator.</p>
    </div>
  );
}
