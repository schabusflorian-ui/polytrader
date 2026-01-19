import { useState } from 'react'
import { Link } from 'react-router-dom'
import './OpportunitiesFeed.css'

interface Opportunity {
  opportunity_id: string
  type: string
  market_id: string
  outcome_id: string
  confidence: number
  expected_edge: number
  recommended_side: 'buy' | 'sell'
  current_price: number
  fair_value?: number
  reasons: string[]
  detected_at: string
  expires_at?: string
  metadata?: Record<string, any>
}

interface OpportunitiesFeedProps {
  opportunities: Opportunity[]
  loading?: boolean
}

export default function OpportunitiesFeed({ opportunities, loading }: OpportunitiesFeedProps) {
  const [selectedType, setSelectedType] = useState<string>('all')
  const [minConfidence, setMinConfidence] = useState<number>(0)

  const getTypeConfig = (type: string) => {
    switch (type) {
      case 'arbitrage':
        return { icon: '⚡', label: 'Arbitrage', color: '#17a2b8' }
      case 'mispricing':
        return { icon: '💰', label: 'Mispricing', color: '#28a745' }
      case 'whale_following':
        return { icon: '🐋', label: 'Whale Following', color: '#007bff' }
      case 'insider_activity':
        return { icon: '🔍', label: 'Insider Activity', color: '#dc3545' }
      case 'momentum':
        return { icon: '📈', label: 'Momentum', color: '#fd7e14' }
      case 'mean_reversion':
        return { icon: '↩️', label: 'Mean Reversion', color: '#6c757d' }
      case 'liquidity':
        return { icon: '💧', label: 'Liquidity', color: '#20c997' }
      case 'volatility':
        return { icon: '📊', label: 'Volatility', color: '#6f42c1' }
      default:
        return { icon: '💡', label: type, color: '#6c757d' }
    }
  }

  const getConfidenceColor = (confidence: number) => {
    if (confidence >= 0.8) return '#28a745'
    if (confidence >= 0.6) return '#ffc107'
    return '#6c757d'
  }

  const filteredOpportunities = opportunities.filter(opp => {
    if (selectedType !== 'all' && opp.type !== selectedType) return false
    if (opp.confidence < minConfidence / 100) return false
    return true
  })

  const uniqueTypes = ['all', ...Array.from(new Set(opportunities.map(o => o.type)))]

  if (loading) {
    return (
      <div className="opportunities-feed loading">
        <h2>💡 Trading Opportunities</h2>
        <p>Loading opportunities...</p>
      </div>
    )
  }

  return (
    <div className="opportunities-feed">
      <div className="feed-header">
        <h2>💡 Trading Opportunities</h2>
        <div className="opportunity-count">
          {filteredOpportunities.length} {filteredOpportunities.length === 1 ? 'opportunity' : 'opportunities'}
        </div>
      </div>

      {/* Filters */}
      <div className="feed-filters">
        <div className="filter-group">
          <label>Type:</label>
          <select value={selectedType} onChange={(e) => setSelectedType(e.target.value)}>
            {uniqueTypes.map(type => (
              <option key={type} value={type}>
                {type === 'all' ? 'All Types' : getTypeConfig(type).label}
              </option>
            ))}
          </select>
        </div>

        <div className="filter-group">
          <label>Min Confidence:</label>
          <input
            type="range"
            min="0"
            max="100"
            value={minConfidence}
            onChange={(e) => setMinConfidence(Number(e.target.value))}
          />
          <span className="confidence-value">{minConfidence}%</span>
        </div>
      </div>

      {/* Opportunities List */}
      <div className="opportunities-list">
        {filteredOpportunities.length === 0 ? (
          <div className="empty-state">
            <p>No opportunities match your filters</p>
            <button onClick={() => { setSelectedType('all'); setMinConfidence(0); }}>
              Reset Filters
            </button>
          </div>
        ) : (
          filteredOpportunities.map(opp => {
            const typeConfig = getTypeConfig(opp.type)
            const confidenceColor = getConfidenceColor(opp.confidence)

            return (
              <div key={opp.opportunity_id} className="opportunity-card">
                <div className="opportunity-header">
                  <div className="opportunity-type" style={{ backgroundColor: typeConfig.color }}>
                    <span className="type-icon">{typeConfig.icon}</span>
                    <span className="type-label">{typeConfig.label}</span>
                  </div>
                  
                  <div className="confidence-badge" style={{ backgroundColor: confidenceColor }}>
                    {(opp.confidence * 100).toFixed(0)}%
                  </div>
                </div>

                <div className="opportunity-body">
                  <div className="market-info">
                    <span className="market-id-label">Market:</span>
                    <span className="market-id">{opp.market_id.substring(0, 16)}...</span>
                  </div>

                  <div className="opportunity-metrics">
                    <div className="metric">
                      <span className="metric-label">Expected Edge:</span>
                      <span className="metric-value positive">
                        +{(opp.expected_edge * 100).toFixed(2)}%
                      </span>
                    </div>

                    <div className="metric">
                      <span className="metric-label">Action:</span>
                      <span className={`metric-value ${opp.recommended_side}`}>
                        {opp.recommended_side.toUpperCase()}
                      </span>
                    </div>

                    <div className="metric">
                      <span className="metric-label">Current Price:</span>
                      <span className="metric-value">
                        {(opp.current_price * 100).toFixed(1)}¢
                      </span>
                    </div>

                    {opp.fair_value && (
                      <div className="metric">
                        <span className="metric-label">Fair Value:</span>
                        <span className="metric-value">
                          {(opp.fair_value * 100).toFixed(1)}¢
                        </span>
                      </div>
                    )}
                  </div>

                  {opp.reasons && opp.reasons.length > 0 && (
                    <div className="opportunity-reasons">
                      <strong>Why:</strong>
                      <ul>
                        {opp.reasons.slice(0, 2).map((reason, idx) => (
                          <li key={idx}>{reason}</li>
                        ))}
                      </ul>
                    </div>
                  )}
                </div>

                <div className="opportunity-footer">
                  <span className="detected-time">
                    {new Date(opp.detected_at).toLocaleString()}
                  </span>
                  <Link 
                    to={`/trade-decision?market_id=${opp.market_id}&outcome_id=${opp.outcome_id}`}
                    className="action-button"
                  >
                    Analyze Trade →
                  </Link>
                </div>
              </div>
            )
          })
        )}
      </div>
    </div>
  )
}
