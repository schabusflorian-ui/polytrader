import React, { useEffect, useState } from 'react'
import { api } from '../services/api'
import { Account, CreateAccountRequest } from '../types/account'
import AccountCard from '../components/AccountCard'
import MarginIndicator from '../components/MarginIndicator'
import DataTable from '../components/DataTable'
import { LineChart, Line, XAxis, YAxis, CartesianGrid, Tooltip, Legend, ResponsiveContainer } from 'recharts'

export default function AccountManagement() {
  const [accounts, setAccounts] = useState<Account[]>([])
  const [selectedAccount, setSelectedAccount] = useState<Account | null>(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)
  const [showCreateForm, setShowCreateForm] = useState(false)
  const [newAccountId, setNewAccountId] = useState('')
  const [newAccountCash, setNewAccountCash] = useState('10000')

  useEffect(() => {
    loadAccounts()
    // Poll for updates every 10 seconds
    const interval = setInterval(loadAccounts, 10000)
    return () => clearInterval(interval)
  }, [])

  useEffect(() => {
    if (selectedAccount) {
      // Poll for selected account updates
      const interval = setInterval(() => {
        loadAccount(selectedAccount.account_id)
      }, 5000)
      return () => clearInterval(interval)
    }
  }, [selectedAccount])

  async function loadAccounts() {
    try {
      const data = await api.getAccounts()
      setAccounts(data)
      if (selectedAccount) {
        const updated = data.find((a) => a.account_id === selectedAccount.account_id)
        if (updated) setSelectedAccount(updated)
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to load accounts')
    } finally {
      setLoading(false)
    }
  }

  async function loadAccount(accountId: string) {
    try {
      const account = await api.getAccount(accountId)
      setSelectedAccount(account)
      // Update in accounts list
      setAccounts((prev) => prev.map((a) => (a.account_id === accountId ? account : a)))
    } catch (err) {
      // Silently fail for polling
    }
  }

  async function handleCreateAccount() {
    if (!newAccountId || !newAccountCash) {
      alert('Please enter account ID and initial cash')
      return
    }

    try {
      const request: CreateAccountRequest = {
        account_id: newAccountId,
        initial_cash: parseFloat(newAccountCash),
      }
      const account = await api.createAccount(request)
      setAccounts([...accounts, account])
      setShowCreateForm(false)
      setNewAccountId('')
      setNewAccountCash('10000')
    } catch (err) {
      alert(`Failed to create account: ${err instanceof Error ? err.message : 'Unknown error'}`)
    }
  }

  if (loading && accounts.length === 0) {
    return <div className="loading">Loading accounts...</div>
  }

  if (error && accounts.length === 0) {
    return <div className="error">Error: {error}</div>
  }

  const formatCurrency = (value: number) => {
    return new Intl.NumberFormat('en-US', {
      style: 'currency',
      currency: 'USD',
      minimumFractionDigits: 2,
      maximumFractionDigits: 2,
    }).format(value)
  }

  // Prepare chart data (simplified - would need historical data)
  const chartData = selectedAccount
    ? [
        {
          time: new Date(selectedAccount.updated_at).toLocaleTimeString(),
          equity: selectedAccount.equity,
          cash: selectedAccount.cash,
        },
      ]
    : []

  const columns = [
    { key: 'account_id', label: 'Account ID' },
    { key: 'equity', label: 'Equity', render: (item: Account) => formatCurrency(item.equity) },
    { key: 'cash', label: 'Cash', render: (item: Account) => formatCurrency(item.cash) },
    {
      key: 'total_pnl',
      label: 'Total P&L',
      render: (item: Account) => {
        const total = item.realized_pnl + item.unrealized_pnl
        return (
          <span style={{ color: total >= 0 ? '#22c55e' : '#ef4444' }}>{formatCurrency(total)}</span>
        )
      },
    },
    {
      key: 'updated_at',
      label: 'Updated',
      render: (item: Account) => new Date(item.updated_at).toLocaleString(),
    },
    {
      key: 'actions',
      label: 'Actions',
      render: (item: Account) => (
        <button className="button" onClick={() => setSelectedAccount(item)}>
          View Details
        </button>
      ),
    },
  ]

  return (
    <div>
      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '1rem' }}>
        <h1>Account Management</h1>
        <button className="button button-primary" onClick={() => setShowCreateForm(!showCreateForm)}>
          {showCreateForm ? 'Cancel' : 'Create Account'}
        </button>
      </div>

      {showCreateForm && (
        <div className="card" style={{ marginBottom: '1rem' }}>
          <h2>Create New Account</h2>
          <div className="form-group">
            <label>Account ID</label>
            <input
              type="text"
              value={newAccountId}
              onChange={(e) => setNewAccountId(e.target.value)}
              placeholder="e.g., main_account"
            />
          </div>
          <div className="form-group">
            <label>Initial Cash</label>
            <input
              type="number"
              value={newAccountCash}
              onChange={(e) => setNewAccountCash(e.target.value)}
              placeholder="10000"
            />
          </div>
          <button className="button button-primary" onClick={handleCreateAccount}>
            Create Account
          </button>
        </div>
      )}

      {selectedAccount ? (
        <div>
          <button className="button" onClick={() => setSelectedAccount(null)} style={{ marginBottom: '1rem' }}>
            ← Back to List
          </button>

          <div className="card">
            <h2>Account Details: {selectedAccount.account_id}</h2>
            <AccountCard account={selectedAccount} />

            <div style={{ marginTop: '2rem' }}>
              <h3>Margin Utilization</h3>
              <MarginIndicator
                marginUsed={selectedAccount.margin_used}
                marginAvailable={selectedAccount.margin_available}
              />
            </div>

            <div style={{ marginTop: '2rem' }}>
              <h3>Account Balance Over Time</h3>
              <ResponsiveContainer width="100%" height={300}>
                <LineChart data={chartData}>
                  <CartesianGrid strokeDasharray="3 3" />
                  <XAxis dataKey="time" />
                  <YAxis />
                  <Tooltip formatter={(value: number) => formatCurrency(value)} />
                  <Legend />
                  <Line type="monotone" dataKey="equity" stroke="#3b82f6" name="Equity" />
                  <Line type="monotone" dataKey="cash" stroke="#22c55e" name="Cash" />
                </LineChart>
              </ResponsiveContainer>
            </div>
          </div>
        </div>
      ) : (
        <div>
          <div className="card">
            <h2>All Accounts</h2>
            <DataTable data={accounts} columns={columns} loading={loading} />
          </div>
        </div>
      )}
    </div>
  )
}
