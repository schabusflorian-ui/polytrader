import React, { useState } from 'react'
import { useApp } from '../../contexts/AppContext'
import './PreferencesPanel.css'

export default function PreferencesPanel({ onClose }: { onClose: () => void }) {
  const { state, setTheme } = useApp()
  const [preferences, setPreferences] = useState({
    theme: state.theme,
    defaultTimeframe: '1h',
    currency: 'USD',
    notifications: true,
  })

  const handleSave = () => {
    setTheme(preferences.theme)
    localStorage.setItem('preferences', JSON.stringify(preferences))
    onClose()
  }

  return (
    <div className="preferences-overlay" onClick={onClose}>
      <div className="preferences-panel" onClick={e => e.stopPropagation()}>
        <div className="preferences-header">
          <h2>Preferences</h2>
          <button className="close-btn" onClick={onClose}>×</button>
        </div>

        <div className="preferences-content">
          <div className="preference-group">
            <label>Theme</label>
            <select
              value={preferences.theme}
              onChange={e => setPreferences(prev => ({ ...prev, theme: e.target.value as any }))}
            >
              <option value="light">Light</option>
              <option value="dark">Dark</option>
              <option value="auto">Auto (System)</option>
            </select>
          </div>

          <div className="preference-group">
            <label>Default Timeframe</label>
            <select
              value={preferences.defaultTimeframe}
              onChange={e => setPreferences(prev => ({ ...prev, defaultTimeframe: e.target.value }))}
            >
              <option value="1m">1 Minute</option>
              <option value="5m">5 Minutes</option>
              <option value="1h">1 Hour</option>
              <option value="1d">1 Day</option>
            </select>
          </div>

          <div className="preference-group">
            <label>Currency</label>
            <select
              value={preferences.currency}
              onChange={e => setPreferences(prev => ({ ...prev, currency: e.target.value }))}
            >
              <option value="USD">USD ($)</option>
              <option value="EUR">EUR (€)</option>
            </select>
          </div>

          <div className="preference-group">
            <label>
              <input
                type="checkbox"
                checked={preferences.notifications}
                onChange={e => setPreferences(prev => ({ ...prev, notifications: e.target.checked }))}
              />
              Enable Notifications
            </label>
          </div>
        </div>

        <div className="preferences-actions">
          <button className="btn-primary" onClick={handleSave}>
            Save Preferences
          </button>
          <button className="btn-secondary" onClick={onClose}>
            Cancel
          </button>
        </div>
      </div>
    </div>
  )
}