import React from 'react';
import { useNavigate } from 'react-router-dom';
import { useRole, ROLES } from '../context/RoleContext';

export default function LoginPage() {
  const { setRole } = useRole();
  const navigate = useNavigate();

  const handleSelectRole = (roleKey) => {
    setRole(roleKey);
    navigate('/dashboard');
  };

  return (
    <div
      style={{
        minHeight: '100vh',
        width: '100%',
        display: 'flex',
        flexDirection: 'column',
        justifyContent: 'space-between',
        background: 'radial-gradient(ellipse at 50% 20%, rgba(0, 212, 255, 0.08) 0%, transparent 60%), radial-gradient(ellipse at 80% 80%, rgba(124, 58, 237, 0.1) 0%, transparent 60%), #0a0e1a',
        position: 'relative',
        overflow: 'hidden',
      }}
    >
      {/* Background ambient glowing orbs */}
      <div
        style={{
          position: 'absolute',
          top: '-10%',
          left: '30%',
          width: '500px',
          height: '500px',
          borderRadius: '50%',
          background: 'rgba(0, 212, 255, 0.05)',
          filter: 'blur(120px)',
          pointerEvents: 'none',
        }}
      />
      <div
        style={{
          position: 'absolute',
          bottom: '-10%',
          right: '20%',
          width: '600px',
          height: '600px',
          borderRadius: '50%',
          background: 'rgba(124, 58, 237, 0.06)',
          filter: 'blur(140px)',
          pointerEvents: 'none',
        }}
      />

      {/* Top Bar Indicator */}
      <div
        style={{
          padding: '24px 36px',
          display: 'flex',
          alignItems: 'center',
          justifyContent: 'space-between',
        }}
      >
        <div style={{ display: 'flex', alignItems: 'center', gap: '10px' }}>
          <div
            style={{
              width: '40px',
              height: '40px',
              borderRadius: '10px',
              background: 'linear-gradient(135deg, #00d4ff 0%, #7c3aed 100%)',
              display: 'flex',
              alignItems: 'center',
              justifyContent: 'center',
              fontSize: '18px',
              fontWeight: '800',
              color: '#0a0e1a',
              boxShadow: '0 0 20px rgba(0, 212, 255, 0.4)',
            }}
          >
            FS
          </div>
          <div>
            <div style={{ fontWeight: '800', fontSize: '18px', letterSpacing: '0.5px' }}>FraudSense</div>
            <div style={{ fontSize: '10px', color: 'var(--text-muted)', letterSpacing: '1px' }}>FINANCIAL CYBER INTELLIGENCE</div>
          </div>
        </div>

        <div style={{ display: 'flex', alignItems: 'center', gap: '8px' }}>
          <span className="live-dot" />
          <span style={{ fontSize: '11px', color: '#2ed573', fontWeight: '700', letterSpacing: '0.8px' }}>
            ENGINE ONLINE
          </span>
        </div>
      </div>

      {/* Main Content Center */}
      <div
        style={{
          maxWidth: '1080px',
          width: '100%',
          margin: '0 auto',
          padding: '20px 24px',
          textAlign: 'center',
          zIndex: 10,
        }}
      >
        {/* Title & Headline */}
        <div className="animate-fade-in" style={{ marginBottom: '48px' }}>
          <div
            style={{
              display: 'inline-flex',
              alignItems: 'center',
              gap: '8px',
              padding: '6px 16px',
              borderRadius: '999px',
              background: 'rgba(0, 212, 255, 0.08)',
              border: '1px solid rgba(0, 212, 255, 0.25)',
              fontSize: '12px',
              color: 'var(--primary)',
              marginBottom: '20px',
              boxShadow: '0 0 15px rgba(0, 212, 255, 0.15)',
            }}
          >
            <span>⚡ Next-Generation Maker-Checker Architecture</span>
          </div>

          <h1
            style={{
              fontSize: '48px',
              fontWeight: '900',
              lineHeight: 1.15,
              marginBottom: '16px',
              letterSpacing: '-1px',
            }}
          >
            <span className="gradient-text">FraudSense</span> Investigation Console
          </h1>
          <p
            style={{
              fontSize: '17px',
              color: 'var(--text-secondary)',
              maxWidth: '680px',
              margin: '0 auto',
              lineHeight: 1.6,
            }}
          >
            Autonomous tri-modal fraud adjudication engine blending Graph Neural Networks,
            regulatory RAG compliance, and real-time transaction velocity telemetry.
          </p>
        </div>

        {/* 3 Role Selection Cards */}
        <div
          style={{
            display: 'grid',
            gridTemplateColumns: 'repeat(auto-fit, minmax(280px, 1fr))',
            gap: '24px',
            marginBottom: '40px',
          }}
        >
          {/* Role 1: Finance Analyst */}
          <div
            onClick={() => handleSelectRole('ANALYST')}
            className="card card-interactive animate-fade-in"
            style={{
              padding: '32px 24px',
              cursor: 'pointer',
              textAlign: 'left',
              display: 'flex',
              flexDirection: 'column',
              justifyContent: 'space-between',
              borderTop: '3px solid #00d4ff',
              background: 'rgba(255, 255, 255, 0.03)',
            }}
          >
            <div>
              <div
                style={{
                  width: '54px',
                  height: '54px',
                  borderRadius: '12px',
                  background: 'rgba(0, 212, 255, 0.12)',
                  border: '1px solid rgba(0, 212, 255, 0.3)',
                  display: 'flex',
                  alignItems: 'center',
                  justifyContent: 'center',
                  fontSize: '24px',
                  marginBottom: '20px',
                  boxShadow: '0 0 15px rgba(0, 212, 255, 0.2)',
                }}
              >
                💼
              </div>
              <h3 style={{ fontSize: '18px', fontWeight: '800', color: 'var(--text-primary)', marginBottom: '8px' }}>
                Finance Analyst
              </h3>
              <p style={{ fontSize: '13px', color: 'var(--text-secondary)', lineHeight: 1.5, marginBottom: '20px' }}>
                Investigate active cases, inspect ego-graphs, run automated triple-checks, and submit initial decisions.
              </p>
            </div>

            <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', paddingTop: '16px', borderTop: '1px solid var(--border-color)' }}>
              <span className="badge badge-primary">Maker Role</span>
              <span style={{ fontSize: '13px', color: 'var(--primary)', fontWeight: '700' }}>Enter Console ➔</span>
            </div>
          </div>

          {/* Role 2: Supervisor */}
          <div
            onClick={() => handleSelectRole('SUPERVISOR')}
            className="card card-interactive animate-fade-in"
            style={{
              padding: '32px 24px',
              cursor: 'pointer',
              textAlign: 'left',
              display: 'flex',
              flexDirection: 'column',
              justifyContent: 'space-between',
              borderTop: '3px solid #7c3aed',
              background: 'rgba(255, 255, 255, 0.03)',
              boxShadow: '0 4px 25px rgba(124, 58, 237, 0.1)',
            }}
          >
            <div>
              <div
                style={{
                  width: '54px',
                  height: '54px',
                  borderRadius: '12px',
                  background: 'rgba(124, 58, 237, 0.12)',
                  border: '1px solid rgba(124, 58, 237, 0.3)',
                  display: 'flex',
                  alignItems: 'center',
                  justifyContent: 'center',
                  fontSize: '24px',
                  marginBottom: '20px',
                  boxShadow: '0 0 15px rgba(124, 58, 237, 0.2)',
                }}
              >
                🏢
              </div>
              <h3 style={{ fontSize: '18px', fontWeight: '800', color: 'var(--text-primary)', marginBottom: '8px' }}>
                Supervisor
              </h3>
              <p style={{ fontSize: '13px', color: 'var(--text-secondary)', lineHeight: 1.5, marginBottom: '20px' }}>
                Checker-Maker dual custody gate. Concur or reject high-value holds (≥ ₹5L) and syndicate escalations.
              </p>
            </div>

            <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', paddingTop: '16px', borderTop: '1px solid var(--border-color)' }}>
              <span className="badge badge-purple">Checker Master</span>
              <span style={{ fontSize: '13px', color: '#a78bfa', fontWeight: '700' }}>Authorize ➔</span>
            </div>
          </div>

          {/* Role 3: Help Desk */}
          <div
            onClick={() => handleSelectRole('HELPDESK')}
            className="card card-interactive animate-fade-in"
            style={{
              padding: '32px 24px',
              cursor: 'pointer',
              textAlign: 'left',
              display: 'flex',
              flexDirection: 'column',
              justifyContent: 'space-between',
              borderTop: '3px solid #ffa502',
              background: 'rgba(255, 255, 255, 0.03)',
            }}
          >
            <div>
              <div
                style={{
                  width: '54px',
                  height: '54px',
                  borderRadius: '12px',
                  background: 'rgba(255, 165, 2, 0.12)',
                  border: '1px solid rgba(255, 165, 2, 0.3)',
                  display: 'flex',
                  alignItems: 'center',
                  justifyContent: 'center',
                  fontSize: '24px',
                  marginBottom: '20px',
                  boxShadow: '0 0 15px rgba(255, 165, 2, 0.2)',
                }}
              >
                🎧
              </div>
              <h3 style={{ fontSize: '18px', fontWeight: '800', color: 'var(--text-primary)', marginBottom: '8px' }}>
                Help Desk
              </h3>
              <p style={{ fontSize: '13px', color: 'var(--text-secondary)', lineHeight: 1.5, marginBottom: '20px' }}>
                RAG regulatory policy chatbot assistant and customer inquiry resolution with read-only audit log access.
              </p>
            </div>

            <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', paddingTop: '16px', borderTop: '1px solid var(--border-color)' }}>
              <span className="badge badge-medium">Read-Only & AI</span>
              <span style={{ fontSize: '13px', color: '#ffa502', fontWeight: '700' }}>Assistance ➔</span>
            </div>
          </div>
        </div>
      </div>

      {/* Mandatory Simulated Disclaimer Banner */}
      <div className="simulated-banner">
        <span>⚠️ FraudSense</span>
        <span>•</span>
        <span>DEMONSTRATION ENVIRONMENT</span>
        <span>•</span>
        <span>RESEARCH & ACADEMIC DEFENSE ENVIRONMENT</span>
        <span>•</span>
        <span>NO ACTUAL CUSTOMER IMPACT</span>
      </div>
    </div>
  );
}
