import { useState, useEffect } from 'react'
import { LineChart, Line, BarChart, Bar, XAxis, YAxis, CartesianGrid, Tooltip, Legend, ResponsiveContainer } from 'recharts'
import { api } from '../services/api'

interface BacktestSummary {
  id: string
  strategy_name: string
  start_date: string
  end_date: string
  initial_capital: number
  final_equity: number
  total_return_pct: number
  sharpe_ratio: number
  max_drawdown_pct: number
  total_trades: number
  win_rate: number
  created_at: string
}

interface BacktestDetail {
  id: string
  strategy_name: string
  total_return_pct: number
  sharpe_ratio: number
  sortino_ratio: number
  max_drawdown_pct: number
  calmar_ratio: number
  total_trades: number
  winning_trades: number
  losing_trades: number
  win_rate: number
  profit_factor: number
  equity_curve: Array<{timestamp: string, equity: number}>
  trades: Array<any>
}

function BacktestVisualization() {
  const [backtests, setBacktests] = useState<BacktestSummary[]>([])
  const [selectedBacktest, setSelectedBacktest] = useState<BacktestDetail | null>(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)
  
  // Filters
  const [strategyFilter, setStrategyFilter] = useState('')
  const [uniqueStrategies, setUniqueStrategies] = useState<string[]>([])

  useEffect(() => {
    loadBacktests()
  }, [strategyFilter])

  const loadBacktests = async () => {
    try {
      setLoading(true)
      setError(null)
      
      const results = await api.getBacktestResults(strategyFilter || undefined, 50)
      setBacktests(results)
      
      // Extract unique strategies
      const strategies = [...new Set(results.map((b: BacktestSummary) => b.strategy_name))]
      setUniqueStrategies(strategies)
      
    } catch (err: any) {
      console.error('Failed to load backtests:', err)
      setError(err.message || 'Failed to load backtests')
    } finally {
      setLoading(false)
    }
  }

  const loadBacktestDetail = async (backtestId: string) => {
    try {
      const detail = await api.getBacktestDetail(backtestId)
      setSelectedBacktest(detail)
    } catch (err: any) {
      console.error('Failed to load backtest detail:', err)
      alert(`Failed to load details: ${err.message}`)
    }
  }

  if (loading && backtests.length === 0) {
    return <div className="page"><h1>Backtest Visualization</h1><p>Loading...</p></div>
  }

  return (
    <div className="page">
      <h1>📈 Backtest Visualization</h1>
      <p className="subtitle">Historical backtest results and performance analysis</p>

      {/* Filters */}
      <div className="card">
        <h3>Filters</h3>
        <div style={{ display: 'flex', gap: '20px', alignItems: 'center' }}>
          <div>
            <label>Strategy: </label>
            <select value={strategyFilter} onChange={(e) => setStrategyFilter(e.target.value)}>
              <option value="">All Strategies</option>
              {uniqueStrategies.map(s => (
                <option key={s} value={s}>{s}</option>
              ))}
            </select>
          </div>
          <button onClick={loadBacktests}>Refresh</button>
        </div>
      </div>

      {error && <div className="card"><p className="error">{error}</p></div>}

      {/* Backtest List */}
      <div className="card">
        <h3>Backtest Results ({backtests.length})</h3>
        <div style={{ maxHeight: '400px', overflowY: 'auto' }}>
          <table>
            <thead>
              <tr>
                <th>Strategy</th>
                <th>Period</th>
                <th>Return %</th>
                <th>Sharpe</th>
                <th>Max DD %</th>
                <th>Trades</th>
                <th>Win Rate</th>
                <th>Actions</th>
              </tr>
            </thead>
            <tbody>
              {backtests.map((bt) => (
                <tr key={bt.id}>
                  <td>{bt.strategy_name}</td>
                  <td style={{ fontSize: '0.85em' }}>
                    {new Date(bt.start_date).toLocaleDateString()} - {new Date(bt.end_date).toLocaleDateString()}
                  </td>
                  <td className={bt.total_return_pct >= 0 ? 'positive' : 'negative'}>
                    {bt.total_return_pct.toFixed(2)}%
                  </td>
                  <td>{bt.sharpe_ratio.toFixed(2)}</td>
                  <td className="negative">{bt.max_drawdown_pct.toFixed(2)}%</td>
                  <td>{bt.total_trades}</td>
                  <td>{(bt.win_rate * 100).toFixed(1)}%</td>
                  <td>
                    <button onClick={() => loadBacktestDetail(bt.id)}>View Details</button>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>

      {/* Backtest Detail */}
      {selectedBacktest && (
        <>
          <div className="card">
            <h3>Detailed Results: {selectedBacktest.strategy_name}</h3>
            <div className="metric-grid">
              <div className="metric-card">
                <div className="metric-label">Total Return</div>
                <div className={`metric-value ${selectedBacktest.total_return_pct >= 0 ? 'positive' : 'negative'}`}>
                  {selectedBacktest.total_return_pct.toFixed(2)}%
                </div>
              </div>
              <div className="metric-card">
                <div className="metric-label">Sharpe Ratio</div>
                <div className="metric-value">{selectedBacktest.sharpe_ratio.toFixed(2)}</div>
              </div>
              <div className="metric-card">
                <div className="metric-label">Sortino Ratio</div>
                <div className="metric-value">{selectedBacktest.sortino_ratio.toFixed(2)}</div>
              </div>
              <div className="metric-card">
                <div className="metric-label">Calmar Ratio</div>
                <div className="metric-value">{selectedBacktest.calmar_ratio.toFixed(2)}</div>
              </div>
              <div className="metric-card">
                <div className="metric-label">Max Drawdown</div>
                <div className="metric-value negative">{selectedBacktest.max_drawdown_pct.toFixed(2)}%</div>
              </div>
              <div className="metric-card">
                <div className="metric-label">Total Trades</div>
                <div className="metric-value">{selectedBacktest.total_trades}</div>
              </div>
              <div className="metric-card">
                <div className="metric-label">Win Rate</div>
                <div className="metric-value">{(selectedBacktest.win_rate * 100).toFixed(1)}%</div>
              </div>
              <div className="metric-card">
                <div className="metric-label">Profit Factor</div>
                <div className="metric-value">{selectedBacktest.profit_factor.toFixed(2)}</div>
              </div>
            </div>
          </div>

          {/* Equity Curve */}
          {selectedBacktest.equity_curve && selectedBacktest.equity_curve.length > 0 && (
            <div className="card">
              <h3>Equity Curve</h3>
              <ResponsiveContainer width="100%" height={300}>
                <LineChart data={selectedBacktest.equity_curve}>
                  <CartesianGrid strokeDasharray="3 3" />
                  <XAxis 
                    dataKey="timestamp" 
                    tickFormatter={(value) => new Date(value).toLocaleDateString()}
                  />
                  <YAxis />
                  <Tooltip 
                    labelFormatter={(value) => new Date(value).toLocaleString()}
                    formatter={(value: number) => [`$${value.toFixed(2)}`, 'Equity']}
                  />
                  <Legend />
                  <Line type="monotone" dataKey="equity" stroke="#4caf50" name="Portfolio Equity" />
                </LineChart>
              </ResponsiveContainer>
            </div>
          )}

          {/* Trade Win/Loss Distribution */}
          <div className="card">
            <h3>Trade Distribution</h3>
            <ResponsiveContainer width="100%" height={200}>
              <BarChart data={[
                { name: 'Winning Trades', count: selectedBacktest.winning_trades },
                { name: 'Losing Trades', count: selectedBacktest.losing_trades },
              ]}>
                <CartesianGrid strokeDasharray="3 3" />
                <XAxis dataKey="name" />
                <YAxis />
                <Tooltip />
                <Legend />
                <Bar dataKey="count" fill="#4caf50" />
              </BarChart>
            </ResponsiveContainer>
          </div>

          {/* Recent Trades */}
          {selectedBacktest.trades && selectedBacktest.trades.length > 0 && (
            <div className="card">
              <h3>Recent Trades ({selectedBacktest.trades.length})</h3>
              <div style={{ maxHeight: '300px', overflowY: 'auto' }}>
                <table>
                  <thead>
                    <tr>
                      <th>Market</th>
                      <th>Entry</th>
                      <th>Exit</th>
                      <th>PnL</th>
                      <th>Result</th>
                    </tr>
                  </thead>
                  <tbody>
                    {selectedBacktest.trades.slice(0, 50).map((trade, idx) => (
                      <tr key={idx}>
                        <td style={{ fontSize: '0.85em' }}>{trade.market_id || 'N/A'}</td>
                        <td>{trade.entry_price ? `$${trade.entry_price.toFixed(3)}` : 'N/A'}</td>
                        <td>{trade.exit_price ? `$${trade.exit_price.toFixed(3)}` : 'N/A'}</td>
                        <td className={trade.pnl >= 0 ? 'positive' : 'negative'}>
                          ${trade.pnl?.toFixed(2) || 'N/A'}
                        </td>
                        <td>
                          <span className={`badge ${trade.is_winning ? 'badge-success' : 'badge-danger'}`}>
                            {trade.is_winning ? 'Win' : 'Loss'}
                          </span>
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
    </div>
  )
}

export default BacktestVisualization
