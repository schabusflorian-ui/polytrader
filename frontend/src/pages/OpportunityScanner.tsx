import React, { useEffect, useState } from 'react'
import { Link, useNavigate } from 'react-router-dom'
import { api } from '../services/api'
import MetricCard from '../components/shared/MetricCard'
import './OpportunityScanner.css'

export default function OpportunityScanner() {
  const navigate = useNavigate()
  const [opportunities, setOpportunities] = useState<any[]>([])
  const [filter, setFilter] = useState<'all' | 'high_confidence' | 'high_edge'>('all')
  const [minConfidence, setMinConfidence] = useState(0.7)
  const [loading, setLoading] = useState(true)
  const [watchlist, setWatchlist] = useState<Set<string>>(new Set())

  useEffect(() => {
    loadOpportunities()
    const interval = setInterval(loadOpportunities, 30000) // Refresh every 30s
    return () => clearInterval(interval)
  }, [minConfidence])

  async function loadOpportunities() {
    try {
      const data = await api.getOpportunities({ min_confidence: minConfidence, limit: 100 })
      setOpportunities(data.opportunities || [])
      setLoading(false)
    } catch (err) {
      console.error('[OpportunityScanner] Load error:', err)
      setLoading(false)
    }
  }

  const filteredOpportunities = opportunities.filter(opp => {
    if (filter === 'high_confidence') return (opp.confidence || 0) > 0.8
    if (filter === 'high_edge') return (opp.expected_edge || 0) > 0.1
    return true
  })

  const toggleWatchlist = (marketId: string) => {
    setWatchlist(prev => {
      const next = new Set(prev)
      if (next.has(marketId)) {
        next.delete(marketId)
      } else {
        next.add(marketId)
      }
      return next
    })
  }

  const totalOpportunities = opportunities.length
  const highConfidenceCount = opportunities.filter(o => (o.confidence || 0) > 0.8).length
  const highEdgeCount = opportunities.filter(o => (o.expected_edge || 0) > 0.1).length
  const avgEdge = opportunities.length > 0
    ? opportunities.reduce((sum, o) => sum + (o.expected_edge || 0), 0) / opportunities.length
    : 0

  return (
    <div className="opportunity-scanner">
      <div className="scanner-header">
        <h1>Opportunity Scanner</h1>
        <div className="scanner-controls">
          <div className="confidence-filter">
            <label>Min Confidence:</label>
            <input
              type="range"
              min="0"
              max="1"
              step="0.05"
              value={minConfidence}
              onChange={e => setMinConfidence(parseFloat(e.target.value))}
            />
            <span>{(minConfidence * 100).toFixed(0)}%</span>
          </div>
        </div>
      </div>

      {/* Stats */}
      <div className="scanner-stats">
        <MetricCard
          title="Total Opportunities"
          value={totalOpportunities}
          icon="💡"
          color="info"
        />
        <MetricCard
          title="High Confidence"
          value={highConfidenceCount}
          subtitle="> 80% confidence"
          icon="⭐"
          color="success"
        />
        <MetricCard
          title="High Edge"
          value={highEdgeCount}
          subtitle="> 10% expected edge"
          icon="📈"
          color="primary"
        />
        <MetricCard
          title="Avg Expected Edge"
          value={`${(avgEdge * 100).toFixed(1)}%`}
          icon="📊"
          color="info"
        />
      </div>

      {/* Filters */}
      <div className="scanner-filters">
        <button
          className={`filter-btn ${filter === 'all' ? 'active' : ''}`}
          onClick={() => setFilter('all')}
        >
          All Opportunities
        </button>
        <button
          className={`filter-btn ${filter === 'high_confidence' ? 'active' : ''}`}
          onClick={() => setFilter('high_confidence')}
        >
          High Confidence
        </button>
        <button
          className={`filter-btn ${filter === 'high_edge' ? 'active' : ''}`}
          onClick={() => setFilter('high_edge')}
        >
          High Edge
        </button>
      </div>

      {/* Opportunities List */}
      <div className="opportunities-grid">
        {filteredOpportunities.map((opp, idx) => (
          <div key={idx} className="opportunity-card">
            <div className="opportunity-header">
              <div className="opportunity-type-badge">{opp.type?.replace('_', ' ').toUpperCase()}</div>
              <button
                className={`watchlist-btn ${watchlist.has(opp.market_id) ? 'active' : ''}`}
                onClick={() => toggleWatchlist(opp.market_id)}
                title={watchlist.has(opp.market_id) ? 'Remove from watchlist' : 'Add to watchlist'}
              >
                {watchlist.has(opp.market_id) ? '★' : '☆'}
              </button>
            </div>

            <div className="opportunity-metrics">
              <div className="metric-item">
                <span className="metric-label">Expected Edge</span>
                <span className="metric-value positive">+{(opp.expected_edge * 100).toFixed(1)}%</span>
              </div>
              <div className="metric-item">
                <span className="metric-label">Confidence</span>
                <span className="metric-value">{(opp.confidence * 100).toFixed(0)}%</span>
              </div>
            </div>

            <div className="opportunity-details">
              <div className="detail-item">
                <span className="detail-label">Market:</span>
                <span className="detail-value">{opp.market_id?.substring(0, 40)}...</span>
              </div>
              {opp.outcome_id && (
                <div className="detail-item">
                  <span className="detail-label">Outcome:</span>
                  <span className="detail-value">{opp.outcome_id}</span>
                </div>
              )}
              {opp.reason && (
                <div className="detail-item">
                  <span className="detail-label">Reason:</span>
                  <span className="detail-value">{opp.reason}</span>
                </div>
              )}
            </div>

            <div className="opportunity-actions">
              <button
                className="btn-primary"
                onClick={() => navigate(`/trade-decision?market_id=${opp.market_id}&outcome_id=${opp.outcome_id}`)}
              >
                Review & Trade
              </button>
              <button
                className="btn-secondary"
                onClick={() => navigate(`/markets/${opp.market_id}`)}
              >
                View Market
              </button>
            </div>
          </div>
        ))}
      </div>

      {filteredOpportunities.length === 0 && !loading && (
        <div className="empty-state">
          <p>No opportunities found matching your criteria</p>
        </div>
      )}
    </div>
  )
}