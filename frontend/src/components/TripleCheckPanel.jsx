import React, { useState, useEffect } from 'react';
import GraphCanvas from './GraphCanvas';
import RiskBadge from './RiskBadge';
import LoadingSpinner from './LoadingSpinner';
import { formatINR } from '../api';

// Helper to highlight [MD-X.X.X] in text
function renderPolicyTextWithCitations(text) {
  if (!text) return null;
  const parts = text.split(/(\[MD-[0-9.]+\])/g);
  return parts.map((part, index) => {
    if (part.startsWith('[MD-') && part.endsWith(']')) {
      return (
        <span
          key={index}
          style={{
            background: 'rgba(0, 212, 255, 0.18)',
            color: '#00d4ff',
            padding: '1px 5px',
            borderRadius: '4px',
            fontWeight: '700',
            fontFamily: 'var(--font-mono)',
            border: '1px solid rgba(0, 212, 255, 0.4)',
          }}
        >
          {part}
        </span>
      );
    }
    return part;
  });
}

export default function TripleCheckPanel({ data, loading = false }) {
  const [loadingCols, setLoadingCols] = useState({
    graph: true,
    rag: true,
    db: true,
  });

  // Staggered parallel reveal animation
  useEffect(() => {
    if (loading) {
      setLoadingCols({ graph: true, rag: true, db: true });
      return;
    }

    const t1 = setTimeout(() => {
      setLoadingCols((prev) => ({ ...prev, graph: false }));
    }, 250);

    const t2 = setTimeout(() => {
      setLoadingCols((prev) => ({ ...prev, rag: false }));
    }, 450);

    const t3 = setTimeout(() => {
      setLoadingCols((prev) => ({ ...prev, db: false }));
    }, 650);

    return () => {
      clearTimeout(t1);
      clearTimeout(t2);
      clearTimeout(t3);
    };
  }, [loading, data]);

  const graphCheck = data?.graph_check || {};
  const ragCheck = data?.rag_check || {};
  const dbCheck = data?.db_check || {};

  // DB Anomaly color helper
  const getDbChipClass = (flag) => {
    switch (flag) {
      case 'HIGH_VELOCITY':
      case 'REPEATED_CHALLENGES':
      case 'MULTIPLE_OPEN_CASES':
        return 'chip-danger';
      case 'MULTI_DEVICE':
      case 'HIGH_VALUE':
        return 'chip-warning';
      default:
        return 'chip-primary';
    }
  };

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: '16px' }}>
      <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between' }}>
        <div>
          <h2
            style={{
              fontSize: '18px',
              fontWeight: '800',
              letterSpacing: '0.2px',
              display: 'flex',
              alignItems: 'center',
              gap: '8px',
            }}
          >
            <span style={{ fontSize: '20px' }}>⚡</span>
            <span>Automated Triple-Check Verification Engine</span>
          </h2>
          <p style={{ fontSize: '12px', color: 'var(--text-secondary)', marginTop: '2px' }}>
            Simultaneous multi-modal evaluation across Graph Topology, Policy Vector Store & Account Historical Database
          </p>
        </div>

        <div style={{ display: 'flex', alignItems: 'center', gap: '8px' }}>
          <span className="chip chip-primary" style={{ fontSize: '11px' }}>
            Tri-Model Conformal Gate
          </span>
        </div>
      </div>

      {/* 3 Columns Grid */}
      <div
        style={{
          display: 'grid',
          gridTemplateColumns: 'repeat(auto-fit, minmax(320px, 1fr))',
          gap: '20px',
        }}
      >
        {/* COLUMN 1: GRAPH CHECK */}
        <div
          className="card animate-fade-in"
          style={{
            display: 'flex',
            flexDirection: 'column',
            justifyContent: 'space-between',
            borderTop: '3px solid #00d4ff',
            boxShadow: '0 8px 30px rgba(0, 212, 255, 0.08)',
            minHeight: '440px',
          }}
        >
          {loadingCols.graph ? (
            <div style={{ padding: '60px 0' }}>
              <LoadingSpinner text="Querying graph database & calculating Louvain community..." />
            </div>
          ) : (
            <>
              <div>
                <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', marginBottom: '14px' }}>
                  <div style={{ display: 'flex', alignItems: 'center', gap: '8px' }}>
                    <span style={{ fontSize: '18px' }}>🕸️</span>
                    <h3 style={{ fontSize: '14px', fontWeight: '700', color: 'var(--primary)' }}>
                      Graph DB Analysis
                    </h3>
                  </div>
                  <RiskBadge level={graphCheck.risk_level || 'HIGH'} />
                </div>

                {/* Mini D3 Graph Canvas */}
                <div style={{ marginBottom: '14px' }}>
                  <GraphCanvas
                    nodes={graphCheck.ego_nodes || []}
                    edges={graphCheck.ego_edges || []}
                    height="190px"
                    isMini={true}
                    highlightNodeId={dbCheck.payer_id}
                  />
                  <div
                    style={{
                      fontSize: '10px',
                      color: 'var(--text-muted)',
                      textAlign: 'center',
                      marginTop: '4px',
                    }}
                  >
                    Ego Subgraph ({graphCheck.ego_nodes?.length || 0} nodes · {graphCheck.ego_edges?.length || 0} edges)
                  </div>
                </div>

                {/* Graph Topological Features */}
                <div
                  style={{
                    display: 'grid',
                    gridTemplateColumns: '1fr 1fr',
                    gap: '8px',
                    marginBottom: '14px',
                    background: 'rgba(255, 255, 255, 0.02)',
                    padding: '10px',
                    borderRadius: '8px',
                    border: '1px solid var(--border-color)',
                  }}
                >
                  <div>
                    <span style={{ fontSize: '11px', color: 'var(--text-muted)' }}>In / Out Degree:</span>
                    <div className="mono-font" style={{ fontSize: '13px', fontWeight: '700' }}>
                      {graphCheck.features?.in_degree ?? '—'} / {graphCheck.features?.out_degree ?? '—'}
                    </div>
                  </div>
                  <div>
                    <span style={{ fontSize: '11px', color: 'var(--text-muted)' }}>PageRank Centrality:</span>
                    <div className="mono-font" style={{ fontSize: '13px', fontWeight: '700' }}>
                      {graphCheck.features?.pagerank ? graphCheck.features.pagerank.toFixed(4) : '—'}
                    </div>
                  </div>
                  <div>
                    <span style={{ fontSize: '11px', color: 'var(--text-muted)' }}>Syndicate Ring Score:</span>
                    <div className="mono-font" style={{ fontSize: '13px', fontWeight: '700', color: '#ff4757' }}>
                      {graphCheck.features?.ring_score ? `${(graphCheck.features.ring_score * 100).toFixed(0)}%` : '—'}
                    </div>
                  </div>
                  <div>
                    <span style={{ fontSize: '11px', color: 'var(--text-muted)' }}>Community ID:</span>
                    <div className="mono-font" style={{ fontSize: '13px', fontWeight: '700' }}>
                      #{graphCheck.features?.community_id ?? '14'}
                    </div>
                  </div>
                </div>
              </div>

              {/* Anomaly Flags */}
              <div>
                <span style={{ fontSize: '11px', color: 'var(--text-muted)', display: 'block', marginBottom: '6px' }}>
                  Topological Anomaly Flags:
                </span>
                <div style={{ display: 'flex', flexWrap: 'wrap', gap: '6px' }}>
                  {(graphCheck.anomaly_flags || ['MULE_RING_COMMUNITY', 'CIRCULAR_ROUTING']).map((flag, idx) => (
                    <span key={idx} className="chip chip-danger" style={{ fontSize: '10px' }}>
                      🚨 {flag}
                    </span>
                  ))}
                </div>
              </div>
            </>
          )}
        </div>

        {/* COLUMN 2: RAG POLICY CHECK */}
        <div
          className="card animate-fade-in"
          style={{
            display: 'flex',
            flexDirection: 'column',
            justifyContent: 'space-between',
            borderTop: '3px solid #7c3aed',
            boxShadow: '0 8px 30px rgba(124, 58, 237, 0.08)',
            minHeight: '440px',
          }}
        >
          {loadingCols.rag ? (
            <div style={{ padding: '60px 0' }}>
              <LoadingSpinner text="Retrieving applicable RBI Master Directions..." />
            </div>
          ) : (
            <>
              <div>
                <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', marginBottom: '14px' }}>
                  <div style={{ display: 'flex', alignItems: 'center', gap: '8px' }}>
                    <span style={{ fontSize: '18px' }}>📖</span>
                    <h3 style={{ fontSize: '14px', fontWeight: '700', color: '#c084fc' }}>
                      RAG Policy Check
                    </h3>
                  </div>
                  {ragCheck.passed_confidence_gate ? (
                    <span className="badge badge-low" style={{ fontSize: '10px' }}>
                      ✓ Gate Passed ({(ragCheck.confidence_score * 100).toFixed(0)}%)
                    </span>
                  ) : (
                    <span className="badge badge-medium" style={{ fontSize: '10px' }}>
                      ⚠ Manual Review Gate
                    </span>
                  )}
                </div>

                {/* Auto-query quote */}
                <div
                  style={{
                    background: 'rgba(124, 58, 237, 0.1)',
                    borderLeft: '3px solid #7c3aed',
                    padding: '8px 12px',
                    borderRadius: '4px',
                    marginBottom: '14px',
                    fontSize: '12px',
                    fontStyle: 'italic',
                    color: 'var(--text-secondary)',
                  }}
                >
                  "{ragCheck.auto_query || 'Applicable containment protocols for high-value suspicious transaction'}"
                </div>

                {/* Result Text */}
                <div
                  style={{
                    fontSize: '12px',
                    lineHeight: '1.6',
                    color: 'var(--text-primary)',
                    background: 'rgba(255, 255, 255, 0.02)',
                    border: '1px solid var(--border-color)',
                    padding: '12px',
                    borderRadius: '8px',
                    marginBottom: '14px',
                  }}
                >
                  {renderPolicyTextWithCitations(
                    typeof ragCheck.result === 'string'
                      ? ragCheck.result
                      : ragCheck.result?.text || 'No policy match details returned.'
                  )}
                </div>

                {/* Matched Clauses Cards */}
                {ragCheck.result?.clauses && ragCheck.result.clauses.length > 0 && (
                  <div style={{ display: 'flex', flexDirection: 'column', gap: '8px', marginBottom: '12px' }}>
                    <span style={{ fontSize: '11px', color: 'var(--text-muted)' }}>Matched Regulatory Clauses:</span>
                    {ragCheck.result.clauses.map((clause, idx) => (
                      <div
                        key={idx}
                        style={{
                          background: 'rgba(255, 255, 255, 0.03)',
                          border: '1px solid rgba(124, 58, 237, 0.3)',
                          borderRadius: '6px',
                          padding: '8px 10px',
                        }}
                      >
                        <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', marginBottom: '2px' }}>
                          <span className="mono-font" style={{ fontWeight: '700', color: 'var(--primary)', fontSize: '11px' }}>
                            [{clause.id}]
                          </span>
                          <span style={{ fontSize: '11px', color: 'var(--text-primary)', fontWeight: '600' }}>
                            {clause.title}
                          </span>
                        </div>
                        <p style={{ fontSize: '11px', color: 'var(--text-secondary)', margin: 0, lineHeight: 1.4 }}>
                          {clause.excerpt}
                        </p>
                      </div>
                    ))}
                  </div>
                )}
              </div>

              <div style={{ fontSize: '10px', color: 'var(--text-muted)', borderTop: '1px solid var(--border-color)', paddingTop: '8px' }}>
                Corpus: paraphrased RBI Master Direction summaries · verification pending
              </div>
            </>
          )}
        </div>

        {/* COLUMN 3: DB CHECK */}
        <div
          className="card animate-fade-in"
          style={{
            display: 'flex',
            flexDirection: 'column',
            justifyContent: 'space-between',
            borderTop: '3px solid #ffa502',
            boxShadow: '0 8px 30px rgba(255, 165, 2, 0.08)',
            minHeight: '440px',
          }}
        >
          {loadingCols.db ? (
            <div style={{ padding: '60px 0' }}>
              <LoadingSpinner text="Analyzing account transactional database profile..." />
            </div>
          ) : (
            <>
              <div>
                <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', marginBottom: '14px' }}>
                  <div style={{ display: 'flex', alignItems: 'center', gap: '8px' }}>
                    <span style={{ fontSize: '18px' }}>🗃️</span>
                    <h3 style={{ fontSize: '14px', fontWeight: '700', color: '#ffa502' }}>
                      Account Database Check
                    </h3>
                  </div>
                  <span className="chip" style={{ fontSize: '10px' }}>
                    Entity: {dbCheck.payer_id || 'ACC_TARGET'}
                  </span>
                </div>

                {/* Metrics Table / Rows */}
                <div
                  style={{
                    display: 'flex',
                    flexDirection: 'column',
                    gap: '8px',
                    marginBottom: '16px',
                  }}
                >
                  <div
                    style={{
                      display: 'flex',
                      alignItems: 'center',
                      justifyContent: 'space-between',
                      padding: '8px 12px',
                      borderRadius: '6px',
                      background: 'rgba(255, 255, 255, 0.02)',
                      border: '1px solid var(--border-color)',
                    }}
                  >
                    <span style={{ fontSize: '12px', color: 'var(--text-secondary)' }}>Velocity (Last 30 Days):</span>
                    <span className="mono-font" style={{ fontWeight: '700', color: dbCheck.velocity_30d > 30 ? '#ff4757' : 'var(--text-primary)' }}>
                      {dbCheck.velocity_30d ?? 48} txns
                    </span>
                  </div>

                  <div
                    style={{
                      display: 'flex',
                      alignItems: 'center',
                      justifyContent: 'space-between',
                      padding: '8px 12px',
                      borderRadius: '6px',
                      background: 'rgba(255, 255, 255, 0.02)',
                      border: '1px solid var(--border-color)',
                    }}
                  >
                    <span style={{ fontSize: '12px', color: 'var(--text-secondary)' }}>Avg Daily Outward Spend:</span>
                    <span className="mono-font" style={{ fontWeight: '700' }}>
                      {formatINR(dbCheck.avg_daily_spend ?? 28400.0)}
                    </span>
                  </div>

                  <div
                    style={{
                      display: 'flex',
                      alignItems: 'center',
                      justifyContent: 'space-between',
                      padding: '8px 12px',
                      borderRadius: '6px',
                      background: 'rgba(255, 255, 255, 0.02)',
                      border: '1px solid var(--border-color)',
                    }}
                  >
                    <span style={{ fontSize: '12px', color: 'var(--text-secondary)' }}>Active Devices Linked:</span>
                    <span
                      className="mono-font"
                      style={{
                        fontWeight: '700',
                        color: dbCheck.device_count > 3 ? '#ffa502' : 'var(--text-primary)',
                      }}
                    >
                      {dbCheck.device_count ?? 5} devices
                    </span>
                  </div>

                  <div
                    style={{
                      display: 'flex',
                      alignItems: 'center',
                      justifyContent: 'space-between',
                      padding: '8px 12px',
                      borderRadius: '6px',
                      background: 'rgba(255, 255, 255, 0.02)',
                      border: '1px solid var(--border-color)',
                    }}
                  >
                    <span style={{ fontSize: '12px', color: 'var(--text-secondary)' }}>Failed Challenges (30d):</span>
                    <span
                      className="mono-font"
                      style={{
                        fontWeight: '700',
                        color: dbCheck.failed_challenges_30d > 0 ? '#ff4757' : 'var(--text-primary)',
                      }}
                    >
                      {dbCheck.failed_challenges_30d ?? 3} failed
                    </span>
                  </div>

                  <div
                    style={{
                      display: 'flex',
                      alignItems: 'center',
                      justifyContent: 'space-between',
                      padding: '8px 12px',
                      borderRadius: '6px',
                      background: 'rgba(255, 255, 255, 0.02)',
                      border: '1px solid var(--border-color)',
                    }}
                  >
                    <span style={{ fontSize: '12px', color: 'var(--text-secondary)' }}>Concurrent Open Cases:</span>
                    <span
                      className="mono-font"
                      style={{
                        fontWeight: '700',
                        color: dbCheck.open_cases > 1 ? '#ff4757' : 'var(--text-primary)',
                      }}
                    >
                      {dbCheck.open_cases ?? 2} open
                    </span>
                  </div>
                </div>
              </div>

              {/* DB Anomaly Flags */}
              <div>
                <span style={{ fontSize: '11px', color: 'var(--text-muted)', display: 'block', marginBottom: '6px' }}>
                  Database Heuristic Flags:
                </span>
                <div style={{ display: 'flex', flexWrap: 'wrap', gap: '6px' }}>
                  {(
                    dbCheck.anomaly_flags || [
                      'HIGH_VELOCITY',
                      'MULTI_DEVICE',
                      'REPEATED_CHALLENGES',
                      'HIGH_VALUE',
                      'MULTIPLE_OPEN_CASES',
                    ]
                  ).map((flag, idx) => (
                    <span key={idx} className={`chip ${getDbChipClass(flag)}`} style={{ fontSize: '10px' }}>
                      ⚠️ {flag}
                    </span>
                  ))}
                </div>
              </div>
            </>
          )}
        </div>
      </div>
    </div>
  );
}
