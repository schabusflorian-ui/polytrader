import React from 'react'
import './MetricCard.css'

interface MetricCardProps {
  title: string
  value: string | number
  subtitle?: string
  trend?: 'up' | 'down' | 'neutral'
  trendValue?: string
  icon?: string
  color?: 'primary' | 'success' | 'warning' | 'danger' | 'info'
  onClick?: () => void
}

export default function MetricCard({
  title,
  value,
  subtitle,
  trend,
  trendValue,
  icon,
  color = 'primary',
  onClick,
}: MetricCardProps) {
  return (
    <div className={`metric-card metric-card-${color} ${onClick ? 'clickable' : ''}`} onClick={onClick}>
      <div className="metric-card-header">
        {icon && <span className="metric-icon">{icon}</span>}
        <h3 className="metric-title">{title}</h3>
      </div>
      <div className="metric-card-body">
        <div className="metric-value">{value}</div>
        {subtitle && <div className="metric-subtitle">{subtitle}</div>}
        {trend && trendValue && (
          <div className={`metric-trend metric-trend-${trend}`}>
            {trend === 'up' && '↑'}
            {trend === 'down' && '↓'}
            {trend === 'neutral' && '→'}
            {trendValue}
          </div>
        )}
      </div>
    </div>
  )
}