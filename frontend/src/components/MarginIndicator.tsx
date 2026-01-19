import React from 'react'

interface MarginIndicatorProps {
  marginUsed: number
  marginAvailable: number
}

export default function MarginIndicator({ marginUsed, marginAvailable }: MarginIndicatorProps) {
  const totalMargin = marginUsed + marginAvailable
  const utilizationPercent = totalMargin > 0 ? (marginUsed / totalMargin) * 100 : 0

  const getColor = () => {
    if (utilizationPercent < 50) return '#22c55e'
    if (utilizationPercent < 80) return '#f59e0b'
    return '#ef4444'
  }

  return (
    <div>
      <div style={{ display: 'flex', justifyContent: 'space-between', marginBottom: '0.5rem' }}>
        <span style={{ fontSize: '0.875rem', color: '#666' }}>Margin Utilization</span>
        <span style={{ fontSize: '0.875rem', fontWeight: 600, color: getColor() }}>
          {utilizationPercent.toFixed(1)}%
        </span>
      </div>
      <div
        style={{
          width: '100%',
          height: '8px',
          background: '#e5e7eb',
          borderRadius: '4px',
          overflow: 'hidden',
        }}
      >
        <div
          style={{
            width: `${utilizationPercent}%`,
            height: '100%',
            background: getColor(),
            transition: 'width 0.3s ease',
          }}
        />
      </div>
      <div style={{ display: 'flex', justifyContent: 'space-between', marginTop: '0.5rem', fontSize: '0.75rem', color: '#666' }}>
        <span>Used: ${marginUsed.toFixed(2)}</span>
        <span>Available: ${marginAvailable.toFixed(2)}</span>
      </div>
    </div>
  )
}
