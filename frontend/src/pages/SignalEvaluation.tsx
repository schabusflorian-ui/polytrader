import React, { useEffect, useState } from 'react'
import { PieChart, Pie, Cell, BarChart, Bar, ScatterChart, Scatter, LineChart, Line, XAxis, YAxis, CartesianGrid, Tooltip, Legend, ResponsiveContainer } from 'recharts'

const COLORS = ['#22c55e', '#ef4444', '#ffc658']
const ACTION_COLORS = { TAKE: '#22c55e', SKIP: '#ef4444', REDUCE: '#ffc658' }

export default function SignalEvaluation() {
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)
  const [summary, setSummary] = useState<any>(null)
  const [selectedEvaluation, setSelectedEvaluation] = useState<any>(null)
  const [hoursBack, setHoursBack] = useState(24)
  const [actionFilter, setActionFilter] = useState('')
  const [strategyFilter, setStrategyFilter] = useState('')

  useEffect(() => {
    loadSummary()
    const interval = setInterval(loadSummary, 30000) // Refresh every 30 seconds
    return () => clearInterval(interval)
  }, [hoursBack, actionFilter, strategyFilter])

  async function loadSummary() {
    try {
      setLoading(true)
      setError(null)
      
      let url = `/signals/recent-evaluations?hours_back=${hoursBack}&limit=100`
      if (actionFilter) url += `&action=${actionFilter}`
      if (strategyFilter) url += `&strategy_name=${strategyFilter}`
      
      const data = await fetch(url).then(r => r.json())
      setSummary(data)
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to load signal evaluations')
    } finally {
      setLoading(false)
    }
  }

  async function loadEvaluationDetail(signalId: string) {
    try {
      const data = await fetch(`/signals/evaluation/${signalId}`).then(r => r.json())
      setSelectedEvaluation(data)
    } catch (err) {
      console.error('Failed to load evaluation detail:', err)
    }
  }

  if (loading && !summary) {
    return <div className="loading">Loading signal evaluations...</div>
  }

  if (error && !summary) {
    return <div className="error">Error: {error}</div>
  }

  // Prepare pie chart data
  const actionBreakdown = summary ? [
    { name: 'TAKE', value: summary.take_count },
    { name: 'SKIP', value: summary.skip_count },
    { name: 'REDUCE', value: summary.reduce_count },
  ].filter(d => d.value > 0) : []

  return (
    <div>
      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '1rem' }}>
        <h1>Signal Evaluation Inspector</h1>
        <button onClick={loadSummary} className="button" disabled={loading}>
          {loading ? 'Loading...' : 'Refresh'}
        </button>
      </div>

      {error && <div className="error" style={{ marginBottom: '1rem' }}>Error: {error}</div>}

      {/* Filters */}
      <div className="card" style={{ marginBottom: '1rem' }}>
        <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(180px, 1fr))', gap: '1rem' }}>
          <div>
            <label style={{ display: 'block', marginBottom: '0.5rem', fontWeight: 600 }}>
              Time Period
            </label>
            <select
              value={hoursBack}
              onChange={(e) => setHoursBack(Number(e.target.value))}
              style={{ width: '100%', padding: '0.5rem', border: '1px solid #ddd', borderRadius: '4px' }}
            >
              <option value={1}>Last Hour</option>
              <option value={6}>Last 6 Hours</option>
              <option value={24}>Last 24 Hours</option>
              <option value={72}>Last 3 Days</option>
              <option value={168}>Last Week</option>
            </select>
          </div>
          <div>
            <label style={{ display: 'block', marginBottom: '0.5rem', fontWeight: 600 }}>
              Action
            </label>
            <select
              value={actionFilter}
              onChange={(e) => setActionFilter(e.target.value)}
              style={{ width: '100%', padding: '0.5rem', border: '1px solid #ddd', borderRadius: '4px' }}
            >
              <option value="">All Actions</option>
              <option value="TAKE">TAKE</option>
              <option value="SKIP">SKIP</option>
              <option value="REDUCE">REDUCE</option>
            </select>
          </div>
          <div>
            <label style={{ display: 'block', marginBottom: '0.5rem', fontWeight: 600 }}>
              Strategy
            </label>
            <input
              type="text"
              placeholder="Filter by strategy..."
              value={strategyFilter}
              onChange={(e) => setStrategyFilter(e.target.value)}
              style={{ width: '100%', padding: '0.5rem', border: '1px solid #ddd', borderRadius: '4px' }}
            />
          </div>
        </div>
      </div>

      {summary && (
        <>
          {/* Summary Stats */}
          <div className="stats-grid" style={{ marginBottom: '2rem' }}>
            <div className="stat-card">
              <h3>Total Evaluations</h3>
              <div className="value">{summary.total_count}</div>
            </div>
            <div className="stat-card">
              <h3>TAKE</h3>
              <div className="value" style={{ color: '#22c55e' }}>{summary.take_count}</div>
              <div style={{ fontSize: '0.875rem', color: '#666', marginTop: '0.5rem' }}>
                {summary.total_count > 0 ? `${((summary.take_count / summary.total_count) * 100).toFixed(1)}%` : '0%'}
              </div>
            </div>
            <div className="stat-card">
              <h3>SKIP</h3>
              <div className="value" style={{ color: '#ef4444' }}>{summary.skip_count}</div>
              <div style={{ fontSize: '0.875rem', color: '#666', marginTop: '0.5rem' }}>
                {summary.total_count > 0 ? `${((summary.skip_count / summary.total_count) * 100).toFixed(1)}%` : '0%'}
              </div>
            </div>
            <div className="stat-card">
              <h3>REDUCE</h3>
              <div className="value" style={{ color: '#ffc658' }}>{summary.reduce_count}</div>
              <div style={{ fontSize: '0.875rem', color: '#666', marginTop: '0.5rem' }}>
                {summary.total_count > 0 ? `${((summary.reduce_count / summary.total_count) * 100).toFixed(1)}%` : '0%'}
              </div>
            </div>
            <div className="stat-card">
              <h3>Avg Edge</h3>
              <div className="value" style={{ color: summary.avg_edge >= 0 ? '#22c55e' : '#ef4444' }}>
                {(summary.avg_edge * 100).toFixed(2)}%
              </div>
            </div>
            <div className="stat-card">
              <h3>Avg Confidence</h3>
              <div className="value">{(summary.avg_confidence * 100).toFixed(1)}%</div>
            </div>
          </div>

          {/* Charts */}
          <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(400px, 1fr))', gap: '1rem', marginBottom: '2rem' }}>
            {/* Action Breakdown */}
            {actionBreakdown.length > 0 && (
              <div className="card">
                <h2>Action Breakdown</h2>
                <ResponsiveContainer width="100%" height={300}>
                  <PieChart>
                    <Pie
                      data={actionBreakdown}
                      cx="50%"
                      cy="50%"
                      labelLine={false}
                      label={({ name, value }) => `${name}: ${value}`}
                      outerRadius={80}
                      fill="#8884d8"
                      dataKey="value"
                    >
                      {actionBreakdown.map((entry) => (
                        <Cell key={entry.name} fill={ACTION_COLORS[entry.name as keyof typeof ACTION_COLORS]} />
                      ))}
                    </Pie>
                    <Tooltip />
                    <Legend />
                  </PieChart>
                </ResponsiveContainer>
              </div>
            )}

            {/* Edge Distribution */}
            {summary.evaluations.length > 0 && (
              <div className="card">
                <h2>Edge Distribution</h2>
                <ResponsiveContainer width="100%" height={300}>
                  <BarChart data={summary.evaluations.slice(0, 30)}>
                    <CartesianGrid strokeDasharray="3 3" />
                    <XAxis dataKey="strategy_name" angle={-45} textAnchor="end" height={100} />
                    <YAxis />
                    <Tooltip formatter={(value: number) => `${(value * 100).toFixed(2)}%`} />
                    <Bar dataKey="true_edge" fill="#8884d8" name="Edge">
                      {summary.evaluations.slice(0, 30).map((entry: any, index: number) => (
                        <Cell key={`cell-${index}`} fill={entry.true_edge > 0 ? '#22c55e' : '#ef4444'} />
                      ))}
                    </Bar>
                  </BarChart>
                </ResponsiveContainer>
              </div>
            )}
          </div>

          {/* Evaluations Table */}
          <div className="card" style={{ marginBottom: '2rem' }}>
            <h2>Recent Evaluations</h2>
            <table className="table">
              <thead>
                <tr>
                  <th>Time</th>
                  <th>Strategy</th>
                  <th>Market</th>
                  <th>Edge</th>
                  <th>Kelly %</th>
                  <th>Confidence</th>
                  <th>Action</th>
                  <th>Details</th>
                </tr>
              </thead>
              <tbody>
                {summary.evaluations.map((evaluation: any) => (
                  <tr key={evaluation.signal_id}>
                    <td>{new Date(evaluation.timestamp).toLocaleTimeString()}</td>
                    <td>{evaluation.strategy_name}</td>
                    <td style={{ maxWidth: '200px', overflow: 'hidden', textOverflow: 'ellipsis' }}>
                      {evaluation.market_id.substring(0, 20)}...
                    </td>
                    <td style={{ color: evaluation.true_edge >= 0 ? '#22c55e' : '#ef4444', fontWeight: 600 }}>
                      {(evaluation.true_edge * 100).toFixed(2)}%
                    </td>
                    <td>{evaluation.kelly_fraction ? `${(evaluation.kelly_fraction * 100).toFixed(1)}%` : 'N/A'}</td>
                    <td>{(evaluation.confidence_score * 100).toFixed(1)}%</td>
                    <td>
                      <span style={{
                        padding: '0.25rem 0.5rem',
                        borderRadius: '4px',
                        backgroundColor: ACTION_COLORS[evaluation.recommended_action as keyof typeof ACTION_COLORS] || '#666',
                        color: 'white',
                        fontSize: '0.75rem',
                        fontWeight: 600,
                      }}>
                        {evaluation.recommended_action}
                      </span>
                    </td>
                    <td>
                      <button
                        onClick={() => loadEvaluationDetail(evaluation.signal_id)}
                        className="button"
                        style={{ padding: '0.25rem 0.5rem', fontSize: '0.875rem' }}
                      >
                        View
                      </button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>

          {/* Selected Evaluation Detail */}
          {selectedEvaluation && (
            <div className="card">
              <h2>Evaluation Detail</h2>
              <div className="stats-grid" style={{ marginBottom: '1rem' }}>
                <div className="stat-card">
                  <h3>True Edge</h3>
                  <div className="value" style={{ color: selectedEvaluation.true_edge >= 0 ? '#22c55e' : '#ef4444' }}>
                    {(selectedEvaluation.true_edge * 100).toFixed(2)}%
                  </div>
                </div>
                <div className="stat-card">
                  <h3>Kelly Fraction</h3>
                  <div className="value">
                    {selectedEvaluation.kelly_fraction ? `${(selectedEvaluation.kelly_fraction * 100).toFixed(1)}%` : 'N/A'}
                  </div>
                </div>
                <div className="stat-card">
                  <h3>Confidence</h3>
                  <div className="value">{(selectedEvaluation.confidence_score * 100).toFixed(1)}%</div>
                </div>
                <div className="stat-card">
                  <h3>Action</h3>
                  <div style={{ marginTop: '0.5rem' }}>
                    <span style={{
                      padding: '0.5rem 1rem',
                      borderRadius: '4px',
                      backgroundColor: ACTION_COLORS[selectedEvaluation.recommended_action as keyof typeof ACTION_COLORS] || '#666',
                      color: 'white',
                      fontSize: '1rem',
                      fontWeight: 600,
                    }}>
                      {selectedEvaluation.recommended_action}
                    </span>
                  </div>
                </div>
              </div>

              <table className="table">
                <tbody>
                  <tr>
                    <td><strong>Signal ID</strong></td>
                    <td>{selectedEvaluation.signal_id}</td>
                  </tr>
                  <tr>
                    <td><strong>Strategy</strong></td>
                    <td>{selectedEvaluation.strategy_name}</td>
                  </tr>
                  <tr>
                    <td><strong>Market</strong></td>
                    <td>{selectedEvaluation.market_id}</td>
                  </tr>
                  <tr>
                    <td><strong>Strategy Probability</strong></td>
                    <td>{(selectedEvaluation.strategy_probability * 100).toFixed(2)}%</td>
                  </tr>
                  <tr>
                    <td><strong>Market Price</strong></td>
                    <td>{(selectedEvaluation.market_price * 100).toFixed(2)}%</td>
                  </tr>
                  {selectedEvaluation.calibrated_probability && (
                    <tr>
                      <td><strong>Calibrated Probability</strong></td>
                      <td>{(selectedEvaluation.calibrated_probability * 100).toFixed(2)}%</td>
                    </tr>
                  )}
                  <tr>
                    <td><strong>Value Bet?</strong></td>
                    <td>{selectedEvaluation.is_value_bet ? 'YES' : 'NO'}</td>
                  </tr>
                  {selectedEvaluation.tail_risk_impact && (
                    <tr>
                      <td><strong>Tail Risk Impact</strong></td>
                      <td>{selectedEvaluation.tail_risk_impact.toFixed(4)}</td>
                    </tr>
                  )}
                  {selectedEvaluation.recommended_position_size && (
                    <tr>
                      <td><strong>Recommended Size</strong></td>
                      <td>${selectedEvaluation.recommended_position_size.toFixed(2)}</td>
                    </tr>
                  )}
                  <tr>
                    <td><strong>Timestamp</strong></td>
                    <td>{new Date(selectedEvaluation.timestamp).toLocaleString()}</td>
                  </tr>
                </tbody>
              </table>
            </div>
          )}
        </>
      )}
    </div>
  )
}
