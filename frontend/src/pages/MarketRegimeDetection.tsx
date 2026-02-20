import { useState, useMemo } from 'react'
import { useQuery } from '@tanstack/react-query'
import {
  AreaChart,
  Area,
  XAxis,
  YAxis,
  CartesianGrid,
  Tooltip,
  Legend,
  ResponsiveContainer,
  PieChart,
  Pie,
  Cell,
} from 'recharts'
import { api } from '../services/api'
import './MarketRegimeDetection.css'

// RegimeData type for API response
type RegimeData = {
  regime: string
  volatility: number
  stress_score: number
  confidence: number
  average_correlation: number
  description: string
  recommendations: string[]
  timestamp: string
}
// eslint-disable-next-line @typescript-eslint/no-unused-vars
const _regimeDataType: RegimeData | null = null

interface RegimeHistoryEntry {
  date: string
  regime: string
  volatility: number
  stress_score: number
}

interface RegimeTransition {
  date: string
  from_regime: string
  to_regime: string
  volatility_change: number
}

interface RegimePerformance {
  regime: string
  win_rate: number
  total_trades: number
  total_pnl: number
  avg_pnl: number
}

interface StrategyRegimeData {
  strategy_name: string
  performances: RegimePerformance[]
}

type TimeRange = '7d' | '30d' | '60d' | '90d'

const TIME_RANGE_MAP: Record<TimeRange, number> = {
  '7d': 7,
  '30d': 30,
  '60d': 60,
  '90d': 90,
}

const REGIME_COLORS: Record<string, string> = {
  normal: '#4caf50',
  trending: '#2196f3',
  mean_reverting: '#9c27b0',
  volatile: '#ff9800',
  high_volatility: '#ff5722',
  low_volatility: '#00bcd4',
  stress: '#ff5722',
  crisis: '#d32f2f',
}

const getRegimeColor = (regime: string) => {
  return REGIME_COLORS[regime.toLowerCase()] || '#9e9e9e'
}

function MarketRegimeDetection() {
  const [timeRange, setTimeRange] = useState<TimeRange>('30d')
  const [autoRefresh, setAutoRefresh] = useState(false)

  // Fetch current regime
  const { data: currentRegime, isLoading: loadingCurrent, refetch } = useQuery({
    queryKey: ['currentRegime'],
    queryFn: () => api.getCurrentRegime(),
    refetchInterval: autoRefresh ? 60000 : false,
  })

  // Fetch regime history
  const { data: historyData, isLoading: loadingHistory } = useQuery({
    queryKey: ['regimeHistory', TIME_RANGE_MAP[timeRange]],
    queryFn: () => api.getRegimeHistory(TIME_RANGE_MAP[timeRange], 24),
    refetchInterval: autoRefresh ? 60000 : false,
  })

  // Fetch regime transitions
  const { data: transitionsData } = useQuery({
    queryKey: ['regimeTransitions', TIME_RANGE_MAP[timeRange]],
    queryFn: () => api.getRegimeTransitions(TIME_RANGE_MAP[timeRange]),
  })

  // Fetch strategies
  const { data: strategies = [] } = useQuery({
    queryKey: ['strategies'],
    queryFn: () => api.getStrategies(),
  })

  // Fetch regime performance for all strategies
  const { data: strategyRegimeData = [] } = useQuery({
    queryKey: ['strategyRegimePerformance', strategies],
    queryFn: async () => {
      const results: StrategyRegimeData[] = []
      for (const strategy of strategies) {
        try {
          const perf = await api.getStrategyRegimePerformance(strategy.name)
          results.push({
            strategy_name: strategy.name,
            performances: perf || [],
          })
        } catch (e) {
          // Skip if no data
        }
      }
      return results
    },
    enabled: strategies.length > 0,
  })

  const regimeHistory = historyData?.history || []
  const transitions = transitionsData?.transitions || []

  // Calculate regime distribution
  const regimeDistribution = useMemo(() => {
    const dist = regimeHistory.reduce((acc: Record<string, number>, entry: RegimeHistoryEntry) => {
      acc[entry.regime] = (acc[entry.regime] || 0) + 1
      return acc
    }, {})

    return Object.entries(dist).map(([regime, count]) => ({
      name: regime,
      value: count,
      percent: regimeHistory.length > 0 ? ((count as number) / regimeHistory.length) * 100 : 0,
      color: getRegimeColor(regime),
    }))
  }, [regimeHistory])

  // Build strategy x regime matrix data
  const regimeMatrix = useMemo(() => {
    if (strategyRegimeData.length === 0) return { strategies: [], regimes: [], matrix: [] }

    // Get all unique regimes
    const allRegimes = new Set<string>()
    strategyRegimeData.forEach((s) => {
      s.performances.forEach((p) => allRegimes.add(p.regime))
    })
    const regimes = Array.from(allRegimes).sort()

    // Build matrix
    const matrix = strategyRegimeData.map((s) => {
      const row: Record<string, any> = { strategy: s.strategy_name }
      regimes.forEach((regime) => {
        const perf = s.performances.find((p) => p.regime === regime)
        row[regime] = perf
          ? {
              winRate: perf.win_rate,
              trades: perf.total_trades,
              pnl: perf.total_pnl,
            }
          : null
      })
      return row
    })

    return { strategies: strategyRegimeData.map((s) => s.strategy_name), regimes, matrix }
  }, [strategyRegimeData])

  // Calculate regime-aware recommendations
  const regimeRecommendations = useMemo(() => {
    if (!currentRegime || strategyRegimeData.length === 0) return []

    const currentRegimeName = currentRegime.regime.toLowerCase()
    const recommendations: { strategy: string; performance: RegimePerformance | null; recommendation: string }[] = []

    strategyRegimeData.forEach((s) => {
      const perfInCurrentRegime = s.performances.find(
        (p) => p.regime.toLowerCase() === currentRegimeName
      )

      let recommendation = 'Insufficient data'
      if (perfInCurrentRegime) {
        if (perfInCurrentRegime.win_rate >= 0.6 && perfInCurrentRegime.total_pnl > 0) {
          recommendation = 'Strong performer - ENABLE'
        } else if (perfInCurrentRegime.win_rate >= 0.5 && perfInCurrentRegime.total_pnl > 0) {
          recommendation = 'Acceptable - Normal allocation'
        } else if (perfInCurrentRegime.win_rate < 0.4 || perfInCurrentRegime.total_pnl < 0) {
          recommendation = 'Weak performer - REDUCE or DISABLE'
        } else {
          recommendation = 'Neutral - Monitor closely'
        }
      }

      recommendations.push({
        strategy: s.strategy_name,
        performance: perfInCurrentRegime || null,
        recommendation,
      })
    })

    return recommendations.sort((a, b) => {
      if (!a.performance) return 1
      if (!b.performance) return -1
      return b.performance.win_rate - a.performance.win_rate
    })
  }, [currentRegime, strategyRegimeData])

  // Color scale for heatmap
  const getHeatmapColor = (winRate: number | null) => {
    if (winRate === null) return '#2a2a2a'
    if (winRate >= 0.65) return '#2e7d32' // Dark green
    if (winRate >= 0.55) return '#4caf50' // Green
    if (winRate >= 0.5) return '#8bc34a' // Light green
    if (winRate >= 0.45) return '#ff9800' // Orange
    if (winRate >= 0.4) return '#f57c00' // Dark orange
    return '#d32f2f' // Red
  }

  const isLoading = loadingCurrent || loadingHistory

  if (isLoading && !currentRegime) {
    return (
      <div className="page market-regime-detection">
        <h1>Market Regime Detection</h1>
        <p>Loading regime data...</p>
      </div>
    )
  }

  return (
    <div className="page market-regime-detection">
      <h1>Market Regime Detection</h1>
      <p className="subtitle">Real-time regime analysis with strategy performance attribution</p>

      {/* Controls */}
      <div className="controls-bar">
        <div className="control-group">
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
        <div className="control-group">
          <label>
            <input
              type="checkbox"
              checked={autoRefresh}
              onChange={(e) => setAutoRefresh(e.target.checked)}
            />
            Auto-Refresh (1 min)
          </label>
        </div>
        <button className="refresh-btn" onClick={() => refetch()}>
          Refresh Now
        </button>
      </div>

      {/* Current Regime Display */}
      {currentRegime && (
        <div
          className="current-regime-card"
          style={{ borderLeftColor: getRegimeColor(currentRegime.regime) }}
        >
          <div className="regime-header">
            <div className="regime-name" style={{ color: getRegimeColor(currentRegime.regime) }}>
              {currentRegime.regime.toUpperCase()}
            </div>
            <div className="regime-description">
              <p>{currentRegime.description}</p>
              <span className="timestamp">
                Last updated: {new Date(currentRegime.timestamp).toLocaleString()}
              </span>
            </div>
          </div>

          <div className="regime-metrics">
            <div className="regime-metric">
              <span className="metric-label">Volatility</span>
              <span className="metric-value">{(currentRegime.volatility * 100).toFixed(1)}%</span>
            </div>
            <div className="regime-metric">
              <span className="metric-label">Stress Score</span>
              <span className={`metric-value ${currentRegime.stress_score > 0.5 ? 'warning' : ''}`}>
                {(currentRegime.stress_score * 100).toFixed(1)}
              </span>
            </div>
            <div className="regime-metric">
              <span className="metric-label">Confidence</span>
              <span className="metric-value">{(currentRegime.confidence * 100).toFixed(1)}%</span>
            </div>
            <div className="regime-metric">
              <span className="metric-label">Avg Correlation</span>
              <span className="metric-value">{currentRegime.average_correlation.toFixed(3)}</span>
            </div>
          </div>

          {currentRegime.recommendations.length > 0 && (
            <div className="recommendations-box">
              <h4>Trading Recommendations</h4>
              <ul>
                {currentRegime.recommendations.map((rec: string, idx: number) => (
                  <li key={idx}>{rec}</li>
                ))}
              </ul>
            </div>
          )}
        </div>
      )}

      {/* Strategy x Regime Heatmap Matrix */}
      {regimeMatrix.matrix.length > 0 && (
        <div className="card">
          <h3>Strategy x Regime Performance Matrix</h3>
          <p className="card-subtitle">Win rate by strategy and market regime (hover for details)</p>
          <div className="heatmap-container">
            <table className="heatmap-table">
              <thead>
                <tr>
                  <th>Strategy</th>
                  {regimeMatrix.regimes.map((regime) => (
                    <th key={regime} className="regime-header">
                      <span style={{ color: getRegimeColor(regime) }}>{regime.replace(/_/g, ' ')}</span>
                    </th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {regimeMatrix.matrix.map((row) => (
                  <tr key={row.strategy}>
                    <td className="strategy-name">{row.strategy.replace(/_/g, ' ')}</td>
                    {regimeMatrix.regimes.map((regime) => {
                      const cell = row[regime]
                      return (
                        <td
                          key={regime}
                          className="heatmap-cell"
                          style={{
                            backgroundColor: cell ? getHeatmapColor(cell.winRate) : '#2a2a2a',
                          }}
                          title={
                            cell
                              ? `Win Rate: ${(cell.winRate * 100).toFixed(1)}%\nTrades: ${cell.trades}\nP&L: $${cell.pnl.toFixed(2)}`
                              : 'No data'
                          }
                        >
                          {cell ? `${(cell.winRate * 100).toFixed(0)}%` : '-'}
                        </td>
                      )
                    })}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <div className="heatmap-legend">
            <span className="legend-label">Win Rate:</span>
            <div className="legend-scale">
              <span style={{ backgroundColor: '#d32f2f' }}>&lt;40%</span>
              <span style={{ backgroundColor: '#f57c00' }}>40-45%</span>
              <span style={{ backgroundColor: '#ff9800' }}>45-50%</span>
              <span style={{ backgroundColor: '#8bc34a' }}>50-55%</span>
              <span style={{ backgroundColor: '#4caf50' }}>55-65%</span>
              <span style={{ backgroundColor: '#2e7d32' }}>&gt;65%</span>
            </div>
          </div>
        </div>
      )}

      {/* Regime-Adjusted Strategy Recommendations */}
      {regimeRecommendations.length > 0 && currentRegime && (
        <div className="card">
          <h3>
            Strategy Recommendations in Current {currentRegime.regime.toUpperCase()} Regime
          </h3>
          <table className="recommendations-table">
            <thead>
              <tr>
                <th>Strategy</th>
                <th>Win Rate</th>
                <th>Trades</th>
                <th>P&L</th>
                <th>Recommendation</th>
              </tr>
            </thead>
            <tbody>
              {regimeRecommendations.map((rec: { strategy: string; performance: RegimePerformance | null; recommendation: string }) => (
                <tr key={rec.strategy}>
                  <td>{rec.strategy.replace(/_/g, ' ')}</td>
                  <td className={rec.performance && rec.performance.win_rate >= 0.5 ? 'positive' : 'warning'}>
                    {rec.performance ? `${(rec.performance.win_rate * 100).toFixed(1)}%` : '-'}
                  </td>
                  <td>{rec.performance?.total_trades || '-'}</td>
                  <td className={rec.performance && rec.performance.total_pnl >= 0 ? 'positive' : 'negative'}>
                    {rec.performance ? `$${rec.performance.total_pnl.toFixed(2)}` : '-'}
                  </td>
                  <td>
                    <span
                      className={`recommendation-badge ${
                        rec.recommendation.includes('ENABLE')
                          ? 'enable'
                          : rec.recommendation.includes('DISABLE') || rec.recommendation.includes('REDUCE')
                          ? 'disable'
                          : 'neutral'
                      }`}
                    >
                      {rec.recommendation}
                    </span>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}

      {/* Two Column Layout */}
      <div className="two-column-grid">
        {/* Regime History Chart */}
        {regimeHistory.length > 0 && (
          <div className="card">
            <h3>Volatility & Stress Timeline</h3>
            <ResponsiveContainer width="100%" height={250}>
              <AreaChart data={regimeHistory} margin={{ top: 20, right: 30, left: 20, bottom: 20 }}>
                <CartesianGrid strokeDasharray="3 3" opacity={0.3} />
                <XAxis
                  dataKey="date"
                  tick={{ fontSize: 10 }}
                  tickFormatter={(value) => new Date(value).toLocaleDateString()}
                />
                <YAxis />
                <Tooltip
                  labelFormatter={(value) => new Date(value).toLocaleString()}
                  formatter={(value: number) => value.toFixed(4)}
                />
                <Legend />
                <Area
                  type="monotone"
                  dataKey="volatility"
                  stroke="#ff5722"
                  fill="#ff5722"
                  fillOpacity={0.3}
                  name="Volatility"
                />
                <Area
                  type="monotone"
                  dataKey="stress_score"
                  stroke="#ff9800"
                  fill="#ff9800"
                  fillOpacity={0.2}
                  name="Stress Score"
                />
              </AreaChart>
            </ResponsiveContainer>
          </div>
        )}

        {/* Regime Distribution Pie */}
        {regimeDistribution.length > 0 && (
          <div className="card">
            <h3>Regime Distribution ({timeRange})</h3>
            <ResponsiveContainer width="100%" height={250}>
              <PieChart>
                <Pie
                  data={regimeDistribution}
                  dataKey="value"
                  nameKey="name"
                  cx="50%"
                  cy="50%"
                  outerRadius={80}
                  label={({ name, percent }) => `${name}: ${percent.toFixed(0)}%`}
                >
                  {regimeDistribution.map((entry, index) => (
                    <Cell key={`cell-${index}`} fill={entry.color} />
                  ))}
                </Pie>
                <Tooltip formatter={(value: number, name: string) => [value, name]} />
                <Legend />
              </PieChart>
            </ResponsiveContainer>
          </div>
        )}
      </div>

      {/* Regime Transitions */}
      {transitions.length > 0 && (
        <div className="card">
          <h3>Recent Regime Transitions ({transitions.length})</h3>
          <table className="transitions-table">
            <thead>
              <tr>
                <th>Date</th>
                <th>From</th>
                <th>To</th>
                <th>Volatility Change</th>
              </tr>
            </thead>
            <tbody>
              {transitions.slice(0, 10).map((trans: RegimeTransition, idx: number) => (
                <tr key={idx}>
                  <td className="date-cell">{trans.date}</td>
                  <td>
                    <span
                      className="regime-badge"
                      style={{ backgroundColor: getRegimeColor(trans.from_regime) }}
                    >
                      {trans.from_regime}
                    </span>
                  </td>
                  <td>
                    <span className="transition-arrow">→</span>
                    <span
                      className="regime-badge"
                      style={{ backgroundColor: getRegimeColor(trans.to_regime) }}
                    >
                      {trans.to_regime}
                    </span>
                  </td>
                  <td className={trans.volatility_change >= 0 ? 'negative' : 'positive'}>
                    {trans.volatility_change >= 0 ? '+' : ''}
                    {(trans.volatility_change * 100).toFixed(2)}%
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}

      {/* Educational Info */}
      <div className="card educational-card">
        <h3>Understanding Market Regimes</h3>
        <div className="regime-info-grid">
          <div className="regime-info-item" style={{ borderLeftColor: '#4caf50' }}>
            <h4 style={{ color: '#4caf50' }}>Normal / Low Volatility</h4>
            <p>Standard market conditions. All strategies can operate at full capacity.</p>
          </div>
          <div className="regime-info-item" style={{ borderLeftColor: '#2196f3' }}>
            <h4 style={{ color: '#2196f3' }}>Trending</h4>
            <p>Markets showing directional momentum. Favor trend-following strategies.</p>
          </div>
          <div className="regime-info-item" style={{ borderLeftColor: '#ff9800' }}>
            <h4 style={{ color: '#ff9800' }}>Volatile / High Volatility</h4>
            <p>Elevated volatility with increased price swings. Reduce position sizes by 25-50%.</p>
          </div>
          <div className="regime-info-item" style={{ borderLeftColor: '#d32f2f' }}>
            <h4 style={{ color: '#d32f2f' }}>Stress / Crisis</h4>
            <p>Extreme conditions with correlation spikes. Preserve capital, reduce exposure 50-75%.</p>
          </div>
        </div>
      </div>
    </div>
  )
}

export default MarketRegimeDetection
