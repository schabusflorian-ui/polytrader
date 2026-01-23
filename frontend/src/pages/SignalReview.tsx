import React, { useEffect, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { api } from '../services/api'
import { useApp } from '../contexts/AppContext'
import './SignalReview.css'

export default function SignalReview() {
  const navigate = useNavigate()
  const { state: appState } = useApp()
  const [signals, setSignals] = useState<any[]>([])
  const [filter, setFilter] = useState<'all' | 'high_quality' | 'pending'>('all')
  const [loading, setLoading] = useState(true)

  useEffect(() => {
    loadSignals()
    const interval = setInterval(loadSignals, 5000) // Refresh every 5s
    return () => clearInterval(interval)
  }, [filter])

  // Merge with real-time signals from context
  useEffect(() => {
    if (appState.signals.length > 0) {
      const merged = [...signals, ...appState.signals]
      const unique = merged.filter((s, idx, self) => 
        idx === self.findIndex(t => t.id === s.id || t.timestamp === s.timestamp)
      )
      setSignals(unique.slice(-50).sort((a, b) => 
        new Date(b.timestamp || 0).getTime() - new Date(a.timestamp || 0).getTime()
      ))
    }
  }, [appState.signals])

  async function loadSignals() {
    try {
      const signalsData = await api.getSignals({ limit: 100 })
      setSignals(signalsData)
      setLoading(false)
    } catch (err) {
      console.error('[SignalReview] Load error:', err)
      setLoading(false)
    }
  }

  const filteredSignals = signals.filter(s => {
    if (filter === 'high_quality') return (s.strength || 0) > 0.7
    if (filter === 'pending') return !s.status || s.status === 'pending'
    return true
  })

  const getSignalQuality = (signal: any) => {
    const strength = signal.strength || 0
    if (strength > 0.8) return { label: 'Excellent', color: '#28a745' }
    if (strength > 0.6) return { label: 'Good', color: '#4caf50' }
    if (strength > 0.4) return { label: 'Fair', color: '#ffc107' }
    return { label: 'Weak', color: '#f44336' }
  }

  return (
    <div className="signal-review">
      <div className="signal-review-header">
        <h1>Signal Review</h1>
        <div className="signal-filters">
          <button
            className={`filter-btn ${filter === 'all' ? 'active' : ''}`}
            onClick={() => setFilter('all')}
          >
            All Signals
          </button>
          <button
            className={`filter-btn ${filter === 'high_quality' ? 'active' : ''}`}
            onClick={() => setFilter('high_quality')}
          >
            High Quality
          </button>
          <button
            className={`filter-btn ${filter === 'pending' ? 'active' : ''}`}
            onClick={() => setFilter('pending')}
          >
            Pending Review
          </button>
        </div>
      </div>

      <div className="signal-stats">
        <div className="stat-card">
          <div className="stat-value">{signals.length}</div>
          <div className="stat-label">Total Signals</div>
        </div>
        <div className="stat-card">
          <div className="stat-value">{signals.filter(s => (s.strength || 0) > 0.7).length}</div>
          <div className="stat-label">High Quality</div>
        </div>
        <div className="stat-card">
          <div className="stat-value">{signals.filter(s => !s.status || s.status === 'pending').length}</div>
          <div className="stat-label">Pending</div>
        </div>
      </div>

      <div className="signals-grid">
        {filteredSignals.map((signal, idx) => {
          const quality = getSignalQuality(signal)
          return (
            <div key={idx} className="signal-card">
              <div className="signal-card-header">
                <div className="signal-meta">
                  <span className="signal-direction">{signal.direction?.toUpperCase() || 'SIGNAL'}</span>
                  <span className="signal-time">{new Date(signal.timestamp || Date.now()).toLocaleString()}</span>
                </div>
                <div className="signal-quality" style={{ color: quality.color }}>
                  {quality.label}
                </div>
              </div>
              
              <div className="signal-strength-bar">
                <div
                  className="strength-fill"
                  style={{
                    width: `${(signal.strength || 0) * 100}%`,
                    background: quality.color
                  }}
                />
                <span className="strength-value">{((signal.strength || 0) * 100).toFixed(0)}%</span>
              </div>

              <div className="signal-details">
                <div className="detail-row">
                  <span className="detail-label">Market:</span>
                  <span className="detail-value">{signal.market_id?.substring(0, 40)}...</span>
                </div>
                {signal.outcome_id && (
                  <div className="detail-row">
                    <span className="detail-label">Outcome:</span>
                    <span className="detail-value">{signal.outcome_id}</span>
                  </div>
                )}
                {signal.source && (
                  <div className="detail-row">
                    <span className="detail-label">Source:</span>
                    <span className="detail-value">{signal.source}</span>
                  </div>
                )}
              </div>

              <div className="signal-actions">
                <button
                  className="btn-primary"
                  onClick={() => navigate(`/trade-decision?market_id=${signal.market_id}&outcome_id=${signal.outcome_id}`)}
                >
                  Review & Trade
                </button>
                <button
                  className="btn-secondary"
                  onClick={() => navigate(`/markets/${signal.market_id}`)}
                >
                  View Market
                </button>
              </div>
            </div>
          )
        })}
      </div>

      {filteredSignals.length === 0 && !loading && (
        <div className="empty-state">
          <p>No signals found</p>
        </div>
      )}
    </div>
  )
}