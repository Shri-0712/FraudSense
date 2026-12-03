import React, { useEffect, useLayoutEffect, useMemo, useRef, useState } from 'react';

/**
 * Workflow canvas in the style of n8n: node cards on a grid, curved connectors between ports,
 * pan (drag background), zoom (buttons / ctrl+wheel) and an optional step-by-step playback.
 *
 * nodes: [{ id, col, row, title, icon, subtitle, rows: [[label, value]], state: 'taken'|'idle'|'muted', tone, badge, note }]
 * edges: [{ from, to, state: 'taken'|'idle', tone, label, dashed }]
 * order: node ids in the order they ran (for playback). tone: CSS colour of the taken path.
 */
const PAD = 24;

export default function FlowCanvas({ nodes, edges, order = [], height = 560, selected, onSelect, playKey, nodeWidth = 196, colPitch = 236, rowPitch = 150, minScale = 0.45, autoPlay = false }) {
  const W = nodeWidth; const COL = colPitch; const ROW = rowPitch;
  const wrap = useRef(null);
  const [scale, setScale] = useState(1);
  const [pan, setPan] = useState({ x: 0, y: 0 });
  const [step, setStep] = useState(null);       // null = everything visible
  const [playing, setPlaying] = useState(false);
  const drag = useRef(null);
  const nodeEls = useRef({});
  const [heights, setHeights] = useState({});

  const cols = Math.max(...nodes.map((n) => n.col)) + 1;
  const rows = Math.max(...nodes.map((n) => n.row)) + 1;
  const contentW = PAD * 2 + (cols - 1) * COL + W;
  const contentH = PAD * 2 + (rows - 1) * ROW + 150;
  const pos = (n) => ({ x: PAD + n.col * COL, y: PAD + n.row * ROW });
  const byId = useMemo(() => Object.fromEntries(nodes.map((n) => [n.id, n])), [nodes]);

  // measure node heights so connectors meet the card's vertical centre
  useLayoutEffect(() => {
    const h = {};
    Object.entries(nodeEls.current).forEach(([id, el]) => { if (el) h[id] = el.offsetHeight; });
    setHeights((cur) => (JSON.stringify(cur) === JSON.stringify(h) ? cur : h));
  });

  const fit = () => {
    const el = wrap.current;
    if (!el) return;
    const s = Math.max(minScale, Math.min(1, (el.clientWidth - 8) / contentW, (height - 8) / contentH));
    setScale(s);
    setPan({ x: Math.max(0, (el.clientWidth - contentW * s) / 2), y: Math.max(36, (height - contentH * s) / 2) });
  };
  useEffect(() => { fit(); }, [contentW, contentH]); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => { const r = () => fit(); window.addEventListener('resize', r); return () => window.removeEventListener('resize', r); });

  // playback
  useEffect(() => { if (autoPlay && order.length) { setStep(-1); setPlaying(true); } else { setStep(null); setPlaying(false); } }, [playKey]); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => {
    if (!playing) return undefined;
    const t = setInterval(() => {
      setStep((s) => {
        const next = (s ?? -1) + 1;
        if (next >= order.length) { setPlaying(false); return null; }
        return next;
      });
    }, 650);
    return () => clearInterval(t);
  }, [playing, order.length]);
  const reached = useMemo(() => (step === null ? null : new Set(order.slice(0, step + 1))), [step, order]);
  const current = step === null ? null : order[step];

  const onDown = (e) => {
    if (e.target.closest('.fc-node') || e.target.closest('.fc-tools')) return;
    drag.current = { x: e.clientX, y: e.clientY, px: pan.x, py: pan.y };
    e.currentTarget.setPointerCapture?.(e.pointerId);
  };
  const onMove = (e) => { if (drag.current) setPan({ x: drag.current.px + e.clientX - drag.current.x, y: drag.current.py + e.clientY - drag.current.y }); };
  const onUp = () => { drag.current = null; };
  const onWheel = (e) => {
    if (!e.ctrlKey && !e.metaKey) { setPan((p) => ({ x: p.x - e.deltaX, y: p.y - e.deltaY })); return; }
    e.preventDefault();
    setScale((s) => Math.max(0.4, Math.min(1.6, s * (e.deltaY > 0 ? 0.92 : 1.08))));
  };

  const path = (a, b) => {
    const pa = pos(a); const pb = pos(b);
    const ha = heights[a.id] || 90; const hb = heights[b.id] || 90;
    const x1 = pa.x + W; const y1 = pa.y + ha / 2;
    const x2 = pb.x; const y2 = pb.y + hb / 2;
    if (a.col === b.col) { // same column: connect bottom -> top
      const sx = pa.x + W / 2; const sy = pa.y + ha; const ex = pb.x + W / 2; const ey = pb.y;
      return `M${sx},${sy} C${sx},${sy + 30} ${ex},${ey - 30} ${ex},${ey}`;
    }
    if (x2 < x1) { // backward (retry loop): leave from the bottom, come back into the target's bottom
      const sx = pa.x + W / 2; const sy = pa.y + ha; const ex = pb.x + W / 2 + 30; const ey = pb.y + hb;
      const low = Math.max(sy, ey) + 46;
      return `M${sx},${sy} C${sx},${low} ${ex},${low} ${ex},${ey}`;
    }
    const dx = Math.max(40, (x2 - x1) / 2);
    return `M${x1},${y1} C${x1 + dx},${y1} ${x2 - dx},${y2} ${x2},${y2}`;
  };

  return (
    <div className="fc-wrap" style={{ height }} ref={wrap} onPointerDown={onDown} onPointerMove={onMove} onPointerUp={onUp} onPointerLeave={onUp} onWheel={onWheel}>
      <div className="fc-tools">
        {order.length > 0 && <button type="button" className="button secondary" onClick={() => { if (!playing && step === null) setStep(-1); setPlaying((p) => !p); }}>{playing ? 'Pause' : step === null ? '▶ Play the flow' : 'Resume'}</button>}
        {step !== null && <button type="button" className="text-button" onClick={() => { setPlaying(false); setStep(null); }}>Show all</button>}
        <span className="fc-zoom">
          <button type="button" aria-label="Zoom out" onClick={() => setScale((s) => Math.max(0.4, s * 0.85))}>−</button>
          <button type="button" onClick={fit}>Fit</button>
          <button type="button" aria-label="Zoom in" onClick={() => setScale((s) => Math.min(1.6, s * 1.15))}>+</button>
        </span>
      </div>
      <div className="fc-stage" style={{ width: contentW, height: contentH, transform: `translate(${pan.x}px, ${pan.y}px) scale(${scale})` }}>
        <svg className="fc-edges" width={contentW} height={contentH}>
          <defs>
            {['idle', ...new Set(edges.filter((e) => e.tone).map((e) => e.tone))].map((t) => (
              <marker key={t} id={`fc-arrow-${String(t).replace('#', '')}`} viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse">
                <path d="M0,0 L10,5 L0,10 z" fill={t === 'idle' ? '#3d4d5a' : t} />
              </marker>
            ))}
          </defs>
          {edges.map((e) => {
            const a = byId[e.from]; const b = byId[e.to];
            if (!a || !b) return null;
            const visible = !reached || (reached.has(e.from) && reached.has(e.to));
            const taken = e.state === 'taken' && visible;
            const col = taken ? e.tone : '#3d4d5a';
            const d = path(a, b);
            return (
              <g key={`${e.from}-${e.to}`} className={`fc-edge ${taken ? 'taken' : 'idle'}`}>
                <path d={d} fill="none" stroke={col} strokeWidth={taken ? 2.5 : 1.5} strokeDasharray={e.dashed ? '5 5' : undefined}
                  markerEnd={`url(#fc-arrow-${taken ? String(e.tone).replace('#', '') : 'idle'})`} opacity={taken ? 1 : 0.7} />
                {taken && !e.dashed && <path d={d} fill="none" stroke="#ffffff" strokeWidth="2.5" className="fc-flow" opacity="0.55" />}
                {e.label && (() => {
                  const pa = pos(a); const pb = pos(b);
                  const back = pb.x < pa.x;
                  const lx = back ? (pa.x + pb.x + W) / 2 + 15 : a.col === b.col ? pa.x + W / 2 + 8 : (pa.x + W + pb.x) / 2;
                  const ly = back ? Math.max(pa.y + (heights[a.id] || 90), pb.y + (heights[b.id] || 90)) + 30
                    : a.col === b.col ? (pa.y + (heights[a.id] || 90) + pb.y) / 2 : (pa.y + pb.y) / 2 + (heights[a.id] || 90) / 2 - 6;
                  return <text className="fc-edge-label" x={lx} y={ly} textAnchor={a.col === b.col ? 'start' : 'middle'}>{e.label}</text>;
                })()}
              </g>
            );
          })}
        </svg>
        {nodes.map((n) => {
          const p = pos(n);
          const hidden = reached && !reached.has(n.id) && n.state === 'taken';
          return (
            <button type="button" key={n.id} ref={(el) => { nodeEls.current[n.id] = el; }}
              className={`fc-node ${n.state} ${selected === n.id ? 'sel' : ''} ${current === n.id ? 'active' : ''} ${hidden ? 'pending' : ''}`}
              style={{ left: p.x, top: p.y, width: W, '--tone': n.tone || '#8dd3e5' }}
              onClick={() => onSelect?.(selected === n.id ? null : n.id)} title={n.note || n.subtitle || ''}>
              <div className="fc-node-head">
                <span className="fc-icon" aria-hidden="true">{n.icon}</span>
                <span className="fc-title">{n.title}</span>
                {n.badge && <span className="fc-badge">{n.badge}</span>}
              </div>
              {n.subtitle && <div className="fc-sub">{n.subtitle}</div>}
              {(n.rows || []).length > 0 && (
                <dl className="fc-rows">
                  {n.rows.slice(0, 4).map(([k, v]) => <React.Fragment key={k}><dt>{k}</dt><dd>{v}</dd></React.Fragment>)}
                </dl>
              )}
              <span className="fc-port in" /><span className="fc-port out" />
            </button>
          );
        })}
      </div>
    </div>
  );
}
