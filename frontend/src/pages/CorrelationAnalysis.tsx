import { useState, useEffect } from 'react'
import { api } from '../services/api'

interface CorrelationPair {
  market_a: string
  market_b: string
  correlation: number
}

interface CorrelationCluster {
  markets: string[]
  avg_correlation: number
}

function CorrelationAnalysis() {
  const [correlationMatrix, setCorrelationMatrix] = useState<any>(null)
  const [highlyCorrelated, setHighlyCorrelated] = useState<CorrelationPair[]>([])
  const [clusters, setClusters] = useState<CorrelationCluster[]>([])
  const [portfolioRisk, setPortfolioRisk] = useState<any>(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)
  
  // Config
  const [timeframe, setTimeframe] = useState('1h')
  const [daysBack, setDaysBack] = useState(30)
  const [corrThreshold, setCorrThreshold] = useState(0.7)
  const [selectedMarkets, setSelectedMarkets] = useState<string>('')

  useEffect(() => {
    loadCorrelationData()
  }, [timeframe, daysBack, corrThreshold])

  const loadCorrelationData = async () => {
    try {
      setLoading(true)
      setError(null)

      const [matrixData, pairsData, clustersData] = await Promise.all([
        api.getCorrelationMatrixAnalysis(timeframe, daysBack, 20),
        api.getHighlyCorrelatedPairs(corrThreshold, timeframe, daysBack),
        api.getCorrelationClusters(timeframe, daysBack),
      ])

      setCorrelationMatrix(matrixData)
      setHighlyCorrelated(pairsData.pairs || [])
      setClusters(clustersData.clusters || [])
    } catch (err: any) {
      console.error('Failed to load correlation data:', err)
      setError(err.message || 'Failed to load correlation data')
    } finally {
      setLoading(false)
    }
  }

  const analyzePortfolioRisk = async () => {
    if (!selectedMarkets.trim()) {
      alert('Please enter at least 2 market IDs (comma-separated)')
      return
    }

    try {
      const marketIds = selectedMarkets.split(',').map(m => m.trim()).filter(m => m)
      const risk = await api.getPortfolioCorrelationRisk(marketIds)
      setPortfolioRisk(risk)
    } catch (err: any) {
      console.error('Failed to analyze portfolio risk:', err)
      alert(`Failed to analyze portfolio: ${err.message}`)
    }
  }

  if (loading) return <div className="page"><h1>Correlation Analysis</h1><p>Loading...</p></div>
  if (error) return <div className="page"><h1>Correlation Analysis</h1><p className="error">Error: {error}</p></div>

  return (
    <div className="page">
      <h1>📊 Correlation Analysis</h1>
      <p className="subtitle">Cross-market correlation and portfolio risk analysis</p>

      {/* Controls */}
      <div className="card">
        <h3>Configuration</h3>
        <div style={{ display: 'flex', gap: '20px', flexWrap: 'wrap' }}>
          <div>
            <label>Timeframe: </label>
            <select value={timeframe} onChange={(e) => setTimeframe(e.target.value)}>
              <option value="1h">1 Hour</option>
              <option value="4h">4 Hours</option>
              <option value="1d">1 Day</option>
            </select>
          </div>
          <div>
            <label>Days Back: </label>
            <input 
              type="number" 
              value={daysBack} 
              onChange={(e) => setDaysBack(parseInt(e.target.value))}
              min="7" 
              max="90" 
              style={{ width: '60px' }}
            />
          </div>
          <div>
            <label>Correlation Threshold: </label>
            <input 
              type="number" 
              value={corrThreshold} 
              onChange={(e) => setCorrThreshold(parseFloat(e.target.value))}
              min="0" 
              max="1" 
              step="0.1"
              style={{ width: '60px' }}
            />
          </div>
        </div>
      </div>

      {/* Correlation Summary */}
      <div className="card">
        <h3>Correlation Summary</h3>
        {correlationMatrix && (
          <div className="metric-grid">
            <div className="metric-card">
              <div className="metric-label">Average Correlation</div>
              <div className="metric-value">{correlationMatrix.average_correlation?.toFixed(3) || 'N/A'}</div>
            </div>
            <div className="metric-card">
              <div className="metric-label">Median Correlation</div>
              <div className="metric-value">{correlationMatrix.median_correlation?.toFixed(3) || 'N/A'}</div>
            </div>
            <div className="metric-card">
              <div className="metric-label">Total Pairs Analyzed</div>
              <div className="metric-value">{correlationMatrix.total_pairs || 0}</div>
            </div>
            <div className="metric-card">
              <div className="metric-label">High Corr. Pairs</div>
              <div className="metric-value">{highlyCorrelated.length}</div>
            </div>
          </div>
        )}
      </div>

      {/* Highly Correlated Pairs */}
      <div className="card">
        <h3>Highly Correlated Pairs (ρ ≥ {corrThreshold})</h3>
        {highlyCorrelated.length === 0 ? (
          <p>No highly correlated pairs found at this threshold.</p>
        ) : (
          <div style={{ maxHeight: '400px', overflowY: 'auto' }}>
            <table>
              <thead>
                <tr>
                  <th>Market A</th>
                  <th>Market B</th>
                  <th>Correlation</th>
                  <th>Strength</th>
                </tr>
              </thead>
              <tbody>
                {highlyCorrelated.map((pair, idx) => (
                  <tr key={idx}>
                    <td style={{ fontSize: '0.85em' }}>{pair.market_a}</td>
                    <td style={{ fontSize: '0.85em' }}>{pair.market_b}</td>
                    <td>{pair.correlation.toFixed(3)}</td>
                    <td>
                      <span 
                        className={`badge ${pair.correlation > 0.85 ? 'badge-danger' : pair.correlation > 0.75 ? 'badge-warning' : 'badge-info'}`}
                      >
                        {pair.correlation > 0.85 ? 'Very Strong' : pair.correlation > 0.75 ? 'Strong' : 'Moderate'}
                      </span>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>

      {/* Correlation Clusters */}
      <div className="card">
        <h3>Correlation Clusters</h3>
        <p>Groups of markets that move together (hierarchical clustering)</p>
        {clusters.length === 0 ? (
          <p>No clusters identified.</p>
        ) : (
          <div style={{ display: 'flex', flexDirection: 'column', gap: '15px' }}>
            {clusters.map((cluster, idx) => (
              <div key={idx} style={{ padding: '15px', background: '#f9f9f9', borderRadius: '4px', border: '1px solid #ddd' }}>
                <h4>Cluster {idx + 1} ({cluster.markets.length} markets)</h4>
                <p><strong>Avg Correlation:</strong> {cluster.avg_correlation?.toFixed(3) || 'N/A'}</p>
                <div style={{ fontSize: '0.85em', color: '#666' }}>
                  {cluster.markets.slice(0, 5).join(', ')}
                  {cluster.markets.length > 5 && ` ... and ${cluster.markets.length - 5} more`}
                </div>
              </div>
            ))}
          </div>
        )}
      </div>

      {/* Portfolio Correlation Risk */}
      <div className="card">
        <h3>Portfolio Correlation Risk Analyzer</h3>
        <p>Analyze concentration risk for a specific portfolio of markets</p>
        <div style={{ marginTop: '15px' }}>
          <label>Market IDs (comma-separated):</label>
          <input 
            type="text" 
            value={selectedMarkets}
            onChange={(e) => setSelectedMarkets(e.target.value)}
            placeholder="e.g., market1, market2, market3"
            style={{ width: '100%', padding: '8px', marginTop: '5px', marginBottom: '10px' }}
          />
          <button onClick={analyzePortfolioRisk}>Analyze Portfolio Risk</button>
        </div>

        {portfolioRisk && (
          <div style={{ marginTop: '20px', padding: '15px', background: '#f0f8ff', borderRadius: '4px' }}>
            <h4>Portfolio Risk Assessment</h4>
            <div className="metric-grid">
              <div className="metric-card">
                <div className="metric-label">Markets</div>
                <div className="metric-value">{portfolioRisk.market_count}</div>
              </div>
              <div className="metric-card">
                <div className="metric-label">Avg Correlation</div>
                <div className="metric-value">{portfolioRisk.correlation_metrics?.average?.toFixed(3)}</div>
              </div>
              <div className="metric-card">
                <div className="metric-label">Max Correlation</div>
                <div className="metric-value">{portfolioRisk.correlation_metrics?.max?.toFixed(3)}</div>
              </div>
            </div>
            <div style={{ marginTop: '15px' }}>
              <p><strong>Concentration Risk:</strong> <span className={`badge badge-${portfolioRisk.risk_assessment?.concentration_risk === 'HIGH' ? 'danger' : portfolioRisk.risk_assessment?.concentration_risk === 'MEDIUM' ? 'warning' : 'success'}`}>{portfolioRisk.risk_assessment?.concentration_risk}</span></p>
              <p><strong>Diversification Quality:</strong> <span className={`badge badge-${portfolioRisk.risk_assessment?.diversification_quality === 'POOR' ? 'danger' : portfolioRisk.risk_assessment?.diversification_quality === 'MODERATE' ? 'warning' : 'success'}`}>{portfolioRisk.risk_assessment?.diversification_quality}</span></p>
              <p><strong>Highly Correlated Pairs:</strong> {portfolioRisk.risk_assessment?.highly_correlated_pairs}</p>
            </div>
          </div>
        )}
      </div>
    </div>
  )
}

export default CorrelationAnalysis
