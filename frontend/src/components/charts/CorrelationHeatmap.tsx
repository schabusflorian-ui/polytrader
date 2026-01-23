import React from 'react'
import './CorrelationHeatmap.css'

interface CorrelationHeatmapProps {
  data: Record<string, Record<string, number>>
  labels?: string[]
}

export default function CorrelationHeatmap({ data, labels }: CorrelationHeatmapProps) {
  const items = labels || Object.keys(data)
  
  const getColor = (value: number) => {
    const absValue = Math.abs(value)
    if (absValue > 0.7) return 'high'
    if (absValue > 0.4) return 'medium'
    return 'low'
  }

  return (
    <div className="correlation-heatmap">
      <div className="heatmap-grid">
        <div className="heatmap-header"></div>
        {items.map(item => (
          <div key={item} className="heatmap-header">{item.substring(0, 10)}...</div>
        ))}
        {items.map((rowItem, rowIdx) => (
          <React.Fragment key={rowItem}>
            <div className="heatmap-label">{rowItem.substring(0, 10)}...</div>
            {items.map((colItem, colIdx) => {
              const value = data[rowItem]?.[colItem] || (rowItem === colItem ? 1 : 0)
              return (
                <div
                  key={`${rowItem}-${colItem}`}
                  className={`heatmap-cell ${getColor(value)}`}
                  title={`${rowItem} / ${colItem}: ${value.toFixed(2)}`}
                >
                  {value.toFixed(2)}
                </div>
              )
            })}
          </React.Fragment>
        ))}
      </div>
    </div>
  )
}