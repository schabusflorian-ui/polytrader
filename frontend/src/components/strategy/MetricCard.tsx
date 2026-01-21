import React from 'react'
import './MetricCard.css'

interface MetricCardProps {
  label: string
  value: string | number
  trend?: 'up' | 'down' | 'neutral'
  trendValue?: string
  icon?: string
  color?: string
  subtitle?: string
}

export default function MetricCard({
  label,
  value,
  trend,
  trendValue,
  icon,
  color = '#3b82f6',
  subtitle,
}: MetricCardProps) {
  const getTrendIcon = () => {
    if (trend === 'up') return '↑'
    if (trend === 'down') return '↓'
    return '→'
  }

  const getTrendColor = () => {
    if (trend === 'up') return '#22c55e'
    if (trend === 'down') return '#ef4444'
    return '#6b7280'
  }

  return (
    <div className="metric-card">
      <div className="metric-card__header">
        {icon && <span className="metric-card__icon">{icon}</span>}
        <span className="metric-card__label">{label}</span>
      </div>
      <div className="metric-card__value" style={{ color }}>
        {value}
      </div>
      {subtitle && <div className="metric-card__subtitle">{subtitle}</div>}
      {trend && trendValue && (
        <div className="metric-card__trend" style={{ color: getTrendColor() }}>
          <span className="metric-card__trend-icon">{getTrendIcon()}</span>
          <span className="metric-card__trend-value">{trendValue}</span>
        </div>
      )}
    </div>
  )
}
