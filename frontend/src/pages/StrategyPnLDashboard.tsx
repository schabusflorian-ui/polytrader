import { useState, useMemo } from 'react'
import { useQuery } from '@tanstack/react-query'
import { api } from '../services/api'
import EquityCurve from '../components/charts/EquityCurve'
import {
  LineChart,
  Line,
  BarChart,
  Bar,
  XAxis,
  YAxis,
  CartesianGrid,
  Tooltip,
  ResponsiveContainer,
  Legend,
  Cell,
  ReferenceLine,
} from 'recharts'
import './StrategyPnLDashboard.css'

interface StrategyPerformance {
  strategy_name: string
  total_bets: number
  wins: number
  losses: number
  win_rate: number
  net_profit: number
}

interface HistoryPoint {
  date: string
  count: number
  wins: number
  losses: number
  win_rate: number
  interval_pnl: number
  cumulative_pnl: number
}

type TimeRange = '7d' | '30d' | '90d' | '180d' | '365d'

const TIME_RANGE_MAP: Record<TimeRange, number> = {
  '7d': 7,
  '30d': 30,
  '90d': 90,
  '180d': 180,
  '365d': 365,
}

const COLORS = [
  '#2196f3', // Blue
  '#4caf50', // Green
  '#ff9800', // Orange
  '#9c27b0', // Purple
  '#f44336', // Red
  '#00bcd4', // Cyan
  '#ffeb3b', // Yellow
  '#e91e63', // Pink
]

function StrategyPnLDashboard() {
  const [timeRange, setTimeRange] = useState<TimeRange>('30d')
  const [selectedStrategies, setSelectedStrategies] = useState<string[]>([])
  const [showDrawdown, setShowDrawdown] = useState(true)

  // Fetch bet performance summary for strategy breakdown
  const { data: summary, isLoading: loadingSummary } = useQuery({
    queryKey: ['betPerformanceSummary', TIME_RANGE_MAP[timeRange]],
    queryFn: () => api.getBetPerformanceSummary(undefined, undefined, TIME_RANGE_MAP[timeRange]),
    refetchInterval: 60000,
  })

  // Fetch overall bet history for cumulative P&L
  const { data: overallHistory = [], isLoading: loadingHistory } = useQuery({
    queryKey: ['betHistory', timeRange],
    queryFn: () => api.getBetPerformanceHistory(undefined, TIME_RANGE_MAP[timeRange], 'day'),
    refetchInterval: 60000,
  })

  // Get unique strategies from summary
  const strategies = useMemo(() => {
    if (!summary?.by_strategy) return []
    return Object.entries(summary.by_strategy).map(([name, data]: [string, any]) => ({
      strategy_name: name,
      ...data,
    })) as StrategyPerformance[]
  }, [summary])

  // Auto-select top strategies if none selected
  const activeStrategies = useMemo(() => {
    if (selectedStrategies.length > 0) return selectedStrategies
    // Auto-select top 5 by net profit
    return strategies
      .sort((a, b) => b.net_profit - a.net_profit)
      .slice(0, 5)
      .map(s => s.strategy_name)
  }, [selectedStrategies, strategies])

  // Fetch per-strategy history for selected strategies
  const strategyHistories = useQuery({
    queryKey: ['strategyHistories', activeStrategies, timeRange],
    queryFn: async () => {
      const results: Record<string, HistoryPoint[]> = {}
      for (const name of activeStrategies) {
        try {
          const history = await api.getBetPerformanceHistory(name, TIME_RANGE_MAP[timeRange], 'day')
          results[name] = history
        } catch (e) {
          results[name] = []
        }
      }
      return results
    },
    enabled: activeStrategies.length > 0,
  })

  // Prepare combined chart data
  const combinedChartData = useMemo(() => {
    if (!strategyHistories.data) return []

    // Get all unique dates
    const allDates = new Set<string>()
    Object.values(strategyHistories.data).forEach(history => {
      history.forEach(point => allDates.add(point.date))
    })

    // Build combined data
    const sortedDates = Array.from(allDates).sort()
    const cumulatives: Record<string, number> = {}

    return sortedDates.map(date => {
      const point: any = { date }

      activeStrategies.forEach(name => {
        const history = strategyHistories.data[name] || []
        const dayData = history.find(h => h.date === date)

        if (dayData) {
          cumulatives[name] = dayData.cumulative_pnl
        }
        point[name] = cumulatives[name] || 0
      })

      return point
    })
  }, [strategyHistories.data, activeStrategies])

  // Calculate drawdown data
  const drawdownData = useMemo(() => {
    if (overallHistory.length === 0) return []

    let peak = 0
    return overallHistory.map((point: HistoryPoint) => {
      peak = Math.max(peak, point.cumulative_pnl)
      const drawdown = peak > 0 ? ((peak - point.cumulative_pnl) / peak) * 100 : 0
      return {
        date: point.date,
        cumulative_pnl: point.cumulative_pnl,
        drawdown: drawdown,
        peak,
      }
    })
  }, [overallHistory])

  // Calculate rolling metrics
  const rollingMetrics = useMemo(() => {
    if (overallHistory.length < 7) return null

    const last7Days = overallHistory.slice(-7)
    const last30Days = overallHistory.slice(-30)

    const calcMetrics = (data: HistoryPoint[]) => {
      const totalBets = data.reduce((sum, d) => sum + d.count, 0)
      const totalWins = data.reduce((sum, d) => sum + d.wins, 0)
      const pnl = data.reduce((sum, d) => sum + d.interval_pnl, 0)
      return {
        bets: totalBets,
        wins: totalWins,
        winRate: totalBets > 0 ? (totalWins / totalBets) * 100 : 0,
        pnl,
      }
    }

    return {
      last7: calcMetrics(last7Days),
      last30: calcMetrics(last30Days),
    }
  }, [overallHistory])

  // Strategy performance metrics
  const strategyMetrics = useMemo(() => {
    return strategies
      .filter(s => activeStrategies.includes(s.strategy_name))
      .sort((a, b) => b.net_profit - a.net_profit)
      .map((s, idx) => ({
        ...s,
        color: COLORS[idx % COLORS.length],
        roi: s.total_bets > 0 ? (s.net_profit / s.total_bets) * 100 : 0,
      }))
  }, [strategies, activeStrategies])

  // Daily P&L bar chart data
  const dailyPnLData = useMemo(() => {
    return overallHistory.slice(-30).map((point: HistoryPoint) => ({
      date: point.date.substring(5), // MM-DD format
      pnl: point.interval_pnl,
      isPositive: point.interval_pnl >= 0,
    }))
  }, [overallHistory])

  const toggleStrategy = (name: string) => {
    setSelectedStrategies(prev => {
      if (prev.includes(name)) {
        return prev.filter(s => s !== name)
      }
      if (prev.length >= 8) return prev // Max 8 strategies
      return [...prev, name]
    })
  }

  const isLoading = loadingSummary || loadingHistory

  if (isLoading) {
    return (
      <div className="page strategy-pnl-dashboard">
        <h1>Strategy P&L Dashboard</h1>
        <p>Loading performance data...</p>
      </div>
    )
  }

  return (
    <div className="page strategy-pnl-dashboard">
      <h1>Strategy P&L Dashboard</h1>
      <p className="subtitle">Multi-strategy equity curves and performance attribution</p>

      {/* Controls */}
      <div className="dashboard-controls">
        <div className="time-range-selector">
          <label>Time Range:</label>
          <div className="range-buttons">
            {Object.keys(TIME_RANGE_MAP).map(range => (
              <button
                key={range}
                className={timeRange === range ? 'active' : ''}
                onClick={() => setTimeRange(range as TimeRange)}
              >
                {range}
              </button>
            ))}
          </div>
        </div>
        <div className="toggle-control">
          <label>
            <input
              type="checkbox"
              checked={showDrawdown}
              onChange={(e) => setShowDrawdown(e.target.checked)}
            />
            Show Drawdown
          </label>
        </div>
      </div>

      {/* Summary Metrics */}
      {summary && (
        <div className="pnl-metrics-row">
          <div className="metric-card">
            <div className={`metric-value ${summary.net_profit >= 0 ? 'positive' : 'negative'}`}>
              ${summary.net_profit.toFixed(2)}
            </div>
            <div className="metric-label">Net P&L</div>
          </div>
          <div className="metric-card">
            <div className={`metric-value ${summary.roi >= 0 ? 'positive' : 'negative'}`}>
              {summary.roi.toFixed(2)}%
            </div>
            <div className="metric-label">ROI</div>
          </div>
          <div className="metric-card">
            <div className={`metric-value ${summary.win_rate >= 0.5 ? 'positive' : 'warning'}`}>
              {(summary.win_rate * 100).toFixed(1)}%
            </div>
            <div className="metric-label">Win Rate</div>
          </div>
          <div className="metric-card">
            <div className={`metric-value ${summary.profit_factor >= 1.5 ? 'positive' : 'warning'}`}>
              {summary.profit_factor.toFixed(2)}
            </div>
            <div className="metric-label">Profit Factor</div>
          </div>
          <div className="metric-card">
            <div className="metric-value">{summary.total_bets.toLocaleString()}</div>
            <div className="metric-label">Total Bets</div>
          </div>
          <div className="metric-card">
            <div className="metric-value">{Object.keys(summary.by_strategy || {}).length}</div>
            <div className="metric-label">Active Strategies</div>
          </div>
        </div>
      )}

      {/* Rolling Metrics */}
      {rollingMetrics && (
        <div className="rolling-metrics-card">
          <h3>Rolling Performance</h3>
          <div className="rolling-metrics-grid">
            <div className="rolling-period">
              <span className="period-label">Last 7 Days</span>
              <div className="period-metrics">
                <span className={rollingMetrics.last7.pnl >= 0 ? 'positive' : 'negative'}>
                  ${rollingMetrics.last7.pnl.toFixed(2)} P&L
                </span>
                <span>{rollingMetrics.last7.winRate.toFixed(1)}% Win Rate</span>
                <span>{rollingMetrics.last7.bets} Bets</span>
              </div>
            </div>
            <div className="rolling-period">
              <span className="period-label">Last 30 Days</span>
              <div className="period-metrics">
                <span className={rollingMetrics.last30.pnl >= 0 ? 'positive' : 'negative'}>
                  ${rollingMetrics.last30.pnl.toFixed(2)} P&L
                </span>
                <span>{rollingMetrics.last30.winRate.toFixed(1)}% Win Rate</span>
                <span>{rollingMetrics.last30.bets} Bets</span>
              </div>
            </div>
          </div>
        </div>
      )}

      {/* Overall Equity Curve with Drawdown */}
      {overallHistory.length > 0 && (
        <div className="card">
          <EquityCurve
            data={overallHistory.map((h: HistoryPoint) => ({
              date: h.date,
              equity: h.cumulative_pnl,
              daily_pnl: h.interval_pnl,
            }))}
            title="Portfolio Equity Curve"
            height={350}
            showDrawdown={showDrawdown}
            showDailyPnL={true}
          />
        </div>
      )}

      {/* Strategy Selector */}
      <div className="card">
        <h3>Strategy Selection</h3>
        <p className="card-subtitle">Click to toggle strategies (max 8)</p>
        <div className="strategy-chips">
          {strategies.map((strategy, idx) => (
            <button
              key={strategy.strategy_name}
              className={`strategy-chip ${activeStrategies.includes(strategy.strategy_name) ? 'active' : ''}`}
              onClick={() => toggleStrategy(strategy.strategy_name)}
              style={{
                borderColor: activeStrategies.includes(strategy.strategy_name)
                  ? COLORS[activeStrategies.indexOf(strategy.strategy_name) % COLORS.length]
                  : undefined,
              }}
            >
              <span className="chip-name">{strategy.strategy_name.replace(/_/g, ' ')}</span>
              <span className={`chip-pnl ${strategy.net_profit >= 0 ? 'positive' : 'negative'}`}>
                ${strategy.net_profit.toFixed(2)}
              </span>
            </button>
          ))}
        </div>
      </div>

      {/* Multi-Strategy Equity Curves */}
      {combinedChartData.length > 0 && (
        <div className="card">
          <h3>Strategy Equity Curves</h3>
          <p className="card-subtitle">Cumulative P&L by strategy</p>
          <ResponsiveContainer width="100%" height={400}>
            <LineChart data={combinedChartData} margin={{ top: 20, right: 30, left: 20, bottom: 20 }}>
              <CartesianGrid strokeDasharray="3 3" opacity={0.3} />
              <XAxis
                dataKey="date"
                tick={{ fontSize: 11 }}
                tickFormatter={(value) => value.substring(5)}
              />
              <YAxis
                tickFormatter={(value) => `$${value.toFixed(0)}`}
                label={{ value: 'Cumulative P&L', angle: -90, position: 'insideLeft' }}
              />
              <Tooltip
                content={({ active, payload, label }: any) => {
                  if (active && payload && payload.length) {
                    return (
                      <div className="pnl-tooltip">
                        <p className="tooltip-date">{label}</p>
                        {payload.map((p: any, idx: number) => (
                          <p key={idx} style={{ color: p.color }}>
                            <span className="tooltip-label">{p.name.replace(/_/g, ' ')}:</span>{' '}
                            <span className={p.value >= 0 ? 'positive' : 'negative'}>
                              ${p.value.toFixed(2)}
                            </span>
                          </p>
                        ))}
                      </div>
                    )
                  }
                  return null
                }}
              />
              <Legend />
              <ReferenceLine y={0} stroke="#888" strokeDasharray="3 3" />
              {activeStrategies.map((name, idx) => (
                <Line
                  key={name}
                  type="monotone"
                  dataKey={name}
                  name={name.replace(/_/g, ' ')}
                  stroke={COLORS[idx % COLORS.length]}
                  strokeWidth={2}
                  dot={false}
                />
              ))}
            </LineChart>
          </ResponsiveContainer>
        </div>
      )}

      {/* Daily P&L Bar Chart */}
      {dailyPnLData.length > 0 && (
        <div className="card">
          <h3>Daily P&L (Last 30 Days)</h3>
          <ResponsiveContainer width="100%" height={200}>
            <BarChart data={dailyPnLData} margin={{ top: 20, right: 30, left: 20, bottom: 20 }}>
              <CartesianGrid strokeDasharray="3 3" opacity={0.3} />
              <XAxis dataKey="date" tick={{ fontSize: 10 }} />
              <YAxis tickFormatter={(value) => `$${value}`} />
              <Tooltip
                formatter={(value: number) => [`$${value.toFixed(2)}`, 'P&L']}
              />
              <ReferenceLine y={0} stroke="#888" />
              <Bar dataKey="pnl">
                {dailyPnLData.map((entry, index) => (
                  <Cell
                    key={`cell-${index}`}
                    fill={entry.isPositive ? '#4caf50' : '#f44336'}
                  />
                ))}
              </Bar>
            </BarChart>
          </ResponsiveContainer>
        </div>
      )}

      {/* Strategy Performance Table */}
      <div className="card">
        <h3>Strategy Performance Breakdown</h3>
        <table className="pnl-table">
          <thead>
            <tr>
              <th></th>
              <th>Strategy</th>
              <th>Bets</th>
              <th>Wins</th>
              <th>Losses</th>
              <th>Win Rate</th>
              <th>Net P&L</th>
              <th>Avg P&L/Bet</th>
            </tr>
          </thead>
          <tbody>
            {strategyMetrics.map(s => (
              <tr key={s.strategy_name}>
                <td>
                  <span
                    className="color-indicator"
                    style={{ backgroundColor: s.color }}
                  />
                </td>
                <td>{s.strategy_name.replace(/_/g, ' ')}</td>
                <td>{s.total_bets.toLocaleString()}</td>
                <td className="positive">{s.wins.toLocaleString()}</td>
                <td className="negative">{s.losses.toLocaleString()}</td>
                <td className={s.win_rate >= 0.5 ? 'positive' : 'warning'}>
                  {(s.win_rate * 100).toFixed(1)}%
                </td>
                <td className={s.net_profit >= 0 ? 'positive' : 'negative'}>
                  ${s.net_profit.toFixed(2)}
                </td>
                <td className={s.roi >= 0 ? 'positive' : 'negative'}>
                  ${s.roi.toFixed(2)}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>

      {/* Drawdown Analysis */}
      {showDrawdown && drawdownData.length > 0 && (
        <div className="card">
          <h3>Drawdown Analysis</h3>
          <ResponsiveContainer width="100%" height={200}>
            <LineChart data={drawdownData} margin={{ top: 20, right: 30, left: 20, bottom: 20 }}>
              <CartesianGrid strokeDasharray="3 3" opacity={0.3} />
              <XAxis
                dataKey="date"
                tick={{ fontSize: 11 }}
                tickFormatter={(value) => value.substring(5)}
              />
              <YAxis
                domain={[0, 'auto']}
                tickFormatter={(value) => `${value.toFixed(0)}%`}
                label={{ value: 'Drawdown %', angle: -90, position: 'insideLeft' }}
              />
              <Tooltip
                formatter={(value: number) => [`${value.toFixed(2)}%`, 'Drawdown']}
              />
              <Line
                type="monotone"
                dataKey="drawdown"
                stroke="#f44336"
                fill="#f44336"
                fillOpacity={0.2}
                strokeWidth={2}
                dot={false}
              />
            </LineChart>
          </ResponsiveContainer>
          <div className="drawdown-stats">
            <div className="stat-item">
              <span className="stat-label">Current Drawdown</span>
              <span className="stat-value negative">
                {drawdownData.length > 0 ? drawdownData[drawdownData.length - 1].drawdown.toFixed(2) : 0}%
              </span>
            </div>
            <div className="stat-item">
              <span className="stat-label">Max Drawdown</span>
              <span className="stat-value negative">
                {Math.max(...drawdownData.map(d => d.drawdown)).toFixed(2)}%
              </span>
            </div>
            <div className="stat-item">
              <span className="stat-label">Peak P&L</span>
              <span className="stat-value positive">
                ${Math.max(...drawdownData.map(d => d.peak)).toFixed(2)}
              </span>
            </div>
          </div>
        </div>
      )}
    </div>
  )
}

export default StrategyPnLDashboard
