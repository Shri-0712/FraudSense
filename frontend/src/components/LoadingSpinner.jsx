import React from 'react';

export default function LoadingSpinner({ text = 'Loading data...', size = 28 }) {
  return (
    <div
      style={{
        display: 'flex',
        flexDirection: 'column',
        alignItems: 'center',
        justifyContent: 'center',
        padding: '32px 16px',
        gap: '12px',
        color: 'var(--text-secondary)',
      }}
    >
      <div
        className="spinner"
        style={{
          width: `${size}px`,
          height: `${size}px`,
          borderWidth: `${Math.max(2, Math.floor(size / 10))}px`,
        }}
      />
      {text && <span style={{ fontSize: '12px', letterSpacing: '0.3px' }}>{text}</span>}
    </div>
  );
}
