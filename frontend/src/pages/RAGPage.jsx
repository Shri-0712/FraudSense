import React, { useEffect, useMemo, useState } from 'react';
import { api } from '../api';
import ChatPanel from '../components/ChatPanel';
import RagFlow, { RagSteps } from '../components/RagFlow';

export default function RAGPage() {
  const [status, setStatus] = useState(null);
  const [corpus, setCorpus] = useState({ clauses: [] });
  const [last, setLast] = useState(null);
  const [n, setN] = useState(0);
  const [filter, setFilter] = useState('');
  const [kind, setKind] = useState('all');
  const [picked, setPicked] = useState(null);
  useEffect(() => {
    api.assistantStatus().then(setStatus).catch((e) => setStatus({ error: e.message }));
    api.clauses().then(setCorpus).catch(() => {});
  }, []);

  const shown = useMemo(() => {
    const f = filter.trim().toLowerCase();
    return (corpus.clauses || []).filter((c) => (kind === 'all' || c.kind === kind)
      && (!f || `${c.id} ${c.title} ${c.topic} ${c.summary}`.toLowerCase().includes(f)));
  }, [corpus, filter, kind]);

  return (
    <div className="page-stack">
      <header className="page-heading"><div>
        <h1>Policy assistant</h1>
        <p>Ask about RBI fraud-risk directions, FraudSense’s internal rules, how the application and model work, or the data itself. Each answer shows which modules it went through.</p>
      </div></header>

      {status && (
        <section className="assist-status">
          {status.error ? <span className="rag-error">Assistant unavailable: {status.error}</span> : (<>
            <span className="count-chip">{status.documents} documents · {status.by_kind?.regulation} regulation · {status.by_kind?.internal_rule} internal rules · {status.by_kind?.guide} guide · {status.by_kind?.metrics} model facts</span>
            <span className="count-chip">Dense: {status.dense_retrieval ? status.embed_model : 'off (BM25 only)'}</span>
            <span className="count-chip">Rerank: {status.reranker ? status.rerank_model : 'off'}</span>
            <span className="count-chip">Generator: {status.generator}</span>
          </>)}
        </section>
      )}

      <div className="assist-grid">
        <section className="panel assist-chat">
          <div className="section-heading"><div><h2>Ask</h2><p>Answers quote their sources word for word and cite them. Hover a citation to read it.</p></div></div>
          <ChatPanel onAnswer={(r) => { setLast(r); setPicked(null); setN((x) => x + 1); }} onShowFlow={(r) => { setLast(r); setPicked(null); setN((x) => x + 1); }} />
        </section>
        <section className="panel assist-steps">
          <div className="section-heading"><div><h2>How it answered</h2>
            <p>{last ? `“${last.question}” · path: ${(last.route || []).join(' + ')}` : 'Each module the last answer went through, in order. Click a step for its inputs and outputs.'}</p></div></div>
          {last ? <RagSteps steps={last.steps} picked={picked} onPick={setPicked} /> : <p className="quiet-line">No question asked yet.</p>}
        </section>
      </div>

      <section className="panel">
        <div className="section-heading"><div>
          <h2>Retrieval flow</h2>
          <p>The assistant’s modules, from the original FraudSense RAG design. After a question the path it took is lit and replayed; modules it skipped are dimmed. Drag to pan, ctrl+scroll to zoom, click a module for details.</p>
        </div></div>
        <RagFlow steps={last?.steps || null} height={520} playKey={n} />
      </section>

      <section className="panel">
        <div className="section-heading">
          <div><h2>Policy corpus</h2><p>{corpus.status}</p></div>
          <div className="corpus-filters">
            <select className="select" value={kind} onChange={(e) => setKind(e.target.value)}>
              <option value="all">All ({corpus.clauses?.length || 0})</option>
              <option value="regulation">RBI directions</option>
              <option value="internal_rule">Internal rules</option>
            </select>
            <input className="input" placeholder="Filter by ID or words" value={filter} onChange={(e) => setFilter(e.target.value)} />
          </div>
        </div>
        <div className="clause-grid policy-grid">
          {shown.map((c) => (
            <article className="clause-card" key={c.id}>
              <div className="clause-meta"><strong className="mono">{c.id}</strong><span>{c.kind === 'internal_rule' ? 'Internal rule' : `Para ${c.para}`}</span></div>
              <small>{c.title || (c.topic || '').replace(/_/g, ' ')}</small>
              <p>{c.summary}</p>
            </article>
          ))}
        </div>
        {corpus.source_url && <p className="quiet-line">Source: <a href={corpus.source_url} target="_blank" rel="noreferrer">RBI Master Directions on Fraud Risk Management (15 July 2024)</a>. Summaries are paraphrased for orientation; they are not legal text or legal advice.</p>}
      </section>
    </div>
  );
}
