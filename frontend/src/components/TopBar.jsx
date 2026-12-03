import React from 'react';
import { useRole, ROLES } from '../context/RoleContext';

export default function TopBar() {
  const { role, setRole, roleInfo } = useRole();
  return <header className="topbar"><div className="topbar-title"><span className="topbar-product">FraudSense</span><span className="topbar-current">{roleInfo.name}<small>{roleInfo.description}</small></span></div><div className="topbar-actions"><button type="button" className="assistant-button" onClick={() => window.dispatchEvent(new Event('fraudsense:toggle-assistant'))} title="Open the assistant (Ctrl/⌘ + K)">
    <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true"><path d="M21 12a8 8 0 0 1-11.6 7.1L4 20l1-4.4A8 8 0 1 1 21 12z" /></svg>
    Assistant <kbd>⌘K</kbd></button><label className="role-switcher"><span>Role</span><select aria-label="Switch role" value={role} onChange={(event) => setRole(event.target.value)}>{Object.values(ROLES).map((item) => <option key={item.id} value={item.id}>{item.name}</option>)}</select></label></div></header>;
}
