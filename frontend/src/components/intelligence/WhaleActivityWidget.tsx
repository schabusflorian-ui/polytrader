import { useEffect, useState } from 'react'
import './WhaleActivityWidget.css'

interface WhaleActivity {
  active_whale_count: number
  total_whale_volume: number
  net_whale_flow_24h: number
  whale_direction: 'BUY' | 'SELL' | 'MIXED' | null
  top_whale_conviction?: number
  timestamp: string
}

interface WhaleActivityWidgetProps {
  marketId?: string
  whaleData?: WhaleActivity | null
}

export default function WhaleActivityWidget({ marketId, whaleData }: WhaleActivityWidgetProps) {
  const [data, setData] = useState<WhaleActivity | null>(whaleData || null)
  const [loading, setLoading] = useState(!whaleData)

  useEffect(() => {
    if (whaleData) {
      setData(whaleData)
      setLoading(false)
    }
  }, [whaleData])

  if (loading && !data) {
    return (
      <div className="whale-activity-widget loading">
        <h3>🐋 Whale Activity</h3>
        <p className="loading-text">Loading...</p>
      </div>
    )
  }

  if (!data) {
    return (
      <div className="whale-activity-widget empty">
        <h3>🐋 Whale Activity</h3>
        <p className="empty-text">No whale activity detected</p>
      </div>
    )
  }

  const getDirectionIndicator = (direction: string | null) => {
    switch (direction) {
      case 'BUY':
        return { symbol: '↑', color: '#28a745', label: 'BUYING' }
      case 'SELL':
        return { symbol: '↓', color: '#dc3545', label: 'SELLING' }
      case 'MIXED':
        return { symbol: '↔', color: '#ffc107', label: 'MIXED' }
      default:
        return { symbol: '—', color: '#6c757d', label: 'NEUTRAL' }
    }
  }

  const direction = getDirectionIndicator(data.whale_direction)
  const netFlow = data.net_whale_flow_24h || 0
  const isPositiveFlow = netFlow > 0

  return (
    <div className="whale-activity-widget">
      <div className="widget-header">
        <h3>🐋 Whale Activity</h3>
        <div className="whale-direction" style={{ color: direction.color }}>
          <span className="direction-symbol">{direction.symbol}</span>
          <span className="direction-label">{direction.label}</span>
        </div>
      </div>

      <div className="whale-metrics">
        <div className="whale-metric">
          <span className="metric-label">Active Whales</span>
          <span className="metric-value large">{data.active_whale_count}</span>
        </div>

        <div className="whale-metric">
          <span className="metric-label">Total Volume</span>
          <span className="metric-value">
            ${(data.total_whale_volume / 1000).toFixed(1)}k
          </span>
        </div>

        <div className="whale-metric">
          <span className="metric-label">24h Net Flow</span>
          <span 
            className={`metric-value ${isPositiveFlow ? 'positive' : 'negative'}`}
            style={{ color: isPositiveFlow ? '#28a745' : '#dc3545' }}
          >
            {isPositiveFlow ? '+' : ''}
            ${(netFlow / 1000).toFixed(1)}k
          </span>
        </div>

        {data.top_whale_conviction !== undefined && (
          <div className="whale-metric">
            <span className="metric-label">Top Conviction</span>
            <span className="metric-value">
              {(data.top_whale_conviction * 100).toFixed(1)}%
            </span>
          </div>
        )}
      </div>

      <div className="whale-flow-bar">
        <div className="flow-bar-bg">
          <div
            className={`flow-bar-fill ${isPositiveFlow ? 'positive' : 'negative'}`}
            style={{
              width: `${Math.min(Math.abs(netFlow) / 10000 * 100, 100)}%`,
              backgroundColor: isPositiveFlow ? '#28a745' : '#dc3545',
            }}
          />
        </div>
        <span className="flow-bar-label">
          {isPositiveFlow ? 'Buy Pressure' : 'Sell Pressure'}
        </span>
      </div>

      <div className="widget-footer">
        <span className="update-time">
          Updated: {new Date(data.timestamp).toLocaleTimeString()}
        </span>
      </div>
    </div>
  )
}
