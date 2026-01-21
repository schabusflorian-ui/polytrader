import React, { useEffect, useState } from 'react'
import { useParams } from 'react-router-dom'
import { api } from '../services/api'
import { formatTimeAgo, formatPercentage } from '../utils/strategyMetrics'
import type { SignalLifecycle, SignalQualityMetrics } from '../types/strategy'
import '../styles/signal-tracker.css'

export default function StrategySignalTracker() {
  const { strategyName } = useParams<{ strategyName: string }>()
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)
  const [signals, setSignals] = useState<SignalLifecycle[]>([])
  const [qualityMetrics, setQualityMetrics] = useState<SignalQualityMetrics | null>(null)
  const [daysBack, setDaysBack] = useState(7)
  const [outcomeFilter, setOutcomeFilter] = useState<'all' | 'win' | 'loss' | 'pending'>('all')

  useEffect(() => {
    if (!strategyName) return
    loadSignalData()
  }, [strategyName, daysBack])

  const loadSignalData = async () => {
    if (!strategyName) return

    try {
      setLoading(true)
      setError(null)

      const [lifecycle, quality] = await Promise.all([
        api.getStrategySignalLifecycle(strategyName, { days_back: daysBack, limit: 500 }),
        api.getStrategySignalQuality(strategyName),
      ])

      setSignals(lifecycle)
      setQualityMetrics(quality)
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to load signal data')
    } finally {
      setLoading(false)
    }
  }

  const getFilteredSignals = () => {
    if (outcomeFilter === 'all') return signals
    return signals.filter((s) => s.trade_outcome === outcomeFilter)
  }

  const filteredSignals = getFilteredSignals()

  if (loading && !signals.length) {
    return (
      <div className="signal-tracker">
        <div className="loading-state">Loading signal data...</div>
      </div>
    )
  }

  return (
    <div className="signal-tracker">
      <div className="signal-tracker__header">
        <h1>Signal Tracker: {strategyName}</h1>
      </div>

      {error && (
        <div className="error-banner">
          <span>⚠ {error}</span>
          <button onClick={loadSignalData}>Retry</button>
        </div>
      )}

      {/* Quality Metrics */}
      {qualityMetrics && (
        <div className="quality-metrics">
          <h2>Signal Quality Metrics</h2>
          <div className="metrics-grid">
            <div className="metric-box">
              <div className="metric-label">Total Signals</div>
              <div className="metric-value">{qualityMetrics.total_signals}</div>
            </div>
            <div className="metric-box">
              <div className="metric-label">Signal-to-Trade Rate</div>
              <div className="metric-value">
                {formatPercentage(qualityMetrics.signal_to_trade_rate * 100, 1)}
              </div>
            </div>
            <div className="metric-box">
              <div className="metric-label">Precision</div>
              <div className="metric-value">
                {formatPercentage(qualityMetrics.precision * 100, 1)}
              </div>
            </div>
            <div className="metric-box">
              <div className="metric-label">Avg Confidence</div>
              <div className="metric-value">
                {formatPercentage(qualityMetrics.avg_confidence * 100, 1)}
              </div>
            </div>
            <div className="metric-box">
              <div className="metric-label">Winning Signals</div>
              <div className="metric-value positive">{qualityMetrics.winning_signals}</div>
            </div>
            <div className="metric-box">
              <div className="metric-label">Losing Signals</div>
              <div className="metric-value negative">{qualityMetrics.losing_signals}</div>
            </div>
          </div>
        </div>
      )}

      {/* Filters */}
      <div className="signal-filters">
        <div className="filter-group">
          <label>Days Back:</label>
          <select value={daysBack} onChange={(e) => setDaysBack(Number(e.target.value))}>
            <option value={1}>1 Day</option>
            <option value={7}>7 Days</option>
            <option value={30}>30 Days</option>
            <option value={90}>90 Days</option>
          </select>
        </div>
        <div className="filter-group">
          <label>Outcome:</label>
          <select value={outcomeFilter} onChange={(e) => setOutcomeFilter(e.target.value as any)}>
            <option value="all">All</option>
            <option value="win">Win</option>
            <option value="loss">Loss</option>
            <option value="pending">Pending</option>
          </select>
        </div>
      </div>

      {/* Signal List */}
      <div className="signal-list">
        <h2>Signal Lifecycle ({filteredSignals.length})</h2>
        {filteredSignals.length === 0 ? (
          <div className="empty-state">No signals found matching filters</div>
        ) : (
          <div className="signal-cards">
            {filteredSignals.map((signal) => (
              <div key={signal.signal_id} className={`signal-card signal-card--${signal.trade_outcome || 'pending'}`}>
                <div className="signal-card__header">
                  <div className="signal-card__id">Signal #{signal.signal_id}</div>
                  <div className={`signal-card__outcome signal-card__outcome--${signal.trade_outcome || 'pending'}`}>
                    {signal.trade_outcome || 'pending'}
                  </div>
                </div>
                <div className="signal-card__body">
                  <div className="signal-card__row">
                    <span className="label">Direction:</span>
                    <span className={`value direction-${signal.direction.toLowerCase()}`}>
                      {signal.direction}
                    </span>
                  </div>
                  <div className="signal-card__row">
                    <span className="label">Strength:</span>
                    <span className="value">{(signal.strength * 100).toFixed(1)}%</span>
                  </div>
                  <div className="signal-card__row">
                    <span className="label">Market ID:</span>
                    <span className="value market-id">{signal.market_id.substring(0, 12)}...</span>
                  </div>
                  <div className="signal-card__row">
                    <span className="label">Timestamp:</span>
                    <span className="value">{formatTimeAgo(signal.timestamp)}</span>
                  </div>
                  {signal.trade_id && (
                    <>
                      <div className="signal-card__row">
                        <span className="label">Trade ID:</span>
                        <span className="value">#{signal.trade_id}</span>
                      </div>
                      {signal.pnl !== undefined && (
                        <div className="signal-card__row">
                          <span className="label">P&L:</span>
                          <span className={`value ${signal.pnl >= 0 ? 'positive' : 'negative'}`}>
                            ${signal.pnl.toFixed(2)}
                          </span>
                        </div>
                      )}
                    </>
                  )}
                </div>
              </div>
            ))}
          </div>
        )}
      </div>
    </div>
  )
}
