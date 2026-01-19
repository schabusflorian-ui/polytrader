import React, { useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import { api } from '../services/api'
import { LineChart, Line, XAxis, YAxis, CartesianGrid, Tooltip, ResponsiveContainer } from 'recharts'
import WhaleActivityWidget from '../components/intelligence/WhaleActivityWidget'
import InsiderRiskWidget from '../components/intelligence/InsiderRiskWidget'
import '../styles/dashboard.css'

interface PriorityCard {
  type: 'urgent' | 'opportunity' | 'today' | 'risk'
  title: string
  data: any
}

export default function DashboardNew() {
  const [urgentAlerts, setUrgentAlerts] = useState<any[]>([])
  const [opportunities, setOpportunities] = useState<any[]>([])
  const [todayStats, setTodayStats] = useState<any>(null)
  const [riskStatus, setRiskStatus] = useState<any>(null)
  const [equityCurve, setEquityCurve] = useState<any[]>([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)
  const [topMarkets, setTopMarkets] = useState<any[]>([])
  const [dashboardOpportunities, setDashboardOpportunities] = useState<any[]>([])

  useEffect(() => {
    loadDashboardData()
    const interval = setInterval(loadDashboardData, 30000) // Refresh every 30s
    return () => clearInterval(interval)
  }, [])

  async function loadDashboardData() {
    try {
      console.log('[Dashboard] Starting data load...')
      setError(null)
      
      const [alertsData, signalsData, accountsData, riskData, tradesData, marketsData, oppsData] = await Promise.all([
        api.getAlertsSummary().catch(() => ({ critical: [], warning: [], total: 0 })),
        api.getSignals({ limit: 10 }).catch(() => []),
        api.getAccounts().catch(() => []),
        api.getRiskStatus().catch(() => null),
        api.getTrades({ limit: 100 }).catch(() => []),
        api.getTopQualityMarkets(5).catch(() => ({ markets: [] })),
        api.getOpportunities({ min_confidence: 0.7, limit: 10 }).catch(() => ({ opportunities: [] })),
      ])

      // Process urgent alerts (critical + warnings)
      const urgent = [
        ...(alertsData.critical_alerts || []).map((a: any) => ({ ...a, severity: 'critical' })),
        ...(alertsData.warning_alerts || []).slice(0, 3).map((a: any) => ({ ...a, severity: 'warning' })),
      ]
      setUrgentAlerts(urgent)

      // Process high-quality signals as opportunities
      const highQualitySignals = signalsData.filter((s: any) => (s.strength || 0) > 0.7)
      setOpportunities(highQualitySignals.slice(0, 5))

      // Calculate today's stats
      const totalEquity = accountsData.reduce((sum: number, acc: any) => sum + acc.equity, 0)
      const totalPnl = accountsData.reduce((sum: number, acc: any) => sum + acc.realized_pnl + acc.unrealized_pnl, 0)
      const todayTrades = tradesData.filter((t: any) => {
        const tradeDate = new Date(t.timestamp)
        const today = new Date()
        return tradeDate.toDateString() === today.toDateString()
      })
      
      setTodayStats({
        equity: totalEquity,
        pnl: totalPnl,
        tradeCount: todayTrades.length,
        accountCount: accountsData.length,
      })

      // Set risk status
      setRiskStatus(riskData)

      // Set intelligence data
      setTopMarkets(marketsData?.markets || [])
      setDashboardOpportunities(oppsData?.opportunities || [])

      // Build simple equity curve from trades
      if (tradesData.length > 0) {
        const sortedTrades = [...tradesData].sort((a, b) => 
          new Date(a.timestamp).getTime() - new Date(b.timestamp).getTime()
        )
        
        let cumulativePnl = 0
        const curve = sortedTrades.map((trade) => {
          cumulativePnl += (trade.price * trade.quantity) - (trade.fee || 0)
          return {
            time: new Date(trade.timestamp).toLocaleDateString(),
            equity: totalEquity - totalPnl + cumulativePnl,
          }
        })
        setEquityCurve(curve.slice(-30)) // Last 30 points
      }

      console.log('[Dashboard] Data loaded successfully')
      setLoading(false)
    } catch (err) {
      console.error('[Dashboard] Load error:', err)
      setError(err instanceof Error ? err.message : 'Failed to load dashboard')
      setLoading(false)
    }
  }

  if (loading) {
    return <div className="page"><div className="loading">Loading dashboard...</div></div>
  }

  if (error) {
    return (
      <div className="page">
        <div className="error-card">
          <h3>Error Loading Dashboard</h3>
          <p>{error}</p>
          <button onClick={() => loadDashboardData()}>Retry</button>
        </div>
      </div>
    )
  }

  return (
    <div className="page">
      <h1>Dashboard</h1>
      
      {/* Priority Cards Row */}
      <div className="priority-cards">
        {/* Urgent Alerts Card */}
        <div className={`priority-card urgent ${urgentAlerts.length === 0 ? 'empty' : ''}`}>
          <div className="priority-card-header">
            <h3>🚨 Urgent</h3>
            <span className="priority-count">{urgentAlerts.length}</span>
          </div>
          <div className="priority-card-content">
            {urgentAlerts.length === 0 ? (
              <p className="empty-message">No urgent alerts</p>
            ) : (
              <ul className="priority-list">
                {urgentAlerts.slice(0, 3).map((alert, idx) => (
                  <li key={idx} className={`priority-item ${alert.severity}`}>
                    <span className="priority-label">{alert.type || 'Alert'}</span>
                    <span className="priority-text">{alert.message || 'No details'}</span>
                  </li>
                ))}
              </ul>
            )}
            {urgentAlerts.length > 0 && (
              <Link to="/alerts" className="priority-action">View All Alerts →</Link>
            )}
          </div>
        </div>

        {/* Opportunities Card */}
        <div className={`priority-card opportunity ${opportunities.length === 0 ? 'empty' : ''}`}>
          <div className="priority-card-header">
            <h3>💡 Opportunities</h3>
            <span className="priority-count">{opportunities.length}</span>
          </div>
          <div className="priority-card-content">
            {opportunities.length === 0 ? (
              <p className="empty-message">No high-quality signals</p>
            ) : (
              <ul className="priority-list">
                {opportunities.map((signal, idx) => (
                  <li key={idx} className="priority-item">
                    <span className="priority-label">{signal.source || 'Signal'}</span>
                    <span className="priority-text">{signal.market_id?.substring(0, 20)}...</span>
                    <span className="priority-strength">Strength: {(signal.strength * 100).toFixed(0)}%</span>
                  </li>
                ))}
              </ul>
            )}
            {opportunities.length > 0 && (
              <Link to="/data" className="priority-action">View Markets →</Link>
            )}
          </div>
        </div>

        {/* Today's Stats Card */}
        <div className="priority-card today">
          <div className="priority-card-header">
            <h3>📊 Today</h3>
          </div>
          <div className="priority-card-content">
            {todayStats ? (
              <div className="today-stats">
                <div className="stat-row">
                  <span className="stat-label">P&L:</span>
                  <span className={`stat-value ${todayStats.pnl >= 0 ? 'positive' : 'negative'}`}>
                    ${todayStats.pnl.toFixed(2)}
                  </span>
                </div>
                <div className="stat-row">
                  <span className="stat-label">Equity:</span>
                  <span className="stat-value">${todayStats.equity.toFixed(2)}</span>
                </div>
                <div className="stat-row">
                  <span className="stat-label">Trades:</span>
                  <span className="stat-value">{todayStats.tradeCount}</span>
                </div>
                <div className="stat-row">
                  <span className="stat-label">Accounts:</span>
                  <span className="stat-value">{todayStats.accountCount}</span>
                </div>
              </div>
            ) : (
              <p className="empty-message">No data available</p>
            )}
            <Link to="/portfolio" className="priority-action">View Portfolio →</Link>
          </div>
        </div>

        {/* Risk Utilization Card */}
        <div className="priority-card risk">
          <div className="priority-card-header">
            <h3>⚠️ Risk</h3>
          </div>
          <div className="priority-card-content">
            {riskStatus ? (
              <>
                <div className="risk-gauge">
                  <div className="gauge-label">Portfolio Exposure</div>
                  <div className="gauge-bar">
                    <div 
                      className={`gauge-fill ${riskStatus.portfolio_exposure_pct > 80 ? 'danger' : riskStatus.portfolio_exposure_pct > 60 ? 'warning' : 'safe'}`}
                      style={{ width: `${riskStatus.portfolio_exposure_pct}%` }}
                    >
                      {riskStatus.portfolio_exposure_pct.toFixed(0)}%
                    </div>
                  </div>
                </div>
                <div className="stat-row">
                  <span className="stat-label">Drawdown:</span>
                  <span className="stat-value negative">{(riskStatus.current_drawdown * 100).toFixed(1)}%</span>
                </div>
                <div className="stat-row">
                  <span className="stat-label">Positions:</span>
                  <span className="stat-value">{riskStatus.position_count}</span>
                </div>
              </>
            ) : (
              <p className="empty-message">No risk data</p>
            )}
            <Link to="/risk" className="priority-action">View Risk Details →</Link>
          </div>
        </div>
      </div>

      {/* Equity Curve */}
      {equityCurve.length > 0 && (
        <div className="card">
          <h3>Equity Curve (Last 30 Trades)</h3>
          <ResponsiveContainer width="100%" height={250}>
            <LineChart data={equityCurve}>
              <CartesianGrid strokeDasharray="3 3" />
              <XAxis dataKey="time" />
              <YAxis />
              <Tooltip formatter={(value: number) => `$${value.toFixed(2)}`} />
              <Line type="monotone" dataKey="equity" stroke="#4caf50" strokeWidth={2} />
            </LineChart>
          </ResponsiveContainer>
        </div>
      )}

      {/* Intelligence Widgets - NEW */}
      {(topMarkets.length > 0 || dashboardOpportunities.length > 0) && (
        <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(300px, 1fr))', gap: '1rem', marginBottom: '1.5rem' }}>
          {topMarkets[0]?.whale_activity && (
            <WhaleActivityWidget whaleData={topMarkets[0].whale_activity} />
          )}
          {topMarkets[0]?.insider_risk && (
            <InsiderRiskWidget insiderData={topMarkets[0].insider_risk} />
          )}
        </div>
      )}

      {/* Top Opportunities - NEW */}
      {dashboardOpportunities.length > 0 && (
        <div className="card">
          <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '1rem' }}>
            <h3>🔥 Top Opportunities</h3>
            <Link to="/intelligence" style={{ fontSize: '0.875rem', color: 'var(--primary-color)' }}>
              View All →
            </Link>
          </div>
          <div style={{ display: 'flex', flexDirection: 'column', gap: '0.75rem' }}>
            {dashboardOpportunities.slice(0, 3).map((opp: any) => (
              <Link
                key={opp.opportunity_id}
                to={`/trade-decision?market_id=${opp.market_id}&outcome_id=${opp.outcome_id}`}
                style={{
                  display: 'flex',
                  justifyContent: 'space-between',
                  alignItems: 'center',
                  padding: '0.75rem',
                  background: '#f8f9fa',
                  borderRadius: '6px',
                  textDecoration: 'none',
                  color: 'inherit',
                  border: '1px solid #e0e0e0',
                  transition: 'all 0.2s',
                }}
                onMouseEnter={(e) => {
                  e.currentTarget.style.borderColor = 'var(--primary-color)'
                  e.currentTarget.style.background = '#fff'
                }}
                onMouseLeave={(e) => {
                  e.currentTarget.style.borderColor = '#e0e0e0'
                  e.currentTarget.style.background = '#f8f9fa'
                }}
              >
                <div>
                  <div style={{ fontWeight: 600, marginBottom: '0.25rem' }}>
                    {opp.type.replace('_', ' ').toUpperCase()}
                  </div>
                  <div style={{ fontSize: '0.875rem', color: '#6c757d' }}>
                    {opp.market_id.substring(0, 20)}...
                  </div>
                </div>
                <div style={{ textAlign: 'right' }}>
                  <div style={{ fontWeight: 700, color: '#28a745', marginBottom: '0.25rem' }}>
                    +{(opp.expected_edge * 100).toFixed(1)}%
                  </div>
                  <div style={{ fontSize: '0.875rem', color: '#6c757d' }}>
                    {(opp.confidence * 100).toFixed(0)}% confident
                  </div>
                </div>
              </Link>
            ))}
          </div>
        </div>
      )}

      {/* Quick Actions */}
      <div className="card">
        <h3>Quick Actions</h3>
        <div className="quick-actions">
          <Link to="/data" className="quick-action-btn">
            <span className="action-icon">🔍</span>
            <span className="action-label">Find Markets</span>
          </Link>
          <Link to="/intelligence" className="quick-action-btn">
            <span className="action-icon">🧠</span>
            <span className="action-label">Market Intel</span>
          </Link>
          <Link to="/analytics/kelly" className="quick-action-btn">
            <span className="action-icon">📐</span>
            <span className="action-label">Size Position</span>
          </Link>
          <Link to="/risk" className="quick-action-btn">
            <span className="action-icon">🛡️</span>
            <span className="action-label">Check Risk</span>
          </Link>
          <Link to="/positions" className="quick-action-btn">
            <span className="action-icon">📍</span>
            <span className="action-label">View Positions</span>
          </Link>
          <Link to="/analytics/regime" className="quick-action-btn">
            <span className="action-icon">🌡️</span>
            <span className="action-label">Market Regime</span>
          </Link>
        </div>
      </div>
    </div>
  )
}
