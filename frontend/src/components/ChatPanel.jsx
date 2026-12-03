import React, { useEffect, useRef, useState } from 'react';
import { Link } from 'react-router-dom';
import { api, compactINR, pct } from '../api';
import { RagSteps } from './RagFlow';

const ID_LINK = [
  [/^CASE-\d+$/, (v) => `/cases/${v}`],
  [/^TX\d+$/, (v) => `/flow?tx=${v}`],
  [/^LIVE\d+$/, (v) => `/flow?tx=${v}`],
];

function fmtCell(col, v) {
  if (v === null || v === undefined) return '—';
  if (typeof v === 'number') {
    if (/amount|sum|total/i.test(col)) return compactINR(v);
    if (/p_fraud|risk|rate/i.test(col)) return pct(v, 1);
    return Number.isInteger(v) ? v.toLocaleString('en-IN') : v.toFixed(3);
  }
  const s = String(v);
  const hit = ID_LINK.find(([re]) => re.test(s));
  return hit ? <Link to={hit[1](s)}>{s}</Link> : s;
}

/** Inline formatting: **bold**, _italic_, and [CITATION] chips (with the cited text as a tooltip). */
function inline(text, cites, key) {
  const out = [];
  const re = /(\*\*[^*]+\*\*|_[^_]+_|\[[^\]]+\]|\b(?:CASE-\d+|TX\d+)\b)/g;
  let last = 0; let m; let i = 0;
  while ((m = re.exec(text))) {
    if (m.index > last) out.push(text.slice(last, m.index));
    const t = m[0];
    if (t.startsWith('**')) out.push(<strong key={`${key}-${i++}`}>{t.slice(2, -2)}</strong>);
    else if (t.startsWith('_')) out.push(<em key={`${key}-${i++}`}>{t.slice(1, -1)}</em>);
    else if (t.startsWith('[')) {
      const id = t.slice(1, -1);
      const c = cites[id];
      out.push(c ? <span key={`${key}-${i++}`} className="cite-chip" tabIndex={0} title={`${c.title}\n\n${c.text}`}>{id.replace(/^Guide: /, '')}</span> : t);
    } else {
      const hit = ID_LINK.find(([r]) => r.test(t));
      out.push(<Link key={`${key}-${i++}`} to={hit[1](t)} className="mono">{t}</Link>);
    }
    last = m.index + t.length;
  }
  if (last < text.length) out.push(text.slice(last));
  return out;
}

export function Answer({ text, citations = [] }) {
  const cites = Object.fromEntries(citations.map((c) => [c.cite, c]));
  const blocks = [];
  let list = null;
  String(text || '').split('\n').forEach((line, n) => {
    const li = line.match(/^\s*[-•]\s+(.*)/);
    if (li) { if (!list) { list = []; blocks.push(list); } list.push(li[1]); return; }
    list = null;
    if (line.trim()) blocks.push(line);
  });
  return (
    <div className="chat-answer">
      {blocks.map((b, i) => (Array.isArray(b)
        ? <ul key={i}>{b.map((x, j) => <li key={j}>{inline(x, cites, `${i}-${j}`)}</li>)}</ul>
        : <p key={i}>{inline(b, cites, i)}</p>))}
    </div>
  );
}

function ResultTable({ table }) {
  if (!table?.rows?.length) return null;
  return (
    <div className="chat-table"><table>
      <thead><tr>{table.columns.map((c) => <th key={c}>{c.replace(/_/g, ' ')}</th>)}</tr></thead>
      <tbody>{table.rows.slice(0, 25).map((r, i) => <tr key={i}>{table.columns.map((c) => <td key={c}>{fmtCell(c, r[c])}</td>)}</tr>)}</tbody>
    </table>{table.rows.length > 25 && <p className="quiet-line">First 25 of {table.rows.length} rows.</p>}</div>
  );
}

function Message({ m, onShowFlow }) {
  const [open, setOpen] = useState(false);
  const [picked, setPicked] = useState(null);
  if (m.role === 'user') return <div className="chat-msg user"><div className="chat-bubble">{m.text}</div></div>;
  if (m.pending) return <div className="chat-msg bot"><div className="chat-bubble"><span className="chat-typing"><i /><i /><i /></span> Retrieving and checking sources…</div></div>;
  if (m.error) return <div className="chat-msg bot"><div className="chat-bubble error">{m.error}</div></div>;
  const r = m.result;
  const docs = (r.citations || []).filter((c) => c.kind !== 'metrics');
  return (
    <div className="chat-msg bot">
      <div className="chat-bubble">
        <Answer text={r.answer} citations={r.citations} />
        <ResultTable table={r.table} />
        {docs.length > 0 && (
          <div className="chat-sources">Sources: {docs.map((c) => <span key={c.cite} className="cite-chip" tabIndex={0} title={`${c.title}\n\n${c.text}`}>{c.cite.replace(/^Guide: /, 'Guide · ')}</span>)}</div>
        )}
        <div className="chat-meta">
          <span>{(r.route || []).join(' + ')}{r.cached ? ' · cached' : ''}</span>
          <button type="button" className="text-button" onClick={() => setOpen((o) => !o)}>{open ? 'Hide' : 'How I answered'} ({r.steps?.length || 0} steps)</button>
          {onShowFlow && <button type="button" className="text-button" onClick={() => onShowFlow(r)}>Show on flow</button>}
        </div>
        {open && <RagSteps steps={r.steps} picked={picked} onPick={setPicked} />}
      </div>
    </div>
  );
}

export const SUGGESTIONS = {
  case: ['Why was this payment held?', 'Who do I report this to?', 'What should I do next on this case?', 'Can I release it without a supervisor?'],
  payment: ['Why did the model route this payment here?', 'What patterns is it part of?', 'What policy applies here?'],
  general: ['How soon must an FMR be filed?', 'When is a payment held instead of challenged?', 'How many cases are still open?', 'What is a conformal set?', 'Top 5 held payments by amount', 'What does FS-RULE-SUP-01 say?'],
};

/**
 * The assistant conversation: input, suggestions, answers with citations, tables and the step trace.
 * context: { case_id | tx_id | account_id | pattern_id } for the record on screen.
 */
export default function ChatPanel({ context = {}, contextLabel, onAnswer, onShowFlow, autoFocus }) {
  const [msgs, setMsgs] = useState([]);
  const [q, setQ] = useState('');
  const [busy, setBusy] = useState(false);
  const end = useRef(null);
  const input = useRef(null);
  useEffect(() => { end.current?.scrollIntoView({ block: 'end' }); }, [msgs]);
  useEffect(() => { if (autoFocus) input.current?.focus(); }, [autoFocus]);

  const ask = async (text) => {
    const question = (text ?? q).trim();
    if (!question || busy) return;
    setQ(''); setBusy(true);
    setMsgs((m) => [...m, { role: 'user', text: question }, { role: 'bot', pending: true }]);
    try {
      const r = await api.chat(question, context);
      setMsgs((m) => [...m.slice(0, -1), { role: 'bot', result: r }]);
      onAnswer?.(r);
    } catch (e) {
      setMsgs((m) => [...m.slice(0, -1), { role: 'bot', error: `The assistant is unavailable: ${e.message}` }]);
    } finally { setBusy(false); }
  };

  const kind = context.case_id ? 'case' : context.tx_id ? 'payment' : 'general';
  return (
    <div className="chat-panel">
      <div className="chat-log">
        {msgs.length === 0 && (
          <div className="chat-empty">
            <p>Ask about a policy clause, how the model decided, this application, or the data. Answers come only from the policy corpus, the app guide, the model reports and the database, with citations.</p>
            {contextLabel && <p className="chat-context-note">Using <b>{contextLabel}</b> as context for “this”.</p>}
          </div>
        )}
        {msgs.map((m, i) => <Message key={i} m={m} onShowFlow={onShowFlow} />)}
        <div ref={end} />
      </div>
      {msgs.length === 0 && (
        <div className="chat-suggest">
          {[...(kind !== 'general' ? SUGGESTIONS[kind] : []), ...SUGGESTIONS.general].slice(0, 6).map((s) => <button key={s} type="button" onClick={() => ask(s)}>{s}</button>)}
        </div>
      )}
      <form className="chat-input" onSubmit={(e) => { e.preventDefault(); ask(); }}>
        <input ref={input} value={q} onChange={(e) => setQ(e.target.value)} maxLength={600} placeholder={contextLabel ? `Ask about ${contextLabel} or anything else…` : 'Ask a question…'} aria-label="Question" />
        <button type="submit" disabled={busy || !q.trim()} aria-label="Send">➤</button>
      </form>
    </div>
  );
}
