import { useState, useEffect } from 'react'
import { LineChart, Line, BarChart, Bar, XAxis, YAxis, CartesianGrid, Tooltip, Legend, ResponsiveContainer } from 'recharts'
import { api } from '../services/api'

function CLVDashboard() {
  const [summary, setSummary] = useState<any>(null)
  const [recentCLV, setRecentCLV] = useState<any[]>([])
  const [history, setHistory] = useState<any[]>([])
  const [loading, setLoading] = useState(true)
  const [strategyFilter, setStrategyFilter] = useState('')
  const [daysBack, setDaysBack] = useState(30)

  useEffect(() => {
    loadCLVData()
  }, [strategyFilter, daysBack])

  const loadCLVData = async () => {
    try {
      setLoading(true)
      const [summaryData, recentData, historyData] = await Promise.all([
        api.getCLVSummary(strategyFilter || undefined, daysBack),
        api.getRecentCLV(50, strategyFilter || undefined, false),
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

  if (loading && !summary) return <div className="page"><h1>CLV Dashboard</h1><p>Loading...</p></div>

  return (
    <div className="page">
      <h1>📈 CLV (Closing Line Value) Dashboard</h1>
      <p className="subtitle">Edge verification using Ed Thorp methodology</p>

      <div className="card">
        <h3>Filters</h3>
        <div style={{ display: 'flex', gap: '20px' }}>
          <div>
            <label>Strategy: </label>
            <input value={strategyFilter} onChange={(e) => setStrategyFilter(e.target.value)} placeholder="All" />
          </div>
          <div>
            <label>Days: </label>
            <input type="number" value={daysBack} onChange={(e) => setDaysBack(parseInt(e.target.value))} min="7" max="365" style={{ width: '60px' }} />
          </div>
        </div>
      </div>

      {summary && (
        <>
          <div className="card">
            <h3>CLV Summary</h3>
            <div className="metric-grid">
              <div className="metric-card">
                <div className="metric-label">Total Bets</div>
                <div className="metric-value">{summary.total_bets}</div>
              </div>
              <div className="metric-card">
                <div className="metric-label">Positive CLV Rate</div>
                <div className="metric-value positive">{(summary.positive_clv_rate * 100).toFixed(1)}%</div>
              </div>
              <div className="metric-card">
                <div className="metric-label">Avg CLV %</div>
                <div className={`metric-value ${summary.avg_clv_percentage >= 0 ? 'positive' : 'negative'}`}>
                  {summary.avg_clv_percentage.toFixed(2)}%
                </div>
              </div>
              <div className="metric-card">
                <div className="metric-label">Total CLV $</div>
                <div className={`metric-value ${summary.total_clv_dollars >= 0 ? 'positive' : 'negative'}`}>
                  ${summary.total_clv_dollars.toFixed(2)}
                </div>
              </div>
            </div>
          </div>

          {history.length > 0 && (
            <div className="card">
              <h3>CLV History</h3>
              <ResponsiveContainer width="100%" height={300}>
                <LineChart data={history}>
                  <CartesianGrid strokeDasharray="3 3" />
                  <XAxis dataKey="date" />
                  <YAxis />
                  <Tooltip />
                  <Legend />
                  <Line type="monotone" dataKey="avg_clv_percentage" stroke="#4caf50" name="Avg CLV %" />
                  <Line type="monotone" dataKey="positive_clv_rate" stroke="#2196f3" name="Positive CLV Rate" />
                </LineChart>
              </ResponsiveContainer>
            </div>
          )}

          {Object.keys(summary.by_strategy).length > 0 && (
            <div className="card">
              <h3>CLV by Strategy</h3>
              <table>
                <thead>
                  <tr>
                    <th>Strategy</th>
                    <th>Bets</th>
                    <th>Positive CLV</th>
                    <th>Avg CLV</th>
                    <th>Total CLV $</th>
                  </tr>
                </thead>
                <tbody>
                  {Object.entries(summary.by_strategy).map(([name, data]: [string, any]) => (
                    <tr key={name}>
                      <td>{name}</td>
                      <td>{data.count}</td>
                      <td>{data.positive_clv}</td>
                      <td className={data.avg_clv >= 0 ? 'positive' : 'negative'}>{data.avg_clv.toFixed(4)}</td>
                      <td className={data.total_clv_dollars >= 0 ? 'positive' : 'negative'}>${data.total_clv_dollars.toFixed(2)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </>
      )}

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
                {recentCLV.map((clv) => (
                  <tr key={clv.bet_id}>
                    <td style={{ fontSize: '0.85em' }}>{clv.bet_id.substring(0, 8)}...</td>
                    <td>{clv.strategy_name || 'N/A'}</td>
                    <td>{clv.bet_price.toFixed(3)}</td>
                    <td>{clv.closing_price.toFixed(3)}</td>
                    <td className={clv.clv >= 0 ? 'positive' : 'negative'}>{clv.clv.toFixed(4)}</td>
                    <td className={clv.clv_percentage >= 0 ? 'positive' : 'negative'}>{clv.clv_percentage.toFixed(2)}%</td>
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

      <div className="card">
        <h3>About CLV</h3>
        <p>
          <strong>Closing Line Value (CLV)</strong> is the gold standard for measuring betting edge, developed by Ed Thorp.
          Positive CLV means you consistently get better prices than the closing line, indicating skill rather than luck.
        </p>
        <ul style={{ lineHeight: '1.8', marginLeft: '20px' }}>
          <li><strong>Positive CLV Rate &gt; 52%:</strong> Excellent - you're beating the closing line consistently</li>
          <li><strong>Avg CLV % &gt; 1%:</strong> Very good - you have a measurable edge</li>
          <li><strong>Consistent positive CLV:</strong> Best predictor of long-term profitability</li>
        </ul>
      </div>
    </div>
  )
}

export default CLVDashboard
