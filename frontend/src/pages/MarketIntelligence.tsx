import React, { useEffect, useState } from 'react'
import { api } from '../services/api'
import { PieChart, Pie, BarChart, Bar, Cell, LineChart, Line, XAxis, YAxis, CartesianGrid, Tooltip, Legend, ResponsiveContainer } from 'recharts'
import WhaleActivityWidget from '../components/intelligence/WhaleActivityWidget'
import InsiderRiskWidget from '../components/intelligence/InsiderRiskWidget'
import OpportunitiesFeed from '../components/intelligence/OpportunitiesFeed'
import MarketQualityBadge from '../components/intelligence/MarketQualityBadge'

const COLORS = ['#8884d8', '#82ca9d', '#ffc658', '#ff7300', '#00ff00', '#0088FE', '#00C49F', '#FFBB28', '#FF8042']

export default function MarketIntelligence() {
  const [structure, setStructure] = useState<any>(null)
  const [statistics, setStatistics] = useState<any>(null)
  const [patterns, setPatterns] = useState<any>(null)
  const [insights, setInsights] = useState<any>(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)
  const [activeTab, setActiveTab] = useState<'structure' | 'statistics' | 'patterns' | 'insights' | 'continuous'>('continuous')
  
  // Analysis parameters
  const [timeframe, setTimeframe] = useState('1h')
  const [daysBack, setDaysBack] = useState(30)
  
  // Continuous intelligence data
  const [continuousStats, setContinuousStats] = useState<any>(null)
  const [topQualityMarkets, setTopQualityMarkets] = useState<any[]>([])
  const [opportunities, setOpportunities] = useState<any[]>([])
  const [anomalies, setAnomalies] = useState<any[]>([])
  const [trackedMarkets, setTrackedMarkets] = useState<any[]>([])

  useEffect(() => {
    loadData()
    const interval = setInterval(loadData, 300000) // Refresh every 5 minutes
    return () => clearInterval(interval)
  }, [timeframe, daysBack])

  async function loadData() {
    try {
      setLoading(true)
      setError(null)
      
      // Load both legacy and continuous intelligence data
      const [
        structureData, 
        statisticsData, 
        patternsData, 
        insightsData,
        continuousStatsData,
        topQualityData,
        opportunitiesData,
        anomaliesData,
        trackedMarketsData,
      ] = await Promise.all([
        // Legacy endpoints
        api.getMarketStructure().catch(() => null),
        api.getMarketStatistics({
          correlation: true,
          covariance: false,
          distributions: true,
          timeframe,
          days_back: daysBack,
        }).catch(() => null),
        api.getMarketPatterns({
          timeframe,
          days_back: daysBack,
        }).catch(() => null),
        api.getStrategyInsights().catch(() => null),
        // New continuous intelligence endpoints
        api.getContinuousIntelligenceStats().catch(() => null),
        api.getContinuousTopQualityMarkets(20).catch(() => ({ markets: [] })),
        api.getContinuousOpportunities({ limit: 50 }).catch(() => ({ opportunities: [] })),
        api.getContinuousAnomalies(50).catch(() => ({ anomalies: [] })),
        api.getContinuousTrackedMarkets({ limit: 100 }).catch(() => ({ markets: [] })),
      ])
      
      setStructure(structureData)
      setStatistics(statisticsData)
      setPatterns(patternsData)
      setInsights(insightsData)
      setContinuousStats(continuousStatsData)
      setTopQualityMarkets(topQualityData?.markets || [])
      setOpportunities(opportunitiesData?.opportunities || [])
      setAnomalies(anomaliesData?.anomalies || [])
      setTrackedMarkets(trackedMarketsData?.markets || [])
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to load market intelligence')
    } finally {
      setLoading(false)
    }
  }

  if (loading && !structure) {
    return <div className="loading">Loading market intelligence...</div>
  }

  if (error && !structure) {
    return <div className="error">Error: {error}</div>
  }

  return (
    <div>
      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '1rem' }}>
        <h1>Market Intelligence</h1>
        <div style={{ display: 'flex', gap: '1rem', alignItems: 'center' }}>
          <select
            value={timeframe}
            onChange={(e) => setTimeframe(e.target.value)}
            style={{ padding: '0.5rem', border: '1px solid #ddd', borderRadius: '4px' }}
          >
            <option value="1h">1 Hour</option>
            <option value="4h">4 Hours</option>
            <option value="1d">1 Day</option>
          </select>
          <select
            value={daysBack}
            onChange={(e) => setDaysBack(Number(e.target.value))}
            style={{ padding: '0.5rem', border: '1px solid #ddd', borderRadius: '4px' }}
          >
            <option value={7}>7 Days</option>
            <option value={14}>14 Days</option>
            <option value={30}>30 Days</option>
            <option value={90}>90 Days</option>
          </select>
          <button onClick={loadData} className="button" disabled={loading}>
            {loading ? 'Loading...' : 'Refresh'}
          </button>
        </div>
      </div>

      {error && <div className="error" style={{ marginBottom: '1rem' }}>Error: {error}</div>}

      {/* Intelligence Widgets - Always Visible */}
      <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(300px, 1fr))', gap: '1rem', marginBottom: '2rem' }}>
        <WhaleActivityWidget whaleData={trackedMarkets[0]?.whale_activity || null} />
        <InsiderRiskWidget insiderData={trackedMarkets[0]?.insider_risk || null} />
      </div>

      {/* Opportunities Feed - Prominent Position */}
      {opportunities.length > 0 && (
        <div style={{ marginBottom: '2rem' }}>
          <OpportunitiesFeed opportunities={opportunities} loading={loading} />
        </div>
      )}

      {/* Navigation Tabs */}
      <div className="tabs">
        <button
          className={`tab ${activeTab === 'continuous' ? 'active' : ''}`}
          onClick={() => setActiveTab('continuous')}
        >
          🔴 Live Intelligence
        </button>
        <button
          className={`tab ${activeTab === 'structure' ? 'active' : ''}`}
          onClick={() => setActiveTab('structure')}
        >
          Market Structure
        </button>
        <button
          className={`tab ${activeTab === 'statistics' ? 'active' : ''}`}
          onClick={() => setActiveTab('statistics')}
        >
          Statistics
        </button>
        <button
          className={`tab ${activeTab === 'patterns' ? 'active' : ''}`}
          onClick={() => setActiveTab('patterns')}
        >
          Patterns
        </button>
        <button
          className={`tab ${activeTab === 'insights' ? 'active' : ''}`}
          onClick={() => setActiveTab('insights')}
        >
          Strategic Insights
        </button>
      </div>

      {/* Continuous Intelligence Tab */}
      {activeTab === 'continuous' && (
        <div>
          {/* Service Stats */}
          {continuousStats && (
            <div className="stats-grid" style={{ marginBottom: '2rem' }}>
              <div className="stat-card">
                <h3>Tracked Markets</h3>
                <div className="value">{continuousStats.total_markets || 0}</div>
              </div>
              <div className="stat-card">
                <h3>High Quality Markets</h3>
                <div className="value">{continuousStats.high_quality_markets || 0}</div>
              </div>
              <div className="stat-card">
                <h3>Active Opportunities</h3>
                <div className="value">{opportunities.length}</div>
              </div>
              <div className="stat-card">
                <h3>Recent Anomalies</h3>
                <div className="value">{anomalies.length}</div>
              </div>
            </div>
          )}

          {/* Top Quality Markets */}
          {topQualityMarkets.length > 0 && (
            <div className="card" style={{ marginBottom: '2rem' }}>
              <h2>Top Quality Markets</h2>
              <table className="table">
                <thead>
                  <tr>
                    <th>Market</th>
                    <th>Quality Score</th>
                    <th>Liquidity</th>
                    <th>Volume (24h)</th>
                    <th>Status</th>
                  </tr>
                </thead>
                <tbody>
                  {topQualityMarkets.slice(0, 10).map((market: any, index: number) => (
                    <tr key={index}>
                      <td style={{ maxWidth: '300px', overflow: 'hidden', textOverflow: 'ellipsis' }}>
                        {market.market_id}
                      </td>
                      <td>
                        <span style={{ 
                          color: market.quality_score >= 0.7 ? '#22c55e' : 
                                 market.quality_score >= 0.5 ? '#eab308' : '#ef4444',
                          fontWeight: 600 
                        }}>
                          {(market.quality_score * 100).toFixed(1)}%
                        </span>
                      </td>
                      <td>${(market.liquidity || 0).toLocaleString()}</td>
                      <td>${(market.volume_24h || 0).toLocaleString()}</td>
                      <td>{market.status || 'active'}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}

          {/* Trading Opportunities */}
          {opportunities.length > 0 && (
            <div className="card" style={{ marginBottom: '2rem' }}>
              <h2>Trading Opportunities ({opportunities.length})</h2>
              <div style={{ display: 'grid', gap: '1rem' }}>
                {opportunities.slice(0, 10).map((opp: any, index: number) => (
                  <div 
                    key={index} 
                    style={{ 
                      padding: '1rem', 
                      background: '#f0f9ff', 
                      borderRadius: '4px',
                      borderLeft: '4px solid #3b82f6'
                    }}
                  >
                    <div style={{ display: 'flex', justifyContent: 'space-between', marginBottom: '0.5rem' }}>
                      <strong>{opp.opportunity_type || 'Opportunity'}</strong>
                      <span style={{ 
                        color: opp.confidence >= 0.7 ? '#22c55e' : 
                               opp.confidence >= 0.5 ? '#eab308' : '#ef4444',
                        fontWeight: 600 
                      }}>
                        {((opp.confidence || 0) * 100).toFixed(0)}% confidence
                      </span>
                    </div>
                    <div style={{ fontSize: '0.9rem', color: '#666' }}>
                      Market: {opp.market_id}
                    </div>
                    {opp.description && (
                      <div style={{ marginTop: '0.5rem', fontSize: '0.9rem' }}>
                        {opp.description}
                      </div>
                    )}
                  </div>
                ))}
              </div>
            </div>
          )}

          {/* Recent Anomalies */}
          {anomalies.length > 0 && (
            <div className="card">
              <h2>Recent Anomalies ({anomalies.length})</h2>
              <div style={{ display: 'grid', gap: '1rem' }}>
                {anomalies.slice(0, 10).map((anomaly: any, index: number) => (
                  <div 
                    key={index} 
                    style={{ 
                      padding: '1rem', 
                      background: '#fef3c7', 
                      borderRadius: '4px',
                      borderLeft: '4px solid #f59e0b'
                    }}
                  >
                    <div style={{ display: 'flex', justifyContent: 'space-between', marginBottom: '0.5rem' }}>
                      <strong>{anomaly.anomaly_type || 'Anomaly'}</strong>
                      <span style={{ fontSize: '0.85rem', color: '#666' }}>
                        {anomaly.detected_at ? new Date(anomaly.detected_at).toLocaleString() : ''}
                      </span>
                    </div>
                    <div style={{ fontSize: '0.9rem', color: '#666' }}>
                      Market: {anomaly.market_id}
                    </div>
                    {anomaly.description && (
                      <div style={{ marginTop: '0.5rem', fontSize: '0.9rem' }}>
                        {anomaly.description}
                      </div>
                    )}
                  </div>
                ))}
              </div>
            </div>
          )}

          {/* No data message */}
          {!continuousStats && !loading && (
            <div className="card" style={{ textAlign: 'center', padding: '3rem' }}>
              <h2>Continuous Intelligence Service</h2>
              <p style={{ color: '#666', marginTop: '1rem' }}>
                The continuous intelligence service is starting up or not yet available.
              </p>
              <p style={{ color: '#666', marginTop: '0.5rem' }}>
                Make sure the backend is running with <code>intelligence_enabled: true</code> in settings.
              </p>
            </div>
          )}
        </div>
      )}

      {/* Market Structure Tab */}
      {activeTab === 'structure' && structure && (
        <div>
          {/* Summary Cards */}
          <div className="stats-grid" style={{ marginBottom: '2rem' }}>
            <div className="stat-card">
              <h3>Total Markets</h3>
              <div className="value">{structure.total_markets || 0}</div>
            </div>
            <div className="stat-card">
              <h3>Open Markets</h3>
              <div className="value">{structure.open_markets || 0}</div>
            </div>
            <div className="stat-card">
              <h3>Total Volume (24h)</h3>
              <div className="value">
                ${((structure.total_volume_24h || 0) / 1000000).toFixed(2)}M
              </div>
            </div>
            <div className="stat-card">
              <h3>Avg Liquidity</h3>
              <div className="value">
                ${(structure.avg_liquidity || 0).toLocaleString()}
              </div>
            </div>
          </div>

          {/* Charts */}
          <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(400px, 1fr))', gap: '1rem', marginBottom: '2rem' }}>
            {structure.liquidity_distribution && (
              <div className="card">
                <h2>Liquidity Distribution</h2>
                <ResponsiveContainer width="100%" height={300}>
                  <BarChart data={structure.liquidity_distribution}>
                    <CartesianGrid strokeDasharray="3 3" />
                    <XAxis dataKey="range" />
                    <YAxis />
                    <Tooltip />
                    <Bar dataKey="count" fill="#8884d8" />
                  </BarChart>
                </ResponsiveContainer>
              </div>
            )}

            {structure.market_type_distribution && (
              <div className="card">
                <h2>Market Types</h2>
                <ResponsiveContainer width="100%" height={300}>
                  <PieChart>
                    <Pie
                      data={structure.market_type_distribution}
                      cx="50%"
                      cy="50%"
                      labelLine={false}
                      label={({ name, percent }) => `${name}: ${(percent * 100).toFixed(0)}%`}
                      outerRadius={80}
                      fill="#8884d8"
                      dataKey="value"
                    >
                      {structure.market_type_distribution.map((entry: any, index: number) => (
                        <Cell key={`cell-${index}`} fill={COLORS[index % COLORS.length]} />
                      ))}
                    </Pie>
                    <Tooltip />
                  </PieChart>
                </ResponsiveContainer>
              </div>
            )}

            {structure.category_distribution && (
              <div className="card">
                <h2>Category Distribution</h2>
                <ResponsiveContainer width="100%" height={300}>
                  <BarChart data={structure.category_distribution.slice(0, 10)}>
                    <CartesianGrid strokeDasharray="3 3" />
                    <XAxis dataKey="category" angle={-45} textAnchor="end" height={100} />
                    <YAxis />
                    <Tooltip />
                    <Bar dataKey="count" fill="#82ca9d" />
                  </BarChart>
                </ResponsiveContainer>
              </div>
            )}

            {structure.volume_distribution && (
              <div className="card">
                <h2>Volume Distribution</h2>
                <ResponsiveContainer width="100%" height={300}>
                  <BarChart data={structure.volume_distribution}>
                    <CartesianGrid strokeDasharray="3 3" />
                    <XAxis dataKey="range" />
                    <YAxis />
                    <Tooltip />
                    <Bar dataKey="count" fill="#ffc658" />
                  </BarChart>
                </ResponsiveContainer>
              </div>
            )}
          </div>

          {/* Key Insights */}
          {structure.key_insights && (
            <div className="card">
              <h2>Key Structural Insights</h2>
              <ul style={{ lineHeight: '2' }}>
                {structure.key_insights.map((insight: string, index: number) => (
                  <li key={index}>{insight}</li>
                ))}
              </ul>
            </div>
          )}
        </div>
      )}

      {/* Statistics Tab */}
      {activeTab === 'statistics' && statistics && (
        <div>
          {/* Correlation Analysis */}
          {statistics.correlation && (
            <div className="card" style={{ marginBottom: '2rem' }}>
              <h2>Correlation Analysis</h2>
              {statistics.correlation.summary && (
                <div style={{ marginBottom: '1rem' }}>
                  <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(200px, 1fr))', gap: '1rem' }}>
                    <div>
                      <strong>Average Correlation:</strong> {statistics.correlation.summary.avg_correlation?.toFixed(3) || 'N/A'}
                    </div>
                    <div>
                      <strong>Max Correlation:</strong> {statistics.correlation.summary.max_correlation?.toFixed(3) || 'N/A'}
                    </div>
                    <div>
                      <strong>Highly Correlated Pairs:</strong> {statistics.correlation.summary.highly_correlated_count || 0}
                    </div>
                  </div>
                </div>
              )}
              
              {statistics.correlation.top_correlated_pairs && (
                <div>
                  <h3>Top Correlated Market Pairs</h3>
                  <table className="table">
                    <thead>
                      <tr>
                        <th>Market 1</th>
                        <th>Market 2</th>
                        <th>Correlation</th>
                      </tr>
                    </thead>
                    <tbody>
                      {statistics.correlation.top_correlated_pairs.slice(0, 10).map((pair: any, index: number) => (
                        <tr key={index}>
                          <td>{pair.market1}</td>
                          <td>{pair.market2}</td>
                          <td>{pair.correlation.toFixed(3)}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}
            </div>
          )}

          {/* Distribution Analysis */}
          {statistics.distributions && (
            <div className="card">
              <h2>Distribution Analysis</h2>
              {statistics.distributions.return_distribution && (
                <div style={{ marginBottom: '1rem' }}>
                  <h3>Return Statistics</h3>
                  <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(150px, 1fr))', gap: '1rem' }}>
                    <div><strong>Mean:</strong> {statistics.distributions.return_distribution.mean?.toFixed(4) || 'N/A'}</div>
                    <div><strong>Std Dev:</strong> {statistics.distributions.return_distribution.std?.toFixed(4) || 'N/A'}</div>
                    <div><strong>Skewness:</strong> {statistics.distributions.return_distribution.skewness?.toFixed(4) || 'N/A'}</div>
                    <div><strong>Kurtosis:</strong> {statistics.distributions.return_distribution.kurtosis?.toFixed(4) || 'N/A'}</div>
                  </div>
                </div>
              )}
            </div>
          )}
        </div>
      )}

      {/* Patterns Tab */}
      {activeTab === 'patterns' && patterns && (
        <div>
          {patterns.trend_patterns && (
            <div className="card" style={{ marginBottom: '2rem' }}>
              <h2>Trend Patterns</h2>
              <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(250px, 1fr))', gap: '1rem' }}>
                {Object.entries(patterns.trend_patterns).map(([key, value]: [string, any]) => (
                  <div key={key} style={{ padding: '1rem', background: '#f5f5f5', borderRadius: '4px' }}>
                    <strong>{key.replace(/_/g, ' ').toUpperCase()}</strong>
                    <div style={{ fontSize: '1.5rem', fontWeight: 600, marginTop: '0.5rem' }}>
                      {Array.isArray(value) ? value.length : value}
                    </div>
                  </div>
                ))}
              </div>
            </div>
          )}

          {patterns.anomalies && (
            <div className="card">
              <h2>Detected Anomalies</h2>
              {patterns.anomalies.volume_anomalies && (
                <div style={{ marginBottom: '1rem' }}>
                  <h3>Volume Anomalies ({patterns.anomalies.volume_anomalies.length})</h3>
                  <ul>
                    {patterns.anomalies.volume_anomalies.slice(0, 5).map((anomaly: any, index: number) => (
                      <li key={index}>{anomaly.market_id}: {anomaly.description}</li>
                    ))}
                  </ul>
                </div>
              )}
              {patterns.anomalies.liquidity_anomalies && (
                <div>
                  <h3>Liquidity Anomalies ({patterns.anomalies.liquidity_anomalies.length})</h3>
                  <ul>
                    {patterns.anomalies.liquidity_anomalies.slice(0, 5).map((anomaly: any, index: number) => (
                      <li key={index}>{anomaly.market_id}: {anomaly.description}</li>
                    ))}
                  </ul>
                </div>
              )}
            </div>
          )}
        </div>
      )}

      {/* Strategic Insights Tab */}
      {activeTab === 'insights' && insights && (
        <div>
          {insights.opportunities && (
            <div className="card" style={{ marginBottom: '2rem' }}>
              <h2>Strategy Opportunities</h2>
              <div style={{ display: 'grid', gap: '1rem' }}>
                {Object.entries(insights.opportunities).map(([key, value]: [string, any]) => (
                  <div key={key} style={{ padding: '1rem', background: '#f5f5f5', borderRadius: '4px' }}>
                    <h3 style={{ marginBottom: '0.5rem' }}>{key.replace(/_/g, ' ').toUpperCase()}</h3>
                    {Array.isArray(value) ? (
                      <ul>
                        {value.map((item: any, index: number) => (
                          <li key={index}>{typeof item === 'string' ? item : JSON.stringify(item)}</li>
                        ))}
                      </ul>
                    ) : typeof value === 'object' ? (
                      <div>{JSON.stringify(value, null, 2)}</div>
                    ) : (
                      <div>{value}</div>
                    )}
                  </div>
                ))}
              </div>
            </div>
          )}

          {insights.risk_insights && (
            <div className="card" style={{ marginBottom: '2rem' }}>
              <h2>Risk Insights</h2>
              <div style={{ display: 'grid', gap: '1rem' }}>
                {Object.entries(insights.risk_insights).map(([key, value]: [string, any]) => (
                  <div key={key} style={{ padding: '1rem', background: '#fff3cd', borderRadius: '4px' }}>
                    <h3 style={{ marginBottom: '0.5rem' }}>{key.replace(/_/g, ' ').toUpperCase()}</h3>
                    <div>{typeof value === 'object' ? JSON.stringify(value, null, 2) : value}</div>
                  </div>
                ))}
              </div>
            </div>
          )}

          {insights.recommendations && (
            <div className="card">
              <h2>Strategic Recommendations</h2>
              <ul style={{ lineHeight: '2' }}>
                {insights.recommendations.map((rec: string, index: number) => (
                  <li key={index}><strong>{rec}</strong></li>
                ))}
              </ul>
            </div>
          )}
        </div>
      )}
    </div>
  )
}
