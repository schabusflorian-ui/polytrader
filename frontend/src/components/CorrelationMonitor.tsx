import React, { useEffect, useState } from 'react'
import { api } from '../services/api'

interface CorrelationData {
  status: string
  num_markets: number
  num_pairs: number
  mean_correlation: number
  max_correlation: number
  min_correlation: number
  high_correlation_pairs: number
  high_correlation_threshold: number
  last_update: string | null
  is_stale: boolean
}

export function CorrelationMonitor() {
  const [correlations, setCorrelations] = useState<CorrelationData | null>(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)
  const [refreshing, setRefreshing] = useState(false)

  useEffect(() => {
    loadCorrelations()
    const interval = setInterval(loadCorrelations, 60000) // Refresh every minute
    return () => clearInterval(interval)
  }, [])

  async function loadCorrelations() {
    try {
      setLoading(true)
      setError(null)
      const data = await api.getCorrelations()
      setCorrelations(data)
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to load correlation data')
    } finally {
      setLoading(false)
    }
  }

  async function handleRefresh() {
    try {
      setRefreshing(true)
      await api.refreshCorrelations()
      await loadCorrelations()
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to refresh correlations')
    } finally {
      setRefreshing(false)
    }
  }

  if (loading && !correlations) {
    return <div className="loading">Loading correlation data...</div>
  }

  if (error) {
    return (
      <div className="card">
        <h2>Portfolio Correlation Risk (Agent 11)</h2>
        <div className="error" style={{ padding: '1rem', background: '#fee', border: '1px solid #fcc', borderRadius: '4px' }}>
          {error}
        </div>
      </div>
    )
  }

  if (!correlations || correlations.status === 'no_data') {
    return (
      <div className="card">
        <h2>Portfolio Correlation Risk (Agent 11)</h2>
        <p>Correlation data not yet available. The correlation monitor service will compute correlations hourly.</p>
        <button onClick={handleRefresh} disabled={refreshing}>
          {refreshing ? 'Refreshing...' : 'Refresh Now'}
        </button>
      </div>
    )
  }

  const getCorrelationColor = (value: number) => {
    if (value >= 0.7) return '#ef4444' // Red - high correlation risk
    if (value >= 0.5) return '#ffc107' // Yellow - medium correlation
    return '#22c55e' // Green - low correlation
  }

  const getStatusColor = () => {
    if (correlations.is_stale) return '#ffc107'
    if (correlations.high_correlation_pairs > 3) return '#ef4444'
    return '#22c55e'
  }

  return (
    <div className="card" style={{ marginBottom: '2rem' }}>
      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '1rem' }}>
        <h2>Portfolio Correlation Risk (Agent 11)</h2>
        <button 
          onClick={handleRefresh} 
          disabled={refreshing}
          style={{ padding: '0.5rem 1rem', cursor: refreshing ? 'not-allowed' : 'pointer' }}
        >
          {refreshing ? 'Refreshing...' : 'Refresh'}
        </button>
      </div>

      {/* Status Indicator */}
      <div style={{ 
        padding: '1rem', 
        background: correlations.is_stale ? '#fff3cd' : '#d4edda',
        border: `1px solid ${getStatusColor()}`,
        borderRadius: '4px',
        marginBottom: '1rem'
      }}>
        <strong>Status:</strong> {correlations.is_stale ? '⚠️ Correlations are stale' : '✓ Up to date'}
        {correlations.last_update && (
          <span style={{ marginLeft: '1rem', fontSize: '0.9em', color: '#666' }}>
            Last updated: {new Date(correlations.last_update).toLocaleString()}
          </span>
        )}
      </div>

      {/* Correlation Statistics */}
      <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(200px, 1fr))', gap: '1rem', marginBottom: '1.5rem' }}>
        <div>
          <div style={{ fontSize: '0.9em', color: '#666', marginBottom: '0.25rem' }}>Active Markets</div>
          <div style={{ fontSize: '1.5em', fontWeight: 'bold' }}>{correlations.num_markets}</div>
        </div>
        <div>
          <div style={{ fontSize: '0.9em', color: '#666', marginBottom: '0.25rem' }}>Market Pairs</div>
          <div style={{ fontSize: '1.5em', fontWeight: 'bold' }}>{correlations.num_pairs}</div>
        </div>
        <div>
          <div style={{ fontSize: '0.9em', color: '#666', marginBottom: '0.25rem' }}>Mean Correlation</div>
          <div style={{ fontSize: '1.5em', fontWeight: 'bold', color: getCorrelationColor(correlations.mean_correlation) }}>
            {correlations.mean_correlation.toFixed(3)}
          </div>
        </div>
        <div>
          <div style={{ fontSize: '0.9em', color: '#666', marginBottom: '0.25rem' }}>Max Correlation</div>
          <div style={{ fontSize: '1.5em', fontWeight: 'bold', color: getCorrelationColor(correlations.max_correlation) }}>
            {correlations.max_correlation.toFixed(3)}
          </div>
        </div>
      </div>

      {/* High Correlation Warning */}
      {correlations.high_correlation_pairs > 0 && (
        <div style={{ 
          padding: '1rem', 
          background: correlations.high_correlation_pairs > 3 ? '#fee' : '#fff3cd',
          border: `1px solid ${correlations.high_correlation_pairs > 3 ? '#fcc' : '#ffe69c'}`,
          borderRadius: '4px',
          marginBottom: '1rem'
        }}>
          <strong>⚠️ Warning:</strong> {correlations.high_correlation_pairs} highly correlated position pair(s) detected
          (threshold: {correlations.high_correlation_threshold.toFixed(2)})
          <div style={{ marginTop: '0.5rem', fontSize: '0.9em' }}>
            Highly correlated positions increase portfolio risk. Consider reducing exposure to correlated markets.
          </div>
        </div>
      )}

      {/* Correlation Ranges */}
      <div style={{ marginTop: '1rem' }}>
        <h3 style={{ marginBottom: '0.5rem' }}>Correlation Risk Guide</h3>
        <div style={{ display: 'flex', gap: '1rem', fontSize: '0.9em' }}>
          <div style={{ display: 'flex', alignItems: 'center', gap: '0.5rem' }}>
            <div style={{ width: '20px', height: '20px', background: '#22c55e', borderRadius: '2px' }}></div>
            <span>&lt; 0.5: Low risk (good diversification)</span>
          </div>
          <div style={{ display: 'flex', alignItems: 'center', gap: '0.5rem' }}>
            <div style={{ width: '20px', height: '20px', background: '#ffc107', borderRadius: '2px' }}></div>
            <span>0.5-0.7: Medium risk</span>
          </div>
          <div style={{ display: 'flex', alignItems: 'center', gap: '0.5rem' }}>
            <div style={{ width: '20px', height: '20px', background: '#ef4444', borderRadius: '2px' }}></div>
            <span>≥ 0.7: High risk (correlated bets)</span>
          </div>
        </div>
      </div>

      {/* Implementation Details */}
      <div style={{ marginTop: '1.5rem', padding: '1rem', background: '#f8f9fa', borderRadius: '4px', fontSize: '0.85em' }}>
        <strong>How it works:</strong>
        <ul style={{ marginTop: '0.5rem', marginBottom: 0 }}>
          <li>Correlations computed from 7-day price history (hourly OHLCV data)</li>
          <li>Falls back to category/keyword defaults for new markets</li>
          <li>Position sizes automatically reduced when portfolio variance exceeds threshold</li>
          <li>Prevents portfolio blow-ups from multiple correlated bets</li>
        </ul>
      </div>
    </div>
  )
}
