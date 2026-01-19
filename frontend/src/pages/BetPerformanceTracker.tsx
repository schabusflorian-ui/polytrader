import { useState, useEffect } from 'react'
import { LineChart, Line, PieChart, Pie, Cell, XAxis, YAxis, CartesianGrid, Tooltip, Legend, ResponsiveContainer } from 'recharts'
import { api } from '../services/api'

function BetPerformanceTracker() {
  const [summary, setSummary] = useState<any>(null)
  const [history, setHistory] = useState<any[]>([])
  const [loading, setLoading] = useState(true)
  const [daysBack, setDaysBack] = useState(30)

  useEffect(() => {
    loadBetData()
  }, [daysBack])

  const loadBetData = async () => {
    try {
      const [summaryData, historyData] = await Promise.all([
        api.getBetPerformanceSummary(undefined, undefined, daysBack),
        api.getBetPerformanceHistory(undefined, daysBack, 'day'),
      ])
      setSummary(summaryData)
      setHistory(historyData)
    } catch (err) {
      console.error(err)
    } finally {
      setLoading(false)
    }
  }

  if (loading) return <div className="page"><h1>Bet Performance</h1><p>Loading...</p></div>

  const pieData = summary ? [
    { name: 'Wins', value: summary.winning_bets, color: '#4caf50' },
    { name: 'Losses', value: summary.losing_bets, color: '#f44336' },
  ] : []

  return (
    <div className="page">
      <h1>💰 Bet Performance Tracker</h1>
      <p className="subtitle">Win/loss analysis and profitability metrics</p>

      {summary && (
        <>
          <div className="card">
            <div className="metric-grid">
              <div className="metric-card">
                <div className="metric-label">Total Bets</div>
                <div className="metric-value">{summary.total_bets}</div>
              </div>
              <div className="metric-card">
                <div className="metric-label">Win Rate</div>
                <div className="metric-value positive">{(summary.win_rate * 100).toFixed(1)}%</div>
              </div>
              <div className="metric-card">
                <div className="metric-label">Net Profit</div>
                <div className={`metric-value ${summary.net_profit >= 0 ? 'positive' : 'negative'}`}>${summary.net_profit.toFixed(2)}</div>
              </div>
              <div className="metric-card">
                <div className="metric-label">ROI</div>
                <div className={`metric-value ${summary.roi >= 0 ? 'positive' : 'negative'}`}>{summary.roi.toFixed(2)}%</div>
              </div>
              <div className="metric-card">
                <div className="metric-label">Profit Factor</div>
                <div className="metric-value">{summary.profit_factor.toFixed(2)}</div>
              </div>
            </div>
          </div>

          <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: '20px' }}>
            <div className="card">
              <h3>Win/Loss Distribution</h3>
              <ResponsiveContainer width="100%" height={250}>
                <PieChart>
                  <Pie data={pieData} dataKey="value" nameKey="name" cx="50%" cy="50%" outerRadius={80} label>
                    {pieData.map((entry, index) => (<Cell key={`cell-${index}`} fill={entry.color} />))}
                  </Pie>
                  <Tooltip />
                  <Legend />
                </PieChart>
              </ResponsiveContainer>
            </div>
            <div className="card">
              <h3>Performance by Strategy</h3>
              <div style={{ maxHeight: '250px', overflowY: 'auto' }}>
                <table>
                  <thead><tr><th>Strategy</th><th>Bets</th><th>Win Rate</th><th>Net P&L</th></tr></thead>
                  <tbody>
                    {Object.entries(summary.by_strategy).map(([name, data]: [string, any]) => (
                      <tr key={name}>
                        <td>{name}</td>
                        <td>{data.total_bets}</td>
                        <td>{(data.win_rate * 100).toFixed(1)}%</td>
                        <td className={data.net_profit >= 0 ? 'positive' : 'negative'}>${data.net_profit.toFixed(2)}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </div>
          </div>

          {history.length > 0 && (
            <div className="card">
              <h3>Cumulative P&L</h3>
              <ResponsiveContainer width="100%" height={300}>
                <LineChart data={history}>
                  <CartesianGrid strokeDasharray="3 3" />
                  <XAxis dataKey="date" />
                  <YAxis />
                  <Tooltip />
                  <Legend />
                  <Line type="monotone" dataKey="cumulative_pnl" stroke="#4caf50" name="Cumulative P&L" />
                </LineChart>
              </ResponsiveContainer>
            </div>
          )}
        </>
      )}
    </div>
  )
}

export default BetPerformanceTracker
