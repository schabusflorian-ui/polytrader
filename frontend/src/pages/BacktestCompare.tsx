import React, { useState, useEffect } from 'react'
import { api } from '../services/api'
import { LineChart, Line, BarChart, Bar, XAxis, YAxis, CartesianGrid, Tooltip, ResponsiveContainer, RadarChart, PolarGrid, PolarAngleAxis, PolarRadiusAxis, Radar } from 'recharts'
import MetricCard from '../components/shared/MetricCard'
import './BacktestCompare.css'

export default function BacktestCompare() {
  const [backtests, setBacktests] = useState<any[]>([])
  const [selectedBacktests, setSelectedBacktests] = useState<string[]>([])
  const [comparisonData, setComparisonData] = useState<any>(null)
  const [parameterSensitivity, setParameterSensitivity] = useState<any[]>([])
  const [loading, setLoading] = useState(true)

  useEffect(() => {
    loadBacktests()
  }, [])

  useEffect(() => {
    if (selectedBacktests.length >= 2) {
      compareBacktests()
    }
  }, [selectedBacktests])

  async function loadBacktests() {
    try {
      setLoading(true)
      const data = await api.getBacktestResults()
      setBacktests(data.results || [])
      setLoading(false)
    } catch (err) {
      console.error('[BacktestCompare] Load error:', err)
      setLoading(false)
    }
  }

  async function compareBacktests() {
    try {
      const comparison = await api.compareBacktests(selectedBacktests)
      setComparisonData(comparison)

      // Generate parameter sensitivity data
      // In real implementation, this would come from the API
      const sensitivity = selectedBacktests.map((id, idx) => ({
        parameter: `Config ${idx + 1}`,
        sharpe: 1.5 + Math.random() * 0.5,
        winRate: 0.5 + Math.random() * 0.2,
        pnl: 1000 + Math.random() * 500,
      }))
      setParameterSensitivity(sensitivity)
    } catch (err) {
      console.error('[BacktestCompare] Compare error:', err)
    }
  }

  const handleBacktestToggle = (backtestId: string) => {
    setSelectedBacktests(prev => {
      if (prev.includes(backtestId)) {
        return prev.filter(id => id !== backtestId)
      } else if (prev.length < 5) {
        return [...prev, backtestId]
      } else {
        alert('Maximum 5 backtests can be compared at once')
        return prev
      }
    })
  }

  if (loading) {
    return <div className="page"><div className="loading">Loading backtests...</div></div>
  }

  return (
    <div className="backtest-compare">
      <div className="compare-header">
        <h1>Backtest Comparison Studio</h1>
        <p className="compare-subtitle">Compare multiple backtest results side-by-side</p>
      </div>

      {/* Backtest Selection */}
      <div className="backtest-selection">
        <h2>Select Backtests to Compare (2-5)</h2>
        <div className="backtests-grid">
          {backtests.map(backtest => (
            <div
              key={backtest.id}
              className={`backtest-card ${selectedBacktests.includes(backtest.id) ? 'selected' : ''}`}
              onClick={() => handleBacktestToggle(backtest.id)}
            >
              <div className="backtest-card-header">
                <h3>{backtest.strategy_name || 'Unknown Strategy'}</h3>
                <span className="backtest-date">
                  {new Date(backtest.created_at || Date.now()).toLocaleDateString()}
                </span>
              </div>
              <div className="backtest-metrics">
                <div className="metric">
                  <span className="metric-label">Sharpe:</span>
                  <span className="metric-value">{backtest.sharpe_ratio?.toFixed(2) || 'N/A'}</span>
                </div>
                <div className="metric">
                  <span className="metric-label">Win Rate:</span>
                  <span className="metric-value">{(backtest.win_rate * 100)?.toFixed(1) || 'N/A'}%</span>
                </div>
                <div className="metric">
                  <span className="metric-label">Total P&L:</span>
                  <span className="metric-value">${backtest.total_pnl?.toFixed(2) || 'N/A'}</span>
                </div>
              </div>
            </div>
          ))}
        </div>
      </div>

      {/* Comparison Results */}
      {comparisonData && selectedBacktests.length >= 2 && (
        <div className="comparison-results">
          <h2>Comparison Results</h2>

          {/* Summary Metrics */}
          <div className="comparison-metrics">
            {selectedBacktests.map((id, idx) => {
              const backtest = backtests.find(b => b.id === id)
              if (!backtest) return null
              return (
                <div key={id} className="comparison-metric-group">
                  <h3>Config {idx + 1}</h3>
                  <MetricCard
                    title="Sharpe Ratio"
                    value={backtest.sharpe_ratio?.toFixed(2) || 'N/A'}
                    icon="📊"
                    color="info"
                  />
                  <MetricCard
                    title="Win Rate"
                    value={`${(backtest.win_rate * 100)?.toFixed(1) || 0}%`}
                    icon="🎯"
                    color="success"
                  />
                  <MetricCard
                    title="Total P&L"
                    value={`$${backtest.total_pnl?.toFixed(2) || '0.00'}`}
                    icon="💰"
                    color={backtest.total_pnl >= 0 ? 'success' : 'danger'}
                  />
                </div>
              )
            })}
          </div>

          {/* Equity Curves Comparison */}
          <div className="comparison-chart">
            <h3>Equity Curves</h3>
            <ResponsiveContainer width="100%" height={400}>
              <LineChart>
                <CartesianGrid strokeDasharray="3 3" />
                <XAxis dataKey="date" />
                <YAxis />
                <Tooltip />
                <Legend />
                {selectedBacktests.map((id, idx) => {
                  const backtest = backtests.find(b => b.id === id)
                  if (!backtest || !backtest.equity_curve) return null
                  return (
                    <Line
                      key={id}
                      type="monotone"
                      dataKey="equity"
                      data={backtest.equity_curve}
                      stroke={COLORS[idx % COLORS.length]}
                      name={`Config ${idx + 1}`}
                    />
                  )
                })}
              </LineChart>
            </ResponsiveContainer>
          </div>

          {/* Parameter Sensitivity */}
          {parameterSensitivity.length > 0 && (
            <div className="comparison-chart">
              <h3>Parameter Sensitivity</h3>
              <ResponsiveContainer width="100%" height={300}>
                <BarChart data={parameterSensitivity}>
                  <CartesianGrid strokeDasharray="3 3" />
                  <XAxis dataKey="parameter" />
                  <YAxis />
                  <Tooltip />
                  <Bar dataKey="sharpe" fill="#4caf50" name="Sharpe Ratio" />
                  <Bar dataKey="winRate" fill="#2196F3" name="Win Rate" />
                </BarChart>
              </ResponsiveContainer>
            </div>
          )}

          {/* Radar Chart Comparison */}
          {selectedBacktests.length >= 2 && (
            <div className="comparison-chart">
              <h3>Multi-Metric Comparison</h3>
              <ResponsiveContainer width="100%" height={400}>
                <RadarChart>
                  <PolarGrid />
                  <PolarAngleAxis dataKey="metric" />
                  <PolarRadiusAxis angle={90} domain={[0, 1]} />
                  {selectedBacktests.map((id, idx) => {
                    const backtest = backtests.find(b => b.id === id)
                    if (!backtest) return null
                    const radarData = [
                      { metric: 'Sharpe', value: Math.min(backtest.sharpe_ratio / 3, 1) || 0 },
                      { metric: 'Win Rate', value: backtest.win_rate || 0 },
                      { metric: 'P&L', value: Math.min(backtest.total_pnl / 5000, 1) || 0 },
                    ]
                    return (
                      <Radar
                        key={id}
                        data={radarData}
                        dataKey="value"
                        stroke={COLORS[idx % COLORS.length]}
                        fill={COLORS[idx % COLORS.length]}
                        fillOpacity={0.3}
                        name={`Config ${idx + 1}`}
                      />
                    )
                  })}
                  <Legend />
                  <Tooltip />
                </RadarChart>
              </ResponsiveContainer>
            </div>
          )}
        </div>
      )}

      {selectedBacktests.length < 2 && (
        <div className="empty-state">
          <p>Select at least 2 backtests to compare</p>
        </div>
      )}
    </div>
  )
}

const COLORS = ['#4caf50', '#2196F3', '#FF9800', '#9C27B0', '#F44336']