import React from 'react';

export default function StateBadge({ state }) {
  const s = (state || 'UNKNOWN').toUpperCase();

  let style = {
    background: 'rgba(255, 255, 255, 0.08)',
    color: '#8892b0',
    border: '1px solid rgba(255, 255, 255, 0.15)',
  };
  let icon = '⚪';

  switch (s) {
    case 'OPENED':
      style = {
        background: 'rgba(0, 212, 255, 0.15)',
        color: '#00d4ff',
        border: '1px solid rgba(0, 212, 255, 0.4)',
        boxShadow: '0 0 8px rgba(0, 212, 255, 0.2)',
      };
      icon = '🔵';
      break;
    case 'ENRICHED':
      style = {
        background: 'rgba(30, 144, 255, 0.15)',
        color: '#60a5fa',
        border: '1px solid rgba(30, 144, 255, 0.4)',
      };
      icon = '🔹';
      break;
    case 'ASSIGNED':
      style = {
        background: 'rgba(124, 58, 237, 0.15)',
        color: '#c084fc',
        border: '1px solid rgba(124, 58, 237, 0.4)',
      };
      icon = '🟣';
      break;
    case 'PENDING_SUPERVISOR':
      style = {
        background: 'rgba(255, 165, 2, 0.18)',
        color: '#ffa502',
        border: '1px solid rgba(255, 165, 2, 0.45)',
        boxShadow: '0 0 10px rgba(255, 165, 2, 0.2)',
      };
      icon = '⏳';
      break;
    case 'DECIDED_FRAUD':
      style = {
        background: 'rgba(255, 71, 87, 0.18)',
        color: '#ff4757',
        border: '1px solid rgba(255, 71, 87, 0.45)',
        boxShadow: '0 0 10px rgba(255, 71, 87, 0.25)',
      };
      icon = '🚨';
      break;
    case 'DECIDED_LEGITIMATE':
      style = {
        background: 'rgba(46, 213, 115, 0.18)',
        color: '#2ed573',
        border: '1px solid rgba(46, 213, 115, 0.45)',
      };
      icon = '✅';
      break;
    case 'CLOSED':
      style = {
        background: 'rgba(255, 255, 255, 0.06)',
        color: '#8892b0',
        border: '1px solid rgba(255, 255, 255, 0.12)',
      };
      icon = '🔒';
      break;
    default:
      break;
  }

  const cleanLabel = s.replace(/_/g, ' ');

  return (
    <span
      className="badge"
      style={{
        ...style,
        display: 'inline-flex',
        alignItems: 'center',
        gap: '5px',
        padding: '3px 8px',
        fontSize: '11px',
        fontWeight: '600',
        letterSpacing: '0.4px',
      }}
    >
      <span style={{ fontSize: '10px' }}>{icon}</span>
      {cleanLabel}
    </span>
  );
}
