import React from 'react'
import { Strategy, HealthMetrics } from '../types/strategy'

interface StrategyCardProps {
  strategy: Strategy
  health?: HealthMetrics
  onClick?: () => void
}

function StatusBadge({ status }: { status: string }) {
  const statusClass =
    status === 'healthy'
      ? 'badge-success'
      : status === 'degraded'
      ? 'badge-warning'
      : status === 'unhealthy' || status === 'circuit_open'
      ? 'badge-error'
      : 'badge-info'

  return <span className={`badge ${statusClass}`}>{status}</span>
}

export default function StrategyCard({
  strategy,
  health,
  onClick,
}: StrategyCardProps) {
  return (
    <div className="card" onClick={onClick} style={{ cursor: onClick ? 'pointer' : 'default' }}>
      <h3>{strategy.name}</h3>
      <p style={{ fontSize: '0.875rem', color: '#666', marginTop: '0.5rem' }}>
        Version: {strategy.version}
      </p>
      {strategy.description && (
        <p style={{ marginTop: '0.5rem', fontSize: '0.875rem' }}>
          {strategy.description}
        </p>
      )}
      {strategy.tags.length > 0 && (
        <div style={{ marginTop: '0.5rem' }}>
          {strategy.tags.map((tag) => (
            <span key={tag} className="badge badge-info" style={{ marginRight: '0.5rem' }}>
              {tag}
            </span>
          ))}
        </div>
      )}
      {health && (
        <div style={{ marginTop: '1rem' }}>
          <StatusBadge status={health.status} />
          <div style={{ marginTop: '0.5rem', fontSize: '0.875rem' }}>
            <div>Executions: {health.total_executions}</div>
            <div>Errors: {health.error_count}</div>
            <div>Avg Latency: {health.average_latency_ms.toFixed(2)}ms</div>
          </div>
        </div>
      )}
    </div>
  )
}
