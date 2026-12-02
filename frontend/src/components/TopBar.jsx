import React from 'react';
import { useRole, ROLES } from '../context/RoleContext';

export default function TopBar() {
  const { role, setRole, roleInfo } = useRole();
  return <header className="topbar"><div className="topbar-title"><span className="topbar-product">FraudSense</span><span className="topbar-current">{roleInfo.name}<small>{roleInfo.description}</small></span></div><label className="role-switcher"><span>Role</span><select aria-label="Switch role" value={role} onChange={(event) => setRole(event.target.value)}>{Object.values(ROLES).map((item) => <option key={item.id} value={item.id}>{item.name}</option>)}</select></label></header>;
}
