import { useState, useMemo } from 'react'
import { useQuery } from '@tanstack/react-query'
import { api } from '../services/api'
import DistributionHistogram from '../components/charts/DistributionHistogram'
import {
  BarChart,
  Bar,
  XAxis,
  YAxis,
  CartesianGrid,
  Tooltip,
  ResponsiveContainer,
  Cell,
  Legend,
  LineChart,
  Line,
  ReferenceLine,
} from 'recharts'
import './SignalQualityDashboard.css'

interface SignalQualityMetrics {
  strategy_name: string
  total_signals: number
  signals_with_trades: number
  signal_to_trade_rate: number
  winning_signals: number
  losing_signals: number
  precision: number
  avg_confidence: number
  avg_win_rate: number
}

interface SignalLifecycleItem {
  signal_id: number
  strategy_name: string
  market_id: string
  direction: string
  strength: number
  timestamp: string
  trade_id: number | null
  trade_outcome: string | null
  pnl: number | null
}

interface Strategy {
  name: string
  status: string
}

const COLORS = {
  generated: '#9e9e9e',
  evaluated: '#2196f3',
  traded: '#ff9800',
  won: '#4caf50',
  lost: '#f44336',
}

function SignalQualityDashboard() {
  const [selectedStrategy, setSelectedStrategy] = useState<string | null>(null)
  const [daysBack, setDaysBack] = useState(7)

  // Fetch available strategies
  const { data: strategies = [] } = useQuery({
    queryKey: ['strategies'],
    queryFn: () => api.listStrategies(),
  })

  // Fetch signal quality metrics for selected strategy
  const { data: qualityMetrics, isLoading: loadingMetrics } = useQuery({
    queryKey: ['signalQuality', selectedStrategy],
    queryFn: () => api.getStrategySignalQuality(selectedStrategy!),
    enabled: !!selectedStrategy,
  })

  // Fetch signal lifecycle for selected strategy
  const { data: lifecycle = [], isLoading: loadingLifecycle } = useQuery({
    queryKey: ['signalLifecycle', selectedStrategy, daysBack],
    queryFn: () => api.getStrategySignalLifecycle(selectedStrategy!, { days_back: daysBack, limit: 500 }),
    enabled: !!selectedStrategy,
  })

  // Fetch all signals for comparison view
  const { data: allStrategiesMetrics = [] } = useQuery({
    queryKey: ['allSignalQuality'],
    queryFn: async () => {
      const results: SignalQualityMetrics[] = []
      for (const strategy of strategies) {
        try {
          const metrics = await api.getStrategySignalQuality(strategy.name)
          results.push(metrics)
        } catch (e) {
          // Skip if no data
        }
      }
      return results
    },
    enabled: strategies.length > 0,
  })

  // Calculate funnel data
  const funnelData = useMemo(() => {
    if (!qualityMetrics) return []

    const total = qualityMetrics.total_signals
    const traded = qualityMetrics.signals_with_trades
    const won = qualityMetrics.winning_signals
    const lost = qualityMetrics.losing_signals

    return [
      { stage: 'Generated', count: total, percent: 100, color: COLORS.generated },
      { stage: 'Traded', count: traded, percent: total > 0 ? (traded / total) * 100 : 0, color: COLORS.traded },
      { stage: 'Won', count: won, percent: total > 0 ? (won / total) * 100 : 0, color: COLORS.won },
    ]
  }, [qualityMetrics])

  // Calculate confidence distribution from lifecycle
  const confidenceDistribution = useMemo(() => {
    return lifecycle.map((s: SignalLifecycleItem) => s.strength * 100)
  }, [lifecycle])

  // Calculate win rate by confidence bucket
  const winRateByConfidence = useMemo(() => {
    if (lifecycle.length === 0) return []

    // Bucket signals by confidence
    const buckets: { [key: string]: { wins: number; total: number } } = {
      '0-20%': { wins: 0, total: 0 },
      '20-40%': { wins: 0, total: 0 },
      '40-60%': { wins: 0, total: 0 },
      '60-80%': { wins: 0, total: 0 },
      '80-100%': { wins: 0, total: 0 },
    }

    lifecycle.forEach((signal: SignalLifecycleItem) => {
      const conf = signal.strength * 100
      let bucket: string
      if (conf < 20) bucket = '0-20%'
      else if (conf < 40) bucket = '20-40%'
      else if (conf < 60) bucket = '40-60%'
      else if (conf < 80) bucket = '60-80%'
      else bucket = '80-100%'

      if (signal.trade_outcome) {
        buckets[bucket].total++
        if (signal.trade_outcome === 'win') {
          buckets[bucket].wins++
        }
      }
    })

    return Object.entries(buckets).map(([range, data]) => ({
      range,
      winRate: data.total > 0 ? (data.wins / data.total) * 100 : 0,
      count: data.total,
    }))
  }, [lifecycle])

  // Calculate signal timing analysis
  const signalTimingData = useMemo(() => {
    if (lifecycle.length === 0) return []

    // Group by hour of day
    const hourlyData: { [hour: number]: { count: number; traded: number; won: number } } = {}
    for (let i = 0; i < 24; i++) {
      hourlyData[i] = { count: 0, traded: 0, won: 0 }
    }

    lifecycle.forEach((signal: SignalLifecycleItem) => {
      const hour = new Date(signal.timestamp).getHours()
      hourlyData[hour].count++
      if (signal.trade_id) hourlyData[hour].traded++
      if (signal.trade_outcome === 'win') hourlyData[hour].won++
    })

    return Object.entries(hourlyData).map(([hour, data]) => ({
      hour: `${hour}:00`,
      signals: data.count,
      traded: data.traded,
      winRate: data.traded > 0 ? (data.won / data.traded) * 100 : 0,
    }))
  }, [lifecycle])

  // Strategy comparison data
  const comparisonData = useMemo(() => {
    return allStrategiesMetrics
      .filter((m) => m.total_signals > 0)
      .sort((a, b) => b.precision - a.precision)
      .map((m) => ({
        name: m.strategy_name.substring(0, 15),
        fullName: m.strategy_name,
        precision: m.precision * 100,
        conversionRate: m.signal_to_trade_rate * 100,
        totalSignals: m.total_signals,
        winRate: m.avg_win_rate * 100,
      }))
  }, [allStrategiesMetrics])

  // Recent signals table data
  const recentSignals = useMemo(() => {
    return lifecycle.slice(0, 20)
  }, [lifecycle])

  const isLoading = loadingMetrics || loadingLifecycle

  return (
    <div className="page signal-quality-dashboard">
      <h1>Signal Quality Dashboard</h1>
      <p className="subtitle">Signal generation, conversion rates, and quality analysis</p>

      {/* Strategy Selector */}
      <div className="dashboard-controls">
        <div className="control-group">
          <label>Strategy:</label>
          <select
            value={selectedStrategy || ''}
            onChange={(e) => setSelectedStrategy(e.target.value || null)}
          >
            <option value="">-- Select a strategy --</option>
            {strategies.map((strategy: Strategy) => (
              <option key={strategy.name} value={strategy.name}>
                {strategy.name.replace(/_/g, ' ')}
              </option>
            ))}
          </select>
        </div>
        <div className="control-group">
          <label>Days Back:</label>
          <select value={daysBack} onChange={(e) => setDaysBack(Number(e.target.value))}>
            <option value={7}>7 days</option>
            <option value={14}>14 days</option>
            <option value={30}>30 days</option>
            <option value={90}>90 days</option>
          </select>
        </div>
      </div>

      {/* Strategy Comparison (shown when no strategy selected) */}
      {!selectedStrategy && comparisonData.length > 0 && (
        <>
          <div className="card">
            <h3>Strategy Signal Quality Comparison</h3>
            <p className="card-subtitle">Precision and conversion rates by strategy</p>
            <ResponsiveContainer width="100%" height={300}>
              <BarChart
                data={comparisonData}
                layout="vertical"
                margin={{ top: 20, right: 30, left: 100, bottom: 20 }}
              >
                <CartesianGrid strokeDasharray="3 3" opacity={0.3} />
                <XAxis type="number" domain={[0, 100]} tickFormatter={(v) => `${v}%`} />
                <YAxis dataKey="name" type="category" tick={{ fontSize: 11 }} width={100} />
                <Tooltip
                  content={({ active, payload }: any) => {
                    if (active && payload && payload.length) {
                      const d = payload[0].payload
                      return (
                        <div className="signal-tooltip">
                          <p className="tooltip-title">{d.fullName.replace(/_/g, ' ')}</p>
                          <p><span className="tooltip-label">Precision:</span> {d.precision.toFixed(1)}%</p>
                          <p><span className="tooltip-label">Conversion:</span> {d.conversionRate.toFixed(1)}%</p>
                          <p><span className="tooltip-label">Win Rate:</span> {d.winRate.toFixed(1)}%</p>
                          <p><span className="tooltip-label">Total Signals:</span> {d.totalSignals.toLocaleString()}</p>
                        </div>
                      )
                    }
                    return null
                  }}
                />
                <Legend />
                <Bar dataKey="precision" fill="#4caf50" name="Precision %" />
                <Bar dataKey="conversionRate" fill="#2196f3" name="Conversion %" />
              </BarChart>
            </ResponsiveContainer>
          </div>

          <div className="card">
            <h3>All Strategies Overview</h3>
            <table className="comparison-table">
              <thead>
                <tr>
                  <th>Strategy</th>
                  <th>Total Signals</th>
                  <th>Traded</th>
                  <th>Conversion Rate</th>
                  <th>Precision</th>
                  <th>Avg Confidence</th>
                </tr>
              </thead>
              <tbody>
                {allStrategiesMetrics.map((m) => (
                  <tr
                    key={m.strategy_name}
                    onClick={() => setSelectedStrategy(m.strategy_name)}
                    className="clickable-row"
                  >
                    <td>{m.strategy_name.replace(/_/g, ' ')}</td>
                    <td>{m.total_signals.toLocaleString()}</td>
                    <td>{m.signals_with_trades.toLocaleString()}</td>
                    <td>{(m.signal_to_trade_rate * 100).toFixed(1)}%</td>
                    <td className={m.precision >= 0.5 ? 'positive' : 'warning'}>
                      {(m.precision * 100).toFixed(1)}%
                    </td>
                    <td>{(m.avg_confidence * 100).toFixed(1)}%</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </>
      )}

      {/* Strategy-specific view */}
      {selectedStrategy && (
        <>
          {isLoading ? (
            <div className="card">
              <p>Loading signal data...</p>
            </div>
          ) : qualityMetrics ? (
            <>
              {/* Quality Metrics Cards */}
              <div className="metrics-grid">
                <div className="metric-card">
                  <div className="metric-value">{qualityMetrics.total_signals.toLocaleString()}</div>
                  <div className="metric-label">Total Signals</div>
                </div>
                <div className="metric-card">
                  <div className="metric-value">{qualityMetrics.signals_with_trades.toLocaleString()}</div>
                  <div className="metric-label">Traded</div>
                </div>
                <div className="metric-card">
                  <div className={`metric-value ${qualityMetrics.signal_to_trade_rate >= 0.3 ? 'positive' : 'warning'}`}>
                    {(qualityMetrics.signal_to_trade_rate * 100).toFixed(1)}%
                  </div>
                  <div className="metric-label">Conversion Rate</div>
                </div>
                <div className="metric-card">
                  <div className={`metric-value ${qualityMetrics.precision >= 0.5 ? 'positive' : 'warning'}`}>
                    {(qualityMetrics.precision * 100).toFixed(1)}%
                  </div>
                  <div className="metric-label">Precision</div>
                </div>
                <div className="metric-card">
                  <div className="metric-value positive">{qualityMetrics.winning_signals.toLocaleString()}</div>
                  <div className="metric-label">Winning Signals</div>
                </div>
                <div className="metric-card">
                  <div className="metric-value negative">{qualityMetrics.losing_signals.toLocaleString()}</div>
                  <div className="metric-label">Losing Signals</div>
                </div>
                <div className="metric-card">
                  <div className="metric-value">{(qualityMetrics.avg_confidence * 100).toFixed(1)}%</div>
                  <div className="metric-label">Avg Confidence</div>
                </div>
                <div className="metric-card">
                  <div className={`metric-value ${qualityMetrics.avg_win_rate >= 0.5 ? 'positive' : 'warning'}`}>
                    {(qualityMetrics.avg_win_rate * 100).toFixed(1)}%
                  </div>
                  <div className="metric-label">Win Rate</div>
                </div>
              </div>

              {/* Signal Conversion Funnel */}
              <div className="card">
                <h3>Signal Conversion Funnel</h3>
                <div className="funnel-container">
                  {funnelData.map((stage, idx) => (
                    <div
                      key={stage.stage}
                      className="funnel-stage"
                      style={{
                        width: `${Math.max(stage.percent, 20)}%`,
                        backgroundColor: stage.color,
                      }}
                    >
                      <div className="funnel-label">
                        <span className="stage-name">{stage.stage}</span>
                        <span className="stage-count">{stage.count.toLocaleString()}</span>
                        <span className="stage-percent">{stage.percent.toFixed(1)}%</span>
                      </div>
                    </div>
                  ))}
                </div>
                <div className="funnel-legend">
                  <span>Generated → Traded → Won</span>
                </div>
              </div>

              {/* Two Column Layout */}
              <div className="two-column-grid">
                {/* Confidence Distribution */}
                {confidenceDistribution.length > 0 && (
                  <div className="card">
                    <DistributionHistogram
                      data={confidenceDistribution}
                      title="Signal Confidence Distribution"
                      height={250}
                      bins={10}
                      xLabel="Confidence %"
                      yLabel="Frequency"
                      formatValue={(v) => `${v.toFixed(0)}%`}
                      positiveColor="#2196f3"
                      negativeColor="#2196f3"
                    />
                  </div>
                )}

                {/* Win Rate by Confidence */}
                {winRateByConfidence.length > 0 && (
                  <div className="card">
                    <h3>Win Rate by Confidence Level</h3>
                    <ResponsiveContainer width="100%" height={250}>
                      <BarChart data={winRateByConfidence} margin={{ top: 20, right: 30, left: 20, bottom: 20 }}>
                        <CartesianGrid strokeDasharray="3 3" opacity={0.3} />
                        <XAxis dataKey="range" tick={{ fontSize: 11 }} />
                        <YAxis domain={[0, 100]} tickFormatter={(v) => `${v}%`} />
                        <Tooltip
                          formatter={(value: number, name: string) => [
                            name === 'winRate' ? `${value.toFixed(1)}%` : value.toLocaleString(),
                            name === 'winRate' ? 'Win Rate' : 'Count',
                          ]}
                        />
                        <ReferenceLine y={50} stroke="#888" strokeDasharray="3 3" />
                        <Bar dataKey="winRate" name="Win Rate">
                          {winRateByConfidence.map((entry, index) => (
                            <Cell
                              key={`cell-${index}`}
                              fill={entry.winRate >= 50 ? '#4caf50' : '#f44336'}
                            />
                          ))}
                        </Bar>
                      </BarChart>
                    </ResponsiveContainer>
                    <p className="chart-note">Higher confidence should correlate with higher win rates</p>
                  </div>
                )}
              </div>

              {/* Signal Timing Analysis */}
              {signalTimingData.length > 0 && (
                <div className="card">
                  <h3>Signal Generation by Hour (UTC)</h3>
                  <ResponsiveContainer width="100%" height={200}>
                    <BarChart data={signalTimingData} margin={{ top: 20, right: 30, left: 20, bottom: 20 }}>
                      <CartesianGrid strokeDasharray="3 3" opacity={0.3} />
                      <XAxis dataKey="hour" tick={{ fontSize: 10 }} interval={1} />
                      <YAxis />
                      <Tooltip />
                      <Legend />
                      <Bar dataKey="signals" fill="#9e9e9e" name="Generated" />
                      <Bar dataKey="traded" fill="#2196f3" name="Traded" />
                    </BarChart>
                  </ResponsiveContainer>
                </div>
              )}

              {/* Recent Signals Table */}
              <div className="card">
                <h3>Recent Signals</h3>
                {recentSignals.length > 0 ? (
                  <table className="signals-table">
                    <thead>
                      <tr>
                        <th>ID</th>
                        <th>Market</th>
                        <th>Direction</th>
                        <th>Confidence</th>
                        <th>Trade ID</th>
                        <th>Outcome</th>
                        <th>P&L</th>
                        <th>Timestamp</th>
                      </tr>
                    </thead>
                    <tbody>
                      {recentSignals.map((signal: SignalLifecycleItem) => (
                        <tr
                          key={signal.signal_id}
                          className={
                            signal.trade_outcome === 'win'
                              ? 'win-row'
                              : signal.trade_outcome === 'loss'
                              ? 'loss-row'
                              : ''
                          }
                        >
                          <td>{signal.signal_id}</td>
                          <td className="market-id">{signal.market_id.substring(0, 12)}...</td>
                          <td>
                            <span className={`badge badge-${signal.direction === 'buy' ? 'buy' : 'sell'}`}>
                              {signal.direction}
                            </span>
                          </td>
                          <td className={signal.strength >= 0.7 ? 'positive' : ''}>
                            {(signal.strength * 100).toFixed(1)}%
                          </td>
                          <td>{signal.trade_id || '-'}</td>
                          <td>
                            {signal.trade_outcome ? (
                              <span className={`badge badge-${signal.trade_outcome}`}>
                                {signal.trade_outcome}
                              </span>
                            ) : (
                              <span className="badge badge-pending">pending</span>
                            )}
                          </td>
                          <td className={signal.pnl && signal.pnl >= 0 ? 'positive' : signal.pnl ? 'negative' : ''}>
                            {signal.pnl ? `$${signal.pnl.toFixed(2)}` : '-'}
                          </td>
                          <td className="date-cell">{new Date(signal.timestamp).toLocaleString()}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                ) : (
                  <p className="empty-state">No signals in the selected period</p>
                )}
              </div>
            </>
          ) : (
            <div className="card">
              <p className="empty-state">No signal quality data available for this strategy</p>
            </div>
          )}
        </>
      )}

      {/* Educational Footer */}
      <div className="card educational-card">
        <h3>Understanding Signal Quality</h3>
        <div className="education-grid">
          <div className="education-item">
            <strong>Precision</strong>
            <p>Winning trades / Total trades. Higher precision means more accurate signals.</p>
            <p className="threshold">&gt;50% is acceptable, &gt;60% is good</p>
          </div>
          <div className="education-item">
            <strong>Conversion Rate</strong>
            <p>Signals that resulted in trades / Total signals. Shows how actionable signals are.</p>
            <p className="threshold">&gt;30% indicates good trade opportunities</p>
          </div>
          <div className="education-item">
            <strong>Confidence Calibration</strong>
            <p>Win rate should increase with signal confidence. If not, the model may be miscalibrated.</p>
            <p className="threshold">70%+ confidence should have &gt;60% win rate</p>
          </div>
          <div className="education-item">
            <strong>Signal Decay</strong>
            <p>Time from signal generation to optimal execution. Delayed execution can reduce edge.</p>
            <p className="threshold">Act quickly on high-confidence signals</p>
          </div>
        </div>
      </div>
    </div>
  )
}

export default SignalQualityDashboard
