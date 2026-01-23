import React, { useEffect, useState } from 'react'
import { useParams, Link } from 'react-router-dom'
import { api } from '../services/api'
import { AreaChart, Area, LineChart, Line, XAxis, YAxis, CartesianGrid, Tooltip, ResponsiveContainer, BarChart, Bar } from 'recharts'
import MetricCard from '../components/shared/MetricCard'
import './PerformanceDeepDive.css'

export default function PerformanceDeepDive() {
  const { strategyName } = useParams<{ strategyName: string }>()
  const [performance, setPerformance] = useState<any>(null)
  const [equityCurve, setEquityCurve] = useState<any[]>([])
  const [tradeDistribution, setTradeDistribution] = useState<any[]>([])
  const [regimePerformance, setRegimePerformance] = useState<any[]>([])
  const [rollingMetrics, setRollingMetrics] = useState<any[]>([])
  const [loading, setLoading] = useState(true)

  useEffect(() => {
    if (strategyName) {
      loadPerformanceData()
    }
  }, [strategyName])

  async function loadPerformanceData() {
    try {
      setLoading(true)
      
      const [
        perfHistory,
        signalLifecycle,
        regimeData,
        liveStatus,
        health,
      ] = await Promise.all([
        api.getStrategyPerformanceHistory(strategyName!, { interval: 'day', days_back: 30 }),
        api.getStrategySignalLifecycle(strategyName!, { days_back: 30, limit: 100 }),
        api.getStrategyRegimePerformance(strategyName!),
        api.getStrategyLiveStatus(strategyName!),
        api.getStrategyHealth(strategyName!),
      ])

      // Build equity curve from performance history
      if (perfHistory && perfHistory.length > 0) {
        let cumulativePnl = 0
        const curve = perfHistory.map((point: any) => {
          cumulativePnl += point.pnl || 0
          return {
            date: point.timestamp || point.date,
            equity: cumulativePnl,
            drawdown: point.drawdown || 0,
          }
        })
        setEquityCurve(curve)
      }

      // Build trade distribution
      if (signalLifecycle && signalLifecycle.length > 0) {
        const wins = signalLifecycle.filter((s: any) => s.outcome === 'win' || s.pnl > 0).length
        const losses = signalLifecycle.filter((s: any) => s.outcome === 'loss' || s.pnl < 0).length
        const pending = signalLifecycle.filter((s: any) => !s.outcome && s.pnl === null).length
        
        setTradeDistribution([
          { name: 'Wins', value: wins, color: '#28a745' },
          { name: 'Losses', value: losses, color: '#f44336' },
          { name: 'Pending', value: pending, color: '#ffc107' },
        ])
      }

      // Regime performance
      if (regimeData) {
        setRegimePerformance(regimeData)
      }

      // Rolling metrics (simulated from performance history)
      if (perfHistory && perfHistory.length > 0) {
        const rolling = perfHistory.map((point: any, idx: number) => ({
          date: point.timestamp || point.date,
          sharpe: point.sharpe || 0,
          winRate: point.win_rate || 0,
        }))
        setRollingMetrics(rolling)
      }

      setPerformance({
        liveStatus,
        health,
        totalSignals: signalLifecycle?.length || 0,
        totalPnl: perfHistory?.reduce((sum: number, p: any) => sum + (p.pnl || 0), 0) || 0,
      })

      setLoading(false)
    } catch (err) {
      console.error('[PerformanceDeepDive] Load error:', err)
      setLoading(false)
    }
  }

  if (loading) {
    return <div className="page"><div className="loading">Loading performance data...</div></div>
  }

  if (!strategyName) {
    return <div className="page"><div className="error">Strategy name required</div></div>
  }

  const totalPnl = performance?.totalPnl || 0
  const winRate = tradeDistribution.length > 0
    ? (tradeDistribution.find(d => d.name === 'Wins')?.value || 0) /
      (tradeDistribution.reduce((sum, d) => sum + (d.name !== 'Pending' ? d.value : 0), 0) || 1)
    : 0

  return (
    <div className="performance-deepdive">
      <div className="deepdive-header">
        <div>
          <h1>{strategyName}</h1>
          <p className="strategy-subtitle">Performance Deep Dive</p>
        </div>
        <div className="header-actions">
          <Link to={`/strategies/${strategyName}`} className="btn-secondary">
            View Dashboard
          </Link>
          <Link to={`/strategies/${strategyName}/signals`} className="btn-secondary">
            View Signals
          </Link>
        </div>
      </div>

      {/* Key Metrics */}
      <div className="deepdive-metrics">
        <MetricCard
          title="Total P&L"
          value={`$${totalPnl.toLocaleString(undefined, { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`}
          trend={totalPnl >= 0 ? 'up' : 'down'}
          icon="💰"
          color={totalPnl >= 0 ? 'success' : 'danger'}
        />
        <MetricCard
          title="Win Rate"
          value={`${(winRate * 100).toFixed(1)}%`}
          icon="📊"
          color="info"
        />
        <MetricCard
          title="Total Signals"
          value={performance?.totalSignals || 0}
          icon="📡"
          color="primary"
        />
        <MetricCard
          title="Status"
          value={performance?.health?.status || 'unknown'}
          icon="⚙️"
          color={performance?.health?.status === 'healthy' ? 'success' : 'warning'}
        />
      </div>

      {/* Equity Curve with Drawdown */}
      {equityCurve.length > 0 && (
        <div className="deepdive-section">
          <h2>Equity Curve & Drawdown</h2>
          <ResponsiveContainer width="100%" height={400}>
            <AreaChart data={equityCurve}>
              <defs>
                <linearGradient id="equityGradient" x1="0" y1="0" x2="0" y2="1">
                  <stop offset="5%" stopColor="#4caf50" stopOpacity={0.3}/>
                  <stop offset="95%" stopColor="#4caf50" stopOpacity={0}/>
                </linearGradient>
                <linearGradient id="drawdownGradient" x1="0" y1="0" x2="0" y2="1">
                  <stop offset="5%" stopColor="#f44336" stopOpacity={0.3}/>
                  <stop offset="95%" stopColor="#f44336" stopOpacity={0}/>
                </linearGradient>
              </defs>
              <CartesianGrid strokeDasharray="3 3" />
              <XAxis dataKey="date" />
              <YAxis yAxisId="left" />
              <YAxis yAxisId="right" orientation="right" />
              <Tooltip formatter={(value: number) => `$${value.toFixed(2)}`} />
              <Area
                yAxisId="left"
                type="monotone"
                dataKey="equity"
                stroke="#4caf50"
                fillOpacity={1}
                fill="url(#equityGradient)"
              />
              <Area
                yAxisId="right"
                type="monotone"
                dataKey="drawdown"
                stroke="#f44336"
                fillOpacity={1}
                fill="url(#drawdownGradient)"
              />
            </AreaChart>
          </ResponsiveContainer>
        </div>
      )}

      {/* Trade Distribution */}
      {tradeDistribution.length > 0 && (
        <div className="deepdive-section">
          <h2>Trade Distribution</h2>
          <div className="distribution-grid">
            <div className="distribution-chart">
              <ResponsiveContainer width="100%" height={300}>
                <BarChart data={tradeDistribution}>
                  <CartesianGrid strokeDasharray="3 3" />
                  <XAxis dataKey="name" />
                  <YAxis />
                  <Tooltip />
                  <Bar dataKey="value" fill="#4caf50">
                    {tradeDistribution.map((entry, index) => (
                      <Cell key={`cell-${index}`} fill={entry.color} />
                    ))}
                  </Bar>
                </BarChart>
              </ResponsiveContainer>
            </div>
            <div className="distribution-stats">
              {tradeDistribution.map((item, idx) => (
                <div key={idx} className="distribution-item">
                  <div className="distribution-label">{item.name}</div>
                  <div className="distribution-value" style={{ color: item.color }}>
                    {item.value}
                  </div>
                </div>
              ))}
            </div>
          </div>
        </div>
      )}

      {/* Regime Performance */}
      {regimePerformance.length > 0 && (
        <div className="deepdive-section">
          <h2>Performance by Market Regime</h2>
          <ResponsiveContainer width="100%" height={300}>
            <BarChart data={regimePerformance}>
              <CartesianGrid strokeDasharray="3 3" />
              <XAxis dataKey="regime" />
              <YAxis />
              <Tooltip formatter={(value: number) => `$${value.toFixed(2)}`} />
              <Bar dataKey="pnl" fill="#4caf50" />
              <Bar dataKey="win_rate" fill="#2196F3" />
            </BarChart>
          </ResponsiveContainer>
        </div>
      )}

      {/* Rolling Metrics */}
      {rollingMetrics.length > 0 && (
        <div className="deepdive-section">
          <h2>Rolling Metrics</h2>
          <ResponsiveContainer width="100%" height={300}>
            <LineChart data={rollingMetrics}>
              <CartesianGrid strokeDasharray="3 3" />
              <XAxis dataKey="date" />
              <YAxis yAxisId="left" />
              <YAxis yAxisId="right" orientation="right" />
              <Tooltip />
              <Line
                yAxisId="left"
                type="monotone"
                dataKey="sharpe"
                stroke="#4caf50"
                name="Sharpe Ratio"
              />
              <Line
                yAxisId="right"
                type="monotone"
                dataKey="winRate"
                stroke="#2196F3"
                name="Win Rate"
              />
            </LineChart>
          </ResponsiveContainer>
        </div>
      )}
    </div>
  )
}