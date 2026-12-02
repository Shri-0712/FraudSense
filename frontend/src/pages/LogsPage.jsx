import React, { useEffect, useState } from 'react';
import { api, formatDate } from '../api';

const ACTIONS = ['', 'PAYMENT_SCORED', 'CASE_OPENED', 'ANALYST_DECISION', 'SUPERVISOR_DECISION'];

export default function LogsPage() {
  const [events, setEvents] = useState([]);
  const [action, setAction] = useState('');
  const [error, setError] = useState('');
  const [open, setOpen] = useState(null);
  useEffect(() => {
    const load = () => api.audit({ limit: 200, action }).then((r) => { setEvents(r.events); setError(''); }).catch((e) => setError(e.message));
    load();
    const t = setInterval(load, 10000);
    return () => clearInterval(t);
  }, [action]);
  return (
    <div className="page-stack">
      <header className="page-heading"><div><h1>Audit trail</h1><p>Append-only log written by the API: every scored payment, opened case, analyst and supervisor decision.</p></div>
        <label className="role-switcher"><span>Event</span><select className="select" value={action} onChange={(e) => setAction(e.target.value)}>{ACTIONS.map((a) => <option key={a} value={a}>{a || 'All events'}</option>)}</select></label>
      </header>
      {error && <div className="rag-error">{error}</div>}
      <section className="panel">
        <div className="table-wrap"><table className="table">
          <thead><tr><th>Time</th><th>Event</th><th>Entity</th><th>Details</th></tr></thead>
          <tbody>
            {events.map((e) => (
              <tr key={e.log_id} onClick={() => setOpen(open === e.log_id ? null : e.log_id)} style={{ cursor: 'pointer' }}>
                <td>{formatDate(e.timestamp || e.created_at, true)}</td>
                <td><span className="count-chip">{e.action}</span></td>
                <td className="mono">{e.entity_type} · {e.entity_id}</td>
                <td>{open === e.log_id ? <pre className="json-row">{JSON.stringify(e.details, null, 2)}</pre> : <span className="quiet-line">{Object.entries(e.details || {}).slice(0, 3).map(([k, v]) => `${k}: ${typeof v === 'object' ? '…' : v}`).join(' · ')}</span>}</td>
              </tr>
            ))}
            {events.length === 0 && <tr><td colSpan={4} className="quiet-line">No audit events yet.</td></tr>}
          </tbody>
        </table></div>
      </section>
    </div>
  );
}
