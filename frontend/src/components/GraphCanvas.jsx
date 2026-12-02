import React, { useEffect, useRef, useState } from 'react';
import * as d3 from 'd3';

export default function GraphCanvas({
  nodes = [],
  edges = [],
  width,
  height,
  onSelectNode,
  isMini = false,
  highlightNodeId = null,
}) {
  const containerRef = useRef(null);
  const svgRef = useRef(null);
  const [tooltip, setTooltip] = useState({ visible: false, x: 0, y: 0, node: null });

  useEffect(() => {
    if (!svgRef.current || !containerRef.current) return;

    // Determine dimensions
    const clientWidth = width || containerRef.current.clientWidth || (isMini ? 320 : 800);
    const clientHeight = height || (isMini ? 240 : 600);

    const svg = d3.select(svgRef.current);
    svg.selectAll('*').remove(); // Clear previous render

    svg.attr('width', clientWidth).attr('height', clientHeight).attr('viewBox', [0, 0, clientWidth, clientHeight]);

    // Definitions for arrow markers
    const defs = svg.append('defs');

    // Arrow markers for different edge types
    const edgeTypes = [
      { id: 'arrow-payment', color: 'rgba(0, 212, 255, 0.8)' },
      { id: 'arrow-device', color: 'rgba(255, 165, 2, 0.9)' },
      { id: 'arrow-repeat', color: 'rgba(124, 58, 237, 0.9)' },
      { id: 'arrow-default', color: 'rgba(255, 255, 255, 0.4)' },
    ];

    edgeTypes.forEach((et) => {
      defs
        .append('marker')
        .attr('id', et.id)
        .attr('viewBox', '0 -5 10 10')
        .attr('refX', isMini ? 16 : 22)
        .attr('refY', 0)
        .attr('markerWidth', 6)
        .attr('markerHeight', 6)
        .attr('orient', 'auto')
        .append('path')
        .attr('d', 'M0,-5L10,0L0,5')
        .attr('fill', et.color);
    });

    // Deep copy data to avoid mutating props
    const dNodes = (nodes || []).map((n) => ({ ...n }));
    const dEdges = (edges || []).map((e) => ({
      ...e,
      source: e.src_account || e.source,
      target: e.dst_account || e.target,
    }));

    // Create main zoomable group
    const g = svg.append('g');

    // Zoom behavior
    if (!isMini) {
      const zoom = d3
        .zoom()
        .scaleExtent([0.3, 4])
        .on('zoom', (event) => {
          g.attr('transform', event.transform);
        });
      svg.call(zoom);
    }

    // Force simulation
    const simulation = d3
      .forceSimulation(dNodes)
      .force(
        'link',
        d3
          .forceLink(dEdges)
          .id((d) => d.id)
          .distance(isMini ? 50 : 90)
      )
      .force('charge', d3.forceManyBody().strength(isMini ? -150 : -320))
      .force('center', d3.forceCenter(clientWidth / 2, clientHeight / 2))
      .force('collision', d3.forceCollide().radius((d) => (isMini ? 12 : 24)));

    // Edge color selector
    const getEdgeColor = (type) => {
      switch (type) {
        case 'PAYMENT':
          return 'rgba(0, 212, 255, 0.45)';
        case 'SHARED_DEVICE':
          return 'rgba(255, 165, 2, 0.65)';
        case 'REPEAT_COUNTERPARTY':
          return 'rgba(124, 58, 237, 0.65)';
        default:
          return 'rgba(255, 255, 255, 0.2)';
      }
    };

    const getMarker = (type) => {
      switch (type) {
        case 'PAYMENT':
          return 'url(#arrow-payment)';
        case 'SHARED_DEVICE':
          return 'url(#arrow-device)';
        case 'REPEAT_COUNTERPARTY':
          return 'url(#arrow-repeat)';
        default:
          return 'url(#arrow-default)';
      }
    };

    // Draw Links
    const link = g
      .append('g')
      .selectAll('line')
      .data(dEdges)
      .enter()
      .append('line')
      .attr('stroke', (d) => getEdgeColor(d.edge_type))
      .attr('stroke-width', (d) => (d.edge_type === 'SHARED_DEVICE' ? 2 : 1.5))
      .attr('stroke-dasharray', (d) => (d.edge_type === 'SHARED_DEVICE' ? '4,4' : null))
      .attr('marker-end', (d) => getMarker(d.edge_type));

    // Node color helper
    const getNodeColor = (risk) => {
      const score = Number(risk || 0);
      if (score >= 0.6) return '#ff4757'; // High Risk Red
      if (score >= 0.3) return '#ffa502'; // Medium Risk Amber
      return '#2ed573'; // Low Risk Green
    };

    // Drag behavior
    const drag = (sim) => {
      function dragstarted(event, d) {
        if (!event.active) sim.alphaTarget(0.3).restart();
        d.fx = d.x;
        d.fy = d.y;
      }
      function dragged(event, d) {
        d.fx = event.x;
        d.fy = event.y;
      }
      function dragended(event, d) {
        if (!event.active) sim.alphaTarget(0);
        d.fx = null;
        d.fy = null;
      }
      return d3.drag().on('start', dragstarted).on('drag', dragged).on('end', dragended);
    };

    // Draw Nodes group
    const node = g
      .append('g')
      .selectAll('g')
      .data(dNodes)
      .enter()
      .append('g')
      .call(drag(simulation))
      .style('cursor', 'pointer')
      .on('click', (event, d) => {
        event.stopPropagation();
        if (onSelectNode) onSelectNode(d);
      })
      .on('mouseover', (event, d) => {
        const bounds = containerRef.current.getBoundingClientRect();
        setTooltip({
          visible: true,
          x: event.clientX - bounds.left + 10,
          y: event.clientY - bounds.top - 10,
          node: d,
        });
      })
      .on('mousemove', (event) => {
        const bounds = containerRef.current.getBoundingClientRect();
        setTooltip((prev) => ({
          ...prev,
          x: event.clientX - bounds.left + 10,
          y: event.clientY - bounds.top - 10,
        }));
      })
      .on('mouseout', () => {
        setTooltip({ visible: false, x: 0, y: 0, node: null });
      });

    // Node Circle
    node
      .append('circle')
      .attr('r', (d) => {
        if (isMini) return 5 + Math.min(d.degree || 1, 6);
        return Math.min(20, 7 + (d.degree || 1) * 0.6);
      })
      .attr('fill', (d) => getNodeColor(d.risk_score))
      .attr('stroke', (d) => {
        if (d.id === highlightNodeId) return '#00d4ff';
        if (d.in_ring) return '#00d4ff';
        return 'rgba(255, 255, 255, 0.4)';
      })
      .attr('stroke-width', (d) => (d.id === highlightNodeId ? 3.5 : d.in_ring ? 2.5 : 1))
      .attr('stroke-dasharray', (d) => (d.in_ring ? '3, 3' : null))
      .style('filter', (d) => (d.in_ring ? 'drop-shadow(0 0 6px rgba(0, 212, 255, 0.8))' : 'none'));

    // Node Label (if not mini or if prominent)
    if (!isMini) {
      node
        .append('text')
        .text((d) => (d.id.length > 12 ? d.id.slice(0, 10) + '..' : d.id))
        .attr('x', 0)
        .attr('y', (d) => Math.min(20, 7 + (d.degree || 1) * 0.6) + 12)
        .attr('text-anchor', 'middle')
        .attr('fill', '#e8eaf6')
        .attr('font-size', '10px')
        .attr('font-family', 'var(--font-mono)')
        .attr('font-weight', '500')
        .attr('pointer-events', 'none');
    }

    // Simulation Ticker
    simulation.on('tick', () => {
      link
        .attr('x1', (d) => d.source.x)
        .attr('y1', (d) => d.source.y)
        .attr('x2', (d) => d.target.x)
        .attr('y2', (d) => d.target.y);

      node.attr('transform', (d) => `translate(${d.x},${d.y})`);
    });

    return () => {
      simulation.stop();
    };
  }, [nodes, edges, width, height, isMini, highlightNodeId]);

  return (
    <div
      ref={containerRef}
      style={{
        width: '100%',
        height: height || (isMini ? '240px' : '600px'),
        position: 'relative',
        background: 'radial-gradient(circle at center, rgba(13, 21, 40, 0.8) 0%, rgba(10, 14, 26, 0.95) 100%)',
        borderRadius: '10px',
        overflow: 'hidden',
        border: '1px solid var(--border-color)',
      }}
    >
      <svg ref={svgRef} style={{ width: '100%', height: '100%', display: 'block' }} />

      {/* Hover Tooltip */}
      {tooltip.visible && tooltip.node && (
        <div
          className="tooltip-box"
          style={{
            left: `${tooltip.x}px`,
            top: `${tooltip.y}px`,
          }}
        >
          <div style={{ fontWeight: '700', color: 'var(--primary)', fontFamily: 'var(--font-mono)' }}>
            {tooltip.node.id}
          </div>
          <div style={{ fontSize: '11px', marginTop: '2px', color: 'var(--text-secondary)' }}>
            Risk Score: <span style={{ color: '#ff4757', fontWeight: '700' }}>{((tooltip.node.risk_score || 0) * 100).toFixed(1)}%</span>
          </div>
          <div style={{ fontSize: '11px', color: 'var(--text-muted)' }}>
            Degree: {tooltip.node.degree || 1} {tooltip.node.in_ring ? '· Mule Ring Member' : ''}
          </div>
        </div>
      )}

      {/* Legend on Bottom Left (Only for full graph) */}
      {!isMini && (
        <div
          style={{
            position: 'absolute',
            bottom: '14px',
            left: '14px',
            background: 'rgba(10, 14, 26, 0.9)',
            border: '1px solid var(--border-color)',
            borderRadius: '8px',
            padding: '10px 12px',
            fontSize: '11px',
            display: 'flex',
            flexDirection: 'column',
            gap: '6px',
            pointerEvents: 'none',
            backdropFilter: 'blur(8px)',
          }}
        >
          <div style={{ fontWeight: '700', color: 'var(--text-primary)', marginBottom: '2px' }}>
            Graph Legend
          </div>
          <div style={{ display: 'flex', alignItems: 'center', gap: '8px' }}>
            <span style={{ width: '10px', height: '10px', borderRadius: '50%', background: '#ff4757' }} />
            <span>High Risk (≥60%)</span>
            <span style={{ width: '10px', height: '10px', borderRadius: '50%', background: '#ffa502', marginLeft: '6px' }} />
            <span>Medium (30-60%)</span>
            <span style={{ width: '10px', height: '10px', borderRadius: '50%', background: '#2ed573', marginLeft: '6px' }} />
            <span>Low (&lt;30%)</span>
          </div>
          <div style={{ display: 'flex', alignItems: 'center', gap: '8px', marginTop: '2px' }}>
            <span
              style={{
                width: '12px',
                height: '12px',
                borderRadius: '50%',
                border: '2px dashed #00d4ff',
              }}
            />
            <span>Mule Ring Member (dashed border)</span>
          </div>
          <div style={{ display: 'flex', alignItems: 'center', gap: '12px', marginTop: '2px', color: 'var(--text-muted)' }}>
            <span style={{ color: 'rgba(0, 212, 255, 0.9)' }}>— Payment</span>
            <span style={{ color: 'rgba(255, 165, 2, 0.9)' }}>··· Shared Device</span>
            <span style={{ color: 'rgba(124, 58, 237, 0.9)' }}>— Repeat Counterparty</span>
          </div>
        </div>
      )}
    </div>
  );
}
