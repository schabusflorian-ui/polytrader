import React, { useEffect, useState } from 'react'
import { api } from '../services/api'
import StatusBadge from './StatusBadge'

interface Alert {
  id: number
  severity: 'critical' | 'warning' | 'info'
  title: string
  message: string
  strategy_name?: string
  component?: string
  acknowledged: boolean
  resolved: boolean
  created_at: string
}

interface AlertPanelProps {
  onClose?: () => void
}

export default function AlertPanel({ onClose }: AlertPanelProps) {
  const [alerts, setAlerts] = useState<Alert[]>([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    loadAlerts()
    // Poll for new alerts every 10 seconds
    const interval = setInterval(loadAlerts, 10000)
    return () => clearInterval(interval)
  }, [])

  async function loadAlerts() {
    try {
      const activeAlerts = await api.getActiveAlerts({ limit: 20 })
      setAlerts(activeAlerts)
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to load alerts')
    } finally {
      setLoading(false)
    }
  }

  async function acknowledgeAlert(id: number) {
    try {
      await api.acknowledgeAlert(id)
      loadAlerts()
    } catch (err) {
      alert(`Failed to acknowledge alert: ${err instanceof Error ? err.message : 'Unknown error'}`)
    }
  }

  async function resolveAlert(id: number) {
    try {
      await api.resolveAlert(id)
      loadAlerts()
    } catch (err) {
      alert(`Failed to resolve alert: ${err instanceof Error ? err.message : 'Unknown error'}`)
    }
  }

  if (loading) {
    return <div className="loading">Loading alerts...</div>
  }

  if (error) {
    return <div className="error">Error: {error}</div>
  }

  const criticalAlerts = alerts.filter((a) => a.severity === 'critical')
  const warningAlerts = alerts.filter((a) => a.severity === 'warning')
  const infoAlerts = alerts.filter((a) => a.severity === 'info')

  return (
    <div
      style={{
        position: 'fixed',
        top: '60px',
        right: '20px',
        width: '400px',
        maxHeight: '600px',
        background: 'white',
        border: '1px solid var(--border-color)',
        borderRadius: '8px',
        boxShadow: '0 4px 6px rgba(0,0,0,0.1)',
        zIndex: 1000,
        overflow: 'auto',
      }}
    >
      <div
        style={{
          padding: '1rem',
          borderBottom: '1px solid var(--border-color)',
          display: 'flex',
          justifyContent: 'space-between',
          alignItems: 'center',
        }}
      >
        <h3>Alerts</h3>
        {onClose && (
          <button className="button" onClick={onClose}>
            ×
          </button>
        )}
      </div>

      <div style={{ padding: '0.5rem' }}>
        {alerts.length === 0 ? (
          <div style={{ padding: '1rem', textAlign: 'center', color: '#666' }}>
            No active alerts
          </div>
        ) : (
          <>
            {criticalAlerts.length > 0 && (
              <div style={{ marginBottom: '1rem' }}>
                <h4 style={{ fontSize: '0.875rem', marginBottom: '0.5rem', color: '#dc3545' }}>
                  Critical ({criticalAlerts.length})
                </h4>
                {criticalAlerts.map((alert) => (
                  <AlertItem
                    key={alert.id}
                    alert={alert}
                    onAcknowledge={acknowledgeAlert}
                    onResolve={resolveAlert}
                  />
                ))}
              </div>
            )}

            {warningAlerts.length > 0 && (
              <div style={{ marginBottom: '1rem' }}>
                <h4 style={{ fontSize: '0.875rem', marginBottom: '0.5rem', color: '#ffc107' }}>
                  Warning ({warningAlerts.length})
                </h4>
                {warningAlerts.map((alert) => (
                  <AlertItem
                    key={alert.id}
                    alert={alert}
                    onAcknowledge={acknowledgeAlert}
                    onResolve={resolveAlert}
                  />
                ))}
              </div>
            )}

            {infoAlerts.length > 0 && (
              <div>
                <h4 style={{ fontSize: '0.875rem', marginBottom: '0.5rem', color: '#0066cc' }}>
                  Info ({infoAlerts.length})
                </h4>
                {infoAlerts.map((alert) => (
                  <AlertItem
                    key={alert.id}
                    alert={alert}
                    onAcknowledge={acknowledgeAlert}
                    onResolve={resolveAlert}
                  />
                ))}
              </div>
            )}
          </>
        )}
      </div>
    </div>
  )
}

function AlertItem({
  alert,
  onAcknowledge,
  onResolve,
}: {
  alert: Alert
  onAcknowledge: (id: number) => void
  onResolve: (id: number) => void
}) {
  return (
    <div
      style={{
        padding: '0.75rem',
        marginBottom: '0.5rem',
        border: '1px solid var(--border-color)',
        borderRadius: '4px',
        background: alert.severity === 'critical' ? '#fee' : alert.severity === 'warning' ? '#fff8e1' : '#e3f2fd',
      }}
    >
      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'start', marginBottom: '0.5rem' }}>
        <div style={{ flex: 1 }}>
          <div style={{ fontWeight: 600, marginBottom: '0.25rem' }}>{alert.title}</div>
          <div style={{ fontSize: '0.875rem', color: '#666' }}>{alert.message}</div>
          {alert.strategy_name && (
            <div style={{ fontSize: '0.75rem', color: '#999', marginTop: '0.25rem' }}>
              Strategy: {alert.strategy_name}
            </div>
          )}
        </div>
        <StatusBadge status={alert.severity} />
      </div>
      <div style={{ display: 'flex', gap: '0.5rem', marginTop: '0.5rem' }}>
        {!alert.acknowledged && (
          <button
            className="button"
            style={{ fontSize: '0.75rem', padding: '0.25rem 0.5rem' }}
            onClick={() => onAcknowledge(alert.id)}
          >
            Acknowledge
          </button>
        )}
        {!alert.resolved && (
          <button
            className="button button-primary"
            style={{ fontSize: '0.75rem', padding: '0.25rem 0.5rem' }}
            onClick={() => onResolve(alert.id)}
          >
            Resolve
          </button>
        )}
      </div>
      <div style={{ fontSize: '0.75rem', color: '#999', marginTop: '0.5rem' }}>
        {new Date(alert.created_at).toLocaleString()}
      </div>
    </div>
  )
}
