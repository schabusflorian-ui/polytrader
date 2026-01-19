import React, { useEffect, useState } from 'react'
import { api } from '../services/api'
import { BarChart, Bar, PieChart, Pie, Cell, XAxis, YAxis, CartesianGrid, Tooltip, Legend, ResponsiveContainer } from 'recharts'

const COLORS = ['#8884d8', '#82ca9d', '#ffc658', '#ff7300', '#ef4444']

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

export default function PositionManagement() {
  const [positions, setPositions] = useState<Position[]>([])
  const [markets, setMarkets] = useState<Record<string, any>>({})
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)
  const [sortBy, setSortBy] = useState<string>('unrealized_pnl')
  const [sortOrder, setSortOrder] = useState<'asc' | 'desc'>('desc')

  useEffect(() => {
    loadData()
    const interval = setInterval(loadData, 10000) // Refresh every 10 seconds for live P&L
    return () => clearInterval(interval)
  }, [])

  async function loadData() {
    try {
      setLoading(true)
      setError(null)
      
      const positionsData = await api.getPositions()
      setPositions(positionsData)
      
      // Load market details for each position
      const marketIds = [...new Set(positionsData.map((p: Position) => p.market_id))]
      const marketData: Record<string, any> = {}
      
      await Promise.all(
        marketIds.map(async (id) => {
          try {
            const market = await api.getMarket(id)
            marketData[id] = market
          } catch {
            // Silently fail for individual markets
          }
        })
      )
      
      setMarkets(marketData)
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to load positions')
    } finally {
      setLoading(false)
    }
  }

  const formatCurrency = (value: number) => {
    return new Intl.NumberFormat('en-US', {
      style: 'currency',
      currency: 'USD',
      minimumFractionDigits: 2,
      maximumFractionDigits: 2,
    }).format(value)
  }

  // Calculate totals
  const totalUnrealizedPnl = positions.reduce((sum, p) => sum + (p.unrealized_pnl || 0), 0)
  const totalRealizedPnl = positions.reduce((sum, p) => sum + (p.realized_pnl || 0), 0)
  const totalPnl = totalUnrealizedPnl + totalRealizedPnl
  const totalValue = positions.reduce((sum, p) => sum + (p.quantity * (p.current_price || p.entry_price)), 0)

  // Sort positions
  const sortedPositions = [...positions].sort((a, b) => {
    const aVal = (a as any)[sortBy] || 0
    const bVal = (b as any)[sortBy] || 0
    return sortOrder === 'asc' ? aVal - bVal : bVal - aVal
  })

  // Prepare chart data
  const pnlByMarket = positions.map(p => ({
    name: markets[p.market_id]?.question?.substring(0, 30) || p.market_id.substring(0, 10),
    pnl: (p.unrealized_pnl || 0) + (p.realized_pnl || 0),
  }))

  const positionSizes = positions.map(p => ({
    name: markets[p.market_id]?.question?.substring(0, 30) || p.market_id.substring(0, 10),
    value: p.quantity * (p.current_price || p.entry_price),
  }))

  return (
    <div>
      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '1rem' }}>
        <h1>Position Management</h1>
        <button onClick={loadData} className="button" disabled={loading}>
          {loading ? 'Loading...' : 'Refresh'}
        </button>
      </div>

      {error && <div className="error" style={{ marginBottom: '1rem' }}>Error: {error}</div>}

      {/* Summary Cards */}
      <div className="stats-grid" style={{ marginBottom: '2rem' }}>
        <div className="stat-card">
          <h3>Total Positions</h3>
          <div className="value">{positions.length}</div>
        </div>
        <div className="stat-card">
          <h3>Total Value</h3>
          <div className="value">{formatCurrency(totalValue)}</div>
        </div>
        <div className="stat-card">
          <h3>Unrealized P&L</h3>
          <div className="value" style={{ color: totalUnrealizedPnl >= 0 ? '#22c55e' : '#ef4444' }}>
            {formatCurrency(totalUnrealizedPnl)}
          </div>
        </div>
        <div className="stat-card">
          <h3>Realized P&L</h3>
          <div className="value" style={{ color: totalRealizedPnl >= 0 ? '#22c55e' : '#ef4444' }}>
            {formatCurrency(totalRealizedPnl)}
          </div>
        </div>
        <div className="stat-card">
          <h3>Total P&L</h3>
          <div className="value" style={{ color: totalPnl >= 0 ? '#22c55e' : '#ef4444' }}>
            {formatCurrency(totalPnl)}
          </div>
        </div>
      </div>

      {/* Charts */}
      {positions.length > 0 && (
        <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(400px, 1fr))', gap: '1rem', marginBottom: '2rem' }}>
          <div className="card">
            <h2>P&L by Position</h2>
            <ResponsiveContainer width="100%" height={300}>
              <BarChart data={pnlByMarket}>
                <CartesianGrid strokeDasharray="3 3" />
                <XAxis dataKey="name" angle={-45} textAnchor="end" height={100} />
                <YAxis />
                <Tooltip formatter={(value: number) => formatCurrency(value)} />
                <Bar dataKey="pnl">
                  {pnlByMarket.map((entry, index) => (
                    <Cell key={`cell-${index}`} fill={entry.pnl >= 0 ? '#82ca9d' : '#ef4444'} />
                  ))}
                </Bar>
              </BarChart>
            </ResponsiveContainer>
          </div>

          <div className="card">
            <h2>Position Allocation</h2>
            <ResponsiveContainer width="100%" height={300}>
              <PieChart>
                <Pie
                  data={positionSizes}
                  cx="50%"
                  cy="50%"
                  labelLine={false}
                  label={({ name, percent }) => `${name}: ${(percent * 100).toFixed(0)}%`}
                  outerRadius={80}
                  fill="#8884d8"
                  dataKey="value"
                >
                  {positionSizes.map((entry, index) => (
                    <Cell key={`cell-${index}`} fill={COLORS[index % COLORS.length]} />
                  ))}
                </Pie>
                <Tooltip formatter={(value: number) => formatCurrency(value)} />
              </PieChart>
            </ResponsiveContainer>
          </div>
        </div>
      )}

      {/* Positions Table */}
      <div className="card">
        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '1rem' }}>
          <h2>Active Positions</h2>
          <div style={{ display: 'flex', gap: '1rem', alignItems: 'center' }}>
            <select
              value={sortBy}
              onChange={(e) => setSortBy(e.target.value)}
              style={{ padding: '0.5rem', border: '1px solid #ddd', borderRadius: '4px' }}
            >
              <option value="unrealized_pnl">Unrealized P&L</option>
              <option value="realized_pnl">Realized P&L</option>
              <option value="quantity">Quantity</option>
              <option value="entry_price">Entry Price</option>
            </select>
            <select
              value={sortOrder}
              onChange={(e) => setSortOrder(e.target.value as 'asc' | 'desc')}
              style={{ padding: '0.5rem', border: '1px solid #ddd', borderRadius: '4px' }}
            >
              <option value="desc">Descending</option>
              <option value="asc">Ascending</option>
            </select>
          </div>
        </div>

        {sortedPositions.length > 0 ? (
          <table className="table">
            <thead>
              <tr>
                <th>Market</th>
                <th>Quantity</th>
                <th>Entry Price</th>
                <th>Current Price</th>
                <th>Unrealized P&L</th>
                <th>Realized P&L</th>
                <th>Total P&L</th>
                <th>% Change</th>
              </tr>
            </thead>
            <tbody>
              {sortedPositions.map((position) => {
                const pnlPercent = ((position.current_price || position.entry_price) - position.entry_price) / position.entry_price * 100
                const totalPnl = (position.unrealized_pnl || 0) + (position.realized_pnl || 0)
                
                return (
                  <tr key={position.id}>
                    <td style={{ maxWidth: '300px', overflow: 'hidden', textOverflow: 'ellipsis' }}>
                      {markets[position.market_id]?.question || position.market_id}
                    </td>
                    <td>{position.quantity.toFixed(2)}</td>
                    <td>{formatCurrency(position.entry_price)}</td>
                    <td>{position.current_price ? formatCurrency(position.current_price) : '-'}</td>
                    <td style={{ color: (position.unrealized_pnl || 0) >= 0 ? '#22c55e' : '#ef4444' }}>
                      {formatCurrency(position.unrealized_pnl || 0)}
                    </td>
                    <td style={{ color: (position.realized_pnl || 0) >= 0 ? '#22c55e' : '#ef4444' }}>
                      {formatCurrency(position.realized_pnl || 0)}
                    </td>
                    <td style={{ color: totalPnl >= 0 ? '#22c55e' : '#ef4444', fontWeight: 600 }}>
                      {formatCurrency(totalPnl)}
                    </td>
                    <td style={{ color: pnlPercent >= 0 ? '#22c55e' : '#ef4444' }}>
                      {pnlPercent.toFixed(2)}%
                    </td>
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
