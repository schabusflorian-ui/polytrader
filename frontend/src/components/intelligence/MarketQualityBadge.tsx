import './MarketQualityBadge.css'

interface MarketQualityBadgeProps {
  qualityScore: number // 0-1
  size?: 'small' | 'medium' | 'large'
  showLabel?: boolean
}

export default function MarketQualityBadge({ 
  qualityScore, 
  size = 'medium', 
  showLabel = true 
}: MarketQualityBadgeProps) {
  const getQualityConfig = (score: number) => {
    if (score >= 0.8) {
      return { label: 'EXCELLENT', color: '#28a745', bgColor: '#e7f9e7', icon: '🌟' }
    } else if (score >= 0.6) {
      return { label: 'GOOD', color: '#17a2b8', bgColor: '#e7f9fc', icon: '✓' }
    } else if (score >= 0.4) {
      return { label: 'FAIR', color: '#ffc107', bgColor: '#fff9e5', icon: '⚡' }
    } else {
      return { label: 'POOR', color: '#dc3545', bgColor: '#ffe5e5', icon: '⚠️' }
    }
  }

  const quality = getQualityConfig(qualityScore)
  const scorePercent = (qualityScore * 100).toFixed(0)

  return (
    <div 
      className={`market-quality-badge size-${size}`}
      style={{ 
        backgroundColor: quality.bgColor,
        borderColor: quality.color,
      }}
    >
      <span className="quality-icon">{quality.icon}</span>
      {showLabel && (
        <div className="quality-info">
          <span className="quality-label" style={{ color: quality.color }}>
            {quality.label}
          </span>
          <span className="quality-score">{scorePercent}%</span>
        </div>
      )}
      {!showLabel && (
        <span className="quality-score-only" style={{ color: quality.color }}>
          {scorePercent}%
        </span>
      )}
    </div>
  )
}
