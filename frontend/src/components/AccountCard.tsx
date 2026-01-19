import React from 'react'
import { Account } from '../types/account'

interface AccountCardProps {
  account: Account
  onClick?: () => void
}

export default function AccountCard({ account, onClick }: AccountCardProps) {
  const formatCurrency = (value: number) => {
    return new Intl.NumberFormat('en-US', {
      style: 'currency',
      currency: 'USD',
      minimumFractionDigits: 2,
      maximumFractionDigits: 2,
    }).format(value)
  }

  const totalPnl = account.realized_pnl + account.unrealized_pnl
  const pnlColor = totalPnl >= 0 ? '#22c55e' : '#ef4444'

  return (
    <div
      className="card"
      onClick={onClick}
      style={{ cursor: onClick ? 'pointer' : 'default' }}
    >
      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'start', marginBottom: '1rem' }}>
        <h3>{account.account_id}</h3>
        <div style={{ fontSize: '0.875rem', color: '#666' }}>
          {new Date(account.updated_at).toLocaleString()}
        </div>
      </div>

      <div className="stats-grid" style={{ gridTemplateColumns: 'repeat(2, 1fr)' }}>
        <div>
          <div style={{ fontSize: '0.875rem', color: '#666', marginBottom: '0.25rem' }}>Equity</div>
          <div style={{ fontSize: '1.5rem', fontWeight: 600 }}>{formatCurrency(account.equity)}</div>
        </div>
        <div>
          <div style={{ fontSize: '0.875rem', color: '#666', marginBottom: '0.25rem' }}>Cash</div>
          <div style={{ fontSize: '1.5rem', fontWeight: 600 }}>{formatCurrency(account.cash)}</div>
        </div>
        <div>
          <div style={{ fontSize: '0.875rem', color: '#666', marginBottom: '0.25rem' }}>Total P&L</div>
          <div style={{ fontSize: '1.25rem', fontWeight: 600, color: pnlColor }}>
            {formatCurrency(totalPnl)}
          </div>
        </div>
        <div>
          <div style={{ fontSize: '0.875rem', color: '#666', marginBottom: '0.25rem' }}>Margin Used</div>
          <div style={{ fontSize: '1.25rem', fontWeight: 600 }}>
            {formatCurrency(account.margin_used)}
          </div>
        </div>
      </div>

      <div style={{ marginTop: '1rem', paddingTop: '1rem', borderTop: '1px solid var(--border-color)' }}>
        <div style={{ display: 'flex', justifyContent: 'space-between', fontSize: '0.875rem' }}>
          <div>
            <span style={{ color: '#666' }}>Realized P&L:</span>{' '}
            <span style={{ color: account.realized_pnl >= 0 ? '#22c55e' : '#ef4444' }}>
              {formatCurrency(account.realized_pnl)}
            </span>
          </div>
          <div>
            <span style={{ color: '#666' }}>Unrealized P&L:</span>{' '}
            <span style={{ color: account.unrealized_pnl >= 0 ? '#22c55e' : '#ef4444' }}>
              {formatCurrency(account.unrealized_pnl)}
            </span>
          </div>
        </div>
      </div>
    </div>
  )
}
