import { useState, useEffect, useMemo } from 'react'
import {
  LineChart,
  Line,
  BarChart,
  Bar,
  XAxis,
  YAxis,
  CartesianGrid,
  Tooltip,
  Legend,
  ResponsiveContainer,
  Cell,
  ComposedChart,
  Area,
  ReferenceLine,
} from 'recharts'
import { api } from '../services/api'
import DistributionHistogram from '../components/charts/DistributionHistogram'

function CLVDashboard() {
  const [summary, setSummary] = useState<any>(null)
  const [recentCLV, setRecentCLV] = useState<any[]>([])
  const [history, setHistory] = useState<any[]>([])
  const [loading, setLoading] = useState(true)
  const [strategyFilter, setStrategyFilter] = useState('')
  const [daysBack, setDaysBack] = useState(30)
  const [activeTab, setActiveTab] = useState<'overview' | 'distribution' | 'strategies'>('overview')

  useEffect(() => {
    loadCLVData()
  }, [strategyFilter, daysBack])

  const loadCLVData = async () => {
    try {
      setLoading(true)
      const [summaryData, recentData, historyData] = await Promise.all([
        api.getCLVSummary(strategyFilter || undefined, daysBack),
        api.getRecentCLV(200, strategyFilter || undefined, false), // Get more for distribution
        api.getCLVHistory(strategyFilter || undefined, daysBack, 'day'),
      ])
      setSummary(summaryData)
      setRecentCLV(recentData)
      setHistory(historyData)
    } catch (err: any) {
      console.error('Failed to load CLV data:', err)
    } finally {
      setLoading(false)
    }
  }

  // Extract CLV percentages for distribution
  const clvPercentages = useMemo(() => {
    return recentCLV.map((clv) => clv.clv_percentage)
  }, [recentCLV])

  // Calculate rolling CLV (7-day and 30-day)
  const rollingCLV = useMemo(() => {
    if (!history || history.length === 0) return []

    return history.map((day, index) => {
      // 7-day rolling average
      const start7 = Math.max(0, index - 6)
      const window7 = history.slice(start7, index + 1)
      const avg7 = window7.reduce((sum, d) => sum + (d.avg_clv_percentage || 0), 0) / window7.length

      // 30-day rolling average (or all available if less than 30 days)
      const start30 = Math.max(0, index - 29)
      const window30 = history.slice(start30, index + 1)
      const avg30 = window30.reduce((sum, d) => sum + (d.avg_clv_percentage || 0), 0) / window30.length

      return {
        ...day,
        rolling_7d: avg7,
        rolling_30d: avg30,
      }
    })
  }, [history])

  // Strategy comparison data for bar chart
  const strategyComparison = useMemo(() => {
    if (!summary?.by_strategy) return []

    return Object.entries(summary.by_strategy)
      .map(([name, data]: [string, any]) => ({
        name: name.length > 20 ? name.substring(0, 17) + '...' : name,
        fullName: name,
        avgCLV: data.avg_clv * 100, // Convert to percentage
        count: data.count,
        totalCLV: data.total_clv_dollars,
        positiveRate: (data.positive_clv / data.count) * 100,
      }))
      .sort((a, b) => b.avgCLV - a.avgCLV)
  }, [summary])

  // Calculate expected value
  const expectedValue = useMemo(() => {
    if (!summary) return null

    const avgCLV = summary.avg_clv_percentage / 100
    const avgBetSize = summary.total_clv_dollars / summary.total_bets / avgCLV || 0

    // Project annual EV based on current edge
    const betsPerDay = summary.total_bets / daysBack
    const dailyEV = betsPerDay * avgBetSize * avgCLV
    const monthlyEV = dailyEV * 30
    const yearlyEV = dailyEV * 365

    return {
      avgCLV: avgCLV * 100,
      avgBetSize,
      betsPerDay,
      dailyEV,
      monthlyEV,
      yearlyEV,
    }
  }, [summary, daysBack])

  if (loading && !summary) return <div className="page"><h1>CLV Dashboard</h1><p>Loading...</p></div>

  return (
    <div className="page">
      <h1>📈 CLV (Closing Line Value) Dashboard</h1>
      <p className="subtitle">Edge verification using Ed Thorp methodology - THE metric for professional bettors</p>

      {/* Filters */}
      <div className="card">
        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: '16px' }}>
          <div style={{ display: 'flex', gap: '20px', alignItems: 'center' }}>
            <div>
              <label>Strategy: </label>
              <input
                value={strategyFilter}
                onChange={(e) => setStrategyFilter(e.target.value)}
                placeholder="All strategies"
                style={{ padding: '8px 12px', borderRadius: '4px', border: '1px solid #444', background: '#2a2a2a', color: '#fff' }}
              />
            </div>
            <div>
              <label>Days: </label>
              <select
                value={daysBack}
                onChange={(e) => setDaysBack(parseInt(e.target.value))}
                style={{ padding: '8px 12px', borderRadius: '4px', border: '1px solid #444', background: '#2a2a2a', color: '#fff' }}
              >
                <option value="7">7 days</option>
                <option value="14">14 days</option>
                <option value="30">30 days</option>
                <option value="60">60 days</option>
                <option value="90">90 days</option>
                <option value="180">180 days</option>
                <option value="365">1 year</option>
              </select>
            </div>
          </div>
          {/* Tab navigation */}
          <div style={{ display: 'flex', gap: '8px' }}>
            {(['overview', 'distribution', 'strategies'] as const).map((tab) => (
              <button
                key={tab}
                onClick={() => setActiveTab(tab)}
                style={{
                  padding: '8px 16px',
                  borderRadius: '4px',
                  border: 'none',
                  background: activeTab === tab ? '#2196f3' : '#333',
                  color: '#fff',
                  cursor: 'pointer',
                  textTransform: 'capitalize',
                }}
              >
                {tab}
              </button>
            ))}
          </div>
        </div>
      </div>

      {summary && (
        <>
          {/* Summary Metrics - Always visible */}
          <div className="card">
            <h3>CLV Summary</h3>
            <div className="metric-grid">
              <div className="metric-card">
                <div className="metric-label">Total Bets</div>
                <div className="metric-value">{summary.total_bets.toLocaleString()}</div>
              </div>
              <div className="metric-card">
                <div className="metric-label">Positive CLV Rate</div>
                <div className={`metric-value ${summary.positive_clv_rate >= 0.52 ? 'positive' : summary.positive_clv_rate >= 0.48 ? '' : 'negative'}`}>
                  {(summary.positive_clv_rate * 100).toFixed(1)}%
                </div>
                <div className="metric-subtext">{summary.positive_clv_rate >= 0.52 ? '✓ Excellent' : summary.positive_clv_rate >= 0.48 ? '⚠ Marginal' : '✗ Poor'}</div>
              </div>
              <div className="metric-card">
                <div className="metric-label">Avg CLV %</div>
                <div className={`metric-value ${summary.avg_clv_percentage >= 0 ? 'positive' : 'negative'}`}>
                  {summary.avg_clv_percentage >= 0 ? '+' : ''}{summary.avg_clv_percentage.toFixed(2)}%
                </div>
                <div className="metric-subtext">{Math.abs(summary.avg_clv_percentage) >= 1 ? '✓ Strong edge' : '⚠ Small edge'}</div>
              </div>
              <div className="metric-card">
                <div className="metric-label">Total CLV $</div>
                <div className={`metric-value ${summary.total_clv_dollars >= 0 ? 'positive' : 'negative'}`}>
                  ${summary.total_clv_dollars.toLocaleString(undefined, { minimumFractionDigits: 2, maximumFractionDigits: 2 })}
                </div>
              </div>
            </div>
          </div>

          {/* Expected Value Projection */}
          {expectedValue && expectedValue.betsPerDay > 0 && (
            <div className="card">
              <h3>Expected Value Projection</h3>
              <p className="subtitle" style={{ marginBottom: '16px' }}>Based on current CLV edge ({expectedValue.avgCLV.toFixed(2)}%) and betting frequency ({expectedValue.betsPerDay.toFixed(1)} bets/day)</p>
              <div className="metric-grid">
                <div className="metric-card">
                  <div className="metric-label">Daily EV</div>
                  <div className={`metric-value ${expectedValue.dailyEV >= 0 ? 'positive' : 'negative'}`}>
                    ${expectedValue.dailyEV.toFixed(2)}
                  </div>
                </div>
                <div className="metric-card">
                  <div className="metric-label">Monthly EV</div>
                  <div className={`metric-value ${expectedValue.monthlyEV >= 0 ? 'positive' : 'negative'}`}>
                    ${expectedValue.monthlyEV.toFixed(2)}
                  </div>
                </div>
                <div className="metric-card">
                  <div className="metric-label">Yearly EV</div>
                  <div className={`metric-value ${expectedValue.yearlyEV >= 0 ? 'positive' : 'negative'}`}>
                    ${expectedValue.yearlyEV.toLocaleString(undefined, { minimumFractionDigits: 2, maximumFractionDigits: 2 })}
                  </div>
                </div>
              </div>
            </div>
          )}

          {/* Overview Tab */}
          {activeTab === 'overview' && (
            <>
              {/* Rolling CLV Chart */}
              {rollingCLV.length > 0 && (
                <div className="card">
                  <h3>Rolling CLV Trend</h3>
                  <p className="subtitle">7-day and 30-day rolling averages - watch for edge decay</p>
                  <ResponsiveContainer width="100%" height={350}>
                    <ComposedChart data={rollingCLV}>
                      <defs>
                        <linearGradient id="clvGradient" x1="0" y1="0" x2="0" y2="1">
                          <stop offset="5%" stopColor="#4caf50" stopOpacity={0.3} />
                          <stop offset="95%" stopColor="#4caf50" stopOpacity={0} />
                        </linearGradient>
                      </defs>
                      <CartesianGrid strokeDasharray="3 3" opacity={0.3} />
                      <XAxis dataKey="date" tick={{ fontSize: 11 }} />
                      <YAxis tickFormatter={(v) => `${v.toFixed(1)}%`} />
                      <Tooltip
                        formatter={(value: number) => [`${value.toFixed(2)}%`, '']}
                        labelFormatter={(label) => `Date: ${label}`}
                      />
                      <Legend />
                      <ReferenceLine y={0} stroke="#666" strokeDasharray="3 3" />
                      <Area
                        type="monotone"
                        dataKey="avg_clv_percentage"
                        stroke="#4caf50"
                        fill="url(#clvGradient)"
                        name="Daily CLV %"
                      />
                      <Line
                        type="monotone"
                        dataKey="rolling_7d"
                        stroke="#2196f3"
                        strokeWidth={2}
                        dot={false}
                        name="7-Day Rolling Avg"
                      />
                      <Line
                        type="monotone"
                        dataKey="rolling_30d"
                        stroke="#ff9800"
                        strokeWidth={2}
                        dot={false}
                        name="30-Day Rolling Avg"
                      />
                    </ComposedChart>
                  </ResponsiveContainer>
                </div>
              )}

              {/* Original History Chart */}
              {history.length > 0 && (
                <div className="card">
                  <h3>Daily CLV & Positive Rate</h3>
                  <ResponsiveContainer width="100%" height={300}>
                    <LineChart data={history}>
                      <CartesianGrid strokeDasharray="3 3" opacity={0.3} />
                      <XAxis dataKey="date" tick={{ fontSize: 11 }} />
                      <YAxis yAxisId="left" tickFormatter={(v) => `${v.toFixed(1)}%`} />
                      <YAxis yAxisId="right" orientation="right" tickFormatter={(v) => `${(v * 100).toFixed(0)}%`} domain={[0, 1]} />
                      <Tooltip />
                      <Legend />
                      <Line yAxisId="left" type="monotone" dataKey="avg_clv_percentage" stroke="#4caf50" name="Avg CLV %" strokeWidth={2} />
                      <Line yAxisId="right" type="monotone" dataKey="positive_clv_rate" stroke="#2196f3" name="Positive CLV Rate" strokeWidth={2} />
                    </LineChart>
                  </ResponsiveContainer>
                </div>
              )}
            </>
          )}

          {/* Distribution Tab */}
          {activeTab === 'distribution' && (
            <div className="card">
              <DistributionHistogram
                data={clvPercentages}
                title="CLV Distribution"
                xLabel="CLV %"
                yLabel="Frequency"
                bins={25}
                formatValue={(v) => `${v.toFixed(1)}%`}
                height={400}
              />
            </div>
          )}

          {/* Strategies Tab */}
          {activeTab === 'strategies' && (
            <>
              {/* Strategy Comparison Bar Chart */}
              {strategyComparison.length > 0 && (
                <div className="card">
                  <h3>Strategy CLV Comparison</h3>
                  <p className="subtitle">Ranked by average CLV percentage</p>
                  <ResponsiveContainer width="100%" height={Math.max(300, strategyComparison.length * 40)}>
                    <BarChart data={strategyComparison} layout="vertical" margin={{ left: 150 }}>
                      <CartesianGrid strokeDasharray="3 3" opacity={0.3} />
                      <XAxis type="number" tickFormatter={(v) => `${v.toFixed(1)}%`} />
                      <YAxis type="category" dataKey="name" width={140} tick={{ fontSize: 11 }} />
                      <Tooltip
                        formatter={(value: number, name: string) => {
                          if (name === 'Avg CLV %') return [`${value.toFixed(2)}%`, name]
                          return [value, name]
                        }}
                        labelFormatter={(label) => strategyComparison.find((s) => s.name === label)?.fullName || label}
                      />
                      <ReferenceLine x={0} stroke="#666" />
                      <Bar dataKey="avgCLV" name="Avg CLV %">
                        {strategyComparison.map((entry, index) => (
                          <Cell key={`cell-${index}`} fill={entry.avgCLV >= 0 ? '#4caf50' : '#f44336'} />
                        ))}
                      </Bar>
                    </BarChart>
                  </ResponsiveContainer>
                </div>
              )}

              {/* Strategy Table */}
              {Object.keys(summary.by_strategy).length > 0 && (
                <div className="card">
                  <h3>CLV by Strategy (Detailed)</h3>
                  <div style={{ overflowX: 'auto' }}>
                    <table>
                      <thead>
                        <tr>
                          <th>Strategy</th>
                          <th>Bets</th>
                          <th>Positive CLV</th>
                          <th>Positive Rate</th>
                          <th>Avg CLV %</th>
                          <th>Total CLV $</th>
                        </tr>
                      </thead>
                      <tbody>
                        {Object.entries(summary.by_strategy)
                          .sort(([, a]: any, [, b]: any) => b.avg_clv - a.avg_clv)
                          .map(([name, data]: [string, any]) => (
                            <tr key={name}>
                              <td style={{ fontWeight: 500 }}>{name}</td>
                              <td>{data.count}</td>
                              <td>{data.positive_clv}</td>
                              <td className={(data.positive_clv / data.count) >= 0.52 ? 'positive' : (data.positive_clv / data.count) >= 0.48 ? '' : 'negative'}>
                                {((data.positive_clv / data.count) * 100).toFixed(1)}%
                              </td>
                              <td className={data.avg_clv >= 0 ? 'positive' : 'negative'}>
                                {data.avg_clv >= 0 ? '+' : ''}{(data.avg_clv * 100).toFixed(2)}%
                              </td>
                              <td className={data.total_clv_dollars >= 0 ? 'positive' : 'negative'}>
                                ${data.total_clv_dollars.toLocaleString(undefined, { minimumFractionDigits: 2, maximumFractionDigits: 2 })}
                              </td>
                            </tr>
                          ))}
                      </tbody>
                    </table>
                  </div>
                </div>
              )}
            </>
          )}
        </>
      )}

      {/* Recent CLV Measurements */}
      {recentCLV.length > 0 && (
        <div className="card">
          <h3>Recent CLV Measurements</h3>
          <div style={{ maxHeight: '400px', overflowY: 'auto' }}>
            <table>
              <thead>
                <tr>
                  <th>Bet ID</th>
                  <th>Strategy</th>
                  <th>Bet Price</th>
                  <th>Closing Price</th>
                  <th>CLV</th>
                  <th>CLV %</th>
                  <th>CLV $</th>
                  <th>Status</th>
                </tr>
              </thead>
              <tbody>
                {recentCLV.slice(0, 50).map((clv) => (
                  <tr key={clv.bet_id}>
                    <td style={{ fontSize: '0.85em', fontFamily: 'monospace' }}>{clv.bet_id.substring(0, 8)}...</td>
                    <td>{clv.strategy_name || 'N/A'}</td>
                    <td>{clv.bet_price.toFixed(3)}</td>
                    <td>{clv.closing_price.toFixed(3)}</td>
                    <td className={clv.clv >= 0 ? 'positive' : 'negative'}>{clv.clv >= 0 ? '+' : ''}{clv.clv.toFixed(4)}</td>
                    <td className={clv.clv_percentage >= 0 ? 'positive' : 'negative'}>{clv.clv_percentage >= 0 ? '+' : ''}{clv.clv_percentage.toFixed(2)}%</td>
                    <td className={clv.clv_dollars >= 0 ? 'positive' : 'negative'}>${clv.clv_dollars.toFixed(2)}</td>
                    <td>
                      <span className={`badge ${clv.positive_clv ? 'badge-success' : 'badge-danger'}`}>
                        {clv.positive_clv ? 'Positive' : 'Negative'}
                      </span>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}

      {/* About CLV */}
      <div className="card">
        <h3>About CLV (Closing Line Value)</h3>
        <p>
          <strong>Closing Line Value (CLV)</strong> is the gold standard for measuring betting edge, developed by Ed Thorp.
          Positive CLV means you consistently get better prices than the closing line, indicating skill rather than luck.
        </p>
        <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(250px, 1fr))', gap: '16px', marginTop: '16px' }}>
          <div style={{ padding: '12px', background: 'rgba(76, 175, 80, 0.1)', borderRadius: '8px', borderLeft: '4px solid #4caf50' }}>
            <strong>Positive CLV Rate &gt; 52%</strong>
            <p style={{ margin: '8px 0 0', color: '#888' }}>Excellent - you're beating the closing line consistently</p>
          </div>
          <div style={{ padding: '12px', background: 'rgba(33, 150, 243, 0.1)', borderRadius: '8px', borderLeft: '4px solid #2196f3' }}>
            <strong>Avg CLV % &gt; 1%</strong>
            <p style={{ margin: '8px 0 0', color: '#888' }}>Very good - you have a measurable, significant edge</p>
          </div>
          <div style={{ padding: '12px', background: 'rgba(255, 152, 0, 0.1)', borderRadius: '8px', borderLeft: '4px solid #ff9800' }}>
            <strong>Consistent positive CLV</strong>
            <p style={{ margin: '8px 0 0', color: '#888' }}>Best predictor of long-term profitability</p>
          </div>
        </div>
      </div>
    </div>
  )
}

export default CLVDashboard
