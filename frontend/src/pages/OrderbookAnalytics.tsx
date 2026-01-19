import React, { useEffect, useState } from 'react'
import { LineChart, Line, BarChart, Bar, XAxis, YAxis, CartesianGrid, Tooltip, Legend, ResponsiveContainer } from 'recharts'

export default function OrderbookAnalytics() {
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)
  const [analysis, setAnalysis] = useState<any>(null)
  const [markets, setMarkets] = useState<any[]>([])
  const [selectedMarket, setSelectedMarket] = useState('')
  const [selectedOutcome, setSelectedOutcome] = useState('')

  useEffect(() => {
    loadMarkets()
  }, [])

  useEffect(() => {
    if (selectedMarket) {
      loadAnalysis()
      const interval = setInterval(loadAnalysis, 10000) // Refresh every 10 seconds
      return () => clearInterval(interval)
    }
  }, [selectedMarket, selectedOutcome])

  async function loadMarkets() {
    try {
      const data = await fetch('/orderbook/markets/active').then(r => r.json())
      setMarkets(data.markets || [])
      if (data.markets?.length > 0) {
        setSelectedMarket(data.markets[0].market_id)
        setSelectedOutcome(data.markets[0].outcome_id)
      }
    } catch (err) {
      console.error('Failed to load markets:', err)
    }
  }

  async function loadAnalysis() {
    try {
      setLoading(true)
      setError(null)
      
      const url = selectedOutcome 
        ? `/orderbook/analysis/${selectedMarket}?outcome_id=${selectedOutcome}`
        : `/orderbook/analysis/${selectedMarket}`
      
      const data = await fetch(url).then(r => r.json())
      setAnalysis(data)
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to load orderbook analysis')
    } finally {
      setLoading(false)
    }
  }

  if (loading && !analysis) {
    return <div className="loading">Loading orderbook analytics...</div>
  }

  const getImbalanceColor = (ratio: number) => {
    if (ratio > 2) return '#22c55e'
    if (ratio < 0.5) return '#ef4444'
    return '#ffc658'
  }

  const getPressureColor = (pressure: number) => {
    if (pressure > 0.6) return '#22c55e'
    if (pressure < 0.4) return '#ef4444'
    return '#ffc658'
  }

  return (
    <div>
      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '1rem' }}>
        <h1>Orderbook Analytics</h1>
        <button onClick={loadAnalysis} className="button" disabled={loading}>
          {loading ? 'Loading...' : 'Refresh'}
        </button>
      </div>

      {error && <div className="error" style={{ marginBottom: '1rem' }}>Error: {error}</div>}

      {/* Market Selector */}
      <div className="card" style={{ marginBottom: '1rem' }}>
        <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(200px, 1fr))', gap: '1rem' }}>
          <div>
            <label style={{ display: 'block', marginBottom: '0.5rem', fontWeight: 600 }}>
              Market
            </label>
            <select
              value={selectedMarket}
              onChange={(e) => {
                setSelectedMarket(e.target.value)
                const market = markets.find(m => m.market_id === e.target.value)
                if (market) setSelectedOutcome(market.outcome_id)
              }}
              style={{ width: '100%', padding: '0.5rem', border: '1px solid #ddd', borderRadius: '4px' }}
            >
              {markets.map(m => (
                <option key={m.market_id + m.outcome_id} value={m.market_id}>
                  {m.market_id.substring(0, 40)}...
                </option>
              ))}
            </select>
          </div>
        </div>
      </div>

      {analysis && (
        <>
          {/* Key Metrics */}
          <div className="stats-grid" style={{ marginBottom: '2rem' }}>
            <div className="stat-card">
              <h3>Imbalance Ratio</h3>
              <div className="value" style={{ color: getImbalanceColor(analysis.imbalance_ratio) }}>
                {analysis.imbalance_ratio.toFixed(2)}
              </div>
              <div style={{ fontSize: '0.875rem', color: '#666', marginTop: '0.5rem' }}>
                {analysis.imbalance_ratio > 1.5 ? 'Bid Heavy' : analysis.imbalance_ratio < 0.67 ? 'Ask Heavy' : 'Balanced'}
              </div>
            </div>
            
            <div className="stat-card">
              <h3>Spread</h3>
              <div className="value">{(analysis.spread_pct * 100).toFixed(2)}%</div>
              {analysis.spread_percentile && (
                <div style={{ fontSize: '0.875rem', color: '#666', marginTop: '0.5rem' }}>
                  Percentile: {(analysis.spread_percentile * 100).toFixed(1)}%
                </div>
              )}
            </div>
            
            <div className="stat-card">
              <h3>Total Depth</h3>
              <div className="value">${analysis.total_depth.toFixed(0)}</div>
            </div>
            
            <div className="stat-card">
              <h3>Informed Score</h3>
              <div className="value">{(analysis.informed_score * 100).toFixed(1)}%</div>
              <div style={{ fontSize: '0.875rem', color: '#666', marginTop: '0.5rem' }}>
                {analysis.informed_score > 0.7 ? 'High' : analysis.informed_score > 0.4 ? 'Medium' : 'Low'}
              </div>
            </div>
            
            <div className="stat-card">
              <h3>Signal Strength</h3>
              <div className="value" style={{ color: analysis.signal_strength > 0 ? '#22c55e' : '#ef4444' }}>
                {analysis.signal_strength.toFixed(2)}
              </div>
              <div style={{ fontSize: '0.875rem', color: '#666', marginTop: '0.5rem' }}>
                Confidence: {(analysis.confidence * 100).toFixed(1)}%
              </div>
            </div>
            
            <div className="stat-card">
              <h3>Large Orders</h3>
              <div className="value">{analysis.large_order_count}</div>
              {analysis.whale_direction && (
                <div style={{ fontSize: '0.875rem', color: '#666', marginTop: '0.5rem' }}>
                  Direction: {analysis.whale_direction}
                </div>
              )}
            </div>
          </div>

          {/* Flow Metrics */}
          <div className="card" style={{ marginBottom: '2rem' }}>
            <h2>Order Flow</h2>
            <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(300px, 1fr))', gap: '1rem' }}>
              <div>
                <h3>Buy Pressure</h3>
                <div style={{ width: '100%', height: '30px', backgroundColor: '#e5e7eb', borderRadius: '4px', overflow: 'hidden', marginTop: '0.5rem' }}>
                  <div style={{
                    width: `${analysis.buy_pressure * 100}%`,
                    height: '100%',
                    backgroundColor: getPressureColor(analysis.buy_pressure),
                    transition: 'width 0.3s',
                    display: 'flex',
                    alignItems: 'center',
                    justifyContent: 'center',
                    color: 'white',
                    fontWeight: 600,
                  }}>
                    {(analysis.buy_pressure * 100).toFixed(1)}%
                  </div>
                </div>
              </div>

              <div>
                <h3>Sell Pressure</h3>
                <div style={{ width: '100%', height: '30px', backgroundColor: '#e5e7eb', borderRadius: '4px', overflow: 'hidden', marginTop: '0.5rem' }}>
                  <div style={{
                    width: `${analysis.sell_pressure * 100}%`,
                    height: '100%',
                    backgroundColor: getPressureColor(1 - analysis.sell_pressure),
                    transition: 'width 0.3s',
                    display: 'flex',
                    alignItems: 'center',
                    justifyContent: 'center',
                    color: 'white',
                    fontWeight: 600,
                  }}>
                    {(analysis.sell_pressure * 100).toFixed(1)}%
                  </div>
                </div>
              </div>

              <div>
                <h3>Net Flow</h3>
                <div style={{ fontSize: '2rem', fontWeight: 600, color: analysis.net_flow > 0 ? '#22c55e' : '#ef4444', marginTop: '0.5rem' }}>
                  {analysis.net_flow.toFixed(2)}
                </div>
                {analysis.flow_momentum && (
                  <div style={{ fontSize: '0.875rem', color: '#666', marginTop: '0.5rem' }}>
                    Momentum: {analysis.flow_momentum.toFixed(2)}
                  </div>
                )}
              </div>
            </div>
          </div>

          {/* Slippage Estimates */}
          {(analysis.slippage_100 || analysis.slippage_1000) && (
            <div className="card" style={{ marginBottom: '2rem' }}>
              <h2>Slippage Estimates</h2>
              <div className="stats-grid">
                {analysis.slippage_100 && (
                  <div className="stat-card">
                    <h3>$100 Order</h3>
                    <div className="value">{(analysis.slippage_100 * 100).toFixed(3)}%</div>
                  </div>
                )}
                {analysis.slippage_1000 && (
                  <div className="stat-card">
                    <h3>$1,000 Order</h3>
                    <div className="value">{(analysis.slippage_1000 * 100).toFixed(3)}%</div>
                  </div>
                )}
              </div>
            </div>
          )}

          {/* Metadata */}
          <div className="card">
            <h2>Analysis Details</h2>
            <table className="table">
              <tbody>
                <tr>
                  <td><strong>Market ID</strong></td>
                  <td>{analysis.market_id}</td>
                </tr>
                <tr>
                  <td><strong>Outcome ID</strong></td>
                  <td>{analysis.outcome_id}</td>
                </tr>
                <tr>
                  <td><strong>Timestamp</strong></td>
                  <td>{new Date(analysis.timestamp).toLocaleString()}</td>
                </tr>
                {analysis.depth_concentration && (
                  <tr>
                    <td><strong>Depth Concentration</strong></td>
                    <td>{analysis.depth_concentration.toFixed(3)}</td>
                  </tr>
                )}
              </tbody>
            </table>
          </div>
        </>
      )}
    </div>
  )
}
