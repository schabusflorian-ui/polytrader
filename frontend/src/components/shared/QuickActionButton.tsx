import React from 'react'
import { Link } from 'react-router-dom'
import './QuickActionButton.css'

interface QuickActionButtonProps {
  to: string
  icon: string
  label: string
  badge?: number
  onClick?: () => void
}

export default function QuickActionButton({ to, icon, label, badge, onClick }: QuickActionButtonProps) {
  return (
    <Link to={to} className="quick-action-button" onClick={onClick}>
      <span className="quick-action-icon">{icon}</span>
      <span className="quick-action-label">{label}</span>
      {badge !== undefined && badge > 0 && (
        <span className="quick-action-badge">{badge}</span>
      )}
    </Link>
  )
}