import { useState, useEffect } from 'react'
import { api } from '../services/api'

interface KellyRequest {
  market_id: string
  entry_price: number
  win_probability: number
  strategy_confidence: number
  account_equity: number
  signal_strength: number
  signal_direction: string
}

interface KellySizingResult {
  recommended_size: number
  kelly_fraction: number
  fractional_kelly: number
  full_kelly_size: number
  max_size_allowed: number
  warnings: string[]
  metadata: {
    edge: number
    calibrated_probability: number
    regime: string
    portfolio_correlation: number
  }
}

function KellyOptimizer() {
  const [kellyConfig, setKellyConfig] = useState<any>(null)
  const [sizingResult, setSizingResult] = useState<KellySizingResult | null>(null)
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState<string | null>(null)

  // Form state
  const [marketId, setMarketId] = useState('')
  const [entryPrice, setEntryPrice] = useState(0.5)
  const [winProbability, setWinProbability] = useState(0.55)
  const [strategyConfidence, setStrategyConfidence] = useState(0.7)
  const [accountEquity, setAccountEquity] = useState(10000)
  const [signalStrength, setSignalStrength] = useState(0.5)
  const [signalDirection, setSignalDirection] = useState('BUY')

  useEffect(() => {
    loadKellyConfig()
  }, [])

  const loadKellyConfig = async () => {
    try {
      const config = await api.getKellyConfig()
      setKellyConfig(config)
    } catch (err: any) {
      console.error('Failed to load Kelly config:', err)
    }
  }

  const calculatePosition = async () => {
    if (!marketId.trim()) {
      alert('Please enter a market ID')
      return
    }

    try {
      setLoading(true)
      setError(null)

      const request: KellyRequest = {
        market_id: marketId,
        entry_price: entryPrice,
        win_probability: winProbability,
        strategy_confidence: strategyConfidence,
        account_equity: accountEquity,
        signal_strength: signalStrength,
        signal_direction: signalDirection,
      }

      const result = await api.calculateKellyPosition(request)
      setSizingResult(result)
    } catch (err: any) {
      console.error('Failed to calculate Kelly position:', err)
      setError(err.message || 'Failed to calculate position')
    } finally {
      setLoading(false)
    }
  }

  return (
    <div className="page">
      <h1>🎯 Kelly Criterion Position Sizing</h1>
      <p className="subtitle">Optimal bet sizing based on Kelly criterion with portfolio optimization</p>

      {/* Kelly Config */}
      {kellyConfig && (
        <div className="card">
          <h3>Current Configuration</h3>
          <div className="metric-grid">
            <div className="metric-card">
              <div className="metric-label">Fractional Kelly</div>
              <div className="metric-value">{kellyConfig.fractional_kelly}</div>
            </div>
            <div className="metric-card">
              <div className="metric-label">Max Bet Fraction</div>
              <div className="metric-value">{kellyConfig.max_bet_fraction}</div>
            </div>
            <div className="metric-card">
              <div className="metric-label">Min Edge</div>
              <div className="metric-value">{kellyConfig.min_edge?.toFixed(3)}</div>
            </div>
            <div className="metric-card">
              <div className="metric-label">Calibration Method</div>
              <div className="metric-value">{kellyConfig.calibration?.method || 'N/A'}</div>
            </div>
          </div>
        </div>
      )}

      {/* Position Size Calculator */}
      <div className="card">
        <h3>Calculate Position Size</h3>
        <div style={{ display: 'grid', gridTemplateColumns: 'repeat(2, 1fr)', gap: '20px' }}>
          <div>
            <label>Market ID:</label>
            <input 
              type="text" 
              value={marketId}
              onChange={(e) => setMarketId(e.target.value)}
              placeholder="Enter market ID"
              style={{ width: '100%' }}
            />
          </div>
          <div>
            <label>Entry Price (0-1):</label>
            <input 
              type="number" 
              value={entryPrice}
              onChange={(e) => setEntryPrice(parseFloat(e.target.value))}
              min="0"
              max="1"
              step="0.01"
              style={{ width: '100%' }}
            />
          </div>
          <div>
            <label>Win Probability (0-1):</label>
            <input 
              type="number" 
              value={winProbability}
              onChange={(e) => setWinProbability(parseFloat(e.target.value))}
              min="0"
              max="1"
              step="0.01"
              style={{ width: '100%' }}
            />
          </div>
          <div>
            <label>Strategy Confidence (0-1):</label>
            <input 
              type="number" 
              value={strategyConfidence}
              onChange={(e) => setStrategyConfidence(parseFloat(e.target.value))}
              min="0"
              max="1"
              step="0.1"
              style={{ width: '100%' }}
            />
          </div>
          <div>
            <label>Account Equity ($):</label>
            <input 
              type="number" 
              value={accountEquity}
              onChange={(e) => setAccountEquity(parseFloat(e.target.value))}
              min="100"
              style={{ width: '100%' }}
            />
          </div>
          <div>
            <label>Signal Strength (0-1):</label>
            <input 
              type="number" 
              value={signalStrength}
              onChange={(e) => setSignalStrength(parseFloat(e.target.value))}
              min="0"
              max="1"
              step="0.1"
              style={{ width: '100%' }}
            />
          </div>
          <div>
            <label>Signal Direction:</label>
            <select value={signalDirection} onChange={(e) => setSignalDirection(e.target.value)} style={{ width: '100%' }}>
              <option value="BUY">BUY</option>
              <option value="SELL">SELL</option>
            </select>
          </div>
        </div>
        <div style={{ marginTop: '20px' }}>
          <button onClick={calculatePosition} disabled={loading}>
            {loading ? 'Calculating...' : 'Calculate Optimal Position Size'}
          </button>
        </div>
        {error && <p className="error" style={{ marginTop: '10px' }}>{error}</p>}
      </div>

      {/* Sizing Results */}
      {sizingResult && (
        <div className="card">
          <h3>Position Sizing Recommendation</h3>
          <div className="metric-grid">
            <div className="metric-card">
              <div className="metric-label">Recommended Size</div>
              <div className="metric-value">${sizingResult.recommended_size.toFixed(2)}</div>
            </div>
            <div className="metric-card">
              <div className="metric-label">Kelly Fraction</div>
              <div className="metric-value">{(sizingResult.kelly_fraction * 100).toFixed(1)}%</div>
            </div>
            <div className="metric-card">
              <div className="metric-label">Full Kelly Size</div>
              <div className="metric-value">${sizingResult.full_kelly_size.toFixed(2)}</div>
            </div>
            <div className="metric-card">
              <div className="metric-label">Max Allowed Size</div>
              <div className="metric-value">${sizingResult.max_size_allowed.toFixed(2)}</div>
            </div>
          </div>

          {/* Edge and Risk Metrics */}
          <div style={{ marginTop: '20px' }}>
            <h4>Edge & Risk Analysis</h4>
            <div className="metric-grid">
              <div className="metric-card">
                <div className="metric-label">Edge</div>
                <div className="metric-value">{(sizingResult.metadata.edge * 100).toFixed(2)}%</div>
              </div>
              <div className="metric-card">
                <div className="metric-label">Calibrated Probability</div>
                <div className="metric-value">{(sizingResult.metadata.calibrated_probability * 100).toFixed(1)}%</div>
              </div>
              <div className="metric-card">
                <div className="metric-label">Market Regime</div>
                <div className="metric-value">{sizingResult.metadata.regime}</div>
              </div>
              <div className="metric-card">
                <div className="metric-label">Portfolio Correlation</div>
                <div className="metric-value">{sizingResult.metadata.portfolio_correlation.toFixed(3)}</div>
              </div>
            </div>
          </div>

          {/* Warnings */}
          {sizingResult.warnings.length > 0 && (
            <div style={{ marginTop: '20px', padding: '15px', background: '#fff3cd', borderRadius: '4px', border: '1px solid #ffc107' }}>
              <h4>⚠️ Warnings</h4>
              <ul style={{ marginLeft: '20px' }}>
                {sizingResult.warnings.map((warning, idx) => (
                  <li key={idx}>{warning}</li>
                ))}
              </ul>
            </div>
          )}

          {/* Visual Representation */}
          <div style={{ marginTop: '20px' }}>
            <h4>Position Sizing Visualization</h4>
            <div style={{ 
              display: 'flex', 
              height: '40px', 
              background: '#f0f0f0', 
              borderRadius: '4px', 
              overflow: 'hidden',
              position: 'relative'
            }}>
              <div style={{ 
                width: `${(sizingResult.recommended_size / accountEquity) * 100}%`,
                background: '#4caf50',
                display: 'flex',
                alignItems: 'center',
                justifyContent: 'center',
                color: 'white',
                fontWeight: 'bold'
              }}>
                {((sizingResult.recommended_size / accountEquity) * 100).toFixed(1)}%
              </div>
            </div>
            <p style={{ marginTop: '5px', fontSize: '0.9em', color: '#666' }}>
              Position size as % of account equity
            </p>
          </div>
        </div>
      )}

      {/* Educational Info */}
      <div className="card">
        <h3>About Kelly Criterion</h3>
        <p>
          The Kelly Criterion is a formula used to determine the optimal size of a series of bets to maximize long-term growth. 
          In betting and trading, it helps balance risk and reward by suggesting position sizes based on:
        </p>
        <ul style={{ marginLeft: '20px', lineHeight: '1.8' }}>
          <li><strong>Win Probability:</strong> Your estimated probability of winning</li>
          <li><strong>Edge:</strong> Your advantage over the market (win prob vs. market price)</li>
          <li><strong>Fractional Kelly:</strong> A conservative multiplier (e.g., 0.25 = Quarter Kelly) to reduce variance</li>
          <li><strong>Portfolio Correlation:</strong> Adjusts sizing based on correlation with existing positions</li>
          <li><strong>Risk Limits:</strong> Enforces maximum position sizes and drawdown constraints</li>
        </ul>
      </div>
    </div>
  )
}

export default KellyOptimizer
