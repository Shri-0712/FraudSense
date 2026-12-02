import React, { useState } from 'react';
import { useNavigate } from 'react-router-dom';
import StateBadge from './StateBadge';
import { formatINR, formatDate } from '../api';

export default function CaseTable({
  cases = [],
  filterState = '',
  setFilterState,
  minAmount = '',
  setMinAmount,
  search = '',
  setSearch,
  showFilters = true,
}) {
  const navigate = useNavigate();
  const [sortField, setSortField] = useState('created_at');
  const [sortAsc, setSortAsc] = useState(false);

  // Sorting logic
  const handleSort = (field) => {
    if (sortField === field) {
      setSortAsc(!sortAsc);
    } else {
      setSortField(field);
      setSortAsc(false);
    }
  };

  const filteredCases = cases.filter((c) => {
    if (filterState && filterState !== 'All' && c.state !== filterState) return false;
    if (minAmount && Number(c.amount) < Number(minAmount)) return false;
    if (search) {
      const q = search.toLowerCase();
      const matchId = (c.case_id || '').toLowerCase().includes(q);
      const matchPayer = (c.payer_id || '').toLowerCase().includes(q);
      const matchPayee = (c.payee_id || '').toLowerCase().includes(q);
      const matchAnalyst = (c.assigned_analyst || '').toLowerCase().includes(q);
      if (!matchId && !matchPayer && !matchPayee && !matchAnalyst) return false;
    }
    return true;
  });

  const sortedCases = [...filteredCases].sort((a, b) => {
    let aVal = a[sortField];
    let bVal = b[sortField];

    if (sortField === 'amount') {
      aVal = Number(aVal || 0);
      bVal = Number(bVal || 0);
    } else if (sortField === 'created_at') {
      aVal = new Date(aVal || 0).getTime();
      bVal = new Date(bVal || 0).getTime();
    } else {
      aVal = String(aVal || '').toLowerCase();
      bVal = String(bVal || '').toLowerCase();
    }

    if (aVal < bVal) return sortAsc ? -1 : 1;
    if (aVal > bVal) return sortAsc ? 1 : -1;
    return 0;
  });

  const stateOptions = [
    'All',
    'OPENED',
    'ENRICHED',
    'ASSIGNED',
    'PENDING_SUPERVISOR',
    'DECIDED_FRAUD',
    'DECIDED_LEGITIMATE',
    'CLOSED',
  ];

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: '16px' }}>
      {/* Optional Filter Bar */}
      {showFilters && (
        <div
          className="card"
          style={{
            padding: '14px 18px',
            display: 'flex',
            alignItems: 'center',
            justifyContent: 'space-between',
            gap: '16px',
            flexWrap: 'wrap',
          }}
        >
          <div style={{ display: 'flex', alignItems: 'center', gap: '12px', flex: 1, minWidth: '240px' }}>
            <span style={{ fontSize: '13px', color: 'var(--text-secondary)' }}>🔍</span>
            <input
              type="text"
              placeholder="Search by Case ID, Payer, or Analyst..."
              value={search}
              onChange={(e) => setSearch && setSearch(e.target.value)}
              className="input"
              style={{ flex: 1 }}
            />
          </div>

          <div style={{ display: 'flex', alignItems: 'center', gap: '12px', flexWrap: 'wrap' }}>
            {/* State filter */}
            <div style={{ display: 'flex', alignItems: 'center', gap: '8px' }}>
              <span style={{ fontSize: '12px', color: 'var(--text-secondary)' }}>State:</span>
              <select
                value={filterState}
                onChange={(e) => setFilterState && setFilterState(e.target.value)}
                className="select"
                style={{ width: '170px' }}
              >
                {stateOptions.map((opt) => (
                  <option key={opt} value={opt === 'All' ? '' : opt}>
                    {opt === 'All' ? 'All States' : opt.replace(/_/g, ' ')}
                  </option>
                ))}
              </select>
            </div>

            {/* Min Amount filter */}
            <div style={{ display: 'flex', alignItems: 'center', gap: '8px' }}>
              <span style={{ fontSize: '12px', color: 'var(--text-secondary)' }}>Min ₹:</span>
              <input
                type="number"
                placeholder="0"
                value={minAmount}
                onChange={(e) => setMinAmount && setMinAmount(e.target.value)}
                className="input"
                style={{ width: '120px' }}
                min="0"
                step="50000"
              />
            </div>
          </div>
        </div>
      )}

      {/* Table */}
      <div className="table-container">
        <table className="table">
          <thead>
            <tr>
              <th onClick={() => handleSort('case_id')} style={{ cursor: 'pointer' }}>
                Case ID {sortField === 'case_id' ? (sortAsc ? '▲' : '▼') : ''}
              </th>
              <th onClick={() => handleSort('state')} style={{ cursor: 'pointer' }}>
                State {sortField === 'state' ? (sortAsc ? '▲' : '▼') : ''}
              </th>
              <th onClick={() => handleSort('amount')} style={{ cursor: 'pointer', textAlign: 'right' }}>
                Amount (₹) {sortField === 'amount' ? (sortAsc ? '▲' : '▼') : ''}
              </th>
              <th>Payer</th>
              <th>Channel</th>
              <th>Analyst</th>
              <th style={{ textAlign: 'center' }}>Supervisor Gate</th>
              <th onClick={() => handleSort('created_at')} style={{ cursor: 'pointer', textAlign: 'right' }}>
                Created {sortField === 'created_at' ? (sortAsc ? '▲' : '▼') : ''}
              </th>
            </tr>
          </thead>
          <tbody>
            {sortedCases.length === 0 ? (
              <tr>
                <td colSpan="8" style={{ textAlign: 'center', padding: '36px', color: 'var(--text-muted)' }}>
                  No cases matching current filter criteria.
                </td>
              </tr>
            ) : (
              sortedCases.map((c) => (
                <tr
                  key={c.case_id}
                  onClick={() => navigate(`/cases/${c.case_id}`)}
                  style={{ cursor: 'pointer' }}
                >
                  <td className="mono-font" style={{ fontWeight: '600', color: 'var(--primary)' }}>
                    {c.case_id}
                  </td>
                  <td>
                    <StateBadge state={c.state} />
                  </td>
                  <td className="mono-font" style={{ textAlign: 'right', fontWeight: '700' }}>
                    {formatINR(c.amount)}
                  </td>
                  <td className="mono-font" style={{ fontSize: '12px', color: 'var(--text-secondary)' }}>
                    {c.payer_id || '—'}
                  </td>
                  <td>
                    <span className="chip" style={{ fontSize: '10px' }}>
                      {c.channel || 'UPI'}
                    </span>
                  </td>
                  <td style={{ fontSize: '12px' }}>
                    {c.assigned_analyst ? (
                      <span style={{ color: 'var(--text-primary)' }}>👤 {c.assigned_analyst}</span>
                    ) : (
                      <span style={{ color: 'var(--text-muted)' }}>Unassigned</span>
                    )}
                  </td>
                  <td style={{ textAlign: 'center' }}>
                    {c.requires_supervisor ? (
                      <span
                        className="badge badge-medium"
                        title="Maker-Checker: Requires Supervisor Concurrence"
                        style={{ fontSize: '10px' }}
                      >
                        ⚠️ Required
                      </span>
                    ) : (
                      <span style={{ color: 'var(--text-muted)', fontSize: '11px' }}>Auto / Direct</span>
                    )}
                  </td>
                  <td style={{ textAlign: 'right', fontSize: '11px', color: 'var(--text-secondary)' }}>
                    {formatDate(c.created_at)}
                  </td>
                </tr>
              ))
            )}
          </tbody>
        </table>
      </div>
    </div>
  );
}
