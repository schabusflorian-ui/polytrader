import React from 'react'
import './ActivityFeed.css'

interface ActivityItem {
  id: string
  type: 'signal' | 'trade' | 'alert' | 'strategy' | 'risk'
  message: string
  timestamp: Date
  severity?: 'info' | 'warning' | 'error' | 'success'
}

interface ActivityFeedProps {
  items: ActivityItem[]
  maxItems?: number
}

export default function ActivityFeed({ items, maxItems = 10 }: ActivityFeedProps) {
  const displayItems = items.slice(0, maxItems)

  const getIcon = (type: ActivityItem['type']) => {
    switch (type) {
      case 'signal': return '📡'
      case 'trade': return '💰'
      case 'alert': return '🚨'
      case 'strategy': return '⚙️'
      case 'risk': return '⚠️'
      default: return '📌'
    }
  }

  const formatTime = (date: Date) => {
    const now = new Date()
    const diff = now.getTime() - date.getTime()
    const seconds = Math.floor(diff / 1000)
    const minutes = Math.floor(seconds / 60)
    const hours = Math.floor(minutes / 60)

    if (seconds < 60) return `${seconds}s ago`
    if (minutes < 60) return `${minutes}m ago`
    if (hours < 24) return `${hours}h ago`
    return date.toLocaleDateString()
  }

  return (
    <div className="activity-feed">
      <h3 className="activity-feed-title">Recent Activity</h3>
      {displayItems.length === 0 ? (
        <div className="activity-feed-empty">No recent activity</div>
      ) : (
        <div className="activity-feed-list">
          {displayItems.map(item => (
            <div key={item.id} className={`activity-item activity-item-${item.severity || 'info'}`}>
              <span className="activity-icon">{getIcon(item.type)}</span>
              <div className="activity-content">
                <div className="activity-message">{item.message}</div>
                <div className="activity-time">{formatTime(item.timestamp)}</div>
              </div>
            </div>
          ))}
        </div>
      )}
    </div>
  )
}