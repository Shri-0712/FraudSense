import React, { useMemo, useState } from 'react';
import { demoData } from '../data/demoData';

export default function LogsPage() {
  const [sessionEvents] = useState(() => { try { return JSON.parse(localStorage.getItem('fraudsense_decision_events') || '[]'); } catch { return []; } });
  const events = useMemo(() => [...demoData.audit, ...sessionEvents], [sessionEvents]);
  return <div className="page-stack"><header className="page-heading"><div><h1>Audit trail</h1><p>Recorded system actions and named staff decisions, with the associated case and cited clauses.</p></div></header><p className="quiet-line">System actors identify automated routing or case services. Named actors identify the staff role that recorded the action.</p><section className="panel"><div className="table-wrap"><table><thead><tr><th>Time</th><th>Actor</th><th>Action</th><th>Case or payment ID</th><th>Clause IDs cited</th></tr></thead><tbody>{events.map((entry, index) => <React.Fragment key={`${entry.id}-${index}`}><tr><td>{entry.time}</td><td>{entry.actor}</td><td>{entry.action}</td><td className="mono">{entry.id}</td><td>{entry.clauses.length ? entry.clauses.join(', ') : '—'}</td></tr><tr className="json-row"><td colSpan="5"><details><summary>View full record</summary><pre>{JSON.stringify(entry.json, null, 2)}</pre></details></td></tr></React.Fragment>)}</tbody></table></div></section></div>;
}
