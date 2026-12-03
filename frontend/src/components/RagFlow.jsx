import React, { useMemo, useState } from 'react';
import FlowCanvas from './FlowCanvas';

// Step status -> colour. Labels always accompany the colour (badge text + legend).
export const STEP_TONE = {
  done: '#8dd3e5', fallback: '#b79cff', retry: '#f2a33a', hit: '#4fb38a', failed: '#ff5d6c', blocked: '#ff5d6c', skipped: '#5b6b78',
};
export const STEP_LABEL = { done: 'ran', fallback: 'fallback', retry: 'retried', hit: 'cache hit', failed: 'failed', blocked: 'blocked', skipped: 'skipped' };

// The assistant's modules, laid out as in the original RAG design (document path on top,
// record path in the middle, Text-to-SQL path below, shared generation + checks on the right).
const STEPS = {
  query: { col: 0, row: 2, icon: '?', title: 'User query', num: '1', about: 'The analyst\'s question, plus the case or payment on screen.' },
  guard_in: { col: 1, row: 2, icon: '⛨', title: 'Input guardrail', about: 'Blocks prompt injection; masks PII.' },
  router: { col: 2, row: 2, icon: '⑂', title: 'Query analysis & router', num: '2', about: 'Chooses document, record and/or SQL paths.' },
  cache: { col: 3, row: 2, icon: '⚡', title: 'Semantic cache lookup', about: 'Re-uses an answer to a near-identical question.' },
  expand: { col: 4, row: 0, icon: '✎', title: 'HyDE expansion', num: '3a', about: 'Hypothetical answer to widen the search (glossary + feedback fallback).' },
  vector: { col: 5, row: 0, icon: '⋰', title: 'Vector search', about: 'MiniLM embeddings, cosine similarity.' },
  bm25: { col: 5, row: 1, icon: '≣', title: 'BM25 keyword search', about: 'Exact terms, clause IDs, names.' },
  rrf: { col: 6, row: 0, icon: '⊕', title: 'RRF fusion', num: '3b', about: 'Reciprocal-rank fusion of both lists.' },
  rerank: { col: 7, row: 0, icon: '⇅', title: 'Cross-encoder rerank', num: '3c', about: 'Cross-encoder scores question–passage pairs.' },
  crag: { col: 8, row: 0, icon: '✓', title: 'CRAG grade', num: '3d', about: 'Correct / ambiguous / incorrect relevance grade.' },
  reformulate: { col: 8, row: 1, icon: '↻', title: 'Reformulate & retry', about: 'Rewrites the query and retrieves again.' },
  record: { col: 6, row: 2, icon: '▣', title: 'Record context (payment / case)', about: 'Loads the payment or case and its stored reasons.' },
  schema: { col: 4, row: 3, icon: '⊞', title: 'Schema linking', num: '4a', about: 'Maps the question to tables and columns.' },
  sqlgen: { col: 5, row: 3, icon: '⌨', title: 'Generate SQL', num: '4b', about: 'Builds a parameterised SELECT.' },
  sqlexec: { col: 6, row: 3, icon: '▶', title: 'Execute & validate SQL', num: '4c', about: 'Validates, then runs read-only with a time budget.' },
  generate: { col: 9, row: 2, icon: '✦', title: 'Self-RAG generation', num: '5', about: 'Drafts the answer only from retrieved evidence.' },
  critique: { col: 10, row: 2, icon: '⚖', title: 'Self-critique', num: '6', about: 'Every sentence must be supported by its source.' },
  guard_out: { col: 11, row: 2, icon: '⛨', title: 'Guardrails', num: '7', about: 'Citation integrity, PII, disclaimer.' },
  cache_write: { col: 12, row: 2, icon: '⤓', title: 'Semantic cache write', num: '8', about: 'Stores the answer for similar questions.' },
  response: { col: 13, row: 2, icon: '❝', title: 'Response + citations', num: '9', about: 'Answer with citations and the trace.' },
};
const EDGES = [
  ['query', 'guard_in'], ['guard_in', 'router'], ['router', 'cache'],
  ['cache', 'expand', 'docs'], ['cache', 'record', 'record'], ['cache', 'schema', 'data'],
  ['expand', 'vector'], ['expand', 'bm25'], ['vector', 'rrf'], ['bm25', 'rrf'], ['rrf', 'rerank'], ['rerank', 'crag'],
  ['crag', 'reformulate', 'incorrect'], ['reformulate', 'vector', 'retry', true],
  ['schema', 'sqlgen'], ['sqlgen', 'sqlexec'],
  ['crag', 'generate'], ['record', 'generate'], ['sqlexec', 'generate'],
  ['generate', 'critique'], ['critique', 'generate', 'unsupported → regenerate', true],
  ['critique', 'guard_out'], ['guard_out', 'cache_write'], ['cache_write', 'response'],
  ['cache', 'response', 'hit', true], ['guard_in', 'response', 'blocked', true],
];

/** Last occurrence of each step id (a retry runs some steps twice) plus how often it ran. */
export function indexSteps(steps = []) {
  const by = {};
  steps.forEach((s) => { by[s.id] = { ...s, runs: (by[s.id]?.runs || 0) + 1 }; });
  return by;
}

function shorten(s, n = 110) { const t = String(s || ''); return t.length > n ? `${t.slice(0, n - 1)}…` : t; }

export function StepDetails({ step }) {
  if (!step) return null;
  const d = step.details || {};
  return (
    <div className="rf-detail">
      <div className="rf-detail-head">
        <strong>{step.title}</strong>
        <span className="rf-status" style={{ '--tone': STEP_TONE[step.status] }}>{STEP_LABEL[step.status] || step.status}</span>
        {step.ms != null && <span className="quiet-line">{step.ms} ms</span>}
        {step.runs > 1 && <span className="quiet-line">ran {step.runs}×</span>}
      </div>
      <p>{step.summary}</p>
      {Object.entries(d).map(([k, v]) => {
        if (k === 'context' && (!v || !Object.keys(v).length)) return null;
        if (Array.isArray(v) && v.length && typeof v[0] === 'object') {
          const cols = Object.keys(v[0]);
          return (
            <div key={k} className="rf-table-wrap"><div className="rf-k">{k.replace(/_/g, ' ')}</div>
              <table className="kv-table compact"><thead><tr>{cols.map((c) => <th key={c}>{c}</th>)}</tr></thead>
                <tbody>{v.map((r, i) => <tr key={i}>{cols.map((c) => <td key={c} className={typeof r[c] === 'number' ? 'mono' : ''}>{typeof r[c] === 'object' ? JSON.stringify(r[c]) : shorten(r[c], 140)}</td>)}</tr>)}</tbody>
              </table></div>
          );
        }
        const val = Array.isArray(v) ? v.join(', ') : typeof v === 'object' && v !== null ? JSON.stringify(v) : String(v);
        return <div key={k} className="rf-kv"><span className="rf-k">{k.replace(/_/g, ' ')}</span><span className={k === 'sql' ? 'mono rf-sql' : ''}>{val}</span></div>;
      })}
    </div>
  );
}

/** Vertical list of the steps that ran, in order (used inside the chat window). */
export function RagSteps({ steps = [], onPick, picked }) {
  return (
    <ol className="rf-steps">
      {steps.map((s, i) => (
        <li key={i} style={{ '--tone': STEP_TONE[s.status] }} className={picked === i ? 'sel' : ''}>
          <button type="button" onClick={() => onPick?.(picked === i ? null : i)}>
            <span className="rf-dot" /><span className="rf-name">{STEPS[s.id]?.num ? `${STEPS[s.id].num} · ` : ''}{s.title}</span>
            <span className="rf-tag">{STEP_LABEL[s.status] || s.status}</span>
            <span className="rf-sum">{s.summary}</span>
          </button>
          {picked === i && <StepDetails step={s} />}
        </li>
      ))}
    </ol>
  );
}

/** Full n8n-style canvas of the assistant pipeline, highlighting the path one answer took. */
export default function RagFlow({ steps, height = 520, playKey }) {
  const [sel, setSel] = useState(null);
  const by = useMemo(() => indexSteps(steps || []), [steps]);
  // cache lookup / write are pass-through: a 'skipped' cache still sits on the path
  const ran = (id) => by[id] && (by[id].status !== 'skipped' || id === 'cache' || id === 'cache_write');
  const flow = useMemo(() => {
    const nodes = Object.entries(STEPS).map(([id, m]) => {
      const s = by[id];
      return {
        id, col: m.col, row: m.row, icon: m.icon, title: `${m.num ? `${m.num} · ` : ''}${m.title}`,
        subtitle: s ? shorten(s.summary, 80) : steps ? 'Not on this question’s path.' : m.about,
        state: !steps ? 'plain' : ran(id) ? 'taken' : 'idle',
        tone: s ? STEP_TONE[s.status] : undefined,
        badge: s ? `${STEP_LABEL[s.status] || s.status}${s.runs > 1 ? ` ×${s.runs}` : ''}` : undefined,
        rows: s?.ms != null ? [['time', `${s.ms} ms`]] : [],
        note: s?.summary,
      };
    });
    const edges = EDGES.map(([from, to, label, dashed]) => {
      let taken = steps && ran(from) && ran(to);
      if (from === 'cache' && to === 'response') taken = by.cache?.status === 'hit';
      if (from === 'guard_in' && to === 'response') taken = by.guard_in?.status === 'blocked';
      if (from === 'reformulate') taken = !!by.reformulate && by.reformulate.status !== 'skipped';
      if (from === 'critique' && to === 'generate') taken = (by.generate?.runs || 0) > 1;
      const tone = to === 'response' && from !== 'cache_write' ? STEP_TONE[by[from]?.status] : STEP_TONE.done;
      return { from, to, label, dashed: !!dashed, state: taken ? 'taken' : 'idle', tone };
    });
    const order = [];
    (steps || []).forEach((s) => { if (!order.includes(s.id) && STEPS[s.id] && ran(s.id)) order.push(s.id); });
    return { nodes, edges, order };
  }, [by, steps]); // eslint-disable-line react-hooks/exhaustive-deps
  return (
    <div className="rf">
      <FlowCanvas nodes={flow.nodes} edges={flow.edges} order={flow.order} height={height} selected={sel} onSelect={setSel}
        playKey={playKey} nodeWidth={160} colPitch={184} rowPitch={158} minScale={0.62} autoPlay={!!steps} />
      <div className="dflow-legend">
        {['done', 'fallback', 'retry', 'hit', 'blocked'].map((k) => <span key={k}><i style={{ background: STEP_TONE[k] }} />{STEP_LABEL[k]}</span>)}
        <span><i className="dim" />not on this path</span>
      </div>
      {sel && by[sel] && <StepDetails step={by[sel]} />}
    </div>
  );
}
