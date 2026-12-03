import React, { useEffect, useState } from 'react';
import { Navigate, Route, Routes } from 'react-router-dom';
import { useRole } from './context/RoleContext';
import { useModel } from './context/ModelContext';
import Sidebar, { MODULE_PATHS } from './components/Sidebar';
import TopBar from './components/TopBar';
import DashboardPage from './pages/DashboardPage';
import CasesPage from './pages/CasesPage';
import CaseDetailPage from './pages/CaseDetailPage';
import GraphPage from './pages/GraphPage';
import PatternsPage from './pages/PatternsPage';
import ModelPage from './pages/ModelPage';
import AccountDetailPage from './pages/AccountDetailPage';
import RAGPage from './pages/RAGPage';
import LogsPage from './pages/LogsPage';
import ReportsPage from './pages/ReportsPage';
import DecisionFlowPage from './pages/DecisionFlowPage';
import ChatWidget from './components/ChatWidget';

function Layout({ children }) {
  const [collapsed, setCollapsed] = useState(window.innerWidth < 960);
  const { status, error } = useModel();
  useEffect(() => { const resize = () => setCollapsed(window.innerWidth < 960); window.addEventListener('resize', resize); return () => window.removeEventListener('resize', resize); }, []);
  return (
    <div className="app-container">
      <Sidebar collapsed={collapsed} setCollapsed={setCollapsed} />
      <div className="app-main">
        <div className="prototype-banner">
          FraudSense · IBM AMLworld HI-Small (synthetic bank data) · {status?.model_version ? `model ${status.model_version}` : 'model not loaded'}
          {error && <span className="banner-error"> · {error}</span>}
        </div>
        <TopBar />
        <main className="app-content">{children}</main>
      </div>
    </div>
  );
}

/** Pages a role cannot use redirect to that role's first module. */
function Guard({ module, children }) {
  const { roleInfo } = useRole();
  const allowed = Array.isArray(module) ? module.some((m) => roleInfo.modules.includes(m)) : roleInfo.modules.includes(module);
  if (!allowed) return <Navigate to={MODULE_PATHS[roleInfo.modules[0]] || '/dashboard'} replace />;
  return <Layout>{children}</Layout>;
}

export default function App() {
  return (
    <>
    <Routes>
      <Route path="/" element={<Navigate to="/dashboard" replace />} />
      <Route path="/dashboard" element={<Guard module={['Live payments', 'Dashboard']}><DashboardPage /></Guard>} />
      <Route path="/cases" element={<Guard module={['Cases', 'Approval queue']}><CasesPage /></Guard>} />
      <Route path="/cases/:id" element={<Guard module="Case detail"><CaseDetailPage /></Guard>} />
      <Route path="/graph" element={<Guard module="Graph"><GraphPage /></Guard>} />
      <Route path="/flow" element={<Guard module="Decision flow"><DecisionFlowPage /></Guard>} />
      <Route path="/patterns" element={<Guard module="Patterns"><PatternsPage /></Guard>} />
      <Route path="/model" element={<Guard module="Model"><ModelPage /></Guard>} />
      <Route path="/accounts/:id" element={<Guard module="Graph"><AccountDetailPage /></Guard>} />
      <Route path="/rag" element={<Guard module="Policy"><RAGPage /></Guard>} />
      <Route path="/logs" element={<Guard module="Audit trail"><LogsPage /></Guard>} />
      <Route path="/reports" element={<Guard module="Reporting checklists"><ReportsPage /></Guard>} />
      <Route path="*" element={<Navigate to="/dashboard" replace />} />
    </Routes>
    <ChatWidget />
    </>
  );
}
