import React, { useEffect, useState } from 'react'
import { useParams } from 'react-router-dom'
import { LineChart, Line, BarChart, Bar, XAxis, YAxis, CartesianGrid, Tooltip, Legend, ResponsiveContainer } from 'recharts'
import { api } from '../services/api'
import MetricCard from '../components/strategy/MetricCard'
import StrategyStatusBadge from '../components/strategy/StrategyStatusBadge'
import { formatCurrency, formatPercentage, formatTimeAgo, formatLatency } from '../utils/strategyMetrics'
import type { StrategyTimeSeriesPoint, RegimePerformance, ExecutionTimelinePoint, LiveStatus } from '../types/strategy'
import '../styles/strategy-dashboard.css'

export default function StrategyDashboard() {
  const { strategyName } = useParams<{ strategyName: string }>()
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)
  const [selectedTimeRange, setSelectedTimeRange] = useState<'1D' | '1W' | '1M' | '3M' | 'ALL'>('1W')
  
  // Data states
  const [liveStatus, setLiveStatus] = useState<LiveStatus | null>(null)
  const [performanceHistory, setPerformanceHistory] = useState<StrategyTimeSeriesPoint[]>([])
  const [regimePerformance, setRegimePerformance] = useState<RegimePerformance[]>([])
  const [executionTimeline, setExecutionTimeline] = useState<ExecutionTimelinePoint[]>([])

  useEffect(() => {
    if (!strategyName) return
    loadDashboardData()
    const interval = setInterval(loadDashboardData, 30000) // Auto-refresh every 30 seconds
    return () => clearInterval(interval)
  }, [strategyName, selectedTimeRange])

  const loadDashboardData = async () => {
    if (!strategyName) return
    
    try {
      setLoading(true)
      setError(null)

      const daysMap = { '1D': 1, '1W': 7, '1M': 30, '3M': 90, 'ALL': 365 }
      const daysBack = daysMap[selectedTimeRange]

      const [status, history, regime, timeline] = await Promise.all([
        api.getStrategyLiveStatus(strategyName),
        api.getStrategyPerformanceHistory(strategyName, { interval: 'day', days_back: daysBack }),
        api.getStrategyRegimePerformance(strategyName),
        api.getStrategyExecutionTimeline(strategyName, { days_back: 7, include_errors: true }),
      ])

      setLiveStatus(status)
      setPerformanceHistory(history)
      setRegimePerformance(regime)
      setExecutionTimeline(timeline.slice(0, 50)) // Limit to 50 most recent
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to load dashboard data')
    } finally {
      setLoading(false)
    }
  }

  if (loading && !liveStatus) {
    return (
      <div className="strategy-dashboard">
        <div className="loading-state">Loading strategy dashboard...</div>
      </div>
    )
  }

  if (error) {
    return (
      <div className="strategy-dashboard">
        <div className="error-state">Error: {error}</div>
      </div>
    )
  }

  if (!liveStatus) {
    return (
      <div className="strategy-dashboard">
        <div className="empty-state">No data available for strategy: {strategyName}</div>
      </div>
    )
  }

  return (
    <div className="strategy-dashboard">
      {/* Header */}
      <div className="strategy-dashboard__header">
        <div className="strategy-dashboard__title">
          <h1>{strategyName}</h1>
          <StrategyStatusBadge status={liveStatus.status} />
        </div>
        <div className="strategy-dashboard__subtitle">
          {liveStatus.last_execution && (
            <span>Last execution: {formatTimeAgo(liveStatus.last_execution)}</span>
          )}
          {liveStatus.circuit_breaker_active && (
            <span className="circuit-breaker-warning">⚠ Circuit Breaker Active</span>
          )}
        </div>
      </div>

      {/* Key Metrics Cards */}
      <div className="strategy-dashboard__metrics">
        <MetricCard
          label="Health Score"
          value={formatPercentage(liveStatus.health_score * 100, 0)}
          color={liveStatus.health_score > 0.8 ? '#22c55e' : liveStatus.health_score > 0.5 ? '#eab308' : '#ef4444'}
          icon="💚"
        />
        <MetricCard
          label="Active Signals"
          value={liveStatus.active_signals}
          icon="📊"
          color="#3b82f6"
        />
        <MetricCard
          label="Active Positions"
          value={liveStatus.active_positions}
          icon="📈"
          color="#8b5cf6"
        />
        <MetricCard
          label="Current P&L"
          value={formatCurrency(liveStatus.current_pnl)}
          color={liveStatus.current_pnl >= 0 ? '#22c55e' : '#ef4444'}
          icon="💰"
          trend={liveStatus.current_pnl >= 0 ? 'up' : 'down'}
        />
      </div>

      {/* Time Range Selector */}
      <div className="strategy-dashboard__time-selector">
        {(['1D', '1W', '1M', '3M', 'ALL'] as const).map((range) => (
          <button
            key={range}
            className={`time-selector-button ${selectedTimeRange === range ? 'active' : ''}`}
            onClick={() => setSelectedTimeRange(range)}
          >
            {range}
          </button>
        ))}
      </div>

      {/* Performance Chart */}
      <div className="strategy-dashboard__section">
        <h2>Performance History</h2>
        <div className="chart-container">
          <ResponsiveContainer width="100%" height={300}>
            <LineChart data={performanceHistory}>
              <CartesianGrid strokeDasharray="3 3" stroke="#374151" />
              <XAxis
                dataKey="timestamp"
                stroke="#9ca3af"
                tickFormatter={(value) => new Date(value).toLocaleDateString()}
              />
              <YAxis stroke="#9ca3af" />
              <Tooltip
                contentStyle={{ backgroundColor: '#1f2937', border: '1px solid #374151' }}
                labelFormatter={(value) => new Date(value).toLocaleString()}
              />
              <Legend />
              <Line
                type="monotone"
                dataKey="win_rate"
                stroke="#3b82f6"
                name="Win Rate"
                strokeWidth={2}
              />
              <Line
                type="monotone"
                dataKey="signals_count"
                stroke="#10b981"
                name="Signals"
                strokeWidth={2}
              />
            </LineChart>
          </ResponsiveContainer>
        </div>
      </div>

      {/* Market Regime Performance */}
      <div className="strategy-dashboard__section">
        <h2>Market Regime Performance</h2>
        <div className="chart-container">
          <ResponsiveContainer width="100%" height={250}>
            <BarChart data={regimePerformance} layout="vertical">
              <CartesianGrid strokeDasharray="3 3" stroke="#374151" />
              <XAxis type="number" stroke="#9ca3af" />
              <YAxis type="category" dataKey="regime" stroke="#9ca3af" width={120} />
              <Tooltip
                contentStyle={{ backgroundColor: '#1f2937', border: '1px solid #374151' }}
                formatter={(value: number) => formatPercentage(value, 1)}
              />
              <Bar dataKey="win_rate" fill="#3b82f6" name="Win Rate %" />
            </BarChart>
          </ResponsiveContainer>
        </div>
      </div>

      {/* Execution Timeline */}
      <div className="strategy-dashboard__section">
        <h2>Recent Executions</h2>
        <div className="execution-timeline">
          {executionTimeline.length === 0 ? (
            <div className="empty-state">No recent executions</div>
          ) : (
            <div className="timeline-list">
              {executionTimeline.map((execution, idx) => (
                <div
                  key={idx}
                  className={`timeline-item ${execution.success ? 'success' : 'error'}`}
                >
                  <div className="timeline-item__icon">
                    {execution.success ? '✓' : '✕'}
                  </div>
                  <div className="timeline-item__content">
                    <div className="timeline-item__time">
                      {formatTimeAgo(execution.timestamp)}
                    </div>
                    <div className="timeline-item__details">
                      {execution.success ? (
                        <>
                          <span>Execution successful</span>
                          <span className="separator">•</span>
                          <span>{formatLatency(execution.execution_time_ms)}</span>
                          {execution.signals_generated > 0 && (
                            <>
                              <span className="separator">•</span>
                              <span>{execution.signals_generated} signals</span>
                            </>
                          )}
                        </>
                      ) : (
                        <>
                          <span>Execution failed</span>
                          {execution.error_message && (
                            <>
                              <span className="separator">•</span>
                              <span className="error-message">{execution.error_message}</span>
                            </>
                          )}
                        </>
                      )}
                    </div>
                  </div>
                </div>
              ))}
            </div>
          )}
        </div>
      </div>
    </div>
  )
}
