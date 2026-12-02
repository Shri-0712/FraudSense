import React, { useState, useEffect } from 'react';
import { useNavigate } from 'react-router-dom';
import RiskBadge from '../components/RiskBadge';
import LoadingSpinner from '../components/LoadingSpinner';
import { getAccounts, formatINR } from '../api';

export default function AccountsPage() {
  const navigate = useNavigate();
  const [accounts, setAccounts] = useState([]);
  const [total, setTotal] = useState(0);
  const [loading, setLoading] = useState(true);
  const [search, setSearch] = useState('');
  const [page, setPage] = useState(1);
  const limit = 15;

  const fetchAccounts = async () => {
    setLoading(true);
    try {
      const data = await getAccounts({ search, page, limit });
      setAccounts(data.accounts || []);
      setTotal(data.total || (data.accounts ? data.accounts.length : 0));
    } catch (err) {
      console.warn('Error fetching accounts:', err);
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    fetchAccounts();
  }, [search, page]);

  const totalPages = Math.ceil(total / limit) || 1;

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: '20px' }}>
      {/* Header */}
      <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', flexWrap: 'wrap', gap: '16px' }}>
        <div>
          <h1 style={{ fontSize: '24px', fontWeight: '800' }}>
            <span className="gradient-text">Accounts Intelligence Database</span>
          </h1>
          <p style={{ fontSize: '13px', color: 'var(--text-secondary)', marginTop: '4px' }}>
            Comprehensive transactional profile, risk scoring, device collusion metrics, and ring affiliation
          </p>
        </div>

        <button onClick={fetchAccounts} className="btn btn-secondary btn-sm">
          ↻ Refresh Database
        </button>
      </div>

      {/* Filter & Search Card */}
      <div
        className="card"
        style={{
          padding: '14px 18px',
          display: 'flex',
          alignItems: 'center',
          justifyContent: 'space-between',
          gap: '16px',
        }}
      >
        <div style={{ display: 'flex', alignItems: 'center', gap: '12px', flex: 1, maxWidth: '480px' }}>
          <span style={{ fontSize: '14px', color: 'var(--text-secondary)' }}>🔍</span>
          <input
            type="text"
            placeholder="Search account identifier (e.g. ACC_IND_9021, ACC_MULE_4401)..."
            value={search}
            onChange={(e) => {
              setSearch(e.target.value);
              setPage(1);
            }}
            className="input"
          />
        </div>

        <div style={{ fontSize: '12px', color: 'var(--text-secondary)' }}>
          Showing <span className="mono-font" style={{ color: 'var(--primary)', fontWeight: '700' }}>{accounts.length}</span> of{' '}
          <span className="mono-font">{total}</span> indexed accounts
        </div>
      </div>

      {/* Accounts Table */}
      {loading && accounts.length === 0 ? (
        <LoadingSpinner text="Searching account profiles..." size={32} />
      ) : (
        <div className="table-container">
          <table className="table">
            <thead>
              <tr>
                <th>Account Identifier</th>
                <th style={{ textAlign: 'center' }}>Risk Level</th>
                <th style={{ textAlign: 'right' }}>Total Txns</th>
                <th style={{ textAlign: 'right' }}>Total Volume (₹)</th>
                <th style={{ textAlign: 'right' }}>Avg Txn Size (₹)</th>
                <th style={{ textAlign: 'center' }}>Device Count</th>
                <th style={{ textAlign: 'right' }}>Ring Score</th>
                <th style={{ textAlign: 'center' }}>Action</th>
              </tr>
            </thead>
            <tbody>
              {accounts.length === 0 ? (
                <tr>
                  <td colSpan="8" style={{ textAlign: 'center', padding: '36px', color: 'var(--text-muted)' }}>
                    No accounts found matching search criteria.
                  </td>
                </tr>
              ) : (
                accounts.map((acc) => (
                  <tr
                    key={acc.account_id}
                    onClick={() => navigate(`/accounts/${acc.account_id}`)}
                    style={{ cursor: 'pointer' }}
                  >
                    <td className="mono-font" style={{ fontWeight: '700', color: 'var(--primary)' }}>
                      {acc.account_id}
                    </td>
                    <td style={{ textAlign: 'center' }}>
                      <RiskBadge level={acc.risk_level} score={acc.risk_score} />
                    </td>
                    <td className="mono-font" style={{ textAlign: 'right' }}>
                      {acc.tx_count}
                    </td>
                    <td className="mono-font" style={{ textAlign: 'right', fontWeight: '700' }}>
                      {formatINR(acc.total_amount)}
                    </td>
                    <td className="mono-font" style={{ textAlign: 'right', color: 'var(--text-secondary)' }}>
                      {formatINR(acc.avg_amount)}
                    </td>
                    <td style={{ textAlign: 'center' }}>
                      <span
                        className="chip"
                        style={{
                          fontSize: '11px',
                          color: acc.device_count > 4 ? '#ffa502' : 'var(--text-primary)',
                        }}
                      >
                        📱 {acc.device_count}
                      </span>
                    </td>
                    <td className="mono-font" style={{ textAlign: 'right', fontWeight: '700', color: acc.ring_score > 0.5 ? '#ff4757' : 'var(--text-muted)' }}>
                      {acc.ring_score ? `${(acc.ring_score * 100).toFixed(0)}%` : '0%'}
                    </td>
                    <td style={{ textAlign: 'center' }}>
                      <span style={{ color: 'var(--primary)', fontSize: '12px', fontWeight: '600' }}>
                        Inspect ➔
                      </span>
                    </td>
                  </tr>
                ))
              )}
            </tbody>
          </table>
        </div>
      )}

      {/* Pagination Controls */}
      <div
        className="card"
        style={{
          padding: '12px 20px',
          display: 'flex',
          alignItems: 'center',
          justifyContent: 'space-between',
          fontSize: '12px',
        }}
      >
        <span style={{ color: 'var(--text-muted)' }}>
          Page <span className="mono-font" style={{ color: 'var(--text-primary)', fontWeight: '700' }}>{page}</span> of{' '}
          <span className="mono-font">{totalPages}</span>
        </span>

        <div style={{ display: 'flex', alignItems: 'center', gap: '8px' }}>
          <button
            onClick={() => setPage((p) => Math.max(1, p - 1))}
            disabled={page === 1}
            className="btn btn-secondary btn-sm"
            style={{ opacity: page === 1 ? 0.4 : 1, cursor: page === 1 ? 'not-allowed' : 'pointer' }}
          >
            ◀ Previous
          </button>
          <button
            onClick={() => setPage((p) => Math.min(totalPages, p + 1))}
            disabled={page >= totalPages}
            className="btn btn-secondary btn-sm"
            style={{ opacity: page >= totalPages ? 0.4 : 1, cursor: page >= totalPages ? 'not-allowed' : 'pointer' }}
          >
            Next ▶
          </button>
        </div>
      </div>
    </div>
  );
}
