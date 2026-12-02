import React, { useEffect, useState } from 'react';
import { Navigate, Route, Routes, useLocation, useNavigate } from 'react-router-dom';
import { useRole } from './context/RoleContext';
import { demoData, formatINR } from './data/demoData';
import Sidebar from './components/Sidebar';
import TopBar from './components/TopBar';
import DashboardPage from './pages/DashboardPage';
import CasesPage from './pages/CasesPage';
import CaseDetailPage from './pages/CaseDetailPage';
import GraphPage from './pages/GraphPage';
import RAGPage from './pages/RAGPage';
import LogsPage from './pages/LogsPage';
import ReportsPage from './pages/ReportsPage';

const steps = [
  { path: '/dashboard', title: 'Step 1 of 7 · Live payments', text: `${demoData.payer.name}’s ${formatINR(demoData.cases[0].amount)} payment arrives from her account to a new recipient.` },
  { path: '/dashboard', title: 'Step 2 of 7 · Risk score', text: `The payment receives a ${demoData.cases[0].score.toFixed(2)} risk score, above the hold threshold.` },
  { path: '/dashboard', title: 'Step 3 of 7 · Hold', text: 'The payment is held because the recipient is linked to a mule account and funds moved rapidly onward.' },
  { path: '/cases', title: 'Step 4 of 7 · Case opened', text: `The held payment becomes case ${demoData.caseId} for analyst review.` },
  { path: `/cases/${demoData.caseId}`, title: 'Step 5 of 7 · Evidence and rules', text: 'The analyst reviews connected accounts and the retrieved clause cards.' },
  { path: `/cases/${demoData.caseId}`, title: 'Step 6 of 7 · Decision', text: 'The analyst confirms fraud and records the reason for the decision.' },
  { path: '/logs', title: 'Step 7 of 7 · Audit trail', text: 'The decision and cited clause IDs are written to the audit record.' },
];

function DemoCoach() {
  const { demoStep, setDemoStep, setRole, setDemoDecisionRecorded } = useRole();
  const navigate = useNavigate();
  if (demoStep < 0) return null;
  const step = steps[demoStep];
  const advance = () => {
    if (demoStep === steps.length - 1) { setDemoStep(-1); return; }
    const next = demoStep + 1;
    if (demoStep === 5) setDemoDecisionRecorded(true);
    if (next === 4 || next === 5) setRole('ANALYST');
    setDemoStep(next);
    navigate(steps[next].path);
  };
  return <section className="demo-coach" aria-live="polite"><div><strong>{step.title}</strong><p>{step.text}</p></div><div className="demo-actions"><button className="button secondary" onClick={advance}>{demoStep === 6 ? 'Finish demo' : 'Skip to next'}</button><button className="text-button" onClick={() => setDemoStep(-1)}>End demo</button></div></section>;
}

function Layout({ children }) {
  const [collapsed, setCollapsed] = useState(window.innerWidth < 960);
  useEffect(() => { const resize = () => setCollapsed(window.innerWidth < 960); window.addEventListener('resize', resize); return () => window.removeEventListener('resize', resize); }, []);
  return <div className="app-container"><Sidebar collapsed={collapsed} setCollapsed={setCollapsed} /><div className="app-main"><div className="prototype-banner">FraudSense · Demonstration environment</div><TopBar /><DemoCoach /><main className="app-content">{children}</main></div></div>;
}

function GuardedPage({ module, children }) {
  const { roleInfo } = useRole();
  const location = useLocation();
  if (!roleInfo.modules.includes(module)) return <Navigate to={roleInfo.modules[0] === 'Fraud head' ? '/dashboard' : firstPath(roleInfo.modules)} replace state={{ from: location }} />;
  return <Layout>{children}</Layout>;
}
function firstPath(modules) { return ({ 'Live payments': '/dashboard', 'Cases': '/cases', 'Approval queue': '/cases', Policy: '/rag', 'Reporting checklists': '/reports', 'Audit trail': '/logs', Dashboard: '/dashboard' })[modules[0]] || '/dashboard'; }

export default function App() {
  return <Routes>
    <Route path="/" element={<Navigate to="/dashboard" replace />} />
    <Route path="/dashboard" element={<DashboardRoute />} />
    <Route path="/cases" element={<CasesRoute />} />
    <Route path="/cases/:id" element={<GuardedPage module="Case detail"><CaseDetailPage /></GuardedPage>} />
    <Route path="/graph" element={<GuardedPage module="Graph"><GraphPage /></GuardedPage>} />
    <Route path="/rag" element={<GuardedPage module="Policy"><RAGPage /></GuardedPage>} />
    <Route path="/logs" element={<GuardedPage module="Audit trail"><LogsPage /></GuardedPage>} />
    <Route path="/reports" element={<GuardedPage module="Reporting checklists"><ReportsPage /></GuardedPage>} />
    <Route path="*" element={<Navigate to="/dashboard" replace />} />
  </Routes>;
}

function DashboardRoute() {
  const { isHead } = useRole();
  return <GuardedPage module={isHead ? 'Dashboard' : 'Live payments'}><DashboardPage /></GuardedPage>;
}

function CasesRoute() {
  const { isSupervisor } = useRole();
  return <GuardedPage module={isSupervisor ? 'Approval queue' : 'Cases'}><CasesPage /></GuardedPage>;
}
