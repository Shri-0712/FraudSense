import React, { createContext, useContext, useState } from 'react';

export const ROLES = {
  ANALYST: { id: 'ANALYST', name: 'Fraud analyst', description: 'You review held payments, read the model’s reasoning and graph, and cite the rule you relied on.', modules: ['Live payments', 'Cases', 'Case detail', 'Graph', 'Decision flow', 'Patterns', 'Policy', 'Audit trail'] },
  SUPERVISOR: { id: 'SUPERVISOR', name: 'Supervisor', description: 'You review an analyst’s proposed release when the high-value approval gate applies.', modules: ['Approval queue', 'Case detail', 'Graph', 'Decision flow', 'Audit trail'] },
  COMPLIANCE: { id: 'COMPLIANCE', name: 'Compliance officer', description: 'You review reportable incidents and prepare the required reporting records.', modules: ['Reporting checklists', 'Policy', 'Decision flow', 'Patterns', 'Audit trail'] },
  HEAD: { id: 'HEAD', name: 'Fraud head', description: 'You oversee model performance, hold outcomes and emerging laundering patterns.', modules: ['Dashboard', 'Model', 'Decision flow', 'Patterns', 'Graph', 'Audit trail'] },
};

const RoleContext = createContext(null);
export function RoleProvider({ children }) {
  const [role, setRole] = useState(() => { const saved = localStorage.getItem('fraudsense_role'); return ROLES[saved] ? saved : 'ANALYST'; });
  const [selectedCaseId, setSelectedCaseId] = useState(null);
  const updateRole = (value) => { if (ROLES[value]) { localStorage.setItem('fraudsense_role', value); setRole(value); } };
  const roleInfo = ROLES[role] || ROLES.ANALYST;
  return (
    <RoleContext.Provider value={{ role, roleInfo, setRole: updateRole, selectedCaseId, setSelectedCaseId, isAnalyst: role === 'ANALYST', isSupervisor: role === 'SUPERVISOR', isCompliance: role === 'COMPLIANCE', isHead: role === 'HEAD' }}>
      {children}
    </RoleContext.Provider>
  );
}
export function useRole() { const context = useContext(RoleContext); if (!context) throw new Error('useRole must be within RoleProvider'); return context; }
