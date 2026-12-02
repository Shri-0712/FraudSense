import React from 'react';
import { NavLink } from 'react-router-dom';
import { useRole } from '../context/RoleContext';
import { demoData } from '../data/demoData';

const paths = { 'Live payments': '/dashboard', 'Cases': '/cases', 'Approval queue': '/cases', 'Case detail': `/cases/${demoData.caseId}`, 'Graph': '/graph', 'Policy': '/rag', 'Reporting checklists': '/reports', 'Audit trail': '/logs', 'Dashboard': '/dashboard' };
export default function Sidebar({ collapsed, setCollapsed }) {
  const { roleInfo, isSupervisor, selectedCaseId } = useRole();
  const defaultCase = isSupervisor
    ? demoData.cases.find((item) => item.supervisorReviewPending) || demoData.cases[0]
    : demoData.cases.find((item) => item.id === selectedCaseId && item.state === 'Open') || demoData.cases[0];
  const selectedSupervisorCase = demoData.cases.find((item) => item.id === selectedCaseId && item.supervisorReviewPending);
  const caseDetailPath = `/cases/${(selectedSupervisorCase || defaultCase).id}`;
  return <aside className={`sidebar ${collapsed ? 'is-collapsed' : ''}`}>
    <div>
      <div className="brand"><span className="brand-mark">FS</span>{!collapsed && <strong>FraudSense</strong>}</div>
      <nav className="side-nav" aria-label="Modules">{roleInfo.modules.map((name) => <NavLink key={name} to={name === 'Case detail' ? caseDetailPath : paths[name]} title={collapsed ? name : undefined} className={({ isActive }) => `side-link ${isActive ? 'active' : ''}`}><span className="side-symbol" aria-hidden="true">{name === 'Live payments' ? '◉' : name === 'Cases' || name === 'Approval queue' ? '▤' : name === 'Case detail' ? '▣' : name === 'Graph' ? '⌘' : name === 'Policy' ? '§' : name === 'Reporting checklists' ? '☷' : name === 'Dashboard' ? '▦' : '≡'}</span>{!collapsed && <span>{name}</span>}</NavLink>)}</nav>
    </div>
    <button className="sidebar-toggle" onClick={() => setCollapsed(!collapsed)} aria-label={collapsed ? 'Expand sidebar' : 'Collapse sidebar'}>{collapsed ? '›' : '‹'}</button>
  </aside>;
}
