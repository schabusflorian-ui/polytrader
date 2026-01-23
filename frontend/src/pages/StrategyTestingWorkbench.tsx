import React, { useState, useEffect } from 'react'
import { api } from '../services/api'
import { LineChart, Line, BarChart, Bar, ScatterChart, Scatter, XAxis, YAxis, CartesianGrid, Tooltip, ResponsiveContainer } from 'recharts'
import MultiTimeframeChart from '../components/charts/MultiTimeframeChart'
import './StrategyTestingWorkbench.css'

export default function StrategyTestingWorkbench() {
  const [strategies, setStrategies] = useState<any[]>([])
  const [selectedStrategies, setSelectedStrategies] = useState<string[]>([])
  const [testResults, setTestResults] = useState<any[]>([])
  const [optimizationResults, setOptimizationResults] = useState<any[]>([])
  const [walkForwardResults, setWalkForwardResults] = useState<any[]>([])
  const [loading, setLoading] = useState(false)

  useEffect(() => {
    loadStrategies()
  }, [])

  async function loadStrategies() {
    try {
      const data = await api.getStrategies()
      setStrategies(data)
    } catch (err) {
      console.error('[TestingWorkbench] Load error:', err)
    }
  }

  const handleRunTest = async () => {
    if (selectedStrategies.length === 0) {
      alert('Please select at least one strategy')
      return
    }

    setLoading(true)
    try {
      // In real implementation, this would run the test
      const results = selectedStrategies.map(strategy => ({
        strategy,
        sharpe: 1.2 + Math.random() * 0.8,
        winRate: 0.5 + Math.random() * 0.2,
        totalPnl: 1000 + Math.random() * 2000,
        maxDrawdown: 0.1 + Math.random() * 0.1,
      }))
      setTestResults(results)
    } catch (err) {
      console.error('[TestingWorkbench] Test error:', err)
    } finally {
      setLoading(false)
    }
  }

  const handleOptimize = async () => {
    if (selectedStrategies.length === 0) return

    setLoading(true)
    try {
      // Simulate parameter optimization
      const optimization = []
      for (let i = 0; i < 20; i++) {
        optimization.push({
          parameter: `param_${i}`,
          value: 0.5 + Math.random() * 0.5,
          sharpe: 1.0 + Math.random() * 1.0,
          pnl: 500 + Math.random() * 1500,
        })
      }
      setOptimizationResults(optimization)
    } catch (err) {
      console.error('[TestingWorkbench] Optimization error:', err)
    } finally {
      setLoading(false)
    }
  }

  return (
    <div className="testing-workbench">
      <div className="workbench-header">
        <h1>Strategy Testing Workbench</h1>
        <p className="workbench-subtitle">Comprehensive testing, optimization, and walk-forward analysis</p>
      </div>

      <div className="workbench-grid">
        {/* Left: Strategy Selection & Controls */}
        <div className="workbench-section">
          <h2>Test Configuration</h2>
          
          <div className="strategy-selector">
            <label>Select Strategies to Test</label>
            <div className="strategy-checkboxes">
              {strategies.map(strategy => (
                <label key={strategy.name} className="strategy-option">
                  <input
                    type="checkbox"
                    checked={selectedStrategies.includes(strategy.name)}
                    onChange={e => {
                      if (e.target.checked) {
                        setSelectedStrategies(prev => [...prev, strategy.name])
                      } else {
                        setSelectedStrategies(prev => prev.filter(s => s !== strategy.name))
                      }
                    }}
                  />
                  <span>{strategy.name}</span>
                </label>
              ))}
            </div>
          </div>

          <div className="test-actions">
            <button className="btn-primary" onClick={handleRunTest} disabled={loading || selectedStrategies.length === 0}>
              {loading ? 'Running...' : 'Run Backtest'}
            </button>
            <button className="btn-secondary" onClick={handleOptimize} disabled={loading || selectedStrategies.length === 0}>
              Optimize Parameters
            </button>
          </div>
        </div>

        {/* Center: Side-by-Side Comparison */}
        {testResults.length > 0 && (
          <div className="workbench-section">
            <h2>Test Results Comparison</h2>
            <div className="comparison-table">
              <table>
                <thead>
                  <tr>
                    <th>Strategy</th>
                    <th>Sharpe</th>
                    <th>Win Rate</th>
                    <th>Total P&L</th>
                    <th>Max DD</th>
                  </tr>
                </thead>
                <tbody>
                  {testResults.map((result, idx) => (
                    <tr key={idx}>
                      <td>{result.strategy}</td>
                      <td>{result.sharpe.toFixed(2)}</td>
                      <td>{(result.winRate * 100).toFixed(1)}%</td>
                      <td className={result.totalPnl >= 0 ? 'positive' : 'negative'}>
                        ${result.totalPnl.toFixed(2)}
                      </td>
                      <td className="negative">{(result.maxDrawdown * 100).toFixed(1)}%</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>

            {/* Performance Chart */}
            <div className="performance-chart">
              <h3>Performance Comparison</h3>
              <ResponsiveContainer width="100%" height={300}>
                <BarChart data={testResults}>
                  <CartesianGrid strokeDasharray="3 3" />
                  <XAxis dataKey="strategy" />
                  <YAxis />
                  <Tooltip />
                  <Bar dataKey="sharpe" fill="#4caf50" name="Sharpe Ratio" />
                  <Bar dataKey="winRate" fill="#2196F3" name="Win Rate" />
                </BarChart>
              </ResponsiveContainer>
            </div>
          </div>
        )}

        {/* Right: Optimization Results */}
        {optimizationResults.length > 0 && (
          <div className="workbench-section">
            <h2>Parameter Optimization</h2>
            <div className="optimization-chart">
              <ResponsiveContainer width="100%" height={300}>
                <ScatterChart data={optimizationResults}>
                  <CartesianGrid strokeDasharray="3 3" />
                  <XAxis dataKey="value" name="Parameter Value" />
                  <YAxis dataKey="sharpe" name="Sharpe Ratio" />
                  <Tooltip cursor={{ strokeDasharray: '3 3' }} />
                  <Scatter dataKey="sharpe" fill="#4caf50" />
                </ScatterChart>
              </ResponsiveContainer>
            </div>

            <div className="optimization-results">
              <h3>Best Parameters</h3>
              {optimizationResults
                .sort((a, b) => b.sharpe - a.sharpe)
                .slice(0, 5)
                .map((result, idx) => (
                  <div key={idx} className="optimization-item">
                    <span>{result.parameter}: {result.value.toFixed(2)}</span>
                    <span>Sharpe: {result.sharpe.toFixed(2)}</span>
                  </div>
                ))}
            </div>
          </div>
        )}
      </div>
    </div>
  )
}