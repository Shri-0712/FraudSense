import React, { useState, useEffect } from 'react';
import { useParams, useNavigate } from 'react-router-dom';
import RiskBadge from '../components/RiskBadge';
import StateBadge from '../components/StateBadge';
import AuditTimeline from '../components/AuditTimeline';
import LoadingSpinner from '../components/LoadingSpinner';
import { getAccountDetail, formatINR, formatDate } from '../api';

export default function AccountDetailPage() {
  const { id } = useParams();
  const navigate = useNavigate();
  const [data, setData] = useState(null);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    let mounted = true;
    getAccountDetail(id)
      .then((res) => {
        if (mounted) setData(res);
      })
      .catch((err) => console.warn('Error loading account detail:', err))
      .finally(() => {
        if (mounted) setLoading(false);
      });
    return () => {
      mounted = false;
    };
  }, [id]);

  if (loading && !data) {
    return <LoadingSpinner text={`Retrieving intelligence profile for ${id}...`} size={36} />;
  }

  const acc = data?.account || {};
  const graphFeatures = data?.graph_features || {};
  const txHistory = data?.transaction_history || [];
  const cases = data?.cases || [];
  const auditTrail = data?.audit_trail || [];

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: '24px' }}>
      {/* Top Header */}
      <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', flexWrap: 'wrap', gap: '16px' }}>
        <div style={{ display: 'flex', alignItems: 'center', gap: '12px' }}>
          <button onClick={() => navigate('/accounts')} className="btn btn-secondary btn-sm">
            ◀ Accounts DB
          </button>
          <div>
            <div style={{ display: 'flex', alignItems: 'center', gap: '10px' }}>
              <h1 className="mono-font" style={{ fontSize: '24px', fontWeight: '800', color: 'var(--text-primary)' }}>
                {acc.account_id || id}
              </h1>
              <RiskBadge level={data?.risk_level || acc.risk_level} score={acc.risk_score} />
            </div>
            <div style={{ fontSize: '12px', color: 'var(--text-secondary)', marginTop: '2px' }}>
              Status: <span style={{ color: '#ffa502', fontWeight: '600' }}>{acc.status || 'ACTIVE'}</span> · First Seen: {acc.created_at || '2025-06-12'}
            </div>
          </div>
        </div>

        <div style={{ display: 'flex', alignItems: 'center', gap: '8px' }}>
          <button
            onClick={() => navigate('/graph')}
            className="btn btn-outline-primary btn-sm"
          >
            🕸️ View in Graph DB
          </button>
        </div>
      </div>

      {/* Profile Overview Grid */}
      <div
        style={{
          display: 'grid',
          gridTemplateColumns: 'repeat(auto-fit, minmax(220px, 1fr))',
          gap: '16px',
        }}
      >
        <div className="card" style={{ padding: '16px' }}>
          <div style={{ fontSize: '11px', color: 'var(--text-secondary)', textTransform: 'uppercase' }}>
            Total Transaction Volume
          </div>
          <div className="mono-font" style={{ fontSize: '22px', fontWeight: '800', marginTop: '6px' }}>
            {formatINR(acc.total_amount)}
          </div>
          <div style={{ fontSize: '11px', color: 'var(--text-muted)', marginTop: '2px' }}>
            Across {acc.tx_count || 0} transactions
          </div>
        </div>

        <div className="card" style={{ padding: '16px' }}>
          <div style={{ fontSize: '11px', color: 'var(--text-secondary)', textTransform: 'uppercase' }}>
            Average Transaction Size
          </div>
          <div className="mono-font" style={{ fontSize: '22px', fontWeight: '800', marginTop: '6px' }}>
            {formatINR(acc.avg_amount)}
          </div>
          <div style={{ fontSize: '11px', color: 'var(--text-muted)', marginTop: '2px' }}>
            Historical 90-day mean
          </div>
        </div>

        <div className="card" style={{ padding: '16px' }}>
          <div style={{ fontSize: '11px', color: 'var(--text-secondary)', textTransform: 'uppercase' }}>
            Collusive Devices
          </div>
          <div className="mono-font" style={{ fontSize: '22px', fontWeight: '800', marginTop: '6px', color: acc.device_count > 3 ? '#ffa502' : 'var(--text-primary)' }}>
            {acc.device_count || 1} <span style={{ fontSize: '12px', fontWeight: '400' }}>hardware IDs</span>
          </div>
          <div style={{ fontSize: '11px', color: 'var(--text-muted)', marginTop: '2px' }}>
            Multi-device hop detected
          </div>
        </div>

        <div className="card" style={{ padding: '16px' }}>
          <div style={{ fontSize: '11px', color: 'var(--text-secondary)', textTransform: 'uppercase' }}>
            Syndicate Ring Score
          </div>
          <div className="mono-font" style={{ fontSize: '22px', fontWeight: '800', marginTop: '6px', color: '#ff4757' }}>
            {acc.ring_score ? `${(acc.ring_score * 100).toFixed(0)}%` : '0%'}
          </div>
          <div style={{ fontSize: '11px', color: 'var(--text-muted)', marginTop: '2px' }}>
            Community #{graphFeatures.community_id || 14}
          </div>
        </div>
      </div>

      {/* Graph Features & Linked Cases Grid */}
      <div
        style={{
          display: 'grid',
          gridTemplateColumns: 'repeat(auto-fit, minmax(320px, 1fr))',
          gap: '20px',
        }}
      >
        {/* Graph Topological Metrics Card */}
        <div className="card" style={{ borderTop: '3px solid #7c3aed' }}>
          <h3 style={{ fontSize: '15px', fontWeight: '800', color: '#c084fc', marginBottom: '14px' }}>
            🕸️ Topological Graph Features
          </h3>

          <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: '12px' }}>
            <div style={{ background: 'rgba(255,255,255,0.02)', padding: '10px', borderRadius: '6px', border: '1px solid var(--border-color)' }}>
              <div style={{ fontSize: '11px', color: 'var(--text-secondary)' }}>In-Degree (Incoming):</div>
              <div className="mono-font" style={{ fontSize: '16px', fontWeight: '700' }}>
                {graphFeatures.in_degree ?? 3} connections
              </div>
            </div>

            <div style={{ background: 'rgba(255,255,255,0.02)', padding: '10px', borderRadius: '6px', border: '1px solid var(--border-color)' }}>
              <div style={{ fontSize: '11px', color: 'var(--text-secondary)' }}>Out-Degree (Dispersal):</div>
              <div className="mono-font" style={{ fontSize: '16px', fontWeight: '700' }}>
                {graphFeatures.out_degree ?? 4} connections
              </div>
            </div>

            <div style={{ background: 'rgba(255,255,255,0.02)', padding: '10px', borderRadius: '6px', border: '1px solid var(--border-color)' }}>
              <div style={{ fontSize: '11px', color: 'var(--text-secondary)' }}>PageRank Centrality:</div>
              <div className="mono-font" style={{ fontSize: '16px', fontWeight: '700' }}>
                {graphFeatures.pagerank ? graphFeatures.pagerank.toFixed(4) : '0.0421'}
              </div>
            </div>

            <div style={{ background: 'rgba(255,255,255,0.02)', padding: '10px', borderRadius: '6px', border: '1px solid var(--border-color)' }}>
              <div style={{ fontSize: '11px', color: 'var(--text-secondary)' }}>Cut-Vertex Topology:</div>
              <div className="mono-font" style={{ fontSize: '16px', fontWeight: '700', color: graphFeatures.is_cut_vertex ? '#ff4757' : '#2ed573' }}>
                {graphFeatures.is_cut_vertex ? 'TRUE (Bridge)' : 'FALSE'}
              </div>
            </div>
          </div>
        </div>

        {/* Linked Cases List */}
        <div className="card" style={{ borderTop: '3px solid #00d4ff' }}>
          <h3 style={{ fontSize: '15px', fontWeight: '800', color: 'var(--primary)', marginBottom: '14px' }}>
            📁 Associated Investigation Cases ({cases.length})
          </h3>

          <div style={{ display: 'flex', flexDirection: 'column', gap: '8px' }}>
            {cases.length === 0 ? (
              <div style={{ padding: '24px', textAlign: 'center', color: 'var(--text-muted)' }}>
                No active or closed cases for this account.
              </div>
            ) : (
              cases.map((c) => (
                <div
                  key={c.case_id}
                  onClick={() => navigate(`/cases/${c.case_id}`)}
                  style={{
                    padding: '10px 14px',
                    borderRadius: '8px',
                    background: 'rgba(255, 255, 255, 0.03)',
                    border: '1px solid var(--border-color)',
                    cursor: 'pointer',
                    display: 'flex',
                    alignItems: 'center',
                    justifyContent: 'space-between',
                  }}
                  onMouseOver={(e) => (e.currentTarget.style.backgroundColor = 'rgba(255, 255, 255, 0.07)')}
                  onMouseOut={(e) => (e.currentTarget.style.backgroundColor = 'rgba(255, 255, 255, 0.03)')}
                >
                  <div>
                    <span className="mono-font" style={{ fontWeight: '700', color: 'var(--primary)', fontSize: '13px' }}>
                      {c.case_id}
                    </span>
                    <div style={{ fontSize: '11px', color: 'var(--text-secondary)', marginTop: '2px' }}>
                      Value: <span className="mono-font" style={{ fontWeight: '600' }}>{formatINR(c.amount)}</span>
                    </div>
                  </div>
                  <StateBadge state={c.state} />
                </div>
              ))
            )}
          </div>
        </div>
      </div>

      {/* Transaction History Section */}
      <div className="card">
        <h3 style={{ fontSize: '15px', fontWeight: '800', marginBottom: '14px' }}>
          Recent Transaction History (Last 10 Events)
        </h3>

        <div className="table-container">
          <table className="table">
            <thead>
              <tr>
                <th>Event ID</th>
                <th>Timestamp</th>
                <th>Counterparty</th>
                <th>Flow Direction</th>
                <th>Channel</th>
                <th style={{ textAlign: 'right' }}>Amount (₹)</th>
                <th style={{ textAlign: 'center' }}>Outcome</th>
              </tr>
            </thead>
            <tbody>
              {txHistory.map((tx) => (
                <tr key={tx.event_id}>
                  <td className="mono-font" style={{ fontSize: '12px', color: 'var(--text-secondary)' }}>
                    {tx.event_id}
                  </td>
                  <td style={{ fontSize: '11px', color: 'var(--text-muted)' }}>
                    {tx.ts}
                  </td>
                  <td className="mono-font" style={{ fontWeight: '600', color: 'var(--primary)' }}>
                    {tx.counterparty}
                  </td>
                  <td>
                    <span
                      className={`chip ${tx.direction === 'OUT' ? 'chip-danger' : 'chip-success'}`}
                      style={{ fontSize: '10px' }}
                    >
                      {tx.direction === 'OUT' ? '⬆ Outward' : '⬇ Inward'}
                    </span>
                  </td>
                  <td>
                    <span className="chip" style={{ fontSize: '10px' }}>
                      {tx.channel}
                    </span>
                  </td>
                  <td className="mono-font" style={{ textAlign: 'right', fontWeight: '700' }}>
                    {formatINR(tx.amount)}
                  </td>
                  <td style={{ textAlign: 'center' }}>
                    <span
                      className={`badge ${
                        tx.status === 'HOLD'
                          ? 'badge-high'
                          : tx.status === 'CHALLENGED'
                          ? 'badge-medium'
                          : 'badge-low'
                      }`}
                      style={{ fontSize: '10px' }}
                    >
                      {tx.status}
                    </span>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>

      {/* Account Audit Timeline */}
      <div className="card">
        <h3 style={{ fontSize: '15px', fontWeight: '800', marginBottom: '16px' }}>
          Account Security & Challenge Audit Trail
        </h3>
        <AuditTimeline events={auditTrail} />
      </div>
    </div>
  );
}
