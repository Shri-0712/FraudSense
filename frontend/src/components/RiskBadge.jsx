import React from 'react';

export default function RiskBadge({ level, score }) {
  let displayLevel = level;
  if (!displayLevel && score !== undefined && score !== null) {
    if (score >= 0.7) displayLevel = 'HIGH';
    else if (score >= 0.35) displayLevel = 'MEDIUM';
    else displayLevel = 'LOW';
  }

  const normalized = (displayLevel || 'LOW').toUpperCase();

  let badgeClass = 'badge-low';
  let dotColor = '#2ed573';
  let icon = '🛡️';

  if (normalized === 'HIGH' || normalized === 'CRITICAL') {
    badgeClass = 'badge-high';
    dotColor = '#ff4757';
    icon = '🚨';
  } else if (normalized === 'MEDIUM') {
    badgeClass = 'badge-medium';
    dotColor = '#ffa502';
    icon = '⚠️';
  }

  return (
    <span className={`badge ${badgeClass}`} title={score !== undefined ? `Risk Score: ${(score * 100).toFixed(1)}%` : undefined}>
      <span style={{ fontSize: '10px' }}>{icon}</span>
      <span>{normalized}</span>
      {score !== undefined && score !== null && (
        <span style={{ opacity: 0.8, fontWeight: 400, marginLeft: 2 }}>
          ({typeof score === 'number' ? (score <= 1 ? (score * 100).toFixed(0) + '%' : score) : score})
        </span>
      )}
    </span>
  );
}
