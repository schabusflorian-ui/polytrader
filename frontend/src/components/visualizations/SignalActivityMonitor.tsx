import React, { useEffect, useState } from 'react'
import { useApp } from '../../contexts/AppContext'
import { BarChart, Bar, LineChart, Line, XAxis, YAxis, CartesianGrid, Tooltip, ResponsiveContainer } from 'recharts'
import './SignalActivityMonitor.css'

interface SignalActivity {
  timestamp: Date
  count: number
  avgStrength: number
  conversions: number
}

export default function SignalActivityMonitor() {
  const { state: appState } = useApp()
  const [activityHistory, setActivityHistory] = useState<SignalActivity[]>([])
  const [conversionFunnel, setConversionFunnel] = useState({
    signals: 0,
    reviewed: 0,
    executed: 0,
    filled: 0,
  })

  useEffect(() => {
    // Process signals from context
    if (appState.signals.length > 0) {
      const recentSignals = appState.signals.slice(-20)
      const now = new Date()
      
      // Group by minute
      const minuteGroups: Record<string, any[]> = {}
      recentSignals.forEach((signal: any) => {
        const time = new Date(signal.timestamp || now)
        const minute = `${time.getHours()}:${time.getMinutes()}`
        if (!minuteGroups[minute]) {
          minuteGroups[minute] = []
        }
        minuteGroups[minute].push(signal)
      })

      const activity = Object.entries(minuteGroups).map(([minute, signals]) => ({
        timestamp: minute,
        count: signals.length,
        avgStrength: signals.reduce((sum: number, s: any) => sum + (s.strength || 0), 0) / signals.length,
        conversions: signals.filter((s: any) => s.status === 'executed' || s.status === 'filled').length,
      }))

      setActivityHistory(activity.slice(-30))

      // Calculate conversion funnel
      const total = appState.signals.length
      const reviewed = appState.signals.filter((s: any) => s.status && s.status !== 'pending').length
      const executed = appState.signals.filter((s: any) => s.status === 'executed' || s.status === 'filled').length
      const filled = appState.signals.filter((s: any) => s.status === 'filled').length

      setConversionFunnel({
        signals: total,
        reviewed,
        executed,
        filled,
      })
    }
  }, [appState.signals])

  return (
    <div className="signal-activity-monitor">
      <div className="monitor-header">
        <h2>Signal Activity Monitor</h2>
        <div className="monitor-status">
          <span className={`status-indicator ${appState.isConnected ? 'connected' : 'disconnected'}`}></span>
          {appState.isConnected ? 'Live' : 'Disconnected'}
        </div>
      </div>

      {/* Conversion Funnel */}
      <div className="conversion-funnel">
        <h3>Signal Conversion Funnel</h3>
        <div className="funnel-steps">
          <div className="funnel-step">
            <div className="step-label">Signals Generated</div>
            <div className="step-value">{conversionFunnel.signals}</div>
            <div className="step-bar" style={{ width: '100%' }}></div>
          </div>
          <div className="funnel-step">
            <div className="step-label">Reviewed</div>
            <div className="step-value">{conversionFunnel.reviewed}</div>
            <div className="step-bar" style={{ width: `${(conversionFunnel.reviewed / conversionFunnel.signals) * 100}%` }}></div>
          </div>
          <div className="funnel-step">
            <div className="step-label">Executed</div>
            <div className="step-value">{conversionFunnel.executed}</div>
            <div className="step-bar" style={{ width: `${(conversionFunnel.executed / conversionFunnel.signals) * 100}%` }}></div>
          </div>
          <div className="funnel-step">
            <div className="step-label">Filled</div>
            <div className="step-value">{conversionFunnel.filled}</div>
            <div className="step-bar" style={{ width: `${(conversionFunnel.filled / conversionFunnel.signals) * 100}%` }}></div>
          </div>
        </div>
      </div>

      {/* Activity Over Time */}
      {activityHistory.length > 0 && (
        <div className="activity-charts">
          <div className="activity-chart">
            <h3>Signal Count Over Time</h3>
            <ResponsiveContainer width="100%" height={200}>
              <BarChart data={activityHistory}>
                <CartesianGrid strokeDasharray="3 3" />
                <XAxis dataKey="timestamp" />
                <YAxis />
                <Tooltip />
                <Bar dataKey="count" fill="#4caf50" />
              </BarChart>
            </ResponsiveContainer>
          </div>

          <div className="activity-chart">
            <h3>Average Signal Strength</h3>
            <ResponsiveContainer width="100%" height={200}>
              <LineChart data={activityHistory}>
                <CartesianGrid strokeDasharray="3 3" />
                <XAxis dataKey="timestamp" />
                <YAxis domain={[0, 1]} />
                <Tooltip formatter={(value: number) => `${(value * 100).toFixed(0)}%`} />
                <Line type="monotone" dataKey="avgStrength" stroke="#2196F3" strokeWidth={2} />
              </LineChart>
            </ResponsiveContainer>
          </div>
        </div>
      )}

      {/* Quality Metrics */}
      <div className="quality-metrics">
        <h3>Signal Quality Metrics</h3>
        <div className="metrics-grid">
          <div className="quality-metric">
            <div className="metric-label">Avg Strength</div>
            <div className="metric-value">
              {activityHistory.length > 0
                ? `${(activityHistory.reduce((sum, a) => sum + a.avgStrength, 0) / activityHistory.length * 100).toFixed(1)}%`
                : 'N/A'}
            </div>
          </div>
          <div className="quality-metric">
            <div className="metric-label">Conversion Rate</div>
            <div className="metric-value">
              {conversionFunnel.signals > 0
                ? `${((conversionFunnel.filled / conversionFunnel.signals) * 100).toFixed(1)}%`
                : '0%'}
            </div>
          </div>
          <div className="quality-metric">
            <div className="metric-label">Review Rate</div>
            <div className="metric-value">
              {conversionFunnel.signals > 0
                ? `${((conversionFunnel.reviewed / conversionFunnel.signals) * 100).toFixed(1)}%`
                : '0%'}
            </div>
          </div>
        </div>
      </div>
    </div>
  )
}