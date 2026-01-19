import React, { useEffect, useState } from 'react'
import { api } from '../services/api'
import { BarChart, Bar, LineChart, Line, RadarChart, Radar, PolarGrid, PolarAngleAxis, PolarRadiusAxis, ScatterChart, Scatter, XAxis, YAxis, CartesianGrid, Tooltip, Legend, ResponsiveContainer, Cell } from 'recharts'

const COLORS = ['#8884d8', '#82ca9d', '#ffc658', '#ff7300', '#00ff00', '#0088FE', '#00C49F', '#FFBB28']

const FACTOR_OPTIONS = [
  { value: 'liquidity', label: 'Liquidity' },
  { value: 'volume', label: 'Volume' },
  { value: 'momentum', label: 'Momentum' },
  { value: 'volatility', label: 'Volatility' },
  { value: 'composite', label: 'Composite Score' },
]

export default function FactorAnalytics() {
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)
  
  // Data states
  const [topMarkets, setTopMarkets] = useState<any[]>([])
  const [factorReturns, setFactorReturns] = useState<any[]>([])
  const [factorSummary, setFactorSummary] = useState<any>(null)
  const [selectedMarket, setSelectedMarket] = useState<any>(null)
  const [marketFactors, setMarketFactors] = useState<any>(null)
  const [marketExposure, setMarketExposure] = useState<any>(null)
  
  // Filter states
  const [selectedFactor, setSelectedFactor] = useState('composite')
  const [topMarketsLimit, setTopMarketsLimit] = useState(20)
  const [returnsDaysBack, setReturnsDaysBack] = useState(30)
  
  useEffect(() => {
    loadData()
    const interval = setInterval(loadData, 300000) // Refresh every 5 minutes
    return () => clearInterval(interval)
  }, [selectedFactor, topMarketsLimit, returnsDaysBack])

  async function loadData() {
    try {
      setLoading(true)
      setError(null)
      
      const [topMarketsData, summaryData] = await Promise.all([
        fetch(`/analytics/factors/markets/top?factor=${selectedFactor}&limit=${topMarketsLimit}`).then(r => r.json()),
        fetch('/analytics/factors/summary').then(r => r.json()),
      ])
      
      setTopMarkets(topMarketsData.markets || [])
      setFactorSummary(summaryData)
      
      // Load factor returns
      const endDate = new Date()
      const startDate = new Date()
      startDate.setDate(startDate.getDate() - returnsDaysBack)
      
      try {
        const returnsData = await fetch(
          `/analytics/factors/daily-returns?start_date=${startDate.toISOString().split('T')[0]}&end_date=${endDate.toISOString().split('T')[0]}`
        ).then(r => r.json())
        setFactorReturns(returnsData.returns || [])
      } catch (err) {
        console.warn('Factor returns not available:', err)
        setFactorReturns([])
      }
      
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to load factor data')
    } finally {
      setLoading(false)
    }
  }

  async function selectMarket(marketId: string) {
    try {
      const [factorData, exposureData] = await Promise.all([
        fetch(`/analytics/factors/market/${marketId}`).then(r => r.json()),
        fetch(`/analytics/factors/exposure/market/${marketId}`).then(r => r.json()).catch(() => null),
      ])
      
      setMarketFactors(factorData)
      setMarketExposure(exposureData)
      setSelectedMarket(marketId)
    } catch (err) {
      console.error('Failed to load market details:', err)
    }
  }

  async function triggerCalculation() {
    try {
      setLoading(true)
      const response = await fetch('/analytics/factors/calculate', {
        method: 'POST',
      }).then(r => r.json())
      
      alert(`Factor calculation complete! Processed ${response.markets_processed} markets`)
      loadData()
    } catch (err) {
      alert('Factor calculation failed: ' + (err instanceof Error ? err.message : 'Unknown error'))
    } finally {
      setLoading(false)
    }
  }

  if (loading && !topMarkets.length) {
    return <div className="loading">Loading factor analytics...</div>
  }

  if (error && !topMarkets.length) {
    return <div className="error">Error: {error}</div>
  }

  // Prepare radar chart data for selected market
  const radarData = marketFactors ? [
    { factor: 'Liquidity', percentile: marketFactors.percentiles?.liquidity || 0 },
    { factor: 'Volume', percentile: marketFactors.percentiles?.volume || 0 },
    { factor: 'Momentum', percentile: marketFactors.percentiles?.momentum || 0 },
    { factor: 'Volatility', percentile: marketFactors.percentiles?.volatility || 0 },
  ] : []

  return (
    <div>
      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '1rem' }}>
        <h1>Factor Analytics</h1>
        <div style={{ display: 'flex', gap: '1rem' }}>
          <button onClick={triggerCalculation} className="button" disabled={loading}>
            Recalculate Factors
          </button>
          <button onClick={loadData} className="button" disabled={loading}>
            {loading ? 'Loading...' : 'Refresh'}
          </button>
        </div>
      </div>

      {error && <div className="error" style={{ marginBottom: '1rem' }}>Error: {error}</div>}

      {/* Summary Statistics */}
      {factorSummary && (
        <div className="card" style={{ marginBottom: '2rem' }}>
          <h2>Factor Universe Summary</h2>
          <div className="stats-grid">
            <div className="stat-card">
              <h3>Markets Analyzed</h3>
              <div className="value">{factorSummary.market_count}</div>
              <div style={{ fontSize: '0.875rem', color: '#666', marginTop: '0.5rem' }}>
                Latest: {factorSummary.latest_date ? new Date(factorSummary.latest_date).toLocaleDateString() : 'N/A'}
              </div>
            </div>
            <div className="stat-card">
              <h3>Avg Composite Score</h3>
              <div className="value">{factorSummary.averages?.composite?.toFixed(2) || 'N/A'}</div>
              <div style={{ fontSize: '0.875rem', color: '#666', marginTop: '0.5rem' }}>
                Std Dev: {factorSummary.std_composite?.toFixed(2) || 'N/A'}
              </div>
            </div>
            <div className="stat-card">
              <h3>Avg Liquidity</h3>
              <div className="value">{factorSummary.averages?.liquidity?.toFixed(1) || 'N/A'}%</div>
            </div>
            <div className="stat-card">
              <h3>Avg Volume</h3>
              <div className="value">{factorSummary.averages?.volume?.toFixed(1) || 'N/A'}%</div>
            </div>
            <div className="stat-card">
              <h3>Avg Momentum</h3>
              <div className="value">{factorSummary.averages?.momentum?.toFixed(1) || 'N/A'}%</div>
            </div>
            <div className="stat-card">
              <h3>Avg Volatility</h3>
              <div className="value">{factorSummary.averages?.volatility?.toFixed(1) || 'N/A'}%</div>
            </div>
          </div>
        </div>
      )}

      {/* Filters */}
      <div className="card" style={{ marginBottom: '1rem' }}>
        <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(200px, 1fr))', gap: '1rem' }}>
          <div>
            <label style={{ display: 'block', marginBottom: '0.5rem', fontWeight: 600 }}>
              Factor
            </label>
            <select
              value={selectedFactor}
              onChange={(e) => setSelectedFactor(e.target.value)}
              style={{ width: '100%', padding: '0.5rem', border: '1px solid #ddd', borderRadius: '4px' }}
            >
              {FACTOR_OPTIONS.map(opt => (
                <option key={opt.value} value={opt.value}>{opt.label}</option>
              ))}
            </select>
          </div>
          <div>
            <label style={{ display: 'block', marginBottom: '0.5rem', fontWeight: 600 }}>
              Top Markets Limit
            </label>
            <select
              value={topMarketsLimit}
              onChange={(e) => setTopMarketsLimit(Number(e.target.value))}
              style={{ width: '100%', padding: '0.5rem', border: '1px solid #ddd', borderRadius: '4px' }}
            >
              <option value={10}>Top 10</option>
              <option value={20}>Top 20</option>
              <option value={50}>Top 50</option>
            </select>
          </div>
          <div>
            <label style={{ display: 'block', marginBottom: '0.5rem', fontWeight: 600 }}>
              Returns Lookback
            </label>
            <select
              value={returnsDaysBack}
              onChange={(e) => setReturnsDaysBack(Number(e.target.value))}
              style={{ width: '100%', padding: '0.5rem', border: '1px solid #ddd', borderRadius: '4px' }}
            >
              <option value={7}>7 Days</option>
              <option value={30}>30 Days</option>
              <option value={90}>90 Days</option>
            </select>
          </div>
        </div>
      </div>

      {/* Top Markets Chart */}
      {topMarkets.length > 0 && (
        <div className="card" style={{ marginBottom: '2rem' }}>
          <h2>Top Markets by {FACTOR_OPTIONS.find(f => f.value === selectedFactor)?.label}</h2>
          <ResponsiveContainer width="100%" height={400}>
            <BarChart data={topMarkets.slice(0, 15)} layout="vertical">
              <CartesianGrid strokeDasharray="3 3" />
              <XAxis type="number" domain={[0, 100]} />
              <YAxis dataKey="market_id" type="category" width={150} />
              <Tooltip />
              <Bar dataKey="score" fill="#8884d8" name={`${FACTOR_OPTIONS.find(f => f.value === selectedFactor)?.label} Score`}>
                {topMarkets.slice(0, 15).map((entry, index) => (
                  <Cell key={`cell-${index}`} fill={COLORS[index % COLORS.length]} />
                ))}
              </Bar>
            </BarChart>
          </ResponsiveContainer>
        </div>
      )}

      {/* Factor Returns Over Time */}
      {factorReturns.length > 0 && (
        <div className="card" style={{ marginBottom: '2rem' }}>
          <h2>Daily Factor Returns</h2>
          <ResponsiveContainer width="100%" height={300}>
            <LineChart data={factorReturns}>
              <CartesianGrid strokeDasharray="3 3" />
              <XAxis dataKey="date" />
              <YAxis />
              <Tooltip />
              <Legend />
              <Line type="monotone" dataKey="liquidity" stroke="#8884d8" name="Liquidity" dot={false} />
              <Line type="monotone" dataKey="volume" stroke="#82ca9d" name="Volume" dot={false} />
              <Line type="monotone" dataKey="momentum" stroke="#ffc658" name="Momentum" dot={false} />
              <Line type="monotone" dataKey="time_to_close" stroke="#ff7300" name="Time to Close" dot={false} />
            </LineChart>
          </ResponsiveContainer>
        </div>
      )}

      {/* Top Markets Table */}
      {topMarkets.length > 0 && (
        <div className="card" style={{ marginBottom: '2rem' }}>
          <h2>Market Details</h2>
          <table className="table">
            <thead>
              <tr>
                <th>Rank</th>
                <th>Market ID</th>
                <th>Score</th>
                <th>Score Date</th>
                <th>Actions</th>
              </tr>
            </thead>
            <tbody>
              {topMarkets.map((market, idx) => (
                <tr key={market.market_id}>
                  <td>{idx + 1}</td>
                  <td style={{ maxWidth: '300px', overflow: 'hidden', textOverflow: 'ellipsis' }}>
                    {market.market_id}
                  </td>
                  <td><strong>{market.score.toFixed(2)}</strong></td>
                  <td>{new Date(market.score_date).toLocaleDateString()}</td>
                  <td>
                    <button
                      onClick={() => selectMarket(market.market_id)}
                      className="button"
                      style={{ padding: '0.25rem 0.5rem', fontSize: '0.875rem' }}
                    >
                      View Details
                    </button>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}

      {/* Selected Market Details */}
      {marketFactors && (
        <div className="card" style={{ marginBottom: '2rem' }}>
          <h2>Market Factor Profile: {selectedMarket}</h2>
          
          <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(400px, 1fr))', gap: '1rem', marginBottom: '2rem' }}>
            {/* Radar Chart */}
            <div>
              <h3>Factor Percentiles</h3>
              <ResponsiveContainer width="100%" height={300}>
                <RadarChart data={radarData}>
                  <PolarGrid />
                  <PolarAngleAxis dataKey="factor" />
                  <PolarRadiusAxis angle={90} domain={[0, 100]} />
                  <Radar name="Percentile" dataKey="percentile" stroke="#8884d8" fill="#8884d8" fillOpacity={0.6} />
                  <Tooltip />
                </RadarChart>
              </ResponsiveContainer>
            </div>

            {/* Factor Values */}
            <div>
              <h3>Raw Factor Values</h3>
              <table className="table">
                <thead>
                  <tr>
                    <th>Factor</th>
                    <th>Value</th>
                    <th>Percentile</th>
                  </tr>
                </thead>
                <tbody>
                  <tr>
                    <td>Liquidity</td>
                    <td>{marketFactors.factors?.liquidity?.toFixed(2) || 'N/A'}</td>
                    <td>{marketFactors.percentiles?.liquidity?.toFixed(1) || 'N/A'}%</td>
                  </tr>
                  <tr>
                    <td>Volume</td>
                    <td>{marketFactors.factors?.volume?.toFixed(2) || 'N/A'}</td>
                    <td>{marketFactors.percentiles?.volume?.toFixed(1) || 'N/A'}%</td>
                  </tr>
                  <tr>
                    <td>Momentum</td>
                    <td>{marketFactors.factors?.momentum?.toFixed(2) || 'N/A'}</td>
                    <td>{marketFactors.percentiles?.momentum?.toFixed(1) || 'N/A'}%</td>
                  </tr>
                  <tr>
                    <td>Volatility</td>
                    <td>{marketFactors.factors?.volatility?.toFixed(2) || 'N/A'}</td>
                    <td>{marketFactors.percentiles?.volatility?.toFixed(1) || 'N/A'}%</td>
                  </tr>
                  <tr>
                    <td><strong>Composite Score</strong></td>
                    <td colSpan={2}><strong>{marketFactors.composite_score?.toFixed(2) || 'N/A'}</strong></td>
                  </tr>
                </tbody>
              </table>
            </div>
          </div>

          {/* Factor Exposure (if available) */}
          {marketExposure && (
            <div>
              <h3>Factor Regression (Betas)</h3>
              <div className="stats-grid">
                <div className="stat-card">
                  <h4>Alpha</h4>
                  <div className="value">{marketExposure.statistics?.alpha?.toFixed(4) || 'N/A'}</div>
                </div>
                <div className="stat-card">
                  <h4>R-Squared</h4>
                  <div className="value">{marketExposure.statistics?.r_squared?.toFixed(3) || 'N/A'}</div>
                </div>
                <div className="stat-card">
                  <h4>Info Ratio</h4>
                  <div className="value">{marketExposure.statistics?.information_ratio?.toFixed(2) || 'N/A'}</div>
                </div>
              </div>
              
              <table className="table" style={{ marginTop: '1rem' }}>
                <thead>
                  <tr>
                    <th>Factor</th>
                    <th>Beta</th>
                  </tr>
                </thead>
                <tbody>
                  <tr>
                    <td>Market</td>
                    <td>{marketExposure.factor_betas?.market?.toFixed(3) || 'N/A'}</td>
                  </tr>
                  <tr>
                    <td>Liquidity</td>
                    <td>{marketExposure.factor_betas?.liquidity?.toFixed(3) || 'N/A'}</td>
                  </tr>
                  <tr>
                    <td>Volume</td>
                    <td>{marketExposure.factor_betas?.volume?.toFixed(3) || 'N/A'}</td>
                  </tr>
                  <tr>
                    <td>Momentum</td>
                    <td>{marketExposure.factor_betas?.momentum?.toFixed(3) || 'N/A'}</td>
                  </tr>
                  <tr>
                    <td>Time to Close</td>
                    <td>{marketExposure.factor_betas?.time_to_close?.toFixed(3) || 'N/A'}</td>
                  </tr>
                </tbody>
              </table>
            </div>
          )}
        </div>
      )}
    </div>
  )
}
