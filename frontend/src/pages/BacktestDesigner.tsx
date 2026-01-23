import React, { useState, useEffect } from 'react'
import { useNavigate } from 'react-router-dom'
import { api } from '../services/api'
import './BacktestDesigner.css'

export default function BacktestDesigner() {
  const navigate = useNavigate()
  const [strategies, setStrategies] = useState<any[]>([])
  const [selectedStrategies, setSelectedStrategies] = useState<string[]>([])
  const [dateRange, setDateRange] = useState({ start: '', end: '' })
  const [marketFilters, setMarketFilters] = useState({
    categories: [] as string[],
    minLiquidity: 0,
    minVolume: 0,
  })
  const [parameterSweep, setParameterSweep] = useState<any>({})
  const [backtestQueue, setBacktestQueue] = useState<any[]>([])
  const [running, setRunning] = useState(false)

  useEffect(() => {
    loadStrategies()
  }, [])

  async function loadStrategies() {
    try {
      const data = await api.getStrategies()
      setStrategies(data)
    } catch (err) {
      console.error('[BacktestDesigner] Load error:', err)
    }
  }

  const handleAddToQueue = () => {
    if (selectedStrategies.length === 0) {
      alert('Please select at least one strategy')
      return
    }

    const backtest = {
      id: Date.now().toString(),
      strategies: selectedStrategies,
      dateRange,
      marketFilters,
      parameterSweep,
      status: 'pending',
      createdAt: new Date(),
    }

    setBacktestQueue(prev => [...prev, backtest])
  }

  const handleRunBacktest = async (backtestId: string) => {
    const backtest = backtestQueue.find(b => b.id === backtestId)
    if (!backtest) return

    setRunning(true)
    try {
      // In real implementation, this would call the backtest API
      alert('Backtest started! (This would integrate with backend)')
      // Update status
      setBacktestQueue(prev =>
        prev.map(b => (b.id === backtestId ? { ...b, status: 'running' } : b))
      )
    } catch (err) {
      console.error('[BacktestDesigner] Run error:', err)
    } finally {
      setRunning(false)
    }
  }

  const handleViewResults = (backtestId: string) => {
    navigate(`/analytics/backtest?backtest_id=${backtestId}`)
  }

  return (
    <div className="backtest-designer">
      <div className="designer-header">
        <h1>Backtest Designer</h1>
        <p className="designer-subtitle">Configure and run historical strategy backtests</p>
      </div>

      <div className="designer-grid">
        {/* Left: Configuration */}
        <div className="designer-section">
          <h2>Backtest Configuration</h2>

          {/* Strategy Selection */}
          <div className="config-group">
            <label>Select Strategies</label>
            <div className="strategy-selector">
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

          {/* Date Range */}
          <div className="config-group">
            <label>Date Range</label>
            <div className="date-range">
              <input
                type="date"
                value={dateRange.start}
                onChange={e => setDateRange(prev => ({ ...prev, start: e.target.value }))}
              />
              <span>to</span>
              <input
                type="date"
                value={dateRange.end}
                onChange={e => setDateRange(prev => ({ ...prev, end: e.target.value }))}
              />
            </div>
          </div>

          {/* Market Filters */}
          <div className="config-group">
            <label>Market Filters</label>
            <div className="filter-inputs">
              <div className="filter-field">
                <label>Min Liquidity ($)</label>
                <input
                  type="number"
                  value={marketFilters.minLiquidity}
                  onChange={e => setMarketFilters(prev => ({ ...prev, minLiquidity: parseFloat(e.target.value) || 0 }))}
                  min="0"
                />
              </div>
              <div className="filter-field">
                <label>Min Volume 24h ($)</label>
                <input
                  type="number"
                  value={marketFilters.minVolume}
                  onChange={e => setMarketFilters(prev => ({ ...prev, minVolume: parseFloat(e.target.value) || 0 }))}
                  min="0"
                />
              </div>
            </div>
          </div>

          {/* Parameter Sweep */}
          <div className="config-group">
            <label>Parameter Sweep (Optional)</label>
            <div className="parameter-sweep">
              <p className="help-text">Configure parameter ranges to test multiple configurations</p>
              <div className="sweep-inputs">
                <input type="text" placeholder="Parameter name (e.g., lookback_period)" />
                <input type="number" placeholder="Min" />
                <input type="number" placeholder="Max" />
                <input type="number" placeholder="Step" />
              </div>
            </div>
          </div>

          <button className="btn-primary" onClick={handleAddToQueue}>
            Add to Queue
          </button>
        </div>

        {/* Right: Queue & Results */}
        <div className="designer-section">
          <h2>Backtest Queue</h2>
          <div className="backtest-queue">
            {backtestQueue.length === 0 ? (
              <div className="empty-state">
                <p>No backtests in queue</p>
                <p className="help-text">Configure a backtest and click "Add to Queue"</p>
              </div>
            ) : (
              backtestQueue.map(backtest => (
                <div key={backtest.id} className="queue-item">
                  <div className="queue-header">
                    <div>
                      <h3>Backtest #{backtest.id.slice(-6)}</h3>
                      <span className="queue-status">{backtest.status}</span>
                    </div>
                    <span className="queue-date">
                      {new Date(backtest.createdAt).toLocaleString()}
                    </span>
                  </div>
                  <div className="queue-details">
                    <div className="detail-item">
                      <span className="detail-label">Strategies:</span>
                      <span className="detail-value">{backtest.strategies.join(', ')}</span>
                    </div>
                    <div className="detail-item">
                      <span className="detail-label">Date Range:</span>
                      <span className="detail-value">
                        {backtest.dateRange.start} to {backtest.dateRange.end}
                      </span>
                    </div>
                  </div>
                  <div className="queue-actions">
                    {backtest.status === 'pending' && (
                      <button
                        className="btn-primary"
                        onClick={() => handleRunBacktest(backtest.id)}
                        disabled={running}
                      >
                        Run
                      </button>
                    )}
                    {backtest.status === 'completed' && (
                      <button
                        className="btn-secondary"
                        onClick={() => handleViewResults(backtest.id)}
                      >
                        View Results
                      </button>
                    )}
                  </div>
                </div>
              ))
            )}
          </div>
        </div>
      </div>
    </div>
  )
}