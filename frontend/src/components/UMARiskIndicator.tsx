import { useEffect, useState } from 'react'
import './UMARiskIndicator.css'

// Use environment variable for API URL, fallback to /api for local development
const API_BASE_URL = import.meta.env.VITE_API_URL || '/api'

interface ResolutionRisk {
  market_id: string
  assessed_at: string
  dispute_probability: number
  ambiguity_score: number
  controversy_level: string
  risk_factors: string[]
  protective_actions: string[]
  has_active_dispute: boolean
}

interface UMARiskIndicatorProps {
  marketId: string
}

export default function UMARiskIndicator({ marketId }: UMARiskIndicatorProps) {
  const [risk, setRisk] = useState<ResolutionRisk | null>(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    const fetchRisk = async () => {
      try {
        const response = await fetch(`${API_BASE_URL}/uma/markets/${marketId}/resolution-risk`)
        if (!response.ok) {
          if (response.status === 404) {
            setError('Risk assessment not available')
            return
          }
          throw new Error('Failed to fetch resolution risk')
        }
        const data = await response.json()
        setRisk(data)
      } catch (err) {
        setError(err instanceof Error ? err.message : 'Unknown error')
      } finally {
        setLoading(false)
      }
    }

    fetchRisk()
  }, [marketId])

  if (loading) {
    return <div className="uma-risk-indicator loading">Loading...</div>
  }

  if (error || !risk) {
    return null // Don't show anything if no risk assessment
  }

  const getRiskLevel = () => {
    if (risk.dispute_probability > 0.7 || risk.ambiguity_score > 0.7) {
      return 'high'
    } else if (risk.dispute_probability > 0.4 || risk.ambiguity_score > 0.4) {
      return 'medium'
    }
    return 'low'
  }

  const riskLevel = getRiskLevel()

  // Only show if risk is medium or high
  if (riskLevel === 'low' && !risk.has_active_dispute) {
    return null
  }

  return (
    <div className={`uma-risk-indicator risk-${riskLevel}`}>
      <div className="risk-header">
        <span className="risk-icon">⚠️</span>
        <span className="risk-title">
          {risk.has_active_dispute ? 'DISPUTED MARKET' : 'Resolution Risk'}
        </span>
        <span className={`risk-badge risk-${riskLevel}`}>
          {riskLevel.toUpperCase()}
        </span>
      </div>
      
      <div className="risk-metrics">
        <div className="risk-metric">
          <span className="metric-label">Dispute Probability:</span>
          <span className="metric-value">{(risk.dispute_probability * 100).toFixed(0)}%</span>
        </div>
        <div className="risk-metric">
          <span className="metric-label">Criteria Ambiguity:</span>
          <span className="metric-value">{(risk.ambiguity_score * 100).toFixed(0)}%</span>
        </div>
      </div>

      {risk.risk_factors.length > 0 && (
        <div className="risk-factors">
          <div className="risk-section-title">Risk Factors:</div>
          <ul>
            {risk.risk_factors.map((factor, i) => (
              <li key={i}>{factor.replace(/_/g, ' ')}</li>
            ))}
          </ul>
        </div>
      )}

      {risk.protective_actions.length > 0 && (
        <div className="protective-actions">
          <div className="risk-section-title">Recommended Actions:</div>
          <ul>
            {risk.protective_actions.map((action, i) => (
              <li key={i}>{action.replace(/_/g, ' ')}</li>
            ))}
          </ul>
        </div>
      )}
    </div>
  )
}
