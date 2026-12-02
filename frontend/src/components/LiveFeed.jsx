import React, { useState, useEffect, useRef } from 'react';
import { WS_URL, formatINR } from '../api';

const SAMPLE_PAYERS = ['ACC_IND_9021', 'ACC_IND_3312', 'ACC_CORP_102', 'ACC_RETAIL_12', 'ACC_IND_8192', 'ACC_USER_554', 'ACC_TECH_91'];
const SAMPLE_PAYEES = ['ACC_MULE_4401', 'ACC_CRYPTO_99', 'ACC_HUB_22', 'ACC_MERCH_501', 'ACC_SHADOW_32', 'ACC_SAVINGS_77', 'ACC_GATEWAY_3'];
const CHANNELS = ['UPI', 'IMPS', 'RTGS', 'NEFT'];
const ACTIONS = ['ALLOW', 'ALLOW', 'CHALLENGE', 'HOLD_FOR_REVIEW', 'ALLOW'];

function timeAgo(date) {
  const seconds = Math.floor((new Date() - date) / 1000);
  if (seconds < 5) return 'just now';
  if (seconds < 60) return `${seconds}s ago`;
  const minutes = Math.floor(seconds / 60);
  return `${minutes}m ago`;
}

export default function LiveFeed({ maxItems = 8 }) {
  const [feed, setFeed] = useState([
    {
      event_id: 'EVT-98101',
      ts: new Date(Date.now() - 3000),
      payer_id: 'ACC_IND_9021',
      payee_id: 'ACC_MULE_4401',
      amount: 850000.0,
      channel: 'IMPS',
      action: 'HOLD_FOR_REVIEW',
      p_fraud: 0.94,
    },
    {
      event_id: 'EVT-98100',
      ts: new Date(Date.now() - 9000),
      payer_id: 'ACC_IND_3312',
      payee_id: 'ACC_CRYPTO_99',
      amount: 125000.0,
      channel: 'UPI',
      action: 'CHALLENGE',
      p_fraud: 0.62,
    },
    {
      event_id: 'EVT-98099',
      ts: new Date(Date.now() - 18000),
      payer_id: 'ACC_RETAIL_12',
      payee_id: 'ACC_MERCH_501',
      amount: 4500.0,
      channel: 'UPI',
      action: 'ALLOW',
      p_fraud: 0.04,
    },
    {
      event_id: 'EVT-98098',
      ts: new Date(Date.now() - 28000),
      payer_id: 'ACC_CORP_102',
      payee_id: 'ACC_HUB_22',
      amount: 340000.0,
      channel: 'RTGS',
      action: 'CHALLENGE',
      p_fraud: 0.58,
    },
  ]);

  const [connected, setConnected] = useState(false);
  const feedListRef = useRef(null);

  // Attempt real WebSocket connection
  useEffect(() => {
    let ws = null;
    let timer = null;

    try {
      ws = new WebSocket(WS_URL);

      ws.onopen = () => {
        setConnected(true);
      };

      ws.onmessage = (event) => {
        try {
          const data = JSON.parse(event.data);
          if (data && (data.type === 'TRANSACTION' || data.event_id)) {
            const item = {
              ...data,
              ts: new Date(data.ts || Date.now()),
            };
            setFeed((prev) => [item, ...prev.slice(0, maxItems - 1)]);
          }
        } catch (e) {
          console.warn('Error parsing WS message:', e);
        }
      };

      ws.onerror = () => {
        setConnected(false);
      };

      ws.onclose = () => {
        setConnected(false);
      };
    } catch (e) {
      setConnected(false);
    }

    // Fallback simulation generator if WS is not streaming
    timer = setInterval(() => {
      setFeed((prev) => {
        const action = ACTIONS[Math.floor(Math.random() * ACTIONS.length)];
        let p_fraud = 0.05;
        let amount = Math.floor(Math.random() * 50000) + 1200;

        if (action === 'HOLD_FOR_REVIEW') {
          p_fraud = 0.75 + Math.random() * 0.23;
          amount = Math.floor(Math.random() * 600000) + 200000;
        } else if (action === 'CHALLENGE') {
          p_fraud = 0.4 + Math.random() * 0.3;
          amount = Math.floor(Math.random() * 150000) + 50000;
        }

        const newItem = {
          event_id: `EVT-${Math.floor(100000 + Math.random() * 900000)}`,
          ts: new Date(),
          payer_id: SAMPLE_PAYERS[Math.floor(Math.random() * SAMPLE_PAYERS.length)],
          payee_id: SAMPLE_PAYEES[Math.floor(Math.random() * SAMPLE_PAYEES.length)],
          amount,
          channel: CHANNELS[Math.floor(Math.random() * CHANNELS.length)],
          action,
          p_fraud: Number(p_fraud.toFixed(2)),
        };

        return [newItem, ...prev.slice(0, maxItems - 1)];
      });
    }, 5000);

    return () => {
      if (ws) ws.close();
      if (timer) clearInterval(timer);
    };
  }, [maxItems]);

  const getActionBadge = (action) => {
    switch (action) {
      case 'ALLOW':
        return (
          <span className="badge badge-low" style={{ fontSize: '10px' }}>
            ALLOW
          </span>
        );
      case 'CHALLENGE':
        return (
          <span className="badge badge-medium" style={{ fontSize: '10px' }}>
            CHALLENGE
          </span>
        );
      case 'HOLD_FOR_REVIEW':
        return (
          <span className="badge badge-high" style={{ fontSize: '10px' }}>
            HOLD
          </span>
        );
      default:
        return (
          <span className="badge badge-neutral" style={{ fontSize: '10px' }}>
            {action}
          </span>
        );
    }
  };

  return (
    <div className="card" style={{ height: '100%', display: 'flex', flexDirection: 'column' }}>
      {/* Feed Header */}
      <div
        style={{
          display: 'flex',
          alignItems: 'center',
          justifyContent: 'space-between',
          marginBottom: '14px',
          paddingBottom: '10px',
          borderBottom: '1px solid var(--border-color)',
        }}
      >
        <div style={{ display: 'flex', alignItems: 'center', gap: '8px' }}>
          <span className="live-dot" />
          <h3 style={{ fontSize: '14px', fontWeight: '700', color: 'var(--text-primary)' }}>
            Real-Time Transaction Stream
          </h3>
        </div>

        <div style={{ display: 'flex', alignItems: 'center', gap: '8px' }}>
          <span
            style={{
              fontSize: '11px',
              color: connected ? '#2ed573' : 'var(--text-muted)',
              display: 'flex',
              alignItems: 'center',
              gap: '4px',
            }}
          >
            {connected ? '● WS Connected' : '○ Scenario feed'}
          </span>
        </div>
      </div>

      {/* Transaction List */}
      <div
        ref={feedListRef}
        style={{
          display: 'flex',
          flexDirection: 'column',
          gap: '8px',
          overflowY: 'auto',
          maxHeight: '420px',
          paddingRight: '4px',
        }}
      >
        {feed.map((item) => (
          <div
            key={item.event_id}
            className="animate-slide-in"
            style={{
              display: 'flex',
              alignItems: 'center',
              justifyContent: 'space-between',
              padding: '10px 12px',
              borderRadius: '8px',
              background: 'rgba(255, 255, 255, 0.03)',
              border: '1px solid rgba(255, 255, 255, 0.05)',
              transition: 'all 0.15s ease',
            }}
            onMouseOver={(e) => (e.currentTarget.style.backgroundColor = 'rgba(255, 255, 255, 0.06)')}
            onMouseOut={(e) => (e.currentTarget.style.backgroundColor = 'rgba(255, 255, 255, 0.03)')}
          >
            <div style={{ display: 'flex', alignItems: 'center', gap: '10px' }}>
              <div>{getActionBadge(item.action)}</div>

              <div>
                <div style={{ display: 'flex', alignItems: 'center', gap: '6px', fontSize: '12px' }}>
                  <span className="mono-font" style={{ color: 'var(--text-primary)', fontWeight: '600' }}>
                    {item.payer_id}
                  </span>
                  <span style={{ color: 'var(--text-muted)', fontSize: '10px' }}>➔</span>
                  <span className="mono-font" style={{ color: 'var(--text-secondary)' }}>
                    {item.payee_id}
                  </span>
                </div>

                <div style={{ display: 'flex', alignItems: 'center', gap: '8px', marginTop: '2px', fontSize: '11px', color: 'var(--text-muted)' }}>
                  <span className="chip" style={{ padding: '1px 5px', fontSize: '9px' }}>
                    {item.channel}
                  </span>
                  <span>Risk: {(item.p_fraud * 100).toFixed(0)}%</span>
                  <span>•</span>
                  <span>{timeAgo(item.ts)}</span>
                </div>
              </div>
            </div>

            <div style={{ textAlign: 'right' }}>
              <div
                className="mono-font"
                style={{
                  fontSize: '13px',
                  fontWeight: '700',
                  color: item.action === 'HOLD_FOR_REVIEW' ? '#ff4757' : 'var(--text-primary)',
                }}
              >
                {formatINR(item.amount)}
              </div>
              <div style={{ fontSize: '10px', color: 'var(--text-muted)', fontFamily: 'var(--font-mono)' }}>
                {item.event_id}
              </div>
            </div>
          </div>
        ))}
      </div>
    </div>
  );
}
