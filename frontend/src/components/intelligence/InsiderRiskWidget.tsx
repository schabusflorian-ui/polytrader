import './InsiderRiskWidget.css'

interface InsiderRisk {
  risk_level: 'low' | 'medium' | 'high' | 'critical'
  suspicious_trader_count: number
  recent_prenews_positioning: boolean
  confidence: number
  details?: Record<string, any>
  timestamp: string
}

interface InsiderRiskWidgetProps {
  insiderData?: InsiderRisk | null
}

export default function InsiderRiskWidget({ insiderData }: InsiderRiskWidgetProps) {
  if (!insiderData) {
    return (
      <div className="insider-risk-widget empty">
        <h3>🔍 Insider Risk</h3>
        <p className="empty-text">No insider risk detected</p>
      </div>
    )
  }

  const getRiskConfig = (level: string) => {
    switch (level) {
      case 'critical':
        return { color: '#dc3545', bgColor: '#ffe5e5', icon: '🚨', label: 'CRITICAL' }
      case 'high':
        return { color: '#ff6b6b', bgColor: '#fff0f0', icon: '⚠️', label: 'HIGH' }
      case 'medium':
        return { color: '#ffc107', bgColor: '#fff9e5', icon: '⚡', label: 'MEDIUM' }
      case 'low':
        return { color: '#28a745', bgColor: '#e7f9e7', icon: '✓', label: 'LOW' }
      default:
        return { color: '#6c757d', bgColor: '#f8f9fa', icon: '—', label: 'UNKNOWN' }
    }
  }

  const risk = getRiskConfig(insiderData.risk_level)

  return (
    <div className="insider-risk-widget" style={{ borderColor: risk.color }}>
      <div className="widget-header">
        <h3>🔍 Insider Risk</h3>
        <div 
          className="risk-badge" 
          style={{ 
            backgroundColor: risk.bgColor,
            color: risk.color,
            borderColor: risk.color,
          }}
        >
          <span className="risk-icon">{risk.icon}</span>
          <span className="risk-label">{risk.label}</span>
        </div>
      </div>

      <div className="risk-metrics">
        <div className="risk-metric">
          <span className="metric-label">Suspicious Traders</span>
          <span 
            className="metric-value"
            style={{ color: insiderData.suspicious_trader_count > 0 ? risk.color : '#6c757d' }}
          >
            {insiderData.suspicious_trader_count}
          </span>
        </div>

        <div className="risk-metric">
          <span className="metric-label">Confidence</span>
          <span className="metric-value">
            {(insiderData.confidence * 100).toFixed(0)}%
          </span>
        </div>
      </div>

      {insiderData.recent_prenews_positioning && (
        <div className="alert-box prenews" style={{ backgroundColor: risk.bgColor, borderColor: risk.color }}>
          <span className="alert-icon">🔔</span>
          <span className="alert-text">Pre-news positioning detected</span>
        </div>
      )}

      {insiderData.risk_level === 'high' || insiderData.risk_level === 'critical' ? (
        <div className="warning-message" style={{ backgroundColor: risk.bgColor, color: risk.color }}>
          <strong>⚠️ Elevated Risk:</strong> Consider avoiding this market or reducing position size.
        </div>
      ) : null}

      <div className="widget-footer">
        <span className="update-time">
          Updated: {new Date(insiderData.timestamp).toLocaleTimeString()}
        </span>
      </div>
    </div>
  )
}
