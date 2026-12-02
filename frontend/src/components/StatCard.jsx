import React, { useEffect, useState } from 'react';

export default function StatCard({
  title,
  value,
  formattedValue,
  icon,
  trend,
  trendLabel,
  color = 'cyan', // 'cyan', 'red', 'green', 'amber', 'purple'
  subtitle,
}) {
  const [displayNum, setDisplayNum] = useState(0);

  // If value is numeric, animate count up
  const isNumeric = typeof value === 'number';

  useEffect(() => {
    if (!isNumeric) return;
    let start = 0;
    const duration = 600; // ms
    const stepTime = 20;
    const steps = duration / stepTime;
    const increment = value / steps;
    let current = 0;

    const timer = setInterval(() => {
      current += increment;
      if ((increment >= 0 && current >= value) || (increment < 0 && current <= value)) {
        setDisplayNum(value);
        clearInterval(timer);
      } else {
        setDisplayNum(current);
      }
    }, stepTime);

    return () => clearInterval(timer);
  }, [value, isNumeric]);

  const colorMap = {
    cyan: {
      accent: '#00d4ff',
      dim: 'rgba(0, 212, 255, 0.12)',
      border: 'rgba(0, 212, 255, 0.25)',
      glow: '0 4px 20px rgba(0, 212, 255, 0.1)',
    },
    red: {
      accent: '#ff4757',
      dim: 'rgba(255, 71, 87, 0.12)',
      border: 'rgba(255, 71, 87, 0.25)',
      glow: '0 4px 20px rgba(255, 71, 87, 0.1)',
    },
    green: {
      accent: '#2ed573',
      dim: 'rgba(46, 213, 115, 0.12)',
      border: 'rgba(46, 213, 115, 0.25)',
      glow: '0 4px 20px rgba(46, 213, 115, 0.1)',
    },
    amber: {
      accent: '#ffa502',
      dim: 'rgba(255, 165, 2, 0.12)',
      border: 'rgba(255, 165, 2, 0.25)',
      glow: '0 4px 20px rgba(255, 165, 2, 0.1)',
    },
    purple: {
      accent: '#7c3aed',
      dim: 'rgba(124, 58, 237, 0.12)',
      border: 'rgba(124, 58, 237, 0.25)',
      glow: '0 4px 20px rgba(124, 58, 237, 0.1)',
    },
  };

  const scheme = colorMap[color] || colorMap.cyan;

  let displayString = formattedValue;
  if (!displayString) {
    if (isNumeric) {
      if (Number.isInteger(value)) {
        displayString = Math.round(displayNum).toLocaleString('en-IN');
      } else {
        displayString = displayNum.toFixed(2);
      }
    } else {
      displayString = String(value);
    }
  }

  return (
    <div
      className="card card-interactive"
      style={{
        boxShadow: scheme.glow,
        borderTop: `2px solid ${scheme.accent}`,
        display: 'flex',
        flexDirection: 'column',
        justifyContent: 'space-between',
        gap: '12px',
        minHeight: '130px',
      }}
    >
      <div style={{ display: 'flex', alignItems: 'flex-start', justifyContent: 'space-between' }}>
        <span
          style={{
            fontSize: '12px',
            fontWeight: '600',
            textTransform: 'uppercase',
            letterSpacing: '0.6px',
            color: 'var(--text-secondary)',
          }}
        >
          {title}
        </span>
        {icon && (
          <div
            style={{
              width: '32px',
              height: '32px',
              borderRadius: '8px',
              background: scheme.dim,
              display: 'flex',
              alignItems: 'center',
              justifyContent: 'center',
              fontSize: '15px',
              border: `1px solid ${scheme.border}`,
            }}
          >
            {icon}
          </div>
        )}
      </div>

      <div>
        <div
          className="mono-font"
          style={{
            fontSize: '26px',
            fontWeight: '700',
            color: 'var(--text-primary)',
            letterSpacing: '-0.5px',
          }}
        >
          {displayString}
        </div>

        <div style={{ display: 'flex', alignItems: 'center', gap: '8px', marginTop: '6px' }}>
          {trend && (
            <span
              style={{
                fontSize: '11px',
                fontWeight: '600',
                color: trend > 0 ? '#ff4757' : '#2ed573',
                display: 'flex',
                alignItems: 'center',
                gap: '2px',
              }}
            >
              {trend > 0 ? '▲' : '▼'} {Math.abs(trend)}%
            </span>
          )}
          {(trendLabel || subtitle) && (
            <span style={{ fontSize: '11px', color: 'var(--text-muted)' }}>
              {trendLabel || subtitle}
            </span>
          )}
        </div>
      </div>
    </div>
  );
}
