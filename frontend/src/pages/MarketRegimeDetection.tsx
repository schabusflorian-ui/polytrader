import { useState, useEffect } from 'react'
import { LineChart, Line, XAxis, YAxis, CartesianGrid, Tooltip, Legend, ResponsiveContainer, PieChart, Pie, Cell } from 'recharts'
import { api } from '../services/api'

interface RegimeData {
  regime: string
  volatility: number
  stress_score: number
  confidence: number
  average_correlation: number
  description: string
  recommendations: string[]
  timestamp: string
}

interface RegimeHistoryEntry {
  date: string
  regime: string
  volatility: number
  stress_score: number
}

interface RegimeTransition {
  date: string
  from_regime: string
  to_regime: string
  volatility_change: number
}

function MarketRegimeDetection() {
  const [currentRegime, setCurrentRegime] = useState<RegimeData | null>(null)
  const [regimeHistory, setRegimeHistory] = useState<RegimeHistoryEntry[]>([])
  const [transitions, setTransitions] = useState<RegimeTransition[]>([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)
  
  // Config
  const [daysBack, setDaysBack] = useState(30)
  const [autoRefresh, setAutoRefresh] = useState(false)

  useEffect(() => {
    loadRegimeData()

    if (autoRefresh) {
      const interval = setInterval(loadRegimeData, 60000) // Refresh every minute
      return () => clearInterval(interval)
    }
  }, [daysBack, autoRefresh])

  const loadRegimeData = async () => {
    try {
      setLoading(true)
      setError(null)

      const [current, history, trans] = await Promise.all([
        api.getCurrentRegime(),
        api.getRegimeHistory(daysBack, 24),
        api.getRegimeTransitions(daysBack),
      ])

      setCurrentRegime(current)
      setRegimeHistory(history.history || [])
      setTransitions(trans.transitions || [])
    } catch (err: any) {
      console.error('Failed to load regime data:', err)
      setError(err.message || 'Failed to load regime data')
    } finally {
      setLoading(false)
    }
  }

  if (loading && !currentRegime) {
    return <div className="page"><h1>Market Regime Detection</h1><p>Loading...</p></div>
  }

  // Get regime color
  const getRegimeColor = (regime: string) => {
    switch (regime.toLowerCase()) {
      case 'normal': return '#4caf50'
      case 'volatile': return '#ff9800'
      case 'stress': return '#ff5722'
      case 'crisis': return '#d32f2f'
      default: return '#9e9e9e'
    }
  }

  // Calculate regime distribution
  const regimeDistribution = regimeHistory.reduce((acc, entry) => {
    acc[entry.regime] = (acc[entry.regime] || 0) + 1
    return acc
  }, {} as Record<string, number>)

  const pieData = Object.entries(regimeDistribution).map(([regime, count]) => ({
    name: regime,
    value: count,
    color: getRegimeColor(regime),
  }))

  return (
    <div className="page">
      <h1>🌡️ Market Regime Detection</h1>
      <p className="subtitle">Real-time and historical market regime classification</p>

      {/* Controls */}
      <div className="card">
        <div style={{ display: 'flex', gap: '20px', alignItems: 'center', flexWrap: 'wrap' }}>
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
            <label>
              <input 
                type="checkbox" 
                checked={autoRefresh}
                onChange={(e) => setAutoRefresh(e.target.checked)}
              />
              {' '}Auto-Refresh (1 min)
            </label>
          </div>
          <button onClick={loadRegimeData}>Refresh Now</button>
        </div>
      </div>

      {error && <div className="card"><p className="error">{error}</p></div>}

      {/* Current Regime */}
      {currentRegime && (
        <div className="card" style={{ borderLeft: `5px solid ${getRegimeColor(currentRegime.regime)}` }}>
          <h3>Current Market Regime</h3>
          <div style={{ display: 'flex', alignItems: 'center', gap: '20px', marginBottom: '15px' }}>
            <div style={{ 
              fontSize: '3em', 
              fontWeight: 'bold', 
              color: getRegimeColor(currentRegime.regime),
              textTransform: 'uppercase'
            }}>
              {currentRegime.regime}
            </div>
            <div style={{ flex: 1 }}>
              <p style={{ marginBottom: '10px' }}>{currentRegime.description}</p>
              <p style={{ fontSize: '0.9em', color: '#666' }}>
                Last updated: {new Date(currentRegime.timestamp).toLocaleString()}
              </p>
            </div>
          </div>

          <div className="metric-grid">
            <div className="metric-card">
              <div className="metric-label">Volatility</div>
              <div className="metric-value">{(currentRegime.volatility * 100).toFixed(1)}%</div>
            </div>
            <div className="metric-card">
              <div className="metric-label">Stress Score</div>
              <div className="metric-value">{(currentRegime.stress_score * 100).toFixed(1)}</div>
            </div>
            <div className="metric-card">
              <div className="metric-label">Confidence</div>
              <div className="metric-value">{(currentRegime.confidence * 100).toFixed(1)}%</div>
            </div>
            <div className="metric-card">
              <div className="metric-label">Avg Correlation</div>
              <div className="metric-value">{currentRegime.average_correlation.toFixed(3)}</div>
            </div>
          </div>

          {/* Recommendations */}
          <div style={{ marginTop: '20px', padding: '15px', background: '#f0f8ff', borderRadius: '4px' }}>
            <h4>Trading Recommendations</h4>
            <ul style={{ marginLeft: '20px', lineHeight: '1.8' }}>
              {currentRegime.recommendations.map((rec, idx) => (
                <li key={idx}>{rec}</li>
              ))}
            </ul>
          </div>
        </div>
      )}

      {/* Regime History Chart */}
      {regimeHistory.length > 0 && (
        <div className="card">
          <h3>Regime History ({daysBack} days)</h3>
          <ResponsiveContainer width="100%" height={300}>
            <LineChart data={regimeHistory}>
              <CartesianGrid strokeDasharray="3 3" />
              <XAxis 
                dataKey="date" 
                tickFormatter={(value) => new Date(value).toLocaleDateString()}
              />
              <YAxis />
              <Tooltip 
                labelFormatter={(value) => new Date(value).toLocaleString()}
              />
              <Legend />
              <Line type="stepAfter" dataKey="volatility" stroke="#ff5722" name="Volatility" />
              <Line type="stepAfter" dataKey="stress_score" stroke="#ff9800" name="Stress Score" />
            </LineChart>
          </ResponsiveContainer>
        </div>
      )}

      {/* Regime Distribution */}
      {pieData.length > 0 && (
        <div className="card">
          <h3>Regime Distribution</h3>
          <ResponsiveContainer width="100%" height={300}>
            <PieChart>
              <Pie
                data={pieData}
                dataKey="value"
                nameKey="name"
                cx="50%"
                cy="50%"
                outerRadius={100}
                label={(entry) => `${entry.name}: ${entry.value}`}
              >
                {pieData.map((entry, index) => (
                  <Cell key={`cell-${index}`} fill={entry.color} />
                ))}
              </Pie>
              <Tooltip />
              <Legend />
            </PieChart>
          </ResponsiveContainer>
        </div>
      )}

      {/* Regime Transitions */}
      {transitions.length > 0 && (
        <div className="card">
          <h3>Regime Transitions ({transitions.length})</h3>
          <div style={{ maxHeight: '400px', overflowY: 'auto' }}>
            <table>
              <thead>
                <tr>
                  <th>Date</th>
                  <th>From</th>
                  <th>To</th>
                  <th>Volatility Change</th>
                </tr>
              </thead>
              <tbody>
                {transitions.map((trans, idx) => (
                  <tr key={idx}>
                    <td>{trans.date}</td>
                    <td>
                      <span style={{ 
                        padding: '4px 8px', 
                        borderRadius: '4px', 
                        background: getRegimeColor(trans.from_regime),
                        color: 'white',
                        fontSize: '0.85em'
                      }}>
                        {trans.from_regime}
                      </span>
                    </td>
                    <td>
                      <span style={{ 
                        padding: '4px 8px', 
                        borderRadius: '4px', 
                        background: getRegimeColor(trans.to_regime),
                        color: 'white',
                        fontSize: '0.85em'
                      }}>
                        {trans.to_regime}
                      </span>
                    </td>
                    <td className={trans.volatility_change >= 0 ? 'negative' : 'positive'}>
                      {trans.volatility_change >= 0 ? '+' : ''}{(trans.volatility_change * 100).toFixed(2)}%
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}

      {/* Educational Info */}
      <div className="card">
        <h3>About Market Regimes</h3>
        <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(250px, 1fr))', gap: '15px' }}>
          <div style={{ padding: '15px', background: '#f0f8ff', borderRadius: '4px', borderLeft: '4px solid #4caf50' }}>
            <h4 style={{ color: '#4caf50' }}>Normal</h4>
            <p style={{ fontSize: '0.9em' }}>Standard market conditions with typical volatility. All strategies can operate normally.</p>
          </div>
          <div style={{ padding: '15px', background: '#fff8e1', borderRadius: '4px', borderLeft: '4px solid #ff9800' }}>
            <h4 style={{ color: '#ff9800' }}>Volatile</h4>
            <p style={{ fontSize: '0.9em' }}>Elevated volatility with increased price swings. Reduce position sizes by 25-50%.</p>
          </div>
          <div style={{ padding: '15px', background: '#ffebee', borderRadius: '4px', borderLeft: '4px solid #ff5722' }}>
            <h4 style={{ color: '#ff5722' }}>Stress</h4>
            <p style={{ fontSize: '0.9em' }}>High volatility with correlation spikes. Exercise caution, reduce exposure by 50-75%.</p>
          </div>
          <div style={{ padding: '15px', background: '#ffcdd2', borderRadius: '4px', borderLeft: '4px solid #d32f2f' }}>
            <h4 style={{ color: '#d32f2f' }}>Crisis</h4>
            <p style={{ fontSize: '0.9em' }}>Extreme market conditions. Preserve capital, close non-essential positions.</p>
          </div>
        </div>
      </div>
    </div>
  )
}

export default MarketRegimeDetection
