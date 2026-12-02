import React, { useState } from 'react';
import { formatDate } from '../api';

export default function AuditTimeline({ events = [] }) {
  const [expandedId, setExpandedId] = useState(null);

  const getActionConfig = (action) => {
    switch (action) {
      case 'CASE_OPENED':
        return { icon: '📁', color: '#00d4ff', bg: 'rgba(0, 212, 255, 0.15)' };
      case 'CHALLENGE_SENT':
        return { icon: '📱', color: '#ffa502', bg: 'rgba(255, 165, 2, 0.15)' };
      case 'CUSTOMER_CONFIRMED':
        return { icon: '✅', color: '#2ed573', bg: 'rgba(46, 213, 115, 0.15)' };
      case 'CUSTOMER_DENIED':
        return { icon: '❌', color: '#ff4757', bg: 'rgba(255, 71, 87, 0.15)' };
      case 'CHALLENGE_TIMEOUT':
        return { icon: '⏰', color: '#ff4757', bg: 'rgba(255, 71, 87, 0.15)' };
      case 'ANALYST_ASSIGNED':
        return { icon: '👤', color: '#60a5fa', bg: 'rgba(96, 165, 250, 0.15)' };
      case 'SUPERVISOR_ESCALATED':
        return { icon: '🏢', color: '#a78bfa', bg: 'rgba(167, 139, 250, 0.15)' };
      case 'ANALYST_DECISION':
        return { icon: '⚖️', color: '#00d4ff', bg: 'rgba(0, 212, 255, 0.15)' };
      case 'SUPERVISOR_DECISION':
        return { icon: '🏢', color: '#2ed573', bg: 'rgba(46, 213, 115, 0.15)' };
      case 'PAYMENT_SCORED':
        return { icon: '💳', color: '#8892b0', bg: 'rgba(136, 146, 176, 0.15)' };
      case 'POLICY_RETRIEVED':
        return { icon: '📖', color: '#c084fc', bg: 'rgba(192, 132, 252, 0.15)' };
      default:
        return { icon: '⚡', color: '#8892b0', bg: 'rgba(255, 255, 255, 0.08)' };
    }
  };

  const toggleExpand = (idx) => {
    setExpandedId(expandedId === idx ? null : idx);
  };

  if (!events || events.length === 0) {
    return (
      <div style={{ padding: '24px', textAlign: 'center', color: 'var(--text-muted)' }}>
        No audit events recorded yet.
      </div>
    );
  }

  return (
    <div style={{ position: 'relative', paddingLeft: '28px' }}>
      {/* Vertical Track Line */}
      <div
        style={{
          position: 'absolute',
          left: '11px',
          top: '12px',
          bottom: '12px',
          width: '2px',
          background: 'linear-gradient(180deg, rgba(0, 212, 255, 0.5) 0%, rgba(124, 58, 237, 0.5) 100%)',
        }}
      />

      <div style={{ display: 'flex', flexDirection: 'column', gap: '16px' }}>
        {events.map((evt, idx) => {
          const cfg = getActionConfig(evt.action);
          const isExpanded = expandedId === idx;
          const detailsObj = evt.details || evt.payload || evt.meta || {};

          return (
            <div key={idx} style={{ position: 'relative' }}>
              {/* Dot Icon */}
              <div
                style={{
                  position: 'absolute',
                  left: '-28px',
                  top: '4px',
                  width: '24px',
                  height: '24px',
                  borderRadius: '50%',
                  background: cfg.bg,
                  border: `2px solid ${cfg.color}`,
                  display: 'flex',
                  alignItems: 'center',
                  justifyContent: 'center',
                  fontSize: '12px',
                  boxShadow: `0 0 8px ${cfg.color}44`,
                  zIndex: 2,
                }}
              >
                {cfg.icon}
              </div>

              {/* Event Content Card */}
              <div
                className="card"
                onClick={() => toggleExpand(idx)}
                style={{
                  padding: '12px 16px',
                  cursor: 'pointer',
                  borderLeft: `3px solid ${cfg.color}`,
                  transition: 'all 0.2s ease',
                  background: isExpanded ? 'rgba(255, 255, 255, 0.06)' : 'rgba(255, 255, 255, 0.03)',
                }}
              >
                <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', flexWrap: 'wrap', gap: '8px' }}>
                  <div style={{ display: 'flex', alignItems: 'center', gap: '8px' }}>
                    <span style={{ fontWeight: '700', fontSize: '13px', color: cfg.color }}>
                      {evt.action ? evt.action.replace(/_/g, ' ') : 'EVENT'}
                    </span>
                    {evt.entity_type && (
                      <span className="chip" style={{ fontSize: '10px', padding: '1px 6px' }}>
                        {evt.entity_type} {evt.entity_id ? `· ${evt.entity_id}` : ''}
                      </span>
                    )}
                  </div>

                  <div style={{ display: 'flex', alignItems: 'center', gap: '8px' }}>
                    <span style={{ fontSize: '11px', color: 'var(--text-muted)' }}>
                      {formatDate(evt.timestamp || evt.ts)}
                    </span>
                    <span style={{ fontSize: '11px', color: 'var(--text-secondary)' }}>
                      {isExpanded ? '▲' : '▼'}
                    </span>
                  </div>
                </div>

                {/* Subtitle / summary info */}
                {evt.model_version && (
                  <div style={{ fontSize: '11px', color: 'var(--text-muted)', marginTop: '4px' }}>
                    Model: <span className="mono-font">{evt.model_version}</span>
                  </div>
                )}

                {/* Expanded Details JSON */}
                {isExpanded && (
                  <div
                    className="animate-fade-in"
                    style={{
                      marginTop: '12px',
                      padding: '12px',
                      background: 'rgba(6, 10, 18, 0.8)',
                      borderRadius: '8px',
                      border: '1px solid var(--border-color)',
                    }}
                  >
                    <div style={{ fontSize: '11px', color: 'var(--text-secondary)', marginBottom: '6px', fontWeight: '600' }}>
                      Payload & Audit Attributes:
                    </div>
                    <pre
                      className="mono-font"
                      style={{
                        fontSize: '11px',
                        color: '#60a5fa',
                        whiteSpace: 'pre-wrap',
                        wordBreak: 'break-all',
                        margin: 0,
                        maxHeight: '220px',
                        overflowY: 'auto',
                      }}
                    >
                      {JSON.stringify(detailsObj, null, 2)}
                    </pre>
                  </div>
                )}
              </div>
            </div>
          );
        })}
      </div>
    </div>
  );
}
