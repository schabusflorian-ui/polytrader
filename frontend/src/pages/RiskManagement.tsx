import React, { useEffect, useState } from 'react'
import { api } from '../services/api'
import { LineChart, Line, BarChart, Bar, PieChart, Pie, Cell, XAxis, YAxis, CartesianGrid, Tooltip, Legend, ResponsiveContainer } from 'recharts'
import { CorrelationMonitor } from '../components/CorrelationMonitor'

interface RiskStatus {
  timestamp: string
  portfolio_exposure: string
  portfolio_exposure_pct: number
  current_drawdown: number
  drawdown_status: string
  account_equity: string
  position_count: number
  category_exposures: Record<string, string>
  risk_limit_utilization: Record<string, number>
  alerts: any[]
}

interface RiskLimits {
  policy_id: string
  version: string
  max_portfolio_exposure: string
  max_drawdown_threshold: number
  max_leverage: number
  max_position_size: string
  max_position_per_market: string
  risk_per_trade: number
  max_category_exposure: string
  category_limits: Record<string, string>
  min_liquidity_requirement: string
  max_liquidity_utilization: number
  min_account_equity: string
}

interface RiskViolation {
  type: string
  severity: string
  description: string
  position_id?: string
  market_id?: string
  limit_exceeded?: string
  actual_value?: string
  limit_value?: string
  recommendation?: string
}

const COLORS = ['#8884d8', '#82ca9d', '#ffc658', '#ff7300', '#00ff00']

export default function RiskManagement() {
  const [riskStatus, setRiskStatus] = useState<RiskStatus | null>(null)
  const [riskLimits, setRiskLimits] = useState<RiskLimits | null>(null)
  const [violations, setViolations] = useState<{ total_violations: number; critical_violations: number; warning_violations: number; violations: RiskViolation[] } | null>(null)
  const [compliance, setCompliance] = useState<{ compliant: boolean; compliance_score: number; violations: number; timestamp: string } | null>(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    loadData()
    const interval = setInterval(loadData, 10000) // Refresh every 10 seconds
    return () => clearInterval(interval)
  }, [])

  async function loadData() {
    try {
      setLoading(true)
      setError(null)
      const [status, limits, violationsData, complianceData] = await Promise.all([
        api.getRiskStatus().catch(() => null),
        api.getRiskLimits().catch(() => null),
        api.getRiskViolations(20).catch(() => null),
        api.getRiskCompliance().catch(() => null),
      ])
      if (status) setRiskStatus(status)
      if (limits) setRiskLimits(limits)
      if (violationsData) setViolations(violationsData)
      if (complianceData) setCompliance(complianceData)
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to load risk data')
    } finally {
      setLoading(false)
    }
  }

  const formatCurrency = (value: string | number) => {
    const num = typeof value === 'string' ? parseFloat(value) : value
    return new Intl.NumberFormat('en-US', {
      style: 'currency',
      currency: 'USD',
      minimumFractionDigits: 2,
      maximumFractionDigits: 2,
    }).format(num)
  }

  const formatPercent = (value: number) => {
    return `${(value * 100).toFixed(2)}%`
  }

  if (loading && !riskStatus) {
    return <div className="loading">Loading risk management data...</div>
  }

  if (error && !riskStatus && !riskLimits) {
    return <div className="error">Error: {error}</div>
  }

  const categoryExposureData = riskStatus
    ? Object.entries(riskStatus.category_exposures).map(([category, exposure]) => ({
        category,
        exposure: parseFloat(exposure),
      }))
    : []

  const limitUtilizationData = riskStatus
    ? Object.entries(riskStatus.risk_limit_utilization).map(([limit, utilization]) => ({
        limit,
        utilization: utilization * 100,
      }))
    : []

  const drawdownStatusColor =
    riskStatus?.drawdown_status === 'normal'
      ? '#22c55e'
      : riskStatus?.drawdown_status === 'warning'
      ? '#ffc107'
      : '#ef4444'

  return (
    <div>
      <h1>Risk Management</h1>

      {error && <div className="error">Error: {error}</div>}

      {/* Risk Overview Cards */}
      <div className="stats-grid" style={{ marginBottom: '2rem' }}>
        {riskStatus && (
          <>
            <div className="stat-card">
              <h3>Portfolio Exposure</h3>
              <div className="value">{formatCurrency(riskStatus.portfolio_exposure)}</div>
              <div style={{ fontSize: '0.875rem', color: '#666', marginTop: '0.5rem' }}>
                {formatPercent(riskStatus.portfolio_exposure_pct)} of equity
              </div>
            </div>
            <div className="stat-card">
              <h3>Current Drawdown</h3>
              <div className="value" style={{ color: drawdownStatusColor }}>
                {formatPercent(riskStatus.current_drawdown)}
              </div>
              <div style={{ fontSize: '0.875rem', color: '#666', marginTop: '0.5rem' }}>
                Status: <strong>{riskStatus.drawdown_status}</strong>
              </div>
            </div>
            <div className="stat-card">
              <h3>Account Equity</h3>
              <div className="value">{formatCurrency(riskStatus.account_equity)}</div>
            </div>
            <div className="stat-card">
              <h3>Active Positions</h3>
              <div className="value">{riskStatus.position_count}</div>
            </div>
            {compliance && (
              <div className="stat-card">
                <h3>Compliance Score</h3>
                <div className="value" style={{ color: compliance.compliant ? '#22c55e' : '#ef4444' }}>
                  {(compliance.compliance_score * 100).toFixed(1)}%
                </div>
                <div style={{ fontSize: '0.875rem', color: '#666', marginTop: '0.5rem' }}>
                  {compliance.compliant ? 'Compliant' : 'Non-Compliant'}
                </div>
              </div>
            )}
            {violations && (
              <div className="stat-card">
                <h3>Risk Violations</h3>
                <div className="value" style={{ color: violations.critical_violations > 0 ? '#ef4444' : '#22c55e' }}>
                  {violations.total_violations}
                </div>
                <div style={{ fontSize: '0.875rem', color: '#666', marginTop: '0.5rem' }}>
                  {violations.critical_violations} critical, {violations.warning_violations} warnings
                </div>
              </div>
            )}
          </>
        )}
      </div>

      {/* Charts Section */}
      <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(400px, 1fr))', gap: '1rem', marginBottom: '2rem' }}>
        {categoryExposureData.length > 0 && (
          <div className="card">
            <h2>Category Exposure</h2>
            <ResponsiveContainer width="100%" height={300}>
              <PieChart>
                <Pie
                  data={categoryExposureData}
                  cx="50%"
                  cy="50%"
                  labelLine={false}
                  label={({ category, exposure }) => `${category}: ${formatCurrency(exposure)}`}
                  outerRadius={80}
                  fill="#8884d8"
                  dataKey="exposure"
                >
                  {categoryExposureData.map((entry, index) => (
                    <Cell key={`cell-${index}`} fill={COLORS[index % COLORS.length]} />
                  ))}
                </Pie>
                <Tooltip formatter={(value: number) => formatCurrency(value)} />
                <Legend />
              </PieChart>
            </ResponsiveContainer>
          </div>
        )}

        {limitUtilizationData.length > 0 && (
          <div className="card">
            <h2>Risk Limit Utilization</h2>
            <ResponsiveContainer width="100%" height={300}>
              <BarChart data={limitUtilizationData}>
                <CartesianGrid strokeDasharray="3 3" />
                <XAxis dataKey="limit" />
                <YAxis label={{ value: 'Utilization %', angle: -90, position: 'insideLeft' }} />
                <Tooltip formatter={(value: number) => `${value.toFixed(1)}%`} />
                <Bar dataKey="utilization" fill="#8884d8">
                  {limitUtilizationData.map((entry, index) => (
                    <Cell
                      key={`cell-${index}`}
                      fill={entry.utilization > 80 ? '#ef4444' : entry.utilization > 60 ? '#ffc107' : '#22c55e'}
                    />
                  ))}
                </Bar>
              </BarChart>
            </ResponsiveContainer>
          </div>
        )}
      </div>

      {/* Risk Limits */}
      {riskLimits && (
        <div className="card" style={{ marginBottom: '2rem' }}>
          <h2>Risk Limits</h2>
          <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(250px, 1fr))', gap: '1rem' }}>
            <div>
              <strong>Max Portfolio Exposure:</strong> {formatCurrency(riskLimits.max_portfolio_exposure)}
            </div>
            <div>
              <strong>Max Drawdown Threshold:</strong> {formatPercent(riskLimits.max_drawdown_threshold)}
            </div>
            <div>
              <strong>Max Leverage:</strong> {riskLimits.max_leverage}x
            </div>
            <div>
              <strong>Max Position Size:</strong> {formatCurrency(riskLimits.max_position_size)}
            </div>
            <div>
              <strong>Max Position Per Market:</strong> {formatCurrency(riskLimits.max_position_per_market)}
            </div>
            <div>
              <strong>Risk Per Trade:</strong> {formatPercent(riskLimits.risk_per_trade)}
            </div>
            <div>
              <strong>Max Category Exposure:</strong> {formatCurrency(riskLimits.max_category_exposure)}
            </div>
            <div>
              <strong>Min Account Equity:</strong> {formatCurrency(riskLimits.min_account_equity)}
            </div>
          </div>
          {Object.keys(riskLimits.category_limits).length > 0 && (
            <div style={{ marginTop: '1rem' }}>
              <h3>Category Limits</h3>
              <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(200px, 1fr))', gap: '0.5rem' }}>
                {Object.entries(riskLimits.category_limits).map(([category, limit]) => (
                  <div key={category}>
                    <strong>{category}:</strong> {formatCurrency(limit)}
                  </div>
                ))}
              </div>
            </div>
          )}
        </div>
      )}

      {/* Correlation Monitor (Agent 11) */}
      <CorrelationMonitor />

      {/* Risk Violations */}
      {violations && violations.violations.length > 0 && (
        <div className="card">
          <h2>Recent Risk Violations</h2>
          <table className="table">
            <thead>
              <tr>
                <th>Type</th>
                <th>Severity</th>
                <th>Description</th>
                <th>Market ID</th>
                <th>Actual</th>
                <th>Limit</th>
                <th>Recommendation</th>
              </tr>
            </thead>
            <tbody>
              {violations.violations.map((violation, index) => (
                <tr key={index}>
                  <td>{violation.type}</td>
                  <td>
                    <span
                      className={`badge ${
                        violation.severity === 'critical' ? 'badge-error' : 'badge-warning'
                      }`}
                    >
                      {violation.severity}
                    </span>
                  </td>
                  <td>{violation.description}</td>
                  <td>{violation.market_id || '-'}</td>
                  <td>{violation.actual_value || '-'}</td>
                  <td>{violation.limit_value || '-'}</td>
                  <td>{violation.recommendation || '-'}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  )
}
