import React, { useEffect, useState } from 'react'
import { LineChart, Line, BarChart, Bar, ScatterChart, Scatter, XAxis, YAxis, CartesianGrid, Tooltip, Legend, ResponsiveContainer, Cell } from 'recharts'

const COLORS = ['#22c55e', '#82ca9d', '#ffc658', '#ff7300', '#ef4444']

export default function StrategyValidation() {
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)
  const [summary, setSummary] = useState<any>(null)
  const [selectedStrategy, setSelectedStrategy] = useState('')
  const [strategyDetail, setStrategyDetail] = useState<any>(null)
  const [rollingIC, setRollingIC] = useState<any[]>([])
  const [daysBack, setDaysBack] = useState(30)

  useEffect(() => {
    loadSummary()
    const interval = setInterval(loadSummary, 60000) // Refresh every minute
    return () => clearInterval(interval)
  }, [daysBack])

  useEffect(() => {
    if (selectedStrategy) {
      loadStrategyDetail()
      loadRollingIC()
    }
  }, [selectedStrategy, daysBack])

  async function loadSummary() {
    try {
      setLoading(true)
      setError(null)
      const data = await fetch(`/analytics/ic/summary?days_back=${daysBack}`).then(r => r.json())
      setSummary(data)
      if (data.strategies?.length > 0 && !selectedStrategy) {
        setSelectedStrategy(data.strategies[0].strategy_name)
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to load IC summary')
    } finally {
      setLoading(false)
    }
  }

  async function loadStrategyDetail() {
    try {
      const data = await fetch(`/analytics/ic/strategy/${selectedStrategy}?days_back=${daysBack}`).then(r => r.json())
      setStrategyDetail(data)
    } catch (err) {
      console.error('Failed to load strategy detail:', err)
    }
  }

  async function loadRollingIC() {
    try {
      const data = await fetch(`/analytics/ic/rolling/${selectedStrategy}?window_days=30&total_days=90`).then(r => r.json())
      setRollingIC(data)
    } catch (err) {
      console.error('Failed to load rolling IC:', err)
      setRollingIC([])
    }
  }

  if (loading && !summary) {
    return <div className="loading">Loading strategy validation...</div>
  }

  if (error && !summary) {
    return <div className="error">Error: {error}</div>
  }

  const getStatusColor = (status: string) => {
    switch (status) {
      case 'STRONG': return '#22c55e'
      case 'WEAK': return '#ffc658'
      case 'NEGATIVE': return '#ef4444'
      case 'NOT_SIGNIFICANT': return '#9ca3af'
      default: return '#6b7280'
    }
  }

  const getStatusBadge = (status: string) => {
    const color = getStatusColor(status)
    return (
      <span style={{
        padding: '0.25rem 0.5rem',
        borderRadius: '4px',
        backgroundColor: color,
        color: 'white',
        fontSize: '0.75rem',
        fontWeight: 600,
      }}>
        {status}
      </span>
    )
  }

  return (
    <div>
      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '1rem' }}>
        <h1>Strategy Validation (IC Analysis)</h1>
        <div style={{ display: 'flex', gap: '1rem', alignItems: 'center' }}>
          <select
            value={daysBack}
            onChange={(e) => setDaysBack(Number(e.target.value))}
            style={{ padding: '0.5rem', border: '1px solid #ddd', borderRadius: '4px' }}
          >
            <option value={7}>7 Days</option>
            <option value={30}>30 Days</option>
            <option value={90}>90 Days</option>
          </select>
          <button onClick={loadSummary} className="button" disabled={loading}>
            {loading ? 'Loading...' : 'Refresh'}
          </button>
        </div>
      </div>

      {error && <div className="error" style={{ marginBottom: '1rem' }}>Error: {error}</div>}

      {summary && (
        <>
          {/* Summary Stats */}
          <div className="stats-grid" style={{ marginBottom: '2rem' }}>
            <div className="stat-card">
              <h3>Total Strategies</h3>
              <div className="value">{summary.total_strategies}</div>
            </div>
            <div className="stat-card">
              <h3>Strong</h3>
              <div className="value" style={{ color: '#22c55e' }}>{summary.strong_count}</div>
            </div>
            <div className="stat-card">
              <h3>Weak</h3>
              <div className="value" style={{ color: '#ffc658' }}>{summary.weak_count}</div>
            </div>
            <div className="stat-card">
              <h3>Negative</h3>
              <div className="value" style={{ color: '#ef4444' }}>{summary.negative_count}</div>
            </div>
            <div className="stat-card">
              <h3>Analysis Time</h3>
              <div className="value" style={{ fontSize: '1rem' }}>
                {new Date(summary.analysis_timestamp).toLocaleString()}
              </div>
            </div>
          </div>

          {/* IC vs Sharpe Scatter Plot */}
          {summary.strategies.length > 0 && (
            <div className="card" style={{ marginBottom: '2rem' }}>
              <h2>IC vs Sharpe Ratio</h2>
              <ResponsiveContainer width="100%" height={400}>
                <ScatterChart>
                  <CartesianGrid strokeDasharray="3 3" />
                  <XAxis dataKey="ic" name="IC" type="number" label={{ value: 'Information Coefficient', position: 'insideBottom', offset: -5 }} />
                  <YAxis dataKey="sharpe_ratio" name="Sharpe" type="number" label={{ value: 'Sharpe Ratio', angle: -90, position: 'insideLeft' }} />
                  <Tooltip cursor={{ strokeDasharray: '3 3' }} />
                  <Legend />
                  <Scatter name="Strategies" data={summary.strategies} fill="#8884d8">
                    {summary.strategies.map((entry: any, index: number) => (
                      <Cell key={`cell-${index}`} fill={getStatusColor(entry.status)} />
                    ))}
                  </Scatter>
                </ScatterChart>
              </ResponsiveContainer>
            </div>
          )}

          {/* Strategy List */}
          <div className="card" style={{ marginBottom: '2rem' }}>
            <h2>Strategy IC Rankings</h2>
            <table className="table">
              <thead>
                <tr>
                  <th>Rank</th>
                  <th>Strategy</th>
                  <th>IC</th>
                  <th>P-Value</th>
                  <th>Signals</th>
                  <th>Win Rate</th>
                  <th>Sharpe</th>
                  <th>Mean Return</th>
                  <th>Status</th>
                  <th>Actions</th>
                </tr>
              </thead>
              <tbody>
                {summary.strategies.map((strategy: any, idx: number) => (
                  <tr key={strategy.strategy_name}>
                    <td>{idx + 1}</td>
                    <td><strong>{strategy.strategy_name}</strong></td>
                    <td style={{ color: strategy.ic > 0.05 ? '#22c55e' : strategy.ic < 0 ? '#ef4444' : '#666' }}>
                      <strong>{strategy.ic.toFixed(3)}</strong>
                    </td>
                    <td>{strategy.ic_pvalue.toFixed(4)}</td>
                    <td>{strategy.num_signals}</td>
                    <td>{(strategy.win_rate * 100).toFixed(1)}%</td>
                    <td>{strategy.sharpe_ratio.toFixed(2)}</td>
                    <td style={{ color: strategy.mean_return >= 0 ? '#22c55e' : '#ef4444' }}>
                      {(strategy.mean_return * 100).toFixed(2)}%
                    </td>
                    <td>{getStatusBadge(strategy.status)}</td>
                    <td>
                      <button
                        onClick={() => setSelectedStrategy(strategy.strategy_name)}
                        className="button"
                        style={{ padding: '0.25rem 0.5rem', fontSize: '0.875rem' }}
                      >
                        Details
                      </button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>

          {/* Selected Strategy Details */}
          {strategyDetail && (
            <div className="card" style={{ marginBottom: '2rem' }}>
              <h2>Strategy Details: {strategyDetail.strategy_name}</h2>
              
              <div className="stats-grid" style={{ marginBottom: '2rem' }}>
                <div className="stat-card">
                  <h3>IC</h3>
                  <div className="value" style={{ color: getStatusColor(strategyDetail.status) }}>
                    {strategyDetail.ic.toFixed(3)}
                  </div>
                </div>
                <div className="stat-card">
                  <h3>Significance</h3>
                  <div className="value">{strategyDetail.ic_pvalue.toFixed(4)}</div>
                  <div style={{ fontSize: '0.875rem', color: '#666', marginTop: '0.5rem' }}>
                    {strategyDetail.ic_pvalue < 0.05 ? 'Significant' : 'Not Significant'}
                  </div>
                </div>
                <div className="stat-card">
                  <h3>Win Rate</h3>
                  <div className="value">{(strategyDetail.win_rate * 100).toFixed(1)}%</div>
                </div>
                <div className="stat-card">
                  <h3>Sharpe Ratio</h3>
                  <div className="value">{strategyDetail.sharpe_ratio.toFixed(2)}</div>
                </div>
                <div className="stat-card">
                  <h3>Signals</h3>
                  <div className="value">{strategyDetail.num_signals}</div>
                  <div style={{ fontSize: '0.875rem', color: '#666', marginTop: '0.5rem' }}>
                    Over {strategyDetail.time_period_days} days
                  </div>
                </div>
                <div className="stat-card">
                  <h3>Status</h3>
                  <div style={{ marginTop: '0.5rem' }}>
                    {getStatusBadge(strategyDetail.status)}
                  </div>
                </div>
              </div>

              {/* Rolling IC */}
              {rollingIC.length > 0 && (
                <div>
                  <h3>Rolling IC (30-Day Window)</h3>
                  <ResponsiveContainer width="100%" height={300}>
                    <LineChart data={rollingIC}>
                      <CartesianGrid strokeDasharray="3 3" />
                      <XAxis dataKey="date" tickFormatter={(date) => new Date(date).toLocaleDateString()} />
                      <YAxis domain={[-0.3, 0.3]} />
                      <Tooltip labelFormatter={(date) => new Date(date).toLocaleDateString()} />
                      <Legend />
                      <Line type="monotone" dataKey="ic" stroke="#8884d8" name="IC" strokeWidth={2} />
                      <Line type="monotone" dataKey="win_rate" stroke="#82ca9d" name="Win Rate" strokeWidth={2} />
                    </LineChart>
                  </ResponsiveContainer>
                </div>
              )}
            </div>
          )}
        </>
      )}
    </div>
  )
}
