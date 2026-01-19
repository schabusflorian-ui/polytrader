import React, { useEffect, useState } from 'react'
import { api } from '../services/api'
import DataTable from '../components/DataTable'
import StatusBadge from '../components/StatusBadge'

interface Alert {
  id: number
  severity: 'critical' | 'warning' | 'info'
  title: string
  message: string
  strategy_name?: string
  component?: string
  alert_rule?: string
  acknowledged: boolean
  resolved: boolean
  created_at: string
  acknowledged_at?: string
  resolved_at?: string
}

export default function Alerts() {
  const [alerts, setAlerts] = useState<Alert[]>([])
  const [summary, setSummary] = useState<{ total: number; by_priority: Record<string, number> }>({
    total: 0,
    by_priority: {},
  })
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)
  const [filterSeverity, setFilterSeverity] = useState<string>('')
  const [filterResolved, setFilterResolved] = useState<boolean | null>(null)

  useEffect(() => {
    loadData()
    // Poll for updates every 10 seconds
    const interval = setInterval(loadData, 10000)
    return () => clearInterval(interval)
  }, [filterSeverity, filterResolved])

  async function loadData() {
    try {
      setLoading(true)
      const [alertsData, summaryData] = await Promise.all([
        api.getAlerts({
          severity: filterSeverity || undefined,
          resolved: filterResolved !== null ? filterResolved : undefined,
          limit: 100,
        }),
        api.getAlertsSummary(),
      ])
      setAlerts(alertsData)
      setSummary(summaryData)
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to load alerts')
    } finally {
      setLoading(false)
    }
  }

  async function acknowledgeAlert(id: number) {
    try {
      await api.acknowledgeAlert(id)
      loadData()
    } catch (err) {
      alert(`Failed to acknowledge alert: ${err instanceof Error ? err.message : 'Unknown error'}`)
    }
  }

  async function resolveAlert(id: number) {
    try {
      await api.resolveAlert(id)
      loadData()
    } catch (err) {
      alert(`Failed to resolve alert: ${err instanceof Error ? err.message : 'Unknown error'}`)
    }
  }

  if (error) {
    return <div className="error">Error: {error}</div>
  }

  const columns = [
    { key: 'severity', label: 'Severity', render: (item: Alert) => <StatusBadge status={item.severity} /> },
    { key: 'title', label: 'Title' },
    { key: 'message', label: 'Message', render: (item: Alert) => <div style={{ maxWidth: '300px' }}>{item.message}</div> },
    { key: 'strategy_name', label: 'Strategy', render: (item: Alert) => item.strategy_name || '-' },
    { key: 'component', label: 'Component', render: (item: Alert) => item.component || '-' },
    {
      key: 'acknowledged',
      label: 'Acknowledged',
      render: (item: Alert) => (item.acknowledged ? 'Yes' : 'No'),
    },
    {
      key: 'resolved',
      label: 'Resolved',
      render: (item: Alert) => (item.resolved ? 'Yes' : 'No'),
    },
    {
      key: 'created_at',
      label: 'Created',
      render: (item: Alert) => new Date(item.created_at).toLocaleString(),
    },
    {
      key: 'actions',
      label: 'Actions',
      render: (item: Alert) => (
        <div style={{ display: 'flex', gap: '0.5rem' }}>
          {!item.acknowledged && (
            <button className="button" onClick={() => acknowledgeAlert(item.id)}>
              Ack
            </button>
          )}
          {!item.resolved && (
            <button className="button button-primary" onClick={() => resolveAlert(item.id)}>
              Resolve
            </button>
          )}
        </div>
      ),
    },
  ]

  return (
    <div>
      <h1>Alerts</h1>

      <div className="stats-grid">
        <div className="stat-card">
          <h3>Total Active</h3>
          <div className="value">{summary.total}</div>
        </div>
        <div className="stat-card">
          <h3>Critical</h3>
          <div className="value" style={{ color: '#dc3545' }}>
            {summary.by_priority.critical || 0}
          </div>
        </div>
        <div className="stat-card">
          <h3>Warning</h3>
          <div className="value" style={{ color: '#ffc107' }}>
            {summary.by_priority.warning || 0}
          </div>
        </div>
        <div className="stat-card">
          <h3>Info</h3>
          <div className="value" style={{ color: '#0066cc' }}>
            {summary.by_priority.info || 0}
          </div>
        </div>
      </div>

      <div className="card">
        <h2>Filters</h2>
        <div style={{ display: 'flex', gap: '1rem', marginBottom: '1rem' }}>
          <div className="form-group" style={{ flex: 1 }}>
            <label>Severity</label>
            <select value={filterSeverity} onChange={(e) => setFilterSeverity(e.target.value)}>
              <option value="">All</option>
              <option value="critical">Critical</option>
              <option value="warning">Warning</option>
              <option value="info">Info</option>
            </select>
          </div>
          <div className="form-group" style={{ flex: 1 }}>
            <label>Status</label>
            <select
              value={filterResolved === null ? '' : filterResolved ? 'resolved' : 'active'}
              onChange={(e) => {
                if (e.target.value === '') setFilterResolved(null)
                else setFilterResolved(e.target.value === 'resolved')
              }}
            >
              <option value="">All</option>
              <option value="active">Active</option>
              <option value="resolved">Resolved</option>
            </select>
          </div>
        </div>
      </div>

      <div className="card">
        <h2>Alert List</h2>
        <DataTable data={alerts} columns={columns} loading={loading} />
      </div>
    </div>
  )
}
