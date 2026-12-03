import React, { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { Link, useNavigate, useSearchParams } from 'react-router-dom';
import GraphExplorer, { GraphLegend } from '../components/GraphExplorer';
import ReasonPanel from '../components/ReasonPanel';
import ActivityTimeline from '../components/ActivityTimeline';
import { api, compactINR, formatDate, pct, ACTION_LABEL, actionClass, PATTERN_LABEL, PATTERN_HELP } from '../api';
import { useThresholds } from '../context/ModelContext';

function mergeGraphs(a, b) {
  if (!a) return b;
  const nodes = new Map(a.nodes.map((n) => [n.id, n]));
  b.nodes.forEach((n) => { if (!nodes.has(n.id)) nodes.set(n.id, n); });
  const edges = new Map(a.edges.map((e) => [e.event_id, e]));
  b.edges.forEach((e) => { if (!edges.has(e.event_id)) edges.set(e.event_id, e); });
  const pats = new Map((a.patterns || []).map((p) => [p.pattern_id, p]));
  (b.patterns || []).forEach((p) => pats.set(p.pattern_id, p));
  return { ...a, nodes: [...nodes.values()], edges: [...edges.values()].sort((x, y) => String(x.ts).localeCompare(String(y.ts))), patterns: [...pats.values()] };
}

export default function GraphPage() {
  const [params, setParams] = useSearchParams();
  const navigate = useNavigate();
  const thresholds = useThresholds();
  const txParam = params.get('tx') || '';
  const accountParam = params.get('account') || '';
  const patternParam = params.get('pattern') || '';
  const [hops, setHops] = useState(Number(params.get('hops') || 1));
  const [windowHours, setWindowHours] = useState(Number(params.get('window') || 72));
  const [graph, setGraph] = useState(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState('');
  const [highlight, setHighlight] = useState(null);
  const [patternLayout, setPatternLayout] = useState(true);
  const [selNode, setSelNode] = useState(null);
  const [selEdge, setSelEdge] = useState(null);
  const [timeIndex, setTimeIndex] = useState(null);
  const [playing, setPlaying] = useState(false);
  const [txInput, setTxInput] = useState(txParam);
  const [flagged, setFlagged] = useState([]);
  const [picked, setPicked] = useState(new Set());
  const timer = useRef(null);

  const seeds = useMemo(() => txParam.split(',').map((s) => s.trim()).filter(Boolean), [txParam]);

  const load = useCallback(async () => {
    if (!seeds.length && !accountParam && !patternParam) { setGraph(null); return; }
    setLoading(true); setError(''); setSelNode(null); setSelEdge(null); setTimeIndex(null); setPlaying(false);
    try {
      let g;
      if (patternParam) g = await api.graphForPattern(patternParam);
      else if (seeds.length) g = await api.graphForTransactions(seeds, { hops, window_hours: windowHours });
      else g = await api.graphForAccount(accountParam, { hops, window_hours: windowHours });
      setGraph(g);
      setHighlight(patternParam || (g.patterns?.[0]?.pattern_id ?? null));
    } catch (e) { setError(e.message); setGraph(null); }
    finally { setLoading(false); }
  }, [seeds, accountParam, patternParam, hops, windowHours]);

  useEffect(() => { load(); }, [load]);
  useEffect(() => { setTxInput(txParam); }, [txParam]);
  useEffect(() => {
    api.transactions({ action: 'HOLD_FOR_REVIEW', sort: 'risk', limit: 40 }).then((r) => setFlagged(r.transactions)).catch(() => {});
  }, []);

  // playback
  useEffect(() => {
    if (!playing || !graph) return undefined;
    timer.current = setInterval(() => {
      setTimeIndex((t) => {
        const next = (t ?? 0) + 1;
        if (next > graph.edges.length) { setPlaying(false); return null; }
        return next;
      });
    }, Math.max(60, 4000 / Math.max(1, graph.edges.length)));
    return () => clearInterval(timer.current);
  }, [playing, graph]);

  const go = (next) => {
    const p = new URLSearchParams();
    Object.entries({ hops, window: windowHours, ...next }).forEach(([k, v]) => { if (v) p.set(k, v); });
    setParams(p);
  };

  const expandNode = async (id) => {
    try {
      const g = await api.graphForAccount(id, { hops: 1, window_hours: windowHours, max_edges: 120 });
      setGraph((cur) => mergeGraphs(cur, g));
    } catch (e) { setError(e.message); }
  };

  const nodeObj = graph?.nodes.find((n) => n.id === selNode?.id);
  const edgeObj = graph?.edges.find((e) => e.event_id === selEdge?.event_id);
  const activePattern = graph?.patterns?.find((p) => p.pattern_id === highlight);
  const currentTs = timeIndex && graph ? graph.edges[Math.min(timeIndex, graph.edges.length) - 1]?.ts : null;

  return (
    <div className="page-stack">
      <header className="page-heading">
        <div>
          <h1>Graph explorer</h1>
          <p>The account graph the GAT reads: pick one or more payments, an account or a detected pattern to see how money moved around it.</p>
          {graph && <span className="role-description mono">{graph.nodes.length} accounts · {graph.edges.length} payments{graph.window ? ` · ${formatDate(graph.window.from)} → ${formatDate(graph.window.to)}` : ''}{graph.truncated ? ' · trimmed to the highest-risk links' : ''}</span>}
        </div>
      </header>

      <section className="panel gx-controls">
        <form className="gx-seed-form" onSubmit={(e) => { e.preventDefault(); go({ tx: txInput.replace(/\s+/g, '') }); }}>
          <label>Transactions (comma-separated)<input className="input mono" value={txInput} onChange={(e) => setTxInput(e.target.value)} placeholder="TX4245113, TX4251170" /></label>
          <label>Hops<select className="select" value={hops} onChange={(e) => { setHops(Number(e.target.value)); }}><option value={1}>1</option><option value={2}>2</option></select></label>
          <label>Window<select className="select" value={windowHours} onChange={(e) => setWindowHours(Number(e.target.value))}><option value={24}>± 24 h</option><option value={72}>± 72 h</option><option value={168}>± 7 days</option></select></label>
          <button className="button primary" type="submit">Show graph</button>
        </form>
        <details className="gx-picker">
          <summary>Pick from held payments ({flagged.length} highest-risk)</summary>
          <div className="gx-picker-list">
            {flagged.map((t) => (
              <label key={t.event_id} className="check-row">
                <input type="checkbox" checked={picked.has(t.event_id)} onChange={() => setPicked((s) => { const n = new Set(s); n.has(t.event_id) ? n.delete(t.event_id) : n.add(t.event_id); return n; })} />
                <span className="mono">{t.event_id}</span><span>{compactINR(t.amount)} · {t.channel}</span><span>risk {pct(t.p_fraud, 1)}</span>
              </label>
            ))}
          </div>
          <button className="button secondary" type="button" disabled={!picked.size} onClick={() => go({ tx: [...picked].join(',') })}>Show {picked.size} selected together</button>
        </details>
      </section>

      {error && <div className="rag-error" role="alert">{error}</div>}
      {!graph && !loading && !error && <section className="panel"><p className="quiet-line">Choose a payment above, or open the graph from a case, a payment row or a pattern card.</p></section>}
      {loading && <section className="panel"><p className="quiet-line">Loading graph from the database…</p></section>}

      {graph && (
        <div className="gx-layout">
          <section className="panel gx-main">
            <div className="gx-toolbar">
              <div className="gx-play">
                <button type="button" className="button secondary" onClick={() => { if (timeIndex === null) setTimeIndex(0); setPlaying((p) => !p); }}>{playing ? 'Pause' : timeIndex === null ? 'Play payments in time order' : 'Resume'}</button>
                <input type="range" min={0} max={graph.edges.length} value={timeIndex ?? graph.edges.length}
                  onChange={(e) => { setPlaying(false); const v = Number(e.target.value); setTimeIndex(v >= graph.edges.length ? null : v); }} aria-label="Time playback" />
                <span className="mono">{timeIndex === null ? 'All payments' : `${timeIndex}/${graph.edges.length} · ${formatDate(currentTs)}`}</span>
              </div>
              <label className="check-row"><input type="checkbox" checked={patternLayout} onChange={(e) => setPatternLayout(e.target.checked)} />Arrange highlighted pattern by its shape</label>
            </div>
            <GraphExplorer graph={graph} thresholds={thresholds} highlight={highlight} patternLayout={patternLayout}
              timeIndex={timeIndex} selectedNode={selNode?.id} selectedEdge={selEdge?.event_id}
              onSelectNode={(n) => { setSelNode(n); if (n) setSelEdge(null); }} onSelectEdge={(e) => { setSelEdge(e); if (e) setSelNode(null); }} height={600} />
            <GraphLegend patterns={graph.patterns || []} highlight={highlight} onHighlight={setHighlight} />
            {activePattern && <p className="gx-pattern-note"><b>{PATTERN_LABEL[activePattern.type]}:</b> {activePattern.summary} <span className="quiet-line">{PATTERN_HELP[activePattern.type]}</span></p>}
            <ActivityTimeline edges={graph.edges} highlightEdges={activePattern?.edges} cursorTs={currentTs} />
          </section>

          <aside className="panel gx-side">
            {!nodeObj && !edgeObj && <SideIntro graph={graph} onSeed={(id) => go({ tx: id })} />}
            {nodeObj && <NodePanel node={nodeObj} onExpand={() => expandNode(nodeObj.id)} onOpen={() => navigate(`/accounts/${encodeURIComponent(nodeObj.id)}`)} onCenter={() => go({ account: nodeObj.id })} />}
            {edgeObj && <EdgePanel edge={edgeObj} seeds={seeds} onSeed={(add) => go({ tx: (add ? [...new Set([...seeds, edgeObj.event_id])] : [edgeObj.event_id]).join(',') })} onPattern={setHighlight} activePattern={highlight} />}
          </aside>
        </div>
      )}

      <section className="workflow-summary">
        <h2>How to read this graph</h2>
        <div className="graph-guide">
          <p><b>Nodes</b> are accounts (bank-account ID). The ring colour is the highest risk of any payment touching that account in view; dashed rings are high-volume hub accounts whose history is truncated.</p>
          <p><b>Edges</b> are individual payments, curved when two accounts transact several times. Colour is the model’s calibrated risk band; the white edges are the payments you asked about. Click any edge for its full reasoning.</p>
          <p><b>Patterns</b> are structures found by the detectors (validated against ground truth, see Patterns). Selecting one pins its accounts into the pattern’s shape: rings become circles, fans become stars, scatter-gather becomes three columns.</p>
          <p><b>Playback</b> replays the payments in timestamp order so you can see a ring close or a burst build up.</p>
        </div>
      </section>
    </div>
  );
}

function SideIntro({ graph, onSeed }) {
  const top = [...graph.edges].filter((e) => e.p_fraud != null).sort((a, b) => b.p_fraud - a.p_fraud).slice(0, 6);
  return (
    <>
      <h3>Select a node or a payment</h3>
      <p className="quiet-line">Hover for a summary, click for the full record. Drag nodes to rearrange; scroll to zoom.</p>
      <h4 className="reason-h">Highest-risk payments in view</h4>
      <ul className="side-list">
        {top.map((e) => (
          <li key={e.event_id}><button type="button" className="text-button mono" onClick={() => onSeed(e.event_id)}>{e.event_id}</button> <span>{compactINR(e.amount)} · {pct(e.p_fraud, 1)}</span> <span className={`status-pill ${actionClass(e.action)}`}>{ACTION_LABEL[e.action]}</span></li>
        ))}
      </ul>
    </>
  );
}

function NodePanel({ node, onExpand, onOpen, onCenter }) {
  const [detail, setDetail] = useState(null);
  useEffect(() => { setDetail(null); api.account(node.id).then(setDetail).catch(() => {}); }, [node.id]);
  const a = detail?.account || node;
  return (
    <div className="node-detail">
      <span className="eyebrow">Account</span>
      <h3 className="mono">{node.id}</h3>
      <p>{a.entity_name || 'Entity not listed'} · {a.bank_name || `Bank ${a.bank_id}`}</p>
      <div className="mini-grid">
        <div><span>Max payment risk</span><strong>{pct(a.max_risk, 1)}</strong></div>
        <div><span>Held / challenged</span><strong>{a.held_count ?? 0} / {a.challenged_count ?? 0}</strong></div>
        <div><span>Sent</span><strong>{a.tx_out ?? 0} · {compactINR(a.total_out_inr)}</strong></div>
        <div><span>Received</span><strong>{a.tx_in ?? 0} · {compactINR(a.total_in_inr)}</strong></div>
        <div><span>Distinct payees / payers</span><strong>{a.distinct_payees ?? 0} / {a.distinct_payers ?? 0}</strong></div>
        <div><span>Payments in full dataset</span><strong>{a.full_history_count ?? '—'}</strong></div>
      </div>
      {a.is_hub && <p className="source-note">High-volume hub: only its links to accounts under review are stored.</p>}
      {detail?.patterns?.length > 0 && <><h4 className="reason-h">Patterns involving this account</h4><ul className="side-list">{detail.patterns.slice(0, 6).map((p) => <li key={p.pattern_id}><b>{PATTERN_LABEL[p.type]}</b> <small>{p.summary}</small></li>)}</ul></>}
      <p className="source-note">Ground truth (evaluation only): {a.laundering_count ?? 0} laundering payments involve this account.</p>
      <div className="button-row">
        <button type="button" className="button primary" onClick={onExpand}>Expand neighbours</button>
        <button type="button" className="button secondary" onClick={onCenter}>Centre graph here</button>
        <button type="button" className="button secondary" onClick={onOpen}>Account page</button>
      </div>
    </div>
  );
}

function EdgePanel({ edge, seeds, onSeed, onPattern, activePattern }) {
  const [detail, setDetail] = useState(null);
  const [err, setErr] = useState('');
  useEffect(() => { setDetail(null); setErr(''); api.transaction(edge.event_id).then(setDetail).catch((e) => setErr(e.message)); }, [edge.event_id]);
  return (
    <div className="node-detail">
      <span className="eyebrow">Payment</span>
      <h3 className="mono">{edge.event_id}</h3>
      <p className="mono small">{edge.payer_id} → {edge.payee_id}</p>
      <div className="mini-grid">
        <div><span>Amount</span><strong>{compactINR(edge.amount)}</strong></div>
        <div><span>Paid as</span><strong>{edge.amount_paid?.toLocaleString('en-IN')} {edge.currency} · {edge.channel}</strong></div>
        <div><span>Time</span><strong>{formatDate(edge.ts)}</strong></div>
        <div><span>Risk</span><strong>{edge.p_fraud == null ? 'Unscored (history)' : pct(edge.p_fraud, 2)}</strong></div>
        <div><span>Route</span><strong>{edge.action ? <span className={`status-pill ${actionClass(edge.action)}`}>{ACTION_LABEL[edge.action]}</span> : '—'}</strong></div>
        <div><span>Ground truth</span><strong>{edge.label === 1 ? 'Laundering' : edge.label === 0 ? 'Legitimate' : '—'}{edge.pattern_type ? ` · ${edge.pattern_type}` : ''}</strong></div>
      </div>
      {edge.p_fraud != null && <p className="source-note">Components: GAT {pct(edge.p_gat, 2)} · gradient-boosted (graph features) {pct(edge.p_gbdt, 2)} · baseline without graph {pct(edge.p_baseline, 2)}.</p>}
      <div className="button-row">
        {!seeds.includes(edge.event_id) && <button type="button" className="button secondary" onClick={() => onSeed(true)}>Add to selection</button>}
        <button type="button" className="button secondary" onClick={() => onSeed(false)}>Focus on this payment</button>
        <Link className="button secondary" to={`/flow?tx=${edge.event_id}`}>Decision flow ⇶</Link>
      </div>
      {err && <p className="rag-error">{err}</p>}
      {detail && <>
        {detail.reasons_source !== 'stored' && <p className="source-note">Reasoning recomputed on demand from database history.</p>}
        <ReasonPanel reasons={detail.reasons} compact onPattern={onPattern} activePattern={activePattern} />
      </>}
    </div>
  );
}
