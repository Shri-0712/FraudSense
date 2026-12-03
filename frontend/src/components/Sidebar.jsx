import React from 'react';
import { NavLink } from 'react-router-dom';
import { useRole } from '../context/RoleContext';

export const MODULE_PATHS = { 'Live payments': '/dashboard', Dashboard: '/dashboard', Cases: '/cases', 'Approval queue': '/cases', Graph: '/graph', 'Decision flow': '/flow', Patterns: '/patterns', Model: '/model', Policy: '/rag', 'Reporting checklists': '/reports', 'Audit trail': '/logs' };
const SYMBOLS = { 'Live payments': '◉', Dashboard: '▦', Cases: '▤', 'Approval queue': '▤', 'Case detail': '▣', Graph: '⌘', 'Decision flow': '⇶', Patterns: '◈', Model: '∿', Policy: '§', 'Reporting checklists': '☷', 'Audit trail': '≡' };

export default function Sidebar({ collapsed, setCollapsed }) {
  const { roleInfo, selectedCaseId } = useRole();
  const items = roleInfo.modules.filter((m) => m !== 'Case detail' || selectedCaseId);
  return (
    <aside className={`sidebar ${collapsed ? 'is-collapsed' : ''}`}>
      <div>
        <div className="brand"><span className="brand-mark">FS</span>{!collapsed && <strong>FraudSense</strong>}</div>
        <nav className="side-nav" aria-label="Modules">
          {items.map((name) => (
            <NavLink key={name} to={name === 'Case detail' ? `/cases/${selectedCaseId}` : MODULE_PATHS[name]} end={name !== 'Case detail'} title={collapsed ? name : undefined} className={({ isActive }) => `side-link ${isActive ? 'active' : ''}`}>
              <span className="side-symbol" aria-hidden="true">{SYMBOLS[name] || '•'}</span>{!collapsed && <span>{name === 'Case detail' ? `Case ${selectedCaseId}` : name}</span>}
            </NavLink>
          ))}
        </nav>
      </div>
      <button className="sidebar-toggle" onClick={() => setCollapsed(!collapsed)} aria-label={collapsed ? 'Expand sidebar' : 'Collapse sidebar'}>{collapsed ? '›' : '‹'}</button>
    </aside>
  );
}
