import React, { useEffect, useState } from 'react'
import { api } from '../services/api'
import { LineChart, Line, BarChart, Bar, RadarChart, Radar, PolarGrid, PolarAngleAxis, PolarRadiusAxis, XAxis, YAxis, CartesianGrid, Tooltip, Legend, ResponsiveContainer } from 'recharts'

interface PerformanceMetrics {
  strategy_name: string
  total_signals: number
  total_trades: number
  profitable_trades: number
  total_pnl: number
  win_rate: number
  average_pnl: number
  last_signal_time?: string
  last_trade_time?: string
}

interface HealthMetrics {
  strategy_name: string
  status: string
  total_executions: number
  error_count: number
  success_count: number
  average_latency_ms: number
  last_error_time?: string
  last_success_time?: string
}

const COLORS = ['#8884d8', '#82ca9d', '#ffc658', '#ff7300', '#00ff00', '#0088FE']

export default function StrategyComparison() {
  const [performance, setPerformance] = useState<PerformanceMetrics[]>([])
  const [health, setHealth] = useState<HealthMetrics[]>([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)
  const [selectedStrategies, setSelectedStrategies] = useState<string[]>([])

  useEffect(() => {
    loadData()
    const interval = setInterval(loadData, 60000) // Refresh every minute
    return () => clearInterval(interval)
  }, [])

  async function loadData() {
    try {
      setLoading(true)
      setError(null)
      
      const [perfData, healthData] = await Promise.all([
        api.getStrategyPerformance(),
        api.getStrategyHealth(),
      ])
      
      setPerformance(perfData)
      setHealth(healthData)
      
      // Auto-select top 3 strategies by P&L if none selected
      if (selectedStrategies.length === 0 && perfData.length > 0) {
        const top3 = perfData
          .sort((a, b) => b.total_pnl - a.total_pnl)
          .slice(0, Math.min(3, perfData.length))
          .map(s => s.strategy_name)
        setSelectedStrategies(top3)
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to load strategy data')
    } finally {
      setLoading(false)
    }
  }

  if (loading && !performance.length) {
    return <div className="loading">Loading strategy comparison...</div>
  }

  if (error && !performance.length) {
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

  const toggleStrategy = (strategyName: string) => {
    setSelectedStrategies(prev => 
      prev.includes(strategyName)
        ? prev.filter(s => s !== strategyName)
        : [...prev, strategyName]
    )
  }

  // Merge performance and health data
  const mergedData = performance.map(perf => {
    const healthData = health.find(h => h.strategy_name === perf.strategy_name)
    return {
      ...perf,
      ...healthData,
      error_rate: healthData ? (healthData.error_count / Math.max(healthData.total_executions, 1)) : 0,
      success_rate: healthData ? (healthData.success_count / Math.max(healthData.total_executions, 1)) : 0,
    }
  })

  const selectedData = mergedData.filter(s => selectedStrategies.includes(s.strategy_name))

  // Prepare comparison data
  const comparisonMetrics = [
    { metric: 'Win Rate', key: 'win_rate', format: formatPercent },
    { metric: 'Avg P&L', key: 'average_pnl', format: formatCurrency },
    { metric: 'Total P&L', key: 'total_pnl', format: formatCurrency },
    { metric: 'Total Trades', key: 'total_trades', format: (v: number) => v.toString() },
    { metric: 'Profitable Trades', key: 'profitable_trades', format: (v: number) => v.toString() },
    { metric: 'Success Rate', key: 'success_rate', format: formatPercent },
    { metric: 'Avg Latency (ms)', key: 'average_latency_ms', format: (v: number) => v.toFixed(2) },
  ]

  // Radar chart data (normalized 0-1)
  const radarData = [
    {
      metric: 'Win Rate',
      ...selectedData.reduce((acc, s) => ({ ...acc, [s.strategy_name]: s.win_rate }), {}),
    },
    {
      metric: 'Success Rate',
      ...selectedData.reduce((acc, s) => ({ ...acc, [s.strategy_name]: s.success_rate }), {}),
    },
    {
      metric: 'Trade Volume',
      ...selectedData.reduce((acc, s) => {
        const maxTrades = Math.max(...mergedData.map(d => d.total_trades))
        return { ...acc, [s.strategy_name]: s.total_trades / Math.max(maxTrades, 1) }
      }, {}),
    },
    {
      metric: 'Profitability',
      ...selectedData.reduce((acc, s) => {
        const maxPnl = Math.max(...mergedData.map(d => Math.abs(d.total_pnl)))
        return { ...acc, [s.strategy_name]: Math.max(0, s.total_pnl / Math.max(maxPnl, 1)) }
      }, {}),
    },
    {
      metric: 'Reliability',
      ...selectedData.reduce((acc, s) => ({ ...acc, [s.strategy_name]: 1 - s.error_rate }), {}),
    },
  ]

  // P&L comparison
  const pnlComparisonData = selectedData.map(s => ({
    strategy: s.strategy_name,
    total_pnl: s.total_pnl,
    average_pnl: s.average_pnl,
  }))

  // Trade volume comparison
  const volumeComparisonData = selectedData.map(s => ({
    strategy: s.strategy_name,
    signals: s.total_signals,
    trades: s.total_trades,
    profitable: s.profitable_trades,
  }))

  return (
    <div>
      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '1rem' }}>
        <h1>Strategy Comparison</h1>
        <button onClick={loadData} className="button" disabled={loading}>
          {loading ? 'Loading...' : 'Refresh'}
        </button>
      </div>

      {error && <div className="error" style={{ marginBottom: '1rem' }}>Error: {error}</div>}

      {/* Strategy Selection */}
      <div className="card" style={{ marginBottom: '2rem' }}>
        <h2>Select Strategies to Compare</h2>
        <div style={{ display: 'flex', flexWrap: 'wrap', gap: '0.5rem' }}>
          {mergedData.map(strategy => (
            <button
              key={strategy.strategy_name}
              onClick={() => toggleStrategy(strategy.strategy_name)}
              className="button"
              style={{
                backgroundColor: selectedStrategies.includes(strategy.strategy_name) ? '#3b82f6' : '#f3f4f6',
                color: selectedStrategies.includes(strategy.strategy_name) ? 'white' : '#1f2937',
              }}
            >
              {strategy.strategy_name}
            </button>
          ))}
        </div>
        <div style={{ marginTop: '1rem', fontSize: '0.875rem', color: '#666' }}>
          {selectedStrategies.length} strategies selected
        </div>
      </div>

      {selectedData.length === 0 ? (
        <div className="card">
          <p>Select at least one strategy to compare</p>
        </div>
      ) : (
        <>
          {/* Performance Overview */}
          <div className="card" style={{ marginBottom: '2rem' }}>
            <h2>Performance Overview</h2>
            <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(200px, 1fr))', gap: '1rem' }}>
              {selectedData.map(strategy => (
                <div key={strategy.strategy_name} style={{ padding: '1rem', border: '1px solid #e5e7eb', borderRadius: '8px' }}>
                  <h3 style={{ marginBottom: '0.5rem', fontSize: '1rem' }}>{strategy.strategy_name}</h3>
                  <div style={{ fontSize: '0.875rem', color: '#666' }}>
                    <div style={{ marginBottom: '0.25rem' }}>
                      <strong>Win Rate:</strong> {formatPercent(strategy.win_rate)}
                    </div>
                    <div style={{ marginBottom: '0.25rem' }}>
                      <strong>Total P&L:</strong> <span style={{ color: strategy.total_pnl >= 0 ? '#22c55e' : '#ef4444' }}>
                        {formatCurrency(strategy.total_pnl)}
                      </span>
                    </div>
                    <div style={{ marginBottom: '0.25rem' }}>
                      <strong>Trades:</strong> {strategy.total_trades}
                    </div>
                    <div>
                      <strong>Status:</strong> <span className={`badge ${strategy.status === 'active' ? 'badge-success' : 'badge-warning'}`}>
                        {strategy.status}
                      </span>
                    </div>
                  </div>
                </div>
              ))}
            </div>
          </div>

          {/* Charts */}
          <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(400px, 1fr))', gap: '1rem', marginBottom: '2rem' }}>
            <div className="card">
              <h2>Overall Performance Radar</h2>
              <ResponsiveContainer width="100%" height={400}>
                <RadarChart data={radarData}>
                  <PolarGrid />
                  <PolarAngleAxis dataKey="metric" />
                  <PolarRadiusAxis angle={90} domain={[0, 1]} />
                  {selectedData.map((strategy, idx) => (
                    <Radar
                      key={strategy.strategy_name}
                      name={strategy.strategy_name}
                      dataKey={strategy.strategy_name}
                      stroke={COLORS[idx % COLORS.length]}
                      fill={COLORS[idx % COLORS.length]}
                      fillOpacity={0.3}
                    />
                  ))}
                  <Legend />
                  <Tooltip formatter={(value: number) => value.toFixed(3)} />
                </RadarChart>
              </ResponsiveContainer>
            </div>

            <div className="card">
              <h2>P&L Comparison</h2>
              <ResponsiveContainer width="100%" height={400}>
                <BarChart data={pnlComparisonData}>
                  <CartesianGrid strokeDasharray="3 3" />
                  <XAxis dataKey="strategy" angle={-45} textAnchor="end" height={100} />
                  <YAxis />
                  <Tooltip formatter={(value: number) => formatCurrency(value)} />
                  <Legend />
                  <Bar dataKey="total_pnl" fill="#8884d8" name="Total P&L" />
                  <Bar dataKey="average_pnl" fill="#82ca9d" name="Avg P&L" />
                </BarChart>
              </ResponsiveContainer>
            </div>

            <div className="card">
              <h2>Trade Volume Comparison</h2>
              <ResponsiveContainer width="100%" height={400}>
                <BarChart data={volumeComparisonData}>
                  <CartesianGrid strokeDasharray="3 3" />
                  <XAxis dataKey="strategy" angle={-45} textAnchor="end" height={100} />
                  <YAxis />
                  <Tooltip />
                  <Legend />
                  <Bar dataKey="signals" fill="#8884d8" name="Signals" />
                  <Bar dataKey="trades" fill="#82ca9d" name="Trades" />
                  <Bar dataKey="profitable" fill="#22c55e" name="Profitable" />
                </BarChart>
              </ResponsiveContainer>
            </div>

            <div className="card">
              <h2>Win Rate Comparison</h2>
              <ResponsiveContainer width="100%" height={400}>
                <BarChart data={selectedData} layout="horizontal">
                  <CartesianGrid strokeDasharray="3 3" />
                  <XAxis type="number" domain={[0, 1]} tickFormatter={(v) => formatPercent(v)} />
                  <YAxis dataKey="strategy_name" type="category" width={150} />
                  <Tooltip formatter={(value: number) => formatPercent(value)} />
                  <Bar dataKey="win_rate" fill="#8884d8" name="Win Rate" />
                </BarChart>
              </ResponsiveContainer>
            </div>
          </div>

          {/* Detailed Comparison Table */}
          <div className="card">
            <h2>Detailed Metrics Comparison</h2>
            <table className="table">
              <thead>
                <tr>
                  <th>Metric</th>
                  {selectedData.map(strategy => (
                    <th key={strategy.strategy_name}>{strategy.strategy_name}</th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {comparisonMetrics.map(({ metric, key, format }) => (
                  <tr key={key}>
                    <td><strong>{metric}</strong></td>
                    {selectedData.map(strategy => {
                      const value = (strategy as any)[key]
                      const formatted = format(value)
                      const isPositive = key.includes('pnl') && value >= 0
                      const isNegative = key.includes('pnl') && value < 0
                      
                      return (
                        <td
                          key={strategy.strategy_name}
                          style={{
                            color: isPositive ? '#22c55e' : isNegative ? '#ef4444' : 'inherit',
                            fontWeight: key.includes('pnl') ? 600 : 'normal',
                          }}
                        >
                          {formatted}
                        </td>
                      )
                    })}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </>
      )}
    </div>
  )
}
