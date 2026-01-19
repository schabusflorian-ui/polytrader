import React, { useState, useEffect } from 'react'
import { api } from '../services/api'
import { Strategy } from '../types/strategy'
import { Market } from '../types/market'
import { Signal } from '../types/market'
import { Order } from '../types/market'

type TestType = 'strategy' | 'signal-generation' | 'trade-planning'

export default function StrategyTesting() {
  const [testType, setTestType] = useState<TestType>('strategy')
  const [strategies, setStrategies] = useState<Strategy[]>([])
  const [markets, setMarkets] = useState<Market[]>([])
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [results, setResults] = useState<any>(null)

  // Form state
  const [selectedStrategy, setSelectedStrategy] = useState('')
  const [selectedMarket, setSelectedMarket] = useState('')
  const [selectedMarkets, setSelectedMarkets] = useState<string[]>([])
  const [selectedStrategies, setSelectedStrategies] = useState<string[]>([])
  const [accountEquity, setAccountEquity] = useState('10000')
  const [maxTrades, setMaxTrades] = useState('10')
  const [minSignalStrength, setMinSignalStrength] = useState('0.6')

  useEffect(() => {
    async function loadData() {
      try {
        const [strategiesData, marketsData] = await Promise.all([
          api.getStrategies(),
          api.getMarkets({ limit: 100 }),
        ])
        setStrategies(strategiesData)
        setMarkets(marketsData)
      } catch (err) {
        setError(err instanceof Error ? err.message : 'Failed to load data')
      }
    }
    loadData()
  }, [])

  const handleTestStrategy = async () => {
    if (!selectedStrategy || !selectedMarket) {
      alert('Please select a strategy and market')
      return
    }

    try {
      setLoading(true)
      setError(null)
      const result = await api.testStrategy({
        strategy_name: selectedStrategy,
        market_id: selectedMarket,
      })
      setResults(result)
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Test failed')
    } finally {
      setLoading(false)
    }
  }

  const handleTestSignalGeneration = async () => {
    if (selectedMarkets.length === 0 || selectedStrategies.length === 0) {
      alert('Please select at least one market and one strategy')
      return
    }

    try {
      setLoading(true)
      setError(null)
      const result = await api.testSignalGeneration({
        market_ids: selectedMarkets,
        strategy_names: selectedStrategies,
      })
      setResults(result)
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Test failed')
    } finally {
      setLoading(false)
    }
  }

  const handleTestTradePlanning = async () => {
    try {
      setLoading(true)
      setError(null)
      const result = await api.testTradePlanning({
        account_equity: parseFloat(accountEquity),
        max_trades: parseInt(maxTrades),
        min_signal_strength: parseFloat(minSignalStrength),
      })
      setResults(result)
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Test failed')
    } finally {
      setLoading(false)
    }
  }

  return (
    <div>
      <h1>Strategy Testing</h1>

      {error && <div className="error">Error: {error}</div>}

      <div className="tabs">
        <button
          className={`tab ${testType === 'strategy' ? 'active' : ''}`}
          onClick={() => setTestType('strategy')}
        >
          Test Strategy
        </button>
        <button
          className={`tab ${testType === 'signal-generation' ? 'active' : ''}`}
          onClick={() => setTestType('signal-generation')}
        >
          Test Signal Generation
        </button>
        <button
          className={`tab ${testType === 'trade-planning' ? 'active' : ''}`}
          onClick={() => setTestType('trade-planning')}
        >
          Test Trade Planning
        </button>
      </div>

      <div className="card">
        {testType === 'strategy' && (
          <div>
            <h2>Test Strategy</h2>
            <div className="form-group">
              <label>Strategy</label>
              <select
                value={selectedStrategy}
                onChange={(e) => setSelectedStrategy(e.target.value)}
              >
                <option value="">Select a strategy</option>
                {strategies.map((s) => (
                  <option key={s.name} value={s.name}>
                    {s.name}
                  </option>
                ))}
              </select>
            </div>
            <div className="form-group">
              <label>Market</label>
              <select
                value={selectedMarket}
                onChange={(e) => setSelectedMarket(e.target.value)}
              >
                <option value="">Select a market</option>
                {markets.map((m) => (
                  <option key={m.id} value={m.id}>
                    {m.question}
                  </option>
                ))}
              </select>
            </div>
            <button
              className="button button-primary"
              onClick={handleTestStrategy}
              disabled={loading}
            >
              {loading ? 'Testing...' : 'Run Test'}
            </button>
          </div>
        )}

        {testType === 'signal-generation' && (
          <div>
            <h2>Test Signal Generation</h2>
            <div className="form-group">
              <label>Markets (select multiple)</label>
              <select
                multiple
                value={selectedMarkets}
                onChange={(e) =>
                  setSelectedMarkets(
                    Array.from(e.target.selectedOptions, (option) => option.value)
                  )
                }
                style={{ minHeight: '100px' }}
              >
                {markets.map((m) => (
                  <option key={m.id} value={m.id}>
                    {m.question}
                  </option>
                ))}
              </select>
            </div>
            <div className="form-group">
              <label>Strategies (select multiple)</label>
              <select
                multiple
                value={selectedStrategies}
                onChange={(e) =>
                  setSelectedStrategies(
                    Array.from(e.target.selectedOptions, (option) => option.value)
                  )
                }
                style={{ minHeight: '100px' }}
              >
                {strategies.map((s) => (
                  <option key={s.name} value={s.name}>
                    {s.name}
                  </option>
                ))}
              </select>
            </div>
            <button
              className="button button-primary"
              onClick={handleTestSignalGeneration}
              disabled={loading}
            >
              {loading ? 'Testing...' : 'Run Test'}
            </button>
          </div>
        )}

        {testType === 'trade-planning' && (
          <div>
            <h2>Test Trade Planning</h2>
            <div className="form-group">
              <label>Account Equity</label>
              <input
                type="number"
                value={accountEquity}
                onChange={(e) => setAccountEquity(e.target.value)}
              />
            </div>
            <div className="form-group">
              <label>Max Trades</label>
              <input
                type="number"
                value={maxTrades}
                onChange={(e) => setMaxTrades(e.target.value)}
              />
            </div>
            <div className="form-group">
              <label>Min Signal Strength</label>
              <input
                type="number"
                step="0.1"
                min="0"
                max="1"
                value={minSignalStrength}
                onChange={(e) => setMinSignalStrength(e.target.value)}
              />
            </div>
            <button
              className="button button-primary"
              onClick={handleTestTradePlanning}
              disabled={loading}
            >
              {loading ? 'Testing...' : 'Run Test'}
            </button>
          </div>
        )}
      </div>

      {results && (
        <div className="card">
          <h2>Test Results</h2>
          <pre style={{ background: '#f5f5f5', padding: '1rem', borderRadius: '4px', overflow: 'auto' }}>
            {JSON.stringify(results, null, 2)}
          </pre>
        </div>
      )}
    </div>
  )
}
