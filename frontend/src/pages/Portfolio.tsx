import React, { useEffect, useState } from 'react'
import { api } from '../services/api'
import { PieChart, Pie, Cell, BarChart, Bar, LineChart, Line, XAxis, YAxis, CartesianGrid, Tooltip, Legend, ResponsiveContainer } from 'recharts'

interface Position {
  id: string
  market_id: string
  outcome_id?: string
  quantity: number
  entry_price: number
  current_price?: number
  unrealized_pnl?: number
  realized_pnl?: number
  timestamp: string
  updated_at: string
}

interface Account {
  account_id: string
  equity: number
  cash: number
  margin_used: number
  margin_available: number
  unrealized_pnl: number
  realized_pnl: number
  updated_at: string
}

const COLORS = ['#8884d8', '#82ca9d', '#ffc658', '#ff7300', '#00ff00', '#0088FE', '#00C49F', '#FFBB28']

export default function Portfolio() {
  const [positions, setPositions] = useState<Position[]>([])
  const [accounts, setAccounts] = useState<Account[]>([])
  const [markets, setMarkets] = useState<Map<string, any>>(new Map())
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)
  const [selectedAccount, setSelectedAccount] = useState<string>('all')

  useEffect(() => {
    loadData()
    const interval = setInterval(loadData, 30000) // Refresh every 30 seconds
    return () => clearInterval(interval)
  }, [])

  async function loadData() {
    try {
      setLoading(true)
      setError(null)
      
      const [positionsData, accountsData] = await Promise.all([
        api.getPositions(),
        api.getAccounts().catch(() => []),
      ])
      
      setPositions(positionsData)
      setAccounts(accountsData)

      // Load market data for positions
      const marketIds = [...new Set(positionsData.map(p => p.market_id))]
      const marketPromises = marketIds.map(id => 
        api.getMarket(id).catch(() => null)
      )
      const marketsData = await Promise.all(marketPromises)
      
      const marketMap = new Map()
      marketsData.forEach(market => {
        if (market) marketMap.set(market.id, market)
      })
      setMarkets(marketMap)
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to load portfolio data')
    } finally {
      setLoading(false)
    }
  }

  if (loading && !positions.length) {
    return <div className="loading">Loading portfolio...</div>
  }

  if (error && !positions.length) {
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

  const formatPercent = (value: number) => {
    return `${(value * 100).toFixed(2)}%`
  }

  // Calculate totals
  const totalEquity = accounts.reduce((sum, acc) => sum + acc.equity, 0)
  const totalCash = accounts.reduce((sum, acc) => sum + acc.cash, 0)
  const totalUnrealizedPnl = accounts.reduce((sum, acc) => sum + acc.unrealized_pnl, 0) + 
    positions.reduce((sum, pos) => sum + (pos.unrealized_pnl || 0), 0)
  const totalRealizedPnl = accounts.reduce((sum, acc) => sum + acc.realized_pnl, 0) +
    positions.reduce((sum, pos) => sum + (pos.realized_pnl || 0), 0)
  const totalPnl = totalUnrealizedPnl + totalRealizedPnl
  const totalMarginUsed = accounts.reduce((sum, acc) => sum + acc.margin_used, 0)

  // Position analytics
  const positionsByMarket = positions.reduce((acc, pos) => {
    const market = markets.get(pos.market_id)
    const marketName = market?.question?.substring(0, 30) || pos.market_id
    if (!acc[marketName]) {
      acc[marketName] = { count: 0, value: 0, pnl: 0 }
    }
    acc[marketName].count++
    acc[marketName].value += pos.quantity * (pos.current_price || pos.entry_price)
    acc[marketName].pnl += (pos.unrealized_pnl || 0) + (pos.realized_pnl || 0)
    return acc
  }, {} as Record<string, { count: number; value: number; pnl: number }>)

  const positionChartData = Object.entries(positionsByMarket).map(([market, data]) => ({
    market,
    value: data.value,
    pnl: data.pnl,
    count: data.count,
  }))

  const pnlChartData = positions
    .filter(p => (p.unrealized_pnl || 0) !== 0 || (p.realized_pnl || 0) !== 0)
    .map(p => {
      const market = markets.get(p.market_id)
      return {
        market: market?.question?.substring(0, 30) || p.market_id,
        unrealized: p.unrealized_pnl || 0,
        realized: p.realized_pnl || 0,
      }
    })

  return (
    <div>
      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '1rem' }}>
        <h1>Portfolio Manager</h1>
        <button onClick={loadData} className="button" disabled={loading}>
          {loading ? 'Loading...' : 'Refresh'}
        </button>
      </div>

      {error && <div className="error" style={{ marginBottom: '1rem' }}>Error: {error}</div>}

      {/* Portfolio Summary */}
      <div className="stats-grid" style={{ marginBottom: '2rem' }}>
        <div className="stat-card">
          <h3>Total Equity</h3>
          <div className="value">{formatCurrency(totalEquity)}</div>
        </div>
        <div className="stat-card">
          <h3>Available Cash</h3>
          <div className="value">{formatCurrency(totalCash)}</div>
          <div style={{ fontSize: '0.875rem', color: '#666', marginTop: '0.5rem' }}>
            {formatPercent(totalEquity > 0 ? totalCash / totalEquity : 0)} of equity
          </div>
        </div>
        <div className="stat-card">
          <h3>Total P&L</h3>
          <div className="value" style={{ color: totalPnl >= 0 ? '#22c55e' : '#ef4444' }}>
            {formatCurrency(totalPnl)}
          </div>
          <div style={{ fontSize: '0.875rem', marginTop: '0.5rem' }}>
            <span style={{ color: '#666' }}>Unrealized:</span> {formatCurrency(totalUnrealizedPnl)}<br />
            <span style={{ color: '#666' }}>Realized:</span> {formatCurrency(totalRealizedPnl)}
          </div>
        </div>
        <div className="stat-card">
          <h3>Margin Used</h3>
          <div className="value">{formatCurrency(totalMarginUsed)}</div>
          <div style={{ fontSize: '0.875rem', color: '#666', marginTop: '0.5rem' }}>
            {accounts.reduce((sum, acc) => sum + acc.margin_available, 0) > 0 
              ? `${formatPercent(totalMarginUsed / (totalMarginUsed + accounts.reduce((sum, acc) => sum + acc.margin_available, 0)))} utilized`
              : 'N/A'}
          </div>
        </div>
        <div className="stat-card">
          <h3>Open Positions</h3>
          <div className="value">{positions.length}</div>
          <div style={{ fontSize: '0.875rem', color: '#666', marginTop: '0.5rem' }}>
            {Object.keys(positionsByMarket).length} markets
          </div>
        </div>
        <div className="stat-card">
          <h3>Return on Equity</h3>
          <div className="value" style={{ color: totalPnl >= 0 ? '#22c55e' : '#ef4444' }}>
            {formatPercent(totalEquity > 0 ? totalPnl / totalEquity : 0)}
          </div>
        </div>
      </div>

      {/* Charts */}
      {positionChartData.length > 0 && (
        <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(400px, 1fr))', gap: '1rem', marginBottom: '2rem' }}>
          <div className="card">
            <h2>Position Value by Market</h2>
            <ResponsiveContainer width="100%" height={300}>
              <PieChart>
                <Pie
                  data={positionChartData}
                  cx="50%"
                  cy="50%"
                  labelLine={false}
                  label={({ market, value }) => `${market}: ${formatCurrency(value)}`}
                  outerRadius={80}
                  fill="#8884d8"
                  dataKey="value"
                >
                  {positionChartData.map((entry, index) => (
                    <Cell key={`cell-${index}`} fill={COLORS[index % COLORS.length]} />
                  ))}
                </Pie>
                <Tooltip formatter={(value: number) => formatCurrency(value)} />
              </PieChart>
            </ResponsiveContainer>
          </div>

          <div className="card">
            <h2>P&L by Market</h2>
            <ResponsiveContainer width="100%" height={300}>
              <BarChart data={pnlChartData.slice(0, 10)}>
                <CartesianGrid strokeDasharray="3 3" />
                <XAxis dataKey="market" angle={-45} textAnchor="end" height={100} />
                <YAxis />
                <Tooltip formatter={(value: number) => formatCurrency(value)} />
                <Legend />
                <Bar dataKey="unrealized" fill="#8884d8" name="Unrealized P&L" />
                <Bar dataKey="realized" fill="#82ca9d" name="Realized P&L" />
              </BarChart>
            </ResponsiveContainer>
          </div>
        </div>
      )}

      {/* Accounts Table */}
      {accounts.length > 0 && (
        <div className="card" style={{ marginBottom: '2rem' }}>
          <h2>Accounts</h2>
          <table className="table">
            <thead>
              <tr>
                <th>Account ID</th>
                <th>Equity</th>
                <th>Cash</th>
                <th>Margin Used</th>
                <th>Margin Available</th>
                <th>Unrealized P&L</th>
                <th>Realized P&L</th>
                <th>Total P&L</th>
                <th>Last Updated</th>
              </tr>
            </thead>
            <tbody>
              {accounts.map(account => (
                <tr key={account.account_id}>
                  <td><strong>{account.account_id}</strong></td>
                  <td>{formatCurrency(account.equity)}</td>
                  <td>{formatCurrency(account.cash)}</td>
                  <td>{formatCurrency(account.margin_used)}</td>
                  <td>{formatCurrency(account.margin_available)}</td>
                  <td style={{ color: account.unrealized_pnl >= 0 ? '#22c55e' : '#ef4444' }}>
                    {formatCurrency(account.unrealized_pnl)}
                  </td>
                  <td style={{ color: account.realized_pnl >= 0 ? '#22c55e' : '#ef4444' }}>
                    {formatCurrency(account.realized_pnl)}
                  </td>
                  <td style={{ color: (account.unrealized_pnl + account.realized_pnl) >= 0 ? '#22c55e' : '#ef4444' }}>
                    {formatCurrency(account.unrealized_pnl + account.realized_pnl)}
                  </td>
                  <td>{new Date(account.updated_at).toLocaleString()}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}

      {/* Positions Table */}
      <div className="card">
        <h2>Open Positions ({positions.length})</h2>
        {positions.length > 0 ? (
          <table className="table">
            <thead>
              <tr>
                <th>Market</th>
                <th>Quantity</th>
                <th>Entry Price</th>
                <th>Current Price</th>
                <th>Value</th>
                <th>Unrealized P&L</th>
                <th>Realized P&L</th>
                <th>Total P&L</th>
                <th>Return %</th>
                <th>Opened</th>
              </tr>
            </thead>
            <tbody>
              {positions.map(position => {
                const market = markets.get(position.market_id)
                const currentPrice = position.current_price || position.entry_price
                const value = position.quantity * currentPrice
                const totalPnl = (position.unrealized_pnl || 0) + (position.realized_pnl || 0)
                const returnPct = (currentPrice - position.entry_price) / position.entry_price
                
                return (
                  <tr key={position.id}>
                    <td>
                      <div style={{ maxWidth: '300px' }}>
                        <div style={{ fontWeight: 600 }}>{market?.question || position.market_id}</div>
                        {position.outcome_id && (
                          <div style={{ fontSize: '0.875rem', color: '#666' }}>
                            Outcome: {position.outcome_id}
                          </div>
                        )}
                      </div>
                    </td>
                    <td>{position.quantity.toFixed(4)}</td>
                    <td>${position.entry_price.toFixed(4)}</td>
                    <td>${currentPrice.toFixed(4)}</td>
                    <td>{formatCurrency(value)}</td>
                    <td style={{ color: (position.unrealized_pnl || 0) >= 0 ? '#22c55e' : '#ef4444' }}>
                      {formatCurrency(position.unrealized_pnl || 0)}
                    </td>
                    <td style={{ color: (position.realized_pnl || 0) >= 0 ? '#22c55e' : '#ef4444' }}>
                      {formatCurrency(position.realized_pnl || 0)}
                    </td>
                    <td style={{ color: totalPnl >= 0 ? '#22c55e' : '#ef4444' }}>
                      <strong>{formatCurrency(totalPnl)}</strong>
                    </td>
                    <td style={{ color: returnPct >= 0 ? '#22c55e' : '#ef4444' }}>
                      {formatPercent(returnPct)}
                    </td>
                    <td>{new Date(position.timestamp).toLocaleDateString()}</td>
                  </tr>
                )
              })}
            </tbody>
          </table>
        ) : (
          <p>No open positions</p>
        )}
      </div>
    </div>
  )
}
