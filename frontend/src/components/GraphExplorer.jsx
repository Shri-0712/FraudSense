import React, { useEffect, useMemo, useRef, useState } from 'react';
import * as d3 from 'd3';
import { compactINR, formatDate, pct, PATTERN_COLORS, PATTERN_LABEL, RISK_COLORS, ACTION_LABEL } from '../api';

const shortId = (id) => (id && id.length > 12 ? `${id.split('-')[0]}·${id.slice(-5)}` : id);

function bandOf(p, thr) {
  if (p === null || p === undefined) return 'UNSCORED';
  if (p >= thr.hold) return 'HIGH';
  if (p >= thr.challenge) return 'ELEVATED';
  return 'LOW';
}

/**
 * Interactive account graph.
 *  graph      {nodes, edges, patterns, seeds}
 *  thresholds {hold, challenge}
 *  highlight  pattern_id to emphasise (null = none)
 *  patternLayout  arrange highlighted pattern members in its shape
 *  timeIndex  number of edges (in time order) visible; null = all
 */
export default function GraphExplorer({
  graph, thresholds, highlight = null, patternLayout = true, timeIndex = null,
  selectedNode = null, selectedEdge = null, onSelectNode, onSelectEdge, height = 560,
}) {
  const wrapRef = useRef(null);
  const svgRef = useRef(null);
  const simRef = useRef(null);
  const [tip, setTip] = useState(null);
  const thr = thresholds || { hold: 0.5, challenge: 0.01 };

  const highlightPattern = useMemo(() => (graph?.patterns || []).find((p) => p.pattern_id === highlight) || null, [graph, highlight]);

  // ---------------------------------------------------------------- build layout (only when the graph changes)
  useEffect(() => {
    if (!graph || !svgRef.current) return undefined;
    const width = wrapRef.current.clientWidth || 900;
    const svg = d3.select(svgRef.current);
    svg.selectAll('*').remove();
    svg.attr('viewBox', [0, 0, width, height]);

    const defs = svg.append('defs');
    Object.entries({ ...RISK_COLORS, SEED: '#e8eef4', ...Object.fromEntries(Object.entries(PATTERN_COLORS).map(([k, v]) => [`P_${k}`, v])) })
      .forEach(([k, c]) => {
        defs.append('marker').attr('id', `arrow-${k}`).attr('viewBox', '0 -5 10 10').attr('refX', 10).attr('refY', 0)
          .attr('markerWidth', 6).attr('markerHeight', 6).attr('orient', 'auto')
          .append('path').attr('d', 'M0,-4L10,0L0,4').attr('fill', c);
      });

    const nodes = graph.nodes.map((n) => ({ ...n }));
    const byId = new Map(nodes.map((n) => [n.id, n]));
    const pairCount = new Map();
    const edges = graph.edges.filter((e) => byId.has(e.payer_id) && byId.has(e.payee_id)).map((e, i) => {
      const k = [e.payer_id, e.payee_id].sort().join('|');
      const idx = pairCount.get(k) || 0;
      pairCount.set(k, idx + 1);
      return { ...e, source: e.payer_id, target: e.payee_id, order: i, pairIdx: idx, band: bandOf(e.p_fraud, thr) };
    });
    edges.forEach((e) => { e.pairTotal = pairCount.get([e.payer_id, e.payee_id].sort().join('|')); });

    const deg = d3.rollup(edges.flatMap((e) => [e.source, e.target]), (v) => v.length, (d) => d);
    nodes.forEach((n) => {
      n.r = 6 + Math.min(14, Math.sqrt(deg.get(n.id) || 1) * 2.2);
      n.band = bandOf(n.max_edge_risk ?? n.max_risk, thr);
    });

    const root = svg.append('g');
    svg.call(d3.zoom().scaleExtent([0.2, 5]).on('zoom', (ev) => root.attr('transform', ev.transform)));
    svg.on('click', () => { onSelectNode?.(null); onSelectEdge?.(null); });

    const linkG = root.append('g').attr('class', 'gx-links');
    const link = linkG.selectAll('path').data(edges, (d) => d.event_id).join('path')
      .attr('class', 'gx-edge')
      .attr('fill', 'none')
      .attr('stroke-linecap', 'round')
      .style('cursor', 'pointer')
      .on('mouseenter', (ev, d) => setTip({ x: ev.offsetX, y: ev.offsetY, edge: d }))
      .on('mousemove', (ev) => setTip((t) => (t ? { ...t, x: ev.offsetX, y: ev.offsetY } : t)))
      .on('mouseleave', () => setTip(null))
      .on('click', (ev, d) => { ev.stopPropagation(); onSelectEdge?.(d); });

    const nodeG = root.append('g').attr('class', 'gx-nodes');
    const node = nodeG.selectAll('g').data(nodes, (d) => d.id).join('g').attr('class', 'gx-node').style('cursor', 'pointer')
      .on('mouseenter', (ev, d) => setTip({ x: ev.offsetX, y: ev.offsetY, node: d }))
      .on('mousemove', (ev) => setTip((t) => (t ? { ...t, x: ev.offsetX, y: ev.offsetY } : t)))
      .on('mouseleave', () => setTip(null))
      .on('click', (ev, d) => { ev.stopPropagation(); onSelectNode?.(d); });
    node.append('circle').attr('class', 'gx-halo').attr('r', (d) => d.r + 6).attr('fill', 'none');
    node.append('circle').attr('class', 'gx-body').attr('r', (d) => d.r)
      .attr('fill', '#1b2a36').attr('stroke-width', 3)
      .attr('stroke', (d) => RISK_COLORS[d.band])
      .attr('stroke-dasharray', (d) => (d.is_hub ? '3 2' : null));
    node.append('text').attr('class', 'gx-label').attr('y', (d) => d.r + 13).attr('text-anchor', 'middle')
      .text((d) => (d.is_seed_account || d.r > 11 ? shortId(d.id) : ''));

    const sim = d3.forceSimulation(nodes)
      .force('link', d3.forceLink(edges).id((d) => d.id).distance(70).strength(0.4))
      .force('charge', d3.forceManyBody().strength(-260))
      .force('center', d3.forceCenter(width / 2, height / 2))
      .force('collide', d3.forceCollide().radius((d) => d.r + 8))
      .force('x', d3.forceX(width / 2).strength(0.04))
      .force('y', d3.forceY(height / 2).strength(0.06));
    simRef.current = { sim, nodes, edges, link, node, width };

    node.call(d3.drag()
      .on('start', (ev, d) => { if (!ev.active) sim.alphaTarget(0.25).restart(); d.fx = d.x; d.fy = d.y; })
      .on('drag', (ev, d) => { d.fx = ev.x; d.fy = ev.y; })
      .on('end', (ev, d) => { if (!ev.active) sim.alphaTarget(0); if (!d.pinned) { d.fx = null; d.fy = null; } }));

    const path = (d) => {
      const sx = d.source.x, sy = d.source.y, tx = d.target.x, ty = d.target.y;
      const dx = tx - sx, dy = ty - sy, dist = Math.hypot(dx, dy) || 1;
      const ux = dx / dist, uy = dy / dist;
      const x1 = sx + ux * d.source.r, y1 = sy + uy * d.source.r;
      const x2 = tx - ux * (d.target.r + 3), y2 = ty - uy * (d.target.r + 3);
      const bend = d.pairTotal > 1 ? (d.pairIdx - (d.pairTotal - 1) / 2) * 18 + (d.payer_id > d.payee_id ? 8 : -8) : (d.payer_id > d.payee_id ? 10 : -10);
      const mx = (x1 + x2) / 2 - uy * bend, my = (y1 + y2) / 2 + ux * bend;
      return `M${x1},${y1} Q${mx},${my} ${x2},${y2}`;
    };
    sim.on('tick', () => {
      link.attr('d', path);
      node.attr('transform', (d) => `translate(${d.x},${d.y})`);
    });
    return () => sim.stop();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [graph, height]);

  // ---------------------------------------------------------------- styling (highlight, selection, playback)
  useEffect(() => {
    const st = simRef.current;
    if (!st) return;
    const hp = highlightPattern;
    const hpEdges = new Set(hp?.edges || []);
    const hpNodes = new Set(hp?.accounts || []);
    const seeds = new Set(graph?.seeds || []);
    const visible = (d) => timeIndex === null || d.order < timeIndex;
    const activeNodes = new Set();
    st.edges.forEach((e) => { if (visible(e)) { activeNodes.add(e.payer_id); activeNodes.add(e.payee_id); } });
    const markerFor = (d) => {
      if (hp && hpEdges.has(d.event_id)) return `url(#arrow-P_${hp.type})`;
      if (seeds.has(d.event_id)) return 'url(#arrow-SEED)';
      return `url(#arrow-${d.band})`;
    };
    st.link
      .attr('stroke', (d) => (hp && hpEdges.has(d.event_id) ? PATTERN_COLORS[hp.type] : seeds.has(d.event_id) ? '#e8eef4' : RISK_COLORS[d.band]))
      .attr('stroke-width', (d) => (d.event_id === selectedEdge ? 4.5 : seeds.has(d.event_id) ? 3.5 : hp && hpEdges.has(d.event_id) ? 3 : d.band === 'HIGH' ? 2.2 : 1.4))
      .attr('stroke-opacity', (d) => {
        if (!visible(d)) return 0.04;
        if (hp) return hpEdges.has(d.event_id) || seeds.has(d.event_id) ? 1 : 0.12;
        return d.band === 'LOW' || d.band === 'UNSCORED' ? 0.45 : 0.9;
      })
      .attr('marker-end', markerFor);
    st.node.style('opacity', (d) => {
      if (timeIndex !== null && !activeNodes.has(d.id) && !d.is_seed_account) return 0.12;
      if (hp) return hpNodes.has(d.id) ? 1 : 0.25;
      return 1;
    });
    st.node.select('.gx-halo')
      .attr('stroke', (d) => (d.id === selectedNode ? '#ffffff' : hp && hpNodes.has(d.id) ? PATTERN_COLORS[hp.type] : d.is_seed_account ? '#c9d6e2' : 'none'))
      .attr('stroke-width', (d) => (d.id === selectedNode ? 2.5 : 2))
      .attr('stroke-dasharray', (d) => (d.is_seed_account && d.id !== selectedNode && !(hp && hpNodes.has(d.id)) ? '2 3' : null));

    // pattern-shaped layout: pin members into the pattern's geometry
    const { sim, nodes, width } = st;
    nodes.forEach((n) => { if (n.pinned) { n.fx = null; n.fy = null; n.pinned = false; } });
    if (hp && patternLayout) {
      const cx = width / 2, cy = height / 2;
      const members = [...new Set(hp.accounts)].map((a) => nodes.find((n) => n.id === a)).filter(Boolean);
      const center = nodes.find((n) => n.id === hp.center);
      const pin = (n, x, y) => { n.fx = x; n.fy = y; n.pinned = true; };
      const R = Math.min(height, width) * 0.33;
      if (hp.type === 'CYCLE' || hp.type === 'LAYERING_CHAIN') {
        members.forEach((n, i) => {
          if (hp.type === 'CYCLE') pin(n, cx + R * Math.cos((2 * Math.PI * i) / members.length - Math.PI / 2), cy + R * Math.sin((2 * Math.PI * i) / members.length - Math.PI / 2));
          else pin(n, cx - R * 1.3 + (2.6 * R * i) / Math.max(1, members.length - 1), cy + (i % 2 ? 30 : -30));
        });
      } else if (['FAN_OUT', 'FAN_IN', 'BURST', 'RAPID_PASS_THROUGH'].includes(hp.type) && center) {
        pin(center, cx, cy);
        const rest = members.filter((n) => n !== center);
        rest.forEach((n, i) => pin(n, cx + R * Math.cos((2 * Math.PI * i) / rest.length), cy + R * Math.sin((2 * Math.PI * i) / rest.length)));
      } else if (hp.type === 'SCATTER_GATHER' || hp.type === 'GATHER_SCATTER') {
        const ev = hp.evidence || {};
        const first = hp.type === 'SCATTER_GATHER' ? [nodes.find((n) => n.id === ev.source)].filter(Boolean) : [];
        const last = hp.type === 'SCATTER_GATHER' ? [nodes.find((n) => n.id === ev.sink)].filter(Boolean) : [];
        if (hp.type === 'GATHER_SCATTER' && center) {
          const ins = new Set(graph.edges.filter((e) => e.payee_id === center.id && hpNodes.has(e.payer_id)).map((e) => e.payer_id));
          const left = members.filter((n) => ins.has(n.id) && n !== center);
          const right = members.filter((n) => !ins.has(n.id) && n !== center);
          pin(center, cx, cy);
          left.forEach((n, i) => pin(n, cx - R * 1.2, cy - R + (2 * R * i) / Math.max(1, left.length - 1 || 1)));
          right.forEach((n, i) => pin(n, cx + R * 1.2, cy - R + (2 * R * i) / Math.max(1, right.length - 1 || 1)));
        } else {
          const mids = members.filter((n) => !first.includes(n) && !last.includes(n));
          first.forEach((n) => pin(n, cx - R * 1.3, cy));
          last.forEach((n) => pin(n, cx + R * 1.3, cy));
          mids.forEach((n, i) => pin(n, cx, cy - R + (2 * R * i) / Math.max(1, mids.length - 1 || 1)));
        }
      }
    }
    sim.alpha(0.5).restart();
  }, [highlightPattern, patternLayout, timeIndex, selectedNode, selectedEdge, graph, height]);

  if (!graph) return null;
  return (
    <div className="gx-wrap" ref={wrapRef} style={{ height }}>
      <svg ref={svgRef} className="gx-svg" role="img" aria-label={`Account graph with ${graph.nodes.length} accounts and ${graph.edges.length} payments`} />
      {tip && (
        <div className="gx-tip" style={{ left: Math.min(tip.x + 14, (wrapRef.current?.clientWidth || 600) - 260), top: tip.y + 12 }}>
          {tip.node ? (
            <>
              <strong className="mono">{tip.node.id}</strong>
              <span>{tip.node.entity_name || 'Entity not listed'} · {tip.node.bank_name || `Bank ${tip.node.bank_id || ''}`}</span>
              <span>Max payment risk <b>{pct(tip.node.max_edge_risk ?? tip.node.max_risk, 1)}</b> · held {tip.node.held_count ?? 0}</span>
              <span>{tip.node.tx_out ?? 0} sent · {tip.node.tx_in ?? 0} received in DB{tip.node.is_hub ? ' · high-volume hub (truncated)' : ''}</span>
              {tip.node.patterns?.length > 0 && <span>In {tip.node.patterns.length} detected pattern{tip.node.patterns.length > 1 ? 's' : ''}</span>}
            </>
          ) : (
            <>
              <strong className="mono">{tip.edge.event_id}</strong>
              <span>{shortId(tip.edge.payer_id)} → {shortId(tip.edge.payee_id)}</span>
              <span>{compactINR(tip.edge.amount)} · {tip.edge.channel} · {formatDate(tip.edge.ts)}</span>
              <span>{tip.edge.p_fraud == null ? 'Before evaluation window (unscored)' : <>Risk <b>{pct(tip.edge.p_fraud, 2)}</b> · {ACTION_LABEL[tip.edge.action] || tip.edge.action}</>}</span>
              {tip.edge.patterns?.length > 0 && <span>Part of {tip.edge.patterns.length} pattern{tip.edge.patterns.length > 1 ? 's' : ''}</span>}
            </>
          )}
        </div>
      )}
    </div>
  );
}

export function GraphLegend({ patterns = [], highlight, onHighlight }) {
  return (
    <div className="gx-legend">
      <div className="gx-legend-row">
        <span className="gx-legend-title">Payment risk</span>
        {['HIGH', 'ELEVATED', 'LOW', 'UNSCORED'].map((b) => (
          <span key={b} className="gx-key"><i style={{ background: RISK_COLORS[b] }} />{b === 'UNSCORED' ? 'History (unscored)' : b[0] + b.slice(1).toLowerCase()}</span>
        ))}
        <span className="gx-key"><i style={{ background: '#e8eef4' }} />Payment(s) under review</span>
        <span className="gx-key"><i className="gx-ring-dashed" />Hub account (truncated)</span>
      </div>
      {patterns.length > 0 && (
        <div className="gx-legend-row">
          <span className="gx-legend-title">Detected patterns</span>
          {patterns.map((p) => (
            <button key={p.pattern_id} type="button" className={`gx-pattern-chip ${highlight === p.pattern_id ? 'on' : ''}`}
              onClick={() => onHighlight?.(highlight === p.pattern_id ? null : p.pattern_id)} title={p.summary}>
              <i style={{ background: PATTERN_COLORS[p.type] }} />{PATTERN_LABEL[p.type] || p.type}
              <small>{p.n_edges || p.edges.length} payments</small>
            </button>
          ))}
        </div>
      )}
    </div>
  );
}
