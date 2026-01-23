import React, { useEffect, useState } from 'react'
import { useParams } from 'react-router-dom'
import { api } from '../services/api'
import { BarChart, Bar, XAxis, YAxis, CartesianGrid, Tooltip, ResponsiveContainer, PieChart, Pie, Cell } from 'recharts'
import MetricCard from '../components/shared/MetricCard'
import './PerformanceAttribution.css'

const COLORS = ['#4caf50', '#2196F3', '#FF9800', '#9C27B0', '#F44336', '#00BCD4']

export default function PerformanceAttribution() {
  const { strategyName } = useParams<{ strategyName?: string }>()
  const [attribution, setAttribution] = useState<any>(null)
  const [loading, setLoading] = useState(true)
  const [timeframe, setTimeframe] = useState<'day' | 'week' | 'month'>('week')

  useEffect(() => {
    loadAttribution()
  }, [strategyName, timeframe])

  async function loadAttribution() {
    try {
      setLoading(true)
      // In real implementation, this would call a performance attribution API
      // For now, we'll simulate with available data
      const strategies = await api.getStrategies()
      const positions = await api.getPositions()
      
      // Calculate attribution by strategy
      const strategyAttribution: Record<string, any> = {}
      positions.forEach((pos: any) => {
        const strategy = pos.strategy_name || 'unknown'
        if (!strategyAttribution[strategy]) {
          strategyAttribution[strategy] = {
            pnl: 0,
            trades: 0,
            exposure: 0,
          }
        }
        strategyAttribution[strategy].pnl += pos.unrealized_pnl || 0
        strategyAttribution[strategy].trades += 1
        strategyAttribution[strategy].exposure += Math.abs(pos.quantity * (pos.current_price || 0))
      })

      // Calculate by market category
      const categoryAttribution: Record<string, any> = {}
      // This would come from market data in real implementation

      setAttribution({
        byStrategy: Object.entries(strategyAttribution).map(([name, data]: [string, any]) => ({
          name,
          pnl: data.pnl,
          trades: data.trades,
          exposure: data.exposure,
        })),
        byCategory: [],
        totalPnl: Object.values(strategyAttribution).reduce((sum: number, data: any) => sum + data.pnl, 0),
        totalTrades: positions.length,
      })
      setLoading(false)
    } catch (err) {
      console.error('[PerformanceAttribution] Load error:', err)
      setLoading(false)
    }
  }

  if (loading) {
    return <div className="page"><div className="loading">Loading attribution...</div></div>
  }

  if (!attribution) {
    return <div className="page"><div className="error">No attribution data available</div></div>
  }

  const totalPnl = attribution.totalPnl || 0
  const totalTrades = attribution.totalTrades || 0

  return (
    <div className="performance-attribution">
      <div className="attribution-header">
        <h1>Performance Attribution</h1>
        <div className="timeframe-selector">
          <button
            className={`timeframe-btn ${timeframe === 'day' ? 'active' : ''}`}
            onClick={() => setTimeframe('day')}
          >
            Day
          </button>
          <button
            className={`timeframe-btn ${timeframe === 'week' ? 'active' : ''}`}
            onClick={() => setTimeframe('week')}
          >
            Week
          </button>
          <button
            className={`timeframe-btn ${timeframe === 'month' ? 'active' : ''}`}
            onClick={() => setTimeframe('month')}
          >
            Month
          </button>
        </div>
      </div>

      {/* Summary Metrics */}
      <div className="attribution-summary">
        <MetricCard
          title="Total P&L"
          value={`$${totalPnl.toLocaleString(undefined, { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`}
          trend={totalPnl >= 0 ? 'up' : 'down'}
          icon="💰"
          color={totalPnl >= 0 ? 'success' : 'danger'}
        />
        <MetricCard
          title="Total Trades"
          value={totalTrades}
          icon="📊"
          color="info"
        />
        <MetricCard
          title="Active Strategies"
          value={attribution.byStrategy?.length || 0}
          icon="⚙️"
          color="primary"
        />
      </div>

      {/* Attribution by Strategy */}
      {attribution.byStrategy && attribution.byStrategy.length > 0 && (
        <div className="attribution-section">
          <h2>Attribution by Strategy</h2>
          <div className="attribution-charts">
            <div className="chart-container">
              <h3>P&L by Strategy</h3>
              <ResponsiveContainer width="100%" height={300}>
                <BarChart data={attribution.byStrategy}>
                  <CartesianGrid strokeDasharray="3 3" />
                  <XAxis dataKey="name" angle={-45} textAnchor="end" height={100} />
                  <YAxis />
                  <Tooltip formatter={(value: number) => `$${value.toFixed(2)}`} />
                  <Bar dataKey="pnl" fill="#4caf50" />
                </BarChart>
              </ResponsiveContainer>
            </div>

            <div className="chart-container">
              <h3>P&L Distribution</h3>
              <ResponsiveContainer width="100%" height={300}>
                <PieChart>
                  <Pie
                    data={attribution.byStrategy}
                    dataKey="pnl"
                    nameKey="name"
                    cx="50%"
                    cy="50%"
                    outerRadius={100}
                    label={({ name, percent }) => `${name}: ${(percent * 100).toFixed(0)}%`}
                  >
                    {attribution.byStrategy.map((entry: any, index: number) => (
                      <Cell key={`cell-${index}`} fill={COLORS[index % COLORS.length]} />
                    ))}
                  </Pie>
                  <Tooltip formatter={(value: number) => `$${value.toFixed(2)}`} />
                </PieChart>
              </ResponsiveContainer>
            </div>
          </div>

          <div className="attribution-table">
            <table>
              <thead>
                <tr>
                  <th>Strategy</th>
                  <th>P&L</th>
                  <th>Trades</th>
                  <th>Exposure</th>
                  <th>% of Total</th>
                </tr>
              </thead>
              <tbody>
                {attribution.byStrategy.map((item: any, idx: number) => (
                  <tr key={idx}>
                    <td>{item.name}</td>
                    <td className={item.pnl >= 0 ? 'positive' : 'negative'}>
                      ${item.pnl.toFixed(2)}
                    </td>
                    <td>{item.trades}</td>
                    <td>${item.exposure.toFixed(2)}</td>
                    <td>{totalPnl !== 0 ? ((item.pnl / totalPnl) * 100).toFixed(1) : 0}%</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}
    </div>
  )
}