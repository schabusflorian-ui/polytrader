import React from 'react'
import { getHealthStatusColor, getHealthStatusIcon } from '../../utils/strategyMetrics'
import './StrategyStatusBadge.css'

interface StrategyStatusBadgeProps {
  status: string
  showLabel?: boolean
  size?: 'small' | 'medium' | 'large'
}

export default function StrategyStatusBadge({
  status,
  showLabel = true,
  size = 'medium',
}: StrategyStatusBadgeProps) {
  const color = getHealthStatusColor(status)
  const icon = getHealthStatusIcon(status)
  const label = status.replace('_', ' ').toUpperCase()

  return (
    <span className={`strategy-status-badge strategy-status-badge--${size}`}>
      <span className="strategy-status-badge__icon" style={{ color }}>
        {icon}
      </span>
      {showLabel && <span className="strategy-status-badge__label">{label}</span>}
    </span>
  )
}
