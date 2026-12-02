import React, { useEffect, useState } from 'react';

const API_BASE = import.meta.env.VITE_API_URL || 'http://127.0.0.1:8000';
const examples = [
  'What should banks do to monitor payments and money mule accounts in real time?',
  'What process is required before declaring an account fraudulent?',
  'When should a fraud monitoring return be reported?',
];

export default function RAGPage() {
  const [question, setQuestion] = useState('');
  const [messages, setMessages] = useState([]);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState('');
  const [status, setStatus] = useState(null);
  const [clauses, setClauses] = useState([]);
  useEffect(() => { fetch(`${API_BASE}/api/policy/clauses`).then((r) => r.json()).then((d) => setClauses(d.clauses || [])).catch(() => {}); }, []);

  const refreshStatus = () => fetch(`${API_BASE}/api/rag/status`).then((res) => {
    if (!res.ok) throw new Error('RAG API unavailable');
    return res.json();
  }).then(setStatus).catch(() => setStatus({ active: false, provider: 'API unavailable', message: 'Start the backend API to ask questions. This page will not silently switch to a local answer.' }));

  useEffect(() => { refreshStatus(); }, []);

  const ask = async (event) => {
    event?.preventDefault();
    const prompt = question.trim();
    if (!prompt || loading) return;
    setLoading(true);
    setError('');
    try {
      const res = await fetch(`${API_BASE}/api/rag/query`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ question: prompt }),
      });
      if (!res.ok) throw new Error(`RAG API returned ${res.status}.`);
      const payload = await res.json();
      setMessages((previous) => [...previous, { question: prompt, payload }]);
      setQuestion('');
      refreshStatus();
    } catch (err) {
      setError(`The backend did not answer. Check that it is running at ${API_BASE}. ${err.message}`);
    } finally {
      setLoading(false);
    }
  };

  return <div className="page-stack">
    <header className="page-heading"><div><h1>Policy</h1><p>Ask a question, then inspect how the backend found and checked its evidence.</p></div></header>
    <section className="panel rag-chat">
      <div className="section-heading"><div><h2>Policy research assistant</h2><p>Answers cite verified passages from the shared local clause corpus.</p></div><span className="count-chip">{status ? `${status.verified_clause_count}/${status.clause_count} verified clauses` : 'Checking corpus'}</span></div>
      <form className="rag-form" onSubmit={ask}>
        <label htmlFor="policy-question">Your question</label>
        <textarea id="policy-question" value={question} onChange={(event) => setQuestion(event.target.value)} placeholder="Ask about payment monitoring, red flags, due process, or reporting…" rows={3} />
        <div className="rag-form-footer"><span>Gemini generation is server-side · citations are checked against retrieved clause IDs</span><button className="button primary" type="submit" disabled={!question.trim() || loading}>{loading ? 'Running retrieval flow…' : 'Ask policy assistant'}</button></div>
      </form>
      <div className="rag-examples"><span>Try:</span>{examples.map((example) => <button className="text-button" type="button" key={example} onClick={() => setQuestion(example)}>{example}</button>)}</div>
      {error && <div className="rag-error" role="alert">{error}</div>}
      {messages.length > 0 && <div className="rag-chat-history" aria-live="polite">{messages.map((message, index) => <RAGTurn key={`${index}-${message.question}`} turn={message} index={index} />)}</div>}
    </section>
    <section className="policy-corpus"><div className="section-heading"><div><h2>Policy clauses</h2><p>Retrieved clauses are shown with their source status and paragraph reference.</p></div></div><div className="clause-grid policy-grid">{clauses.map((clause) => <article className="panel clause-card" key={clause.id}><div className="clause-meta"><strong>{clause.id}</strong><span>{clause.verified ? (clause.topic || '').replace(/_/g, ' ') : `Unverified · ${(clause.topic || '').replace(/_/g, ' ')}`}</span></div><small>{clause.para ? `Paragraph ${clause.para}` : 'Internal rule'}</small><p>{clause.summary}</p></article>)}</div><p className="quiet-line">Policy summaries are paraphrased and pending compliance verification. They are not legal advice or official regulatory text. Internal design rules are not regulations.</p></section>
  </div>;
}

function RAGTurn({ turn, index }) {
  const response = turn.payload;
  const clauses = response.clauses || response.result?.clauses || [];
  const pipeline = response.pipeline || response.result?.pipeline;
  return <article className="rag-turn"><p className="rag-question"><span>Question {index + 1}</span>{turn.question}</p><div className="answer-header"><h3>Grounded answer</h3><span className="count-chip">{clauses.length} cited {clauses.length === 1 ? 'clause' : 'clauses'}</span></div><p className="rag-answer">{response.answer || response.result?.text}</p>
    {pipeline?.provider_error && <p className="rag-error" role="status">{pipeline.provider_error} The visible answer uses the local evidence-only fallback.</p>}
    {clauses.length > 0 && <div className="rag-citations">{clauses.map((clause) => <article className="clause-card" key={clause.id}><div className="clause-meta"><strong>{clause.id}</strong><span>{clause.verified === false ? 'Unverified' : 'Verified corpus clause'}</span></div><small>Paragraph {clause.paragraph || clause.para || 'Not listed'} · Relevance {Math.round((clause.score || 0) * 100)}%</small><p>{clause.summary}</p><details><summary>Source details</summary><p>{clause.source || 'Local policy clause corpus'}</p></details></article>)}</div>}
    {clauses.length === 0 && <p className="quiet-line">No verified clause passed the support check; the assistant abstained.</p>}
    {pipeline?.steps?.length > 0 && <RAGFlow steps={pipeline.steps} />}
  </article>;
}

function RAGFlow({ steps }) {
  const [open, setOpen] = useState(false);
  const [stepIndex, setStepIndex] = useState(0);
  const step = steps[Math.min(stepIndex, steps.length - 1)];
  return <section className="rag-flow">
    <button className="button secondary" type="button" onClick={() => setOpen((value) => !value)}>{open ? 'Close RAG flow' : `Step through RAG flow · ${steps.length} steps`}</button>
    {open && <div className="rag-flow-player"><div className="rag-flow-rail">{steps.map((item, idx) => <button type="button" key={`${item.id}-${idx}`} aria-label={`Step ${idx + 1}: ${item.title}`} aria-current={idx === stepIndex ? 'step' : undefined} className={`rag-flow-dot ${idx === stepIndex ? 'current' : ''} ${item.status}`} onClick={() => setStepIndex(idx)}>{idx + 1}</button>)}</div><p className="eyebrow">Step {stepIndex + 1} of {steps.length} · {step.status.replaceAll('_', ' ')}</p><h4>{step.title}</h4><p>{step.summary}</p>{step.duration_ms != null && <small>Stage time: {step.duration_ms} ms</small>}{Object.keys(step.details || {}).length > 0 && <details className="rag-step-details"><summary>Inspect this step</summary><pre>{JSON.stringify(step.details, null, 2)}</pre></details>}<div className="rag-flow-controls"><button className="button secondary" type="button" disabled={stepIndex === 0} onClick={() => setStepIndex((i) => Math.max(0, i - 1))}>Previous</button><button className="button primary" type="button" disabled={stepIndex === steps.length - 1} onClick={() => setStepIndex((i) => Math.min(steps.length - 1, i + 1))}>Next step</button><span>{steps.filter((item) => item.status === 'complete' || item.status === 'passed' || item.status === 'lexical_only').length} completed</span></div></div>}
  </section>;
}
