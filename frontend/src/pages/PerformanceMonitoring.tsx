import React, { useEffect, useState } from 'react'
import { api } from '../services/api'
import { PerformanceMetrics, HealthMetrics } from '../types/strategy'
import DataTable from '../components/DataTable'
import StatusBadge from '../components/StatusBadge'
import PerformanceChart from '../components/PerformanceChart'
import { LineChart, Line, BarChart, Bar, XAxis, YAxis, CartesianGrid, Tooltip, Legend, ResponsiveContainer } from 'recharts'

export default function PerformanceMonitoring() {
  const [performance, setPerformance] = useState<PerformanceMetrics[]>([])
  const [health, setHealth] = useState<HealthMetrics[]>([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)
  
  // Filters
  const [strategyFilter, setStrategyFilter] = useState('')
  const [sortBy, setSortBy] = useState<string>('total_pnl')
  const [sortOrder, setSortOrder] = useState<'asc' | 'desc'>('desc')

  useEffect(() => {
    loadData()
    const interval = setInterval(loadData, 60000) // Refresh every minute
    return () => clearInterval(interval)
  }, [])

  async function loadData() {
    try {
      setLoading(true)
      const [perfData, healthData] = await Promise.all([
        api.getStrategyPerformanceList(),
        api.getStrategyHealthList(),
      ])
      setPerformance(perfData)
      setHealth(healthData)
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to load performance data')
    } finally {
      setLoading(false)
    }
  }

  const exportToCSV = (data: any[], filename: string) => {
    if (!data.length) return
    
    const headers = Object.keys(data[0]).join(',')
    const rows = data.map(row => Object.values(row).join(',')).join('\n')
    const csv = `${headers}\n${rows}`
    
    const blob = new Blob([csv], { type: 'text/csv' })
    const url = URL.createObjectURL(blob)
    const link = document.createElement('a')
    link.href = url
    link.download = `${filename}.csv`
    link.click()
    URL.revokeObjectURL(url)
  }

  const exportToJSON = (data: any[], filename: string) => {
    const json = JSON.stringify(data, null, 2)
    const blob = new Blob([json], { type: 'application/json' })
    const url = URL.createObjectURL(blob)
    const link = document.createElement('a')
    link.href = url
    link.download = `${filename}.json`
    link.click()
    URL.revokeObjectURL(url)
  }

  if (loading && !performance.length) {
    return <div className="loading">Loading performance data...</div>
  }

  if (error && !performance.length) {
    return <div className="error">Error: {error}</div>
  }

  // Apply filters and sorting
  let filteredPerformance = performance.filter(p => 
    !strategyFilter || p.strategy_name.toLowerCase().includes(strategyFilter.toLowerCase())
  )

  filteredPerformance = [...filteredPerformance].sort((a, b) => {
    const aVal = (a as any)[sortBy] || 0
    const bVal = (b as any)[sortBy] || 0
    return sortOrder === 'asc' ? aVal - bVal : bVal - aVal
  })

  const performanceColumns = [
    { key: 'strategy_name', label: 'Strategy' },
    { key: 'total_signals', label: 'Total Signals' },
    { key: 'total_trades', label: 'Total Trades' },
    {
      key: 'win_rate',
      label: 'Win Rate',
      render: (item: any) => `${((item.win_rate || 0) * 100).toFixed(2)}%`,
    },
    {
      key: 'total_pnl',
      label: 'Total P&L',
      render: (item: any) => (item.total_pnl || 0).toFixed(2),
    },
    {
      key: 'average_pnl',
      label: 'Avg P&L',
      render: (item: any) => (item.average_pnl || 0).toFixed(2),
    },
  ]

  const healthColumns = [
    { key: 'strategy_name', label: 'Strategy' },
    {
      key: 'status',
      label: 'Status',
      render: (item: any) => <StatusBadge status={item.status} />,
    },
    { key: 'total_executions', label: 'Executions' },
    { key: 'error_count', label: 'Errors' },
    { key: 'success_count', label: 'Success' },
    {
      key: 'average_latency_ms',
      label: 'Avg Latency',
      render: (item: any) => `${(item.average_latency_ms || 0).toFixed(2)}ms`,
    },
  ]

  // Prepare chart data
  const winRateData = filteredPerformance.map((p: any) => ({
    name: p.strategy_name || 'Unknown',
    value: (p.win_rate || 0) * 100,
  }))

  const pnlData = filteredPerformance.map((p: any) => ({
    name: p.strategy_name || 'Unknown',
    value: parseFloat(p.total_pnl || '0'),
  }))

  const tradeCountData = filteredPerformance.map((p: any) => ({
    name: p.strategy_name || 'Unknown',
    signals: p.total_signals || 0,
    trades: p.total_trades || 0,
  }))

  const errorRateData = health.map((h: any) => ({
    name: h.strategy_name || 'Unknown',
    errorRate: h.total_executions > 0 ? ((h.error_count / h.total_executions) * 100) : 0,
    successRate: h.total_executions > 0 ? ((h.success_count / h.total_executions) * 100) : 0,
  }))

  // Prepare historical trend data
  const performanceTrend = React.useMemo(() => {
    if (!historicalResults.length) return []
    
    // Group by date and strategy
    const byDate: Record<string, Record<string, number>> = {}
    historicalResults.forEach((result: any) => {
      const date = new Date(result.timestamp).toLocaleDateString()
      if (!byDate[date]) byDate[date] = {}
      if (!byDate[date][result.strategy_name]) byDate[date][result.strategy_name] = 0
      byDate[date][result.strategy_name]++
    })
    
    return Object.entries(byDate).map(([date, strategies]) => ({
      date,
      ...strategies,
    }))
  }, [historicalResults])

  return (
    <div>
      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '1rem' }}>
        <h1>Performance Monitoring</h1>
        <div style={{ display: 'flex', gap: '1rem', alignItems: 'center' }}>
          <select
            value={timeRange}
            onChange={(e) => setTimeRange(Number(e.target.value))}
            style={{ padding: '0.5rem', border: '1px solid #ddd', borderRadius: '4px' }}
          >
            <option value={1}>Last 24 Hours</option>
            <option value={7}>Last 7 Days</option>
            <option value={14}>Last 14 Days</option>
            <option value={30}>Last 30 Days</option>
          </select>
          <button onClick={loadData} className="button" disabled={loading}>
            {loading ? 'Loading...' : 'Refresh'}
          </button>
        </div>
      </div>

      {/* Filters */}
      <div className="card" style={{ marginBottom: '2rem' }}>
        <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(200px, 1fr))', gap: '1rem' }}>
          <div>
            <label style={{ display: 'block', marginBottom: '0.5rem', fontWeight: 600 }}>
              Filter by Strategy
            </label>
            <input
              type="text"
              placeholder="Search strategies..."
              value={strategyFilter}
              onChange={(e) => setStrategyFilter(e.target.value)}
              style={{ width: '100%', padding: '0.5rem', border: '1px solid #ddd', borderRadius: '4px' }}
            />
          </div>
          <div>
            <label style={{ display: 'block', marginBottom: '0.5rem', fontWeight: 600 }}>
              Sort By
            </label>
            <select
              value={sortBy}
              onChange={(e) => setSortBy(e.target.value)}
              style={{ width: '100%', padding: '0.5rem', border: '1px solid #ddd', borderRadius: '4px' }}
            >
              <option value="total_pnl">Total P&L</option>
              <option value="win_rate">Win Rate</option>
              <option value="total_trades">Total Trades</option>
              <option value="total_signals">Total Signals</option>
            </select>
          </div>
          <div>
            <label style={{ display: 'block', marginBottom: '0.5rem', fontWeight: 600 }}>
              Order
            </label>
            <select
              value={sortOrder}
              onChange={(e) => setSortOrder(e.target.value as 'asc' | 'desc')}
              style={{ width: '100%', padding: '0.5rem', border: '1px solid #ddd', borderRadius: '4px' }}
            >
              <option value="desc">Descending</option>
              <option value="asc">Ascending</option>
            </select>
          </div>
        </div>
      </div>

      {/* Historical Performance Trend */}
      {performanceTrend.length > 0 && (
        <div className="card" style={{ marginBottom: '2rem' }}>
          <h2>Strategy Activity Over Time</h2>
          <ResponsiveContainer width="100%" height={300}>
            <LineChart data={performanceTrend}>
              <CartesianGrid strokeDasharray="3 3" />
              <XAxis dataKey="date" />
              <YAxis label={{ value: 'Signals Generated', angle: -90, position: 'insideLeft' }} />
              <Tooltip />
              <Legend />
              {Object.keys(performanceTrend[0] || {})
                .filter(key => key !== 'date')
                .map((strategy, index) => (
                  <Line
                    key={strategy}
                    type="monotone"
                    dataKey={strategy}
                    stroke={COLORS[index % COLORS.length]}
                    name={strategy}
                  />
                ))}
            </LineChart>
          </ResponsiveContainer>
        </div>
      )}

      {/* Historical Trends Charts */}
      {historicalTrendsData.length > 0 && (
        <>
          <h2 style={{ marginTop: '2rem', marginBottom: '1rem' }}>Historical Trends</h2>
          <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(400px, 1fr))', gap: '1rem', marginBottom: '2rem' }}>
            <div className="card">
              <h3>Signal Generation Over Time</h3>
              <ResponsiveContainer width="100%" height={300}>
                <AreaChart data={historicalTrendsData}>
                  <CartesianGrid strokeDasharray="3 3" />
                  <XAxis dataKey="date" />
                  <YAxis />
                  <Tooltip />
                  <Legend />
                  <Area type="monotone" dataKey="signals" stroke="#8884d8" fill="#8884d8" fillOpacity={0.6} name="Signals" />
                </AreaChart>
              </ResponsiveContainer>
            </div>

            <div className="card">
              <h3>Average Confidence Over Time</h3>
              <ResponsiveContainer width="100%" height={300}>
                <LineChart data={historicalTrendsData}>
                  <CartesianGrid strokeDasharray="3 3" />
                  <XAxis dataKey="date" />
                  <YAxis domain={[0, 1]} />
                  <Tooltip formatter={(value: number) => value.toFixed(3)} />
                  <Legend />
                  <Line type="monotone" dataKey="avgConfidence" stroke="#82ca9d" name="Avg Confidence" strokeWidth={2} />
                </LineChart>
              </ResponsiveContainer>
            </div>

            <div className="card">
              <h3>Execution Latency Over Time</h3>
              <ResponsiveContainer width="100%" height={300}>
                <LineChart data={historicalTrendsData}>
                  <CartesianGrid strokeDasharray="3 3" />
                  <XAxis dataKey="date" />
                  <YAxis />
                  <Tooltip formatter={(value: number) => `${value.toFixed(2)} ms`} />
                  <Legend />
                  <Line type="monotone" dataKey="avgLatency" stroke="#ffc658" name="Avg Latency (ms)" strokeWidth={2} />
                </LineChart>
              </ResponsiveContainer>
            </div>

            {cumulativePnlData.length > 0 && (
              <div className="card">
                <h3>Cumulative P&L Trend (Simulated)</h3>
                <ResponsiveContainer width="100%" height={300}>
                  <AreaChart data={cumulativePnlData}>
                    <CartesianGrid strokeDasharray="3 3" />
                    <XAxis dataKey="date" />
                    <YAxis />
                    <Tooltip formatter={(value: number) => formatCurrency(value)} />
                    <Legend />
                    <Area 
                      type="monotone" 
                      dataKey="pnl" 
                      stroke="#22c55e" 
                      fill="#22c55e" 
                      fillOpacity={0.6} 
                      name="Cumulative P&L" 
                    />
                  </AreaChart>
                </ResponsiveContainer>
              </div>
            )}
          </div>

          {/* Multi-Strategy Comparison Over Time */}
          {selectedStrategy === 'all' && multiStrategyChartData.length > 0 && (
            <div className="card" style={{ marginBottom: '2rem' }}>
              <h3>Strategy Signal Generation Comparison</h3>
              <ResponsiveContainer width="100%" height={400}>
                <LineChart data={multiStrategyChartData}>
                  <CartesianGrid strokeDasharray="3 3" />
                  <XAxis dataKey="date" />
                  <YAxis />
                  <Tooltip />
                  <Legend />
                  {[...new Set(filteredResults.map(r => r.strategy_name))].map((strategy, idx) => (
                    <Line 
                      key={strategy}
                      type="monotone" 
                      dataKey={strategy} 
                      stroke={COLORS[idx % COLORS.length]} 
                      name={strategy}
                      strokeWidth={2}
                      connectNulls
                    />
                  ))}
                </LineChart>
              </ResponsiveContainer>
            </div>
          )}
        </>
      )}

      {/* Existing Charts */}
      <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(400px, 1fr))', gap: '1rem', marginBottom: '2rem' }}>
        <div className="card">
          <h2>Win Rate by Strategy</h2>
          <ResponsiveContainer width="100%" height={300}>
            <BarChart data={winRateData}>
              <CartesianGrid strokeDasharray="3 3" />
              <XAxis dataKey="name" angle={-45} textAnchor="end" height={100} />
              <YAxis label={{ value: 'Win Rate %', angle: -90, position: 'insideLeft' }} />
              <Tooltip formatter={(value: number) => `${value.toFixed(2)}%`} />
              <Bar dataKey="value" fill="#82ca9d" />
            </BarChart>
          </ResponsiveContainer>
        </div>

        <div className="card">
          <h2>Total P&L by Strategy</h2>
          <ResponsiveContainer width="100%" height={300}>
            <BarChart data={pnlData}>
              <CartesianGrid strokeDasharray="3 3" />
              <XAxis dataKey="name" angle={-45} textAnchor="end" height={100} />
              <YAxis label={{ value: 'P&L ($)', angle: -90, position: 'insideLeft' }} />
              <Tooltip formatter={(value: number) => `$${value.toFixed(2)}`} />
              <Bar dataKey="value" fill="#8884d8">
                {pnlData.map((entry, index) => (
                  <Bar key={`cell-${index}`} fill={entry.value >= 0 ? '#82ca9d' : '#ef4444'} />
                ))}
              </Bar>
            </BarChart>
          </ResponsiveContainer>
        </div>

        <div className="card">
          <h2>Signals vs Trades</h2>
          <ResponsiveContainer width="100%" height={300}>
            <BarChart data={tradeCountData}>
              <CartesianGrid strokeDasharray="3 3" />
              <XAxis dataKey="name" angle={-45} textAnchor="end" height={100} />
              <YAxis />
              <Tooltip />
              <Legend />
              <Bar dataKey="signals" fill="#8884d8" name="Signals" />
              <Bar dataKey="trades" fill="#82ca9d" name="Trades" />
            </BarChart>
          </ResponsiveContainer>
        </div>

        <div className="card">
          <h2>Error Rate by Strategy</h2>
          <ResponsiveContainer width="100%" height={300}>
            <BarChart data={errorRateData}>
              <CartesianGrid strokeDasharray="3 3" />
              <XAxis dataKey="name" angle={-45} textAnchor="end" height={100} />
              <YAxis label={{ value: 'Rate %', angle: -90, position: 'insideLeft' }} />
              <Tooltip formatter={(value: number) => `${value.toFixed(2)}%`} />
              <Legend />
              <Bar dataKey="successRate" fill="#82ca9d" name="Success Rate" stackId="a" />
              <Bar dataKey="errorRate" fill="#ef4444" name="Error Rate" stackId="a" />
            </BarChart>
          </ResponsiveContainer>
        </div>
      </div>

      {/* Performance Table */}
      <div className="card" style={{ marginBottom: '2rem' }}>
        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '1rem' }}>
          <h2>Strategy Performance</h2>
          <div style={{ display: 'flex', gap: '0.5rem' }}>
            <button
              onClick={() => exportToCSV(filteredPerformance, 'strategy-performance')}
              className="button"
              style={{ padding: '0.5rem 1rem' }}
            >
              Export CSV
            </button>
            <button
              onClick={() => exportToJSON(filteredPerformance, 'strategy-performance')}
              className="button"
              style={{ padding: '0.5rem 1rem' }}
            >
              Export JSON
            </button>
          </div>
        </div>
        <DataTable data={filteredPerformance} columns={performanceColumns} loading={loading} />
      </div>

      {/* Health Table */}
      <div className="card">
        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '1rem' }}>
          <h2>Strategy Health</h2>
          <div style={{ display: 'flex', gap: '0.5rem' }}>
            <button
              onClick={() => exportToCSV(health, 'strategy-health')}
              className="button"
              style={{ padding: '0.5rem 1rem' }}
            >
              Export CSV
            </button>
            <button
              onClick={() => exportToJSON(health, 'strategy-health')}
              className="button"
              style={{ padding: '0.5rem 1rem' }}
            >
              Export JSON
            </button>
          </div>
        </div>
        <DataTable data={health} columns={healthColumns} loading={loading} />
      </div>
    </div>
  )
}
