import { useState, useEffect } from 'react'
import { useSearchParams, Link } from 'react-router-dom'
import { api } from '../services/api'
import '../styles/trade-decision.css'

interface TradeDecisionData {
  market: any
  signal: any
  riskCheck: any
  kellySize: any
  orderbookData: any
  factorScores: any
}

export default function TradeDecision() {
  const [searchParams] = useSearchParams()
  const marketId = searchParams.get('market_id')
  const outcomeId = searchParams.get('outcome_id')
  
  const [data, setData] = useState<TradeDecisionData | null>(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)
  const [step, setStep] = useState<'overview' | 'risk' | 'sizing' | 'confirm'>('overview')
  
  // Manual input for Kelly calculator
  const [trueProbability, setTrueProbability] = useState<number>(0.6)
  const [bankroll, setBankroll] = useState<number>(1000)
  const [strategyName, setStrategyName] = useState<string>('manual-trade')

  useEffect(() => {
    if (marketId) {
      loadTradeData()
    }
  }, [marketId, outcomeId])

  async function loadTradeData() {
    if (!marketId) {
      setError('No market ID provided')
      setLoading(false)
      return
    }

    try {
      setLoading(true)
      setError(null)

      const [marketsData, signalsData, riskData, orderbookData, factorsData] = await Promise.all([
        api.getMarkets({ limit: 100 }).catch(() => []),
        api.getSignals({ limit: 100 }).catch(() => []),
        api.getRiskStatus().catch(() => null),
        api.getOrderbookSignals(marketId).catch(() => null),
        api.getFactorScores({ limit: 100 }).catch(() => []),
      ])

      const market = marketsData.find((m: any) => m.market_id === marketId)
      const signal = signalsData.find((s: any) => s.market_id === marketId && (!outcomeId || s.outcome_id === outcomeId))
      const factorScore = factorsData.find((f: any) => f.market_id === marketId)

      setData({
        market: market || null,
        signal: signal || null,
        riskCheck: riskData,
        kellySize: null,
        orderbookData: orderbookData,
        factorScores: factorScore || null,
      })

      setLoading(false)
    } catch (err) {
      console.error('Failed to load trade data:', err)
      setError(err instanceof Error ? err.message : 'Failed to load trade data')
      setLoading(false)
    }
  }

  async function calculateKellySize() {
    if (!data?.market || !outcomeId) return

    try {
      const currentPrice = data.market.outcomes?.find((o: any) => o.id === outcomeId)?.price || 0.5
      const result = await api.calculateKellyPosition(
        marketId!,
        outcomeId,
        currentPrice,
        trueProbability,
        bankroll,
        strategyName
      )
      setData({ ...data, kellySize: result })
    } catch (err) {
      console.error('Failed to calculate Kelly size:', err)
    }
  }

  if (!marketId) {
    return (
      <div className="page">
        <h1>Trade Decision</h1>
        <div className="empty-state">
          <h3>No Market Selected</h3>
          <p>Please select a market from the Markets page or Intelligence dashboard.</p>
          <Link to="/data" className="button">Go to Markets</Link>
        </div>
      </div>
    )
  }

  if (loading) {
    return <div className="page"><div className="loading">Loading trade analysis...</div></div>
  }

  if (error) {
    return (
      <div className="page">
        <h1>Trade Decision</h1>
        <div className="error-card">
          <h3>Error</h3>
          <p>{error}</p>
          <button onClick={loadTradeData} className="button">Retry</button>
        </div>
      </div>
    )
  }

  const { market, signal, riskCheck, kellySize, orderbookData, factorScores } = data || {}

  return (
    <div className="page">
      <h1>Trade Decision Workflow</h1>
      
      {/* Progress Steps */}
      <div className="workflow-steps">
        <div className={`workflow-step ${step === 'overview' ? 'active' : ''}`} onClick={() => setStep('overview')}>
          <span className="step-number">1</span>
          <span className="step-label">Market Overview</span>
        </div>
        <div className={`workflow-step ${step === 'risk' ? 'active' : ''}`} onClick={() => setStep('risk')}>
          <span className="step-number">2</span>
          <span className="step-label">Risk Check</span>
        </div>
        <div className={`workflow-step ${step === 'sizing' ? 'active' : ''}`} onClick={() => setStep('sizing')}>
          <span className="step-number">3</span>
          <span className="step-label">Position Sizing</span>
        </div>
        <div className={`workflow-step ${step === 'confirm' ? 'active' : ''}`} onClick={() => setStep('confirm')}>
          <span className="step-number">4</span>
          <span className="step-label">Confirm</span>
        </div>
      </div>

      {/* Step 1: Market Overview */}
      {step === 'overview' && (
        <div className="workflow-content">
          <h2>Market Overview</h2>
          {market ? (
            <div className="trade-card">
              <h3>{market.question || market.market_id}</h3>
              <div className="market-details-grid">
                <div className="detail-item">
                  <span className="detail-label">Status:</span>
                  <span className={`detail-value status-${market.status}`}>{market.status}</span>
                </div>
                <div className="detail-item">
                  <span className="detail-label">Volume (24h):</span>
                  <span className="detail-value">${market.volume_24h?.toLocaleString() || 'N/A'}</span>
                </div>
                <div className="detail-item">
                  <span className="detail-label">Liquidity:</span>
                  <span className="detail-value">${market.liquidity?.toLocaleString() || 'N/A'}</span>
                </div>
                <div className="detail-item">
                  <span className="detail-label">End Date:</span>
                  <span className="detail-value">{market.end_date ? new Date(market.end_date).toLocaleDateString() : 'N/A'}</span>
                </div>
              </div>

              {signal && (
                <div className="signal-box">
                  <h4>Signal Detected</h4>
                  <p><strong>Source:</strong> {signal.source}</p>
                  <p><strong>Strength:</strong> {(signal.strength * 100).toFixed(0)}%</p>
                  <p><strong>Direction:</strong> {signal.direction}</p>
                  {signal.rationale && <p><strong>Rationale:</strong> {signal.rationale}</p>}
                </div>
              )}

              {factorScores && (
                <div className="factor-box">
                  <h4>Factor Scores</h4>
                  <p><strong>Liquidity Score:</strong> {factorScores.liquidity_score?.toFixed(2) || 'N/A'}</p>
                  <p><strong>Momentum Score:</strong> {factorScores.momentum_score?.toFixed(2) || 'N/A'}</p>
                  <p><strong>Value Score:</strong> {factorScores.value_score?.toFixed(2) || 'N/A'}</p>
                </div>
              )}

              <button onClick={() => setStep('risk')} className="button button-primary">
                Next: Check Risk →
              </button>
            </div>
          ) : (
            <p>Market not found.</p>
          )}
        </div>
      )}

      {/* Step 2: Risk Check */}
      {step === 'risk' && (
        <div className="workflow-content">
          <h2>Risk Check</h2>
          {riskCheck ? (
            <div className="trade-card">
              <div className="risk-overview">
                <div className="risk-metric">
                  <span className="metric-label">Portfolio Exposure:</span>
                  <span className={`metric-value ${riskCheck.portfolio_exposure_pct > 80 ? 'danger' : 'safe'}`}>
                    {riskCheck.portfolio_exposure_pct.toFixed(0)}%
                  </span>
                </div>
                <div className="risk-metric">
                  <span className="metric-label">Current Drawdown:</span>
                  <span className="metric-value danger">
                    {(riskCheck.current_drawdown * 100).toFixed(1)}%
                  </span>
                </div>
                <div className="risk-metric">
                  <span className="metric-label">Active Positions:</span>
                  <span className="metric-value">{riskCheck.position_count}</span>
                </div>
              </div>

              {orderbookData && (
                <div className="orderbook-box">
                  <h4>Orderbook Analysis</h4>
                  <p><strong>Bid-Ask Spread:</strong> {(orderbookData.bid_ask_spread * 100).toFixed(2)}%</p>
                  <p><strong>Market Depth:</strong> ${orderbookData.market_depth?.toFixed(2) || 'N/A'}</p>
                  <p><strong>Imbalance:</strong> {orderbookData.order_imbalance?.toFixed(2) || 'N/A'}</p>
                </div>
              )}

              <div className="risk-verdict">
                {riskCheck.portfolio_exposure_pct < 80 ? (
                  <div className="verdict-box safe">
                    <h4>✓ Risk Check Passed</h4>
                    <p>Current risk levels are acceptable. You can proceed to position sizing.</p>
                  </div>
                ) : (
                  <div className="verdict-box danger">
                    <h4>⚠ Risk Check Warning</h4>
                    <p>Portfolio exposure is high. Consider reducing position size or closing existing positions first.</p>
                  </div>
                )}
              </div>

              <div className="button-group">
                <button onClick={() => setStep('overview')} className="button">
                  ← Back
                </button>
                <button onClick={() => setStep('sizing')} className="button button-primary">
                  Next: Calculate Size →
                </button>
              </div>
            </div>
          ) : (
            <p>No risk data available.</p>
          )}
        </div>
      )}

      {/* Step 3: Position Sizing */}
      {step === 'sizing' && (
        <div className="workflow-content">
          <h2>Position Sizing (Kelly Criterion)</h2>
          <div className="trade-card">
            <div className="kelly-inputs">
              <label>
                True Probability (your belief):
                <input
                  type="number"
                  min="0"
                  max="1"
                  step="0.01"
                  value={trueProbability}
                  onChange={(e) => setTrueProbability(parseFloat(e.target.value))}
                />
              </label>
              <label>
                Bankroll ($):
                <input
                  type="number"
                  min="0"
                  step="100"
                  value={bankroll}
                  onChange={(e) => setBankroll(parseFloat(e.target.value))}
                />
              </label>
              <label>
                Strategy Name:
                <input
                  type="text"
                  value={strategyName}
                  onChange={(e) => setStrategyName(e.target.value)}
                />
              </label>
              <button onClick={calculateKellySize} className="button button-primary">
                Calculate Optimal Size
              </button>
            </div>

            {kellySize && (
              <div className="kelly-result">
                <h4>Kelly Calculation Result</h4>
                <div className="result-grid">
                  <div className="result-item">
                    <span className="result-label">Optimal Bet Size:</span>
                    <span className="result-value">${kellySize.optimal_bet_size?.toFixed(2) || 'N/A'}</span>
                  </div>
                  <div className="result-item">
                    <span className="result-label">Fraction of Bankroll:</span>
                    <span className="result-value">{(kellySize.kelly_fraction * 100).toFixed(2)}%</span>
                  </div>
                  <div className="result-item">
                    <span className="result-label">Expected Value:</span>
                    <span className="result-value">${kellySize.expected_value?.toFixed(2) || 'N/A'}</span>
                  </div>
                  <div className="result-item">
                    <span className="result-label">Risk Level:</span>
                    <span className={`result-value risk-${kellySize.risk_level}`}>
                      {kellySize.risk_level || 'N/A'}
                    </span>
                  </div>
                </div>
                {kellySize.warnings && kellySize.warnings.length > 0 && (
                  <div className="kelly-warnings">
                    <h5>Warnings:</h5>
                    <ul>
                      {kellySize.warnings.map((w: string, idx: number) => (
                        <li key={idx}>{w}</li>
                      ))}
                    </ul>
                  </div>
                )}
              </div>
            )}

            <div className="button-group">
              <button onClick={() => setStep('risk')} className="button">
                ← Back
              </button>
              <button onClick={() => setStep('confirm')} className="button button-primary" disabled={!kellySize}>
                Next: Confirm →
              </button>
            </div>
          </div>
        </div>
      )}

      {/* Step 4: Confirm */}
      {step === 'confirm' && (
        <div className="workflow-content">
          <h2>Confirm Trade</h2>
          <div className="trade-card">
            <div className="trade-summary">
              <h3>Trade Summary</h3>
              <div className="summary-grid">
                <div className="summary-item">
                  <span className="summary-label">Market:</span>
                  <span className="summary-value">{market?.question || market?.market_id}</span>
                </div>
                <div className="summary-item">
                  <span className="summary-label">Outcome:</span>
                  <span className="summary-value">{outcomeId || 'N/A'}</span>
                </div>
                <div className="summary-item">
                  <span className="summary-label">Position Size:</span>
                  <span className="summary-value">${kellySize?.optimal_bet_size?.toFixed(2) || 'N/A'}</span>
                </div>
                <div className="summary-item">
                  <span className="summary-label">Expected Value:</span>
                  <span className="summary-value">${kellySize?.expected_value?.toFixed(2) || 'N/A'}</span>
                </div>
              </div>
            </div>

            <div className="execution-placeholder">
              <h4>⚠️ Execution Not Yet Implemented</h4>
              <p>Manual execution is required at this time. Use the information above to place your trade via the Polymarket interface.</p>
              <p>Future versions will include integrated order execution.</p>
            </div>

            <div className="button-group">
              <button onClick={() => setStep('sizing')} className="button">
                ← Back
              </button>
              <Link to="/" className="button button-primary">
                Return to Dashboard
              </Link>
            </div>
          </div>
        </div>
      )}
    </div>
  )
}
