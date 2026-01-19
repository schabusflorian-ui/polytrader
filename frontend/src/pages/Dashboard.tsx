import React, { useEffect, useState, useRef } from 'react'
import { Link } from 'react-router-dom'
import { api } from '../services/api'
import { Strategy } from '../types/strategy'
import { Market } from '../types/market'
import { Signal } from '../types/market'
import { Account } from '../types/account'
import { LineChart, Line, AreaChart, Area, XAxis, YAxis, CartesianGrid, Tooltip, Legend, ResponsiveContainer } from 'recharts'

export default function Dashboard() {
  const [strategies, setStrategies] = useState<Strategy[]>([])
  const [markets, setMarkets] = useState<Market[]>([])
  const [signals, setSignals] = useState<Signal[]>([])
  const [accounts, setAccounts] = useState<Account[]>([])
  const [trades, setTrades] = useState<any[]>([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)
  const [autoRefresh, setAutoRefresh] = useState(true)
  const [refreshInterval, setRefreshInterval] = useState(30) // seconds
  const intervalRef = useRef<NodeJS.Timeout | null>(null)

  async function loadData() {
    try {
      setLoading(true)
      const [strategiesData, marketsData, signalsData, accountsData, tradesData] = await Promise.all([
        api.getStrategies(),
        api.getMarkets({ limit: 10 }),
        api.getSignals({ limit: 10 }),
        api.getAccounts().catch(() => []),
        api.getTrades({ limit: 100 }).catch(() => []), // Get trades for equity curve
      ])
      setStrategies(strategiesData)
      setMarkets(marketsData)
      setSignals(signalsData)
      setAccounts(accountsData)
      setTrades(tradesData || [])
      setError(null)
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to load data')
    } finally {
      setLoading(false)
    }
  }

  useEffect(() => {
    loadData()
    
    // Setup auto-refresh if enabled
    if (autoRefresh) {
      intervalRef.current = setInterval(() => {
        loadData()
      }, refreshInterval * 1000)
    }

    return () => {
      if (intervalRef.current) {
        clearInterval(intervalRef.current)
      }
    }
  }, [autoRefresh, refreshInterval])

  if (loading) {
    return <div className="loading">Loading dashboard...</div>
  }

  if (error) {
    return <div className="error">Error: {error}</div>
  }

  const openMarkets = markets.filter((m) => m.status === 'open').length
  const recentSignals = signals.length
  const totalEquity = accounts.reduce((sum, acc) => sum + acc.equity, 0)
  const totalPnl = accounts.reduce((sum, acc) => sum + acc.realized_pnl + acc.unrealized_pnl, 0)

  const formatCurrency = (value: number) => {
    return new Intl.NumberFormat('en-US', {
      style: 'currency',
      currency: 'USD',
      minimumFractionDigits: 2,
      maximumFractionDigits: 2,
    }).format(value)
  }

  // Build equity curve from trades
  const equityCurve = React.useMemo(() => {
    if (!accounts.length || !trades.length) return []
    
    const sortedTrades = [...trades].sort((a, b) => 
      new Date(a.timestamp).getTime() - new Date(b.timestamp).getTime()
    )
    
    let cumulativePnl = 0
    const initialEquity = accounts.reduce((sum, acc) => sum + acc.equity, 0) - accounts.reduce((sum, acc) => sum + acc.realized_pnl + acc.unrealized_pnl, 0)
    
    return sortedTrades.map((trade, index) => {
      // Approximate P&L from trade (simplified - assumes trade price movement)
      cumulativePnl += (trade.price * trade.quantity) - (trade.fee || 0)
      return {
        time: new Date(trade.timestamp).toLocaleDateString(),
        timestamp: new Date(trade.timestamp).getTime(),
        equity: initialEquity + cumulativePnl,
        pnl: cumulativePnl,
      }
    }).slice(-30) // Last 30 points for chart
  }, [accounts, trades])

  return (
    <div>
      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '1rem' }}>
        <h1 style={{ margin: 0 }}>Dashboard</h1>
        <div style={{ display: 'flex', alignItems: 'center', gap: '1rem' }}>
          <label style={{ display: 'flex', alignItems: 'center', gap: '0.5rem' }}>
            <input
              type="checkbox"
              checked={autoRefresh}
              onChange={(e) => setAutoRefresh(e.target.checked)}
            />
            <span>Auto-refresh</span>
          </label>
          {autoRefresh && (
            <select
              value={refreshInterval}
              onChange={(e) => setRefreshInterval(Number(e.target.value))}
              style={{ padding: '0.25rem 0.5rem' }}
            >
              <option value={10}>10s</option>
              <option value={30}>30s</option>
              <option value={60}>1m</option>
              <option value={300}>5m</option>
            </select>
          )}
          <button onClick={loadData} className="button" style={{ padding: '0.5rem 1rem' }}>
            Refresh Now
          </button>
        </div>
      </div>

      <div className="stats-grid">
        <div className="stat-card">
          <h3>Total Strategies</h3>
          <div className="value">{strategies.length}</div>
        </div>
        <div className="stat-card">
          <h3>Open Markets</h3>
          <div className="value">{openMarkets}</div>
        </div>
        <div className="stat-card">
          <h3>Recent Signals</h3>
          <div className="value">{recentSignals}</div>
        </div>
        <div className="stat-card">
          <h3>Total Markets</h3>
          <div className="value">{markets.length}</div>
        </div>
        {accounts.length > 0 && (
          <>
            <div className="stat-card">
              <h3>Total Equity</h3>
              <div className="value">{formatCurrency(totalEquity)}</div>
              <Link to="/accounts" style={{ fontSize: '0.875rem', color: '#0066cc', marginTop: '0.5rem', display: 'block' }}>
                View Accounts →
              </Link>
            </div>
            <div className="stat-card">
              <h3>Total P&L</h3>
              <div className="value" style={{ color: totalPnl >= 0 ? '#22c55e' : '#ef4444' }}>
                {formatCurrency(totalPnl)}
              </div>
            </div>
          </>
        )}
      </div>

      {accounts.length > 0 && (
        <div className="card" style={{ marginBottom: '1rem' }}>
          <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
            <h2>Account Summary</h2>
            <Link to="/accounts" className="button">
              Manage Accounts
            </Link>
          </div>
          <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(200px, 1fr))', gap: '1rem' }}>
            {accounts.slice(0, 3).map((account) => (
              <div key={account.account_id} style={{ padding: '1rem', background: '#f5f5f5', borderRadius: '4px' }}>
                <div style={{ fontSize: '0.875rem', color: '#666', marginBottom: '0.25rem' }}>
                  {account.account_id}
                </div>
                <div style={{ fontSize: '1.25rem', fontWeight: 600, marginBottom: '0.25rem' }}>
                  {formatCurrency(account.equity)}
                </div>
                <div style={{ fontSize: '0.875rem', color: account.realized_pnl + account.unrealized_pnl >= 0 ? '#22c55e' : '#ef4444' }}>
                  P&L: {formatCurrency(account.realized_pnl + account.unrealized_pnl)}
                </div>
              </div>
            ))}
          </div>
        </div>
      )}

      {/* Time-series Charts */}
      {equityHistory.length > 2 && (
        <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(400px, 1fr))', gap: '1rem', marginBottom: '2rem' }}>
          <div className="card">
            <h2>Equity & P&L Trend</h2>
            <ResponsiveContainer width="100%" height={250}>
              <LineChart data={equityHistory}>
                <CartesianGrid strokeDasharray="3 3" />
                <XAxis dataKey="time" />
                <YAxis yAxisId="left" />
                <YAxis yAxisId="right" orientation="right" />
                <Tooltip formatter={(value: number) => value.toLocaleString('en-US', { style: 'currency', currency: 'USD' })} />
                <Legend />
                <Line yAxisId="left" type="monotone" dataKey="equity" stroke="#8884d8" name="Equity" />
                <Line yAxisId="right" type="monotone" dataKey="pnl" stroke="#82ca9d" name="P&L" />
              </LineChart>
            </ResponsiveContainer>
          </div>
          
          {signalHistory.length > 2 && (
            <div className="card">
              <h2>Signal Activity</h2>
              <ResponsiveContainer width="100%" height={250}>
                <LineChart data={signalHistory}>
                  <CartesianGrid strokeDasharray="3 3" />
                  <XAxis dataKey="time" />
                  <YAxis />
                  <Tooltip />
                  <Legend />
                  <Line type="monotone" dataKey="count" stroke="#8884d8" name="Recent Signals" />
                </LineChart>
              </ResponsiveContainer>
            </div>
          )}
        </div>
      )}

      <div className="card">
        <h2>Recent Signals</h2>
        {signals.length > 0 ? (
          <table className="table">
            <thead>
              <tr>
                <th>Market ID</th>
                <th>Direction</th>
                <th>Strength</th>
                <th>Source</th>
                <th>Timestamp</th>
              </tr>
            </thead>
            <tbody>
              {signals.slice(0, 10).map((signal, index) => (
                <tr key={index}>
                  <td>{signal.market_id}</td>
                  <td>{signal.direction}</td>
                  <td>{typeof signal.strength === 'number' ? signal.strength.toFixed(2) : Number(signal.strength || 0).toFixed(2)}</td>
                  <td>{signal.source}</td>
                  <td>{new Date(signal.timestamp).toLocaleString()}</td>
                </tr>
              ))}
            </tbody>
          </table>
        ) : (
          <p>No recent signals</p>
        )}
      </div>

      {/* Equity Curve Chart */}
      {equityCurve.length > 0 && (
        <div className="card" style={{ marginBottom: '1rem' }}>
          <h2>Equity Curve</h2>
          <ResponsiveContainer width="100%" height={300}>
            <AreaChart data={equityCurve}>
              <defs>
                <linearGradient id="colorEquity" x1="0" y1="0" x2="0" y2="1">
                  <stop offset="5%" stopColor="#8884d8" stopOpacity={0.8}/>
                  <stop offset="95%" stopColor="#8884d8" stopOpacity={0}/>
                </linearGradient>
              </defs>
              <CartesianGrid strokeDasharray="3 3" />
              <XAxis 
                dataKey="time" 
                angle={-45}
                textAnchor="end"
                height={80}
              />
              <YAxis />
              <Tooltip 
                formatter={(value: number) => formatCurrency(value)}
                labelFormatter={(label) => `Date: ${label}`}
              />
              <Legend />
              <Area 
                type="monotone" 
                dataKey="equity" 
                stroke="#8884d8" 
                fillOpacity={1} 
                fill="url(#colorEquity)" 
                name="Equity"
              />
            </AreaChart>
          </ResponsiveContainer>
        </div>
      )}

      {/* Cumulative P&L Chart */}
      {equityCurve.length > 0 && (
        <div className="card" style={{ marginBottom: '1rem' }}>
          <h2>Cumulative P&L</h2>
          <ResponsiveContainer width="100%" height={300}>
            <LineChart data={equityCurve}>
              <CartesianGrid strokeDasharray="3 3" />
              <XAxis 
                dataKey="time" 
                angle={-45}
                textAnchor="end"
                height={80}
              />
              <YAxis />
              <Tooltip 
                formatter={(value: number) => formatCurrency(value)}
                labelFormatter={(label) => `Date: ${label}`}
              />
              <Legend />
              <Line 
                type="monotone" 
                dataKey="pnl" 
                stroke={totalPnl >= 0 ? "#22c55e" : "#ef4444"} 
                strokeWidth={2}
                name="Cumulative P&L"
              />
            </LineChart>
          </ResponsiveContainer>
        </div>
      )}

      <div className="card">
        <h2>Recent Markets</h2>
        {markets.length > 0 ? (
          <table className="table">
            <thead>
              <tr>
                <th>Question</th>
                <th>Status</th>
                <th>Category</th>
                <th>Volume 24h</th>
              </tr>
            </thead>
            <tbody>
              {markets.slice(0, 10).map((market) => (
                <tr key={market.id}>
                  <td>{market.question}</td>
                  <td>{market.status}</td>
                  <td>{market.category || '-'}</td>
                  <td>{
                    market.volume_24h != null && !isNaN(Number(market.volume_24h))
                      ? Number(market.volume_24h).toFixed(2)
                      : '-'
                  }</td>
                </tr>
              ))}
            </tbody>
          </table>
        ) : (
          <p>No markets available</p>
        )}
      </div>
    </div>
  )
}
