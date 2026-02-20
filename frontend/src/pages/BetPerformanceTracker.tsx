import { useState, useMemo } from 'react'
import { useQuery } from '@tanstack/react-query'
import {
  LineChart,
  Line,
  AreaChart,
  Area,
  PieChart,
  Pie,
  Cell,
  XAxis,
  YAxis,
  CartesianGrid,
  Tooltip,
  Legend,
  ResponsiveContainer,
  ReferenceLine,
} from 'recharts'
import { api } from '../services/api'
import EquityCurve from '../components/charts/EquityCurve'
import './BetPerformanceTracker.css'

interface BetResult {
  bet_id: string
  market_id: string
  bet_size: number
  bet_price: number
  outcome: boolean
  profit_loss: number
  category: string | null
  strategy_name: string | null
  bet_timestamp: string
  resolution_timestamp: string
  days_to_resolution: number | null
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

const COLORS = ['#2196f3', '#4caf50', '#ff9800', '#9c27b0', '#f44336', '#00bcd4', '#ffeb3b', '#e91e63']

function BetPerformanceTracker() {
  const [timeRange, setTimeRange] = useState<TimeRange>('30d')
  const [selectedStrategy, setSelectedStrategy] = useState<string | null>(null)

  // Fetch bet performance summary
  const { data: summary, isLoading: loadingSummary } = useQuery({
    queryKey: ['betPerformanceSummary', TIME_RANGE_MAP[timeRange]],
    queryFn: () => api.getBetPerformanceSummary(undefined, undefined, TIME_RANGE_MAP[timeRange]),
    refetchInterval: 60000,
  })

  // Fetch bet history
  const { data: history = [], isLoading: loadingHistory } = useQuery({
    queryKey: ['betHistory', timeRange],
    queryFn: () => api.getBetPerformanceHistory(undefined, TIME_RANGE_MAP[timeRange], 'day'),
    refetchInterval: 60000,
  })

  // Fetch recent bets for detail view
  const { data: recentBets = [] } = useQuery({
    queryKey: ['recentBets', selectedStrategy],
    queryFn: () => api.getRecentBets(50, selectedStrategy || undefined, false),
    enabled: true,
  })

  // Calculate drawdown data
  const drawdownData = useMemo(() => {
    if (history.length === 0) return []

    let peak = 0
    let maxDrawdown = 0
    let maxDrawdownDate = ''

    return history.map((point: HistoryPoint) => {
      peak = Math.max(peak, point.cumulative_pnl)
      const drawdown = peak > 0 ? ((peak - point.cumulative_pnl) / peak) * 100 : 0
      const drawdownAmount = peak - point.cumulative_pnl

      if (drawdown > maxDrawdown) {
        maxDrawdown = drawdown
        maxDrawdownDate = point.date
      }

      return {
        date: point.date,
        cumulative_pnl: point.cumulative_pnl,
        drawdown,
        drawdownAmount,
        peak,
      }
    })
  }, [history])

  // Calculate rolling win rate (7-day)
  const rollingWinRateData = useMemo(() => {
    if (history.length < 7) return []

    return history.slice(6).map((_, idx) => {
      const window = history.slice(idx, idx + 7)
      const totalBets = window.reduce((sum, d) => sum + d.count, 0)
      const totalWins = window.reduce((sum, d) => sum + d.wins, 0)
      const winRate = totalBets > 0 ? (totalWins / totalBets) * 100 : 0

      return {
        date: history[idx + 6].date,
        rollingWinRate: winRate,
        count: totalBets,
      }
    })
  }, [history])

  // Detect edge decay (win rate declining trend)
  const edgeDecayAlert = useMemo(() => {
    if (rollingWinRateData.length < 14) return null

    const recent7 = rollingWinRateData.slice(-7)
    const previous7 = rollingWinRateData.slice(-14, -7)

    const avgRecent = recent7.reduce((sum, d) => sum + d.rollingWinRate, 0) / 7
    const avgPrevious = previous7.reduce((sum, d) => sum + d.rollingWinRate, 0) / 7

    const decline = avgPrevious - avgRecent

    if (decline > 5) {
      return {
        severity: 'high',
        message: `Win rate declined ${decline.toFixed(1)}% in the last week`,
        avgRecent: avgRecent.toFixed(1),
        avgPrevious: avgPrevious.toFixed(1),
      }
    } else if (decline > 2) {
      return {
        severity: 'medium',
        message: `Win rate declined ${decline.toFixed(1)}% in the last week`,
        avgRecent: avgRecent.toFixed(1),
        avgPrevious: avgPrevious.toFixed(1),
      }
    }

    return null
  }, [rollingWinRateData])

  // Calculate performance metrics
  const performanceMetrics = useMemo(() => {
    if (!summary || history.length === 0) return null

    const latestDrawdown = drawdownData.length > 0 ? drawdownData[drawdownData.length - 1] : null
    const maxDrawdown = Math.max(...drawdownData.map(d => d.drawdown), 0)

    // Calculate streak
    let currentStreak = 0
    let maxWinStreak = 0
    let maxLossStreak = 0
    let tempStreak = 0
    let lastResult: boolean | null = null

    recentBets.forEach((bet: BetResult) => {
      if (lastResult === null || bet.outcome === lastResult) {
        tempStreak++
      } else {
        if (lastResult) maxWinStreak = Math.max(maxWinStreak, tempStreak)
        else maxLossStreak = Math.max(maxLossStreak, tempStreak)
        tempStreak = 1
      }
      lastResult = bet.outcome
    })

    if (lastResult !== null) {
      if (lastResult) maxWinStreak = Math.max(maxWinStreak, tempStreak)
      else maxLossStreak = Math.max(maxLossStreak, tempStreak)
      currentStreak = tempStreak
    }

    return {
      currentDrawdown: latestDrawdown?.drawdown || 0,
      maxDrawdown,
      currentStreak,
      currentStreakType: lastResult ? 'win' : 'loss',
      maxWinStreak,
      maxLossStreak,
      avgBetSize: recentBets.length > 0
        ? recentBets.reduce((sum: number, b: BetResult) => sum + b.bet_size, 0) / recentBets.length
        : 0,
      avgDaysToResolution: recentBets.filter((b: BetResult) => b.days_to_resolution).length > 0
        ? recentBets.filter((b: BetResult) => b.days_to_resolution)
            .reduce((sum: number, b: BetResult) => sum + (b.days_to_resolution || 0), 0) /
          recentBets.filter((b: BetResult) => b.days_to_resolution).length
        : 0,
    }
  }, [summary, history, drawdownData, recentBets])

  // Strategy breakdown for pie chart and table
  const strategyData = useMemo(() => {
    if (!summary?.by_strategy) return []
    return Object.entries(summary.by_strategy)
      .map(([name, data]: [string, any], idx) => ({
        name: name.replace(/_/g, ' '),
        fullName: name,
        ...data,
        color: COLORS[idx % COLORS.length],
      }))
      .sort((a, b) => b.net_profit - a.net_profit)
  }, [summary])

  // Pie chart data
  const pieData = summary
    ? [
        { name: 'Wins', value: summary.winning_bets, color: '#4caf50' },
        { name: 'Losses', value: summary.losing_bets, color: '#f44336' },
      ]
    : []

  const isLoading = loadingSummary || loadingHistory

  if (isLoading) {
    return (
      <div className="page bet-performance-tracker">
        <h1>Bet Performance Tracker</h1>
        <p>Loading bet data...</p>
      </div>
    )
  }

  return (
    <div className="page bet-performance-tracker">
      <h1>Bet Performance Tracker</h1>
      <p className="subtitle">Win/loss analysis, drawdown tracking, and edge decay detection</p>

      {/* Time Range Selector */}
      <div className="time-range-selector">
        <label>Time Range:</label>
        <div className="range-buttons">
          {Object.keys(TIME_RANGE_MAP).map((range) => (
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

      {/* Edge Decay Alert */}
      {edgeDecayAlert && (
        <div className={`alert alert-${edgeDecayAlert.severity}`}>
          <div className="alert-icon">!</div>
          <div className="alert-content">
            <strong>Edge Decay Detected</strong>
            <p>{edgeDecayAlert.message}</p>
            <span className="alert-detail">
              Previous avg: {edgeDecayAlert.avgPrevious}% → Recent avg: {edgeDecayAlert.avgRecent}%
            </span>
          </div>
        </div>
      )}

      {/* Summary Metrics */}
      {summary && (
        <div className="metrics-grid">
          <div className="metric-card">
            <div className="metric-value">{summary.total_bets.toLocaleString()}</div>
            <div className="metric-label">Total Bets</div>
          </div>
          <div className="metric-card">
            <div className={`metric-value ${summary.win_rate >= 0.5 ? 'positive' : 'warning'}`}>
              {(summary.win_rate * 100).toFixed(1)}%
            </div>
            <div className="metric-label">Win Rate</div>
          </div>
          <div className="metric-card">
            <div className={`metric-value ${summary.net_profit >= 0 ? 'positive' : 'negative'}`}>
              ${summary.net_profit.toFixed(2)}
            </div>
            <div className="metric-label">Net Profit</div>
          </div>
          <div className="metric-card">
            <div className={`metric-value ${summary.roi >= 0 ? 'positive' : 'negative'}`}>
              {summary.roi.toFixed(2)}%
            </div>
            <div className="metric-label">ROI</div>
          </div>
          <div className="metric-card">
            <div className={`metric-value ${summary.profit_factor >= 1.5 ? 'positive' : 'warning'}`}>
              {summary.profit_factor.toFixed(2)}
            </div>
            <div className="metric-label">Profit Factor</div>
          </div>
          {performanceMetrics && (
            <>
              <div className="metric-card">
                <div className={`metric-value ${performanceMetrics.currentDrawdown < 10 ? '' : 'negative'}`}>
                  {performanceMetrics.currentDrawdown.toFixed(1)}%
                </div>
                <div className="metric-label">Current Drawdown</div>
              </div>
              <div className="metric-card">
                <div className="metric-value negative">{performanceMetrics.maxDrawdown.toFixed(1)}%</div>
                <div className="metric-label">Max Drawdown</div>
              </div>
              <div className="metric-card">
                <div
                  className={`metric-value ${performanceMetrics.currentStreakType === 'win' ? 'positive' : 'negative'}`}
                >
                  {performanceMetrics.currentStreak} {performanceMetrics.currentStreakType === 'win' ? 'W' : 'L'}
                </div>
                <div className="metric-label">Current Streak</div>
              </div>
            </>
          )}
        </div>
      )}

      {/* Equity Curve with Drawdown */}
      {history.length > 0 && (
        <div className="card">
          <EquityCurve
            data={history.map((h: HistoryPoint) => ({
              date: h.date,
              equity: h.cumulative_pnl,
              daily_pnl: h.interval_pnl,
            }))}
            title="Portfolio Equity Curve"
            height={350}
            showDrawdown={true}
            showDailyPnL={true}
          />
        </div>
      )}

      {/* Two Column Layout */}
      <div className="two-column-grid">
        {/* Win/Loss Pie Chart */}
        <div className="card">
          <h3>Win/Loss Distribution</h3>
          <ResponsiveContainer width="100%" height={250}>
            <PieChart>
              <Pie data={pieData} dataKey="value" nameKey="name" cx="50%" cy="50%" outerRadius={80} label>
                {pieData.map((entry, index) => (
                  <Cell key={`cell-${index}`} fill={entry.color} />
                ))}
              </Pie>
              <Tooltip />
              <Legend />
            </PieChart>
          </ResponsiveContainer>
          {summary && (
            <div className="pie-stats">
              <span className="positive">{summary.winning_bets} Wins</span>
              <span className="negative">{summary.losing_bets} Losses</span>
            </div>
          )}
        </div>

        {/* Rolling Win Rate */}
        {rollingWinRateData.length > 0 && (
          <div className="card">
            <h3>Rolling Win Rate (7-day)</h3>
            <ResponsiveContainer width="100%" height={250}>
              <LineChart data={rollingWinRateData} margin={{ top: 20, right: 30, left: 20, bottom: 20 }}>
                <CartesianGrid strokeDasharray="3 3" opacity={0.3} />
                <XAxis dataKey="date" tick={{ fontSize: 10 }} tickFormatter={(v) => v.substring(5)} />
                <YAxis
                  domain={[0, 100]}
                  tickFormatter={(v) => `${v}%`}
                  label={{ value: 'Win Rate %', angle: -90, position: 'insideLeft' }}
                />
                <Tooltip formatter={(value: number) => [`${value.toFixed(1)}%`, 'Win Rate']} />
                <ReferenceLine y={50} stroke="#888" strokeDasharray="3 3" label="50%" />
                <Line
                  type="monotone"
                  dataKey="rollingWinRate"
                  stroke="#2196f3"
                  strokeWidth={2}
                  dot={false}
                  name="7-Day Win Rate"
                />
              </LineChart>
            </ResponsiveContainer>
          </div>
        )}
      </div>

      {/* Drawdown Chart */}
      {drawdownData.length > 0 && (
        <div className="card">
          <h3>Drawdown Analysis</h3>
          <ResponsiveContainer width="100%" height={200}>
            <AreaChart data={drawdownData} margin={{ top: 20, right: 30, left: 20, bottom: 20 }}>
              <CartesianGrid strokeDasharray="3 3" opacity={0.3} />
              <XAxis dataKey="date" tick={{ fontSize: 10 }} tickFormatter={(v) => v.substring(5)} />
              <YAxis
                domain={[0, 'auto']}
                tickFormatter={(v) => `${v.toFixed(0)}%`}
                label={{ value: 'Drawdown %', angle: -90, position: 'insideLeft' }}
              />
              <Tooltip
                content={({ active, payload, label }: any) => {
                  if (active && payload && payload.length) {
                    const d = payload[0].payload
                    return (
                      <div className="bet-tooltip">
                        <p className="tooltip-date">{label}</p>
                        <p>
                          <span className="tooltip-label">Drawdown:</span>{' '}
                          <span className="negative">{d.drawdown.toFixed(2)}%</span>
                        </p>
                        <p>
                          <span className="tooltip-label">From Peak:</span>{' '}
                          <span className="negative">-${d.drawdownAmount.toFixed(2)}</span>
                        </p>
                        <p>
                          <span className="tooltip-label">Peak P&L:</span> ${d.peak.toFixed(2)}
                        </p>
                      </div>
                    )
                  }
                  return null
                }}
              />
              <Area
                type="monotone"
                dataKey="drawdown"
                stroke="#f44336"
                fill="#f44336"
                fillOpacity={0.3}
                name="Drawdown %"
              />
            </AreaChart>
          </ResponsiveContainer>
        </div>
      )}

      {/* Strategy Performance Table */}
      {strategyData.length > 0 && (
        <div className="card">
          <h3>Performance by Strategy</h3>
          <table className="strategy-table">
            <thead>
              <tr>
                <th></th>
                <th>Strategy</th>
                <th>Bets</th>
                <th>Wins</th>
                <th>Losses</th>
                <th>Win Rate</th>
                <th>Net P&L</th>
                <th>Avg P&L</th>
              </tr>
            </thead>
            <tbody>
              {strategyData.map((s) => (
                <tr
                  key={s.fullName}
                  className={selectedStrategy === s.fullName ? 'selected' : ''}
                  onClick={() => setSelectedStrategy(selectedStrategy === s.fullName ? null : s.fullName)}
                >
                  <td>
                    <span className="color-indicator" style={{ backgroundColor: s.color }} />
                  </td>
                  <td>{s.name}</td>
                  <td>{s.total_bets.toLocaleString()}</td>
                  <td className="positive">{s.wins.toLocaleString()}</td>
                  <td className="negative">{s.losses.toLocaleString()}</td>
                  <td className={s.win_rate >= 0.5 ? 'positive' : 'warning'}>
                    {(s.win_rate * 100).toFixed(1)}%
                  </td>
                  <td className={s.net_profit >= 0 ? 'positive' : 'negative'}>
                    ${s.net_profit.toFixed(2)}
                  </td>
                  <td className={s.net_profit / s.total_bets >= 0 ? 'positive' : 'negative'}>
                    ${(s.net_profit / s.total_bets).toFixed(2)}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}

      {/* Recent Bets */}
      <div className="card">
        <h3>Recent Bets {selectedStrategy && `(${selectedStrategy.replace(/_/g, ' ')})`}</h3>
        {recentBets.length > 0 ? (
          <table className="bets-table">
            <thead>
              <tr>
                <th>Market</th>
                <th>Strategy</th>
                <th>Size</th>
                <th>Price</th>
                <th>Outcome</th>
                <th>P&L</th>
                <th>Days</th>
                <th>Resolved</th>
              </tr>
            </thead>
            <tbody>
              {recentBets.slice(0, 20).map((bet: BetResult) => (
                <tr key={bet.bet_id} className={bet.outcome ? 'win-row' : 'loss-row'}>
                  <td className="market-id">{bet.market_id.substring(0, 12)}...</td>
                  <td>{bet.strategy_name?.replace(/_/g, ' ') || '-'}</td>
                  <td>${bet.bet_size.toFixed(2)}</td>
                  <td>{(bet.bet_price * 100).toFixed(1)}%</td>
                  <td>
                    <span className={`badge ${bet.outcome ? 'badge-success' : 'badge-error'}`}>
                      {bet.outcome ? 'Won' : 'Lost'}
                    </span>
                  </td>
                  <td className={bet.profit_loss >= 0 ? 'positive' : 'negative'}>
                    ${bet.profit_loss.toFixed(2)}
                  </td>
                  <td>{bet.days_to_resolution || '-'}</td>
                  <td className="date-cell">{new Date(bet.resolution_timestamp).toLocaleDateString()}</td>
                </tr>
              ))}
            </tbody>
          </table>
        ) : (
          <p className="empty-state">No recent bets</p>
        )}
      </div>
    </div>
  )
}

export default BetPerformanceTracker
