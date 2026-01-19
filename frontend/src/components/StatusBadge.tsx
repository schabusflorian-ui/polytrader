import React from 'react'

interface StatusBadgeProps {
  status: string
}

export default function StatusBadge({ status }: StatusBadgeProps) {
  const statusClass =
    status === 'healthy' || status === 'OPEN' || status === 'FILLED'
      ? 'badge-success'
      : status === 'degraded' || status === 'PENDING'
      ? 'badge-warning'
      : status === 'unhealthy' || status === 'circuit_open' || status === 'CANCELLED' || status === 'REJECTED'
      ? 'badge-error'
      : 'badge-info'

  return <span className={`badge ${statusClass}`}>{status}</span>
}
