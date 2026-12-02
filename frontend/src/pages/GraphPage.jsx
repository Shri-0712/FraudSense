import React, { useEffect, useState } from 'react';
import { useParams } from 'react-router-dom';
import { demoData, graphEdgeCount, formatINR } from '../data/demoData';

const featuredPositions = {
  ACC_PRIYA_9021: [70, 230], ACC_PRIYA_9021B: [240, 110], ACC_DEVICE_18: [240, 230], ACC_LEGAL_1: [240, 350],
  ACC_MULE_4401: [610, 230], ACC_HUB_22: [430, 150], ACC_MULE_9011: [430, 285], ACC_SHADOW_32: [430, 390],
};

function positionFor(node, index, nodes) {
  if (featuredPositions[node.id]) return featuredPositions[node.id];
  if (node.side === 'payer') return [70, 230];
  if (node.side === 'payee') return [610, 230];
  const sameColumn = nodes.filter((entry) => entry.hop === node.hop && !entry.side);
  const columnIndex = sameColumn.findIndex((entry) => entry.id === node.id);
  const y = sameColumn.length === 1 ? 230 : 130 + columnIndex * (190 / Math.max(1, sameColumn.length - 1));
  return [node.hop >= 2 ? 455 : 300, y];
}

export function GraphView({ compact = false, item = demoData.cases[0] }) {
  const [selectedId, setSelectedId] = useState(item.payeeId);
  const graph = item.graphKey === 'priya' ? demoData.graph : demoData.graphVariants[item.graphKey];
  const selected = graph.nodes.find((node) => node.id === selectedId) || graph.nodes[0];
  const visibleNodes = graph.nodes.slice(0, 12);
  useEffect(() => setSelectedId(item.payeeId), [item.id, item.payeeId]);
  return <div className={`graph-layout ${compact ? 'graph-compact' : ''}`}><div className="graph-column"><div className="graph-canvas"><svg viewBox="0 0 680 470" role="img" aria-label={`Connected account graph for ${item.id}`}><defs><marker id="payment-arrow" markerWidth="8" markerHeight="8" refX="7" refY="4" orient="auto"><path d="M0,0 L8,4 L0,8 z" fill="#d7aa73" /></marker><marker id="link-arrow" markerWidth="7" markerHeight="7" refX="6" refY="3.5" orient="auto"><path d="M0,0 L7,3.5 L0,7 z" fill="#718390" /></marker></defs>
    {graph.edges.map((edge) => { const aNode = graph.nodes.find((node) => node.id === edge.from); const bNode = graph.nodes.find((node) => node.id === edge.to); if (!aNode || !bNode) return null; const a = positionFor(aNode, 0, graph.nodes); const b = positionFor(bNode, 0, graph.nodes); return <g key={`${edge.from}-${edge.to}`}><title>{`${edge.type || 'Payment'} · ${formatINR(edge.amount)} · ${edge.time}`}</title><line x1={a[0]} y1={a[1]} x2={b[0]} y2={b[1]} className={edge.main ? 'graph-edge-main' : edge.type === 'Shared device' ? 'graph-edge-shared' : 'graph-edge'} markerEnd={`url(#${edge.main ? 'payment-arrow' : 'link-arrow'})`} />{edge.main && <text x={(a[0] + b[0]) / 2} y={(a[1] + b[1]) / 2 - 10} className="main-edge-label">{formatINR(edge.amount)}</text>}</g>; })}
    {visibleNodes.map((node, index) => { const [x, y] = positionFor(node, index, visibleNodes); return <g key={node.id} className="graph-node" onClick={() => setSelectedId(node.id)} role="button" tabIndex="0" aria-label={`Select ${node.id}`} onKeyDown={(event) => event.key === 'Enter' && setSelectedId(node.id)}><circle cx={x} cy={y} r={node.hop === 0 ? 24 : 20} className={`${node.ring ? 'ring-member' : ''} ${node.id === selectedId ? 'node-selected' : ''}`} /><text x={x} y={y + 4} textAnchor="middle" className="graph-score">{node.risk.toFixed(2)}</text><text x={x} y={y + 40} textAnchor="middle" className="graph-label">{node.id}</text></g>; })}
    <text x="70" y="36" textAnchor="middle" className="graph-column-label">Payer</text><text x="610" y="36" textAnchor="middle" className="graph-column-label">Payee</text><text x="340" y="36" textAnchor="middle" className="graph-column-label">Connected accounts</text>
  </svg></div><div className="graph-legend"><span><i className="legend-dot" /> Account · score shown</span><span><i className="legend-ring" /> Mule-ring member</span><span>Arrows show transfer direction. Hover for amount and time. Dashed gray lines indicate shared-device links.</span></div></div><aside className="node-panel"><h3>Connected account</h3><strong className="mono">{selected.id}</strong><p>Account risk indicator <b>{selected.risk.toFixed(2)}</b></p><h4>Risk reasons</h4><ul>{selected.reasons.map((reason) => <li key={reason}>{reason}</li>)}</ul></aside></div>;
}

export default function GraphPage() {
  const { id } = useParams();
  const item = demoData.cases.find((entry) => entry.id === id) || demoData.cases[0];
  const graph = item.graphKey === 'priya' ? demoData.graph : demoData.graphVariants[item.graphKey];
  return <div className="page-stack"><header className="page-heading"><div><h1>Graph</h1><p>Who the payer and payee are connected to, for the selected case.</p><span className="role-description mono">{item.id} · {item.paymentId} · {graph.nodes.length} accounts · {graph.edges.length} links</span></div></header><section className="panel"><h2>Connected accounts</h2><p className="quiet-line">The payer is on the left and payee on the right. Middle columns show linked accounts by hop distance. This case view is limited to the connected neighborhood.</p><GraphView item={item} /></section><section className="workflow-summary"><h2>How to read this graph</h2><div className="graph-guide"><p><b>Nodes:</b> each circle is an account. Its label is the account ID; the number inside is the account risk indicator recorded for this case. Click a node to inspect its reasons.</p><p><b>Edges:</b> arrows show the direction of payment. The highlighted line is the payment under review; its amount is labelled. Hover over any line for its amount and time. Dashed gray links show shared-device relationships.</p><p><b>Red dashed border:</b> account is marked as a mule-ring member in this case record. It is an investigative signal, not proof of fraud.</p><p><b>Scope:</b> {graph.nodes.length} accounts and {graph.edges.length} links are shown for {item.id}. The featured Priya case graph contains {demoData.graph.nodes.length} accounts and {graphEdgeCount} links.</p></div></section></div>;
}
