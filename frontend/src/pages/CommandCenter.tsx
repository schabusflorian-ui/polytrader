import React, { useEffect, useState } from 'react'
import { Link, useNavigate } from 'react-router-dom'
import { api } from '../services/api'
import { useApp } from '../contexts/AppContext'
import { LineChart, Line, XAxis, YAxis, CartesianGrid, Tooltip, ResponsiveContainer, Area, AreaChart } from 'recharts'
import MetricCard from '../components/shared/MetricCard'
import QuickActionButton from '../components/shared/QuickActionButton'
import ActivityFeed from '../components/shared/ActivityFeed'
import WhaleActivityWidget from '../components/intelligence/WhaleActivityWidget'
import InsiderRiskWidget from '../components/intelligence/InsiderRiskWidget'
import './CommandCenter.css'

interface ActivityItem {
  id: string
  type: 'signal' | 'trade' | 'alert' | 'strategy' | 'risk'
  message: string
  timestamp: Date
  severity?: 'info' | 'warning' | 'error' | 'success'
}

export default function CommandCenter() {
  const navigate = useNavigate()
  const { state: appState } = useApp()
  const [urgentAlerts, setUrgentAlerts] = useState<any[]>([])
  const [opportunities, setOpportunities] = useState<any[]>([])
  const [todayStats, setTodayStats] = useState<any>(null)
  const [riskStatus, setRiskStatus] = useState<any>(null)
  const [equityCurve, setEquityCurve] = useState<any[]>([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)
  const [topMarkets, setTopMarkets] = useState<any[]>([])
  const [dashboardOpportunities, setDashboardOpportunities] = useState<any[]>([])
  const [activeStrategies, setActiveStrategies] = useState<any[]>([])
  const [systemHealth, setSystemHealth] = useState<any>(null)
  const [activityFeed, setActivityFeed] = useState<ActivityItem[]>([])

  useEffect(() => {
    loadDashboardData()
    const interval = setInterval(loadDashboardData, 30000) // Refresh every 30s
    return () => clearInterval(interval)
  }, [])

  // Build activity feed from real-time data
  useEffect(() => {
    const activities: ActivityItem[] = []
    
    // Add signals from WebSocket
    appState.signals.slice(-5).forEach((signal: any) => {
      activities.push({
        id: `signal-${signal.id || Date.now()}`,
        type: 'signal',
        message: `New signal: ${signal.market_id?.substring(0, 20)}... (${((signal.strength || 0) * 100).toFixed(0)}% strength)`,
        timestamp: new Date(signal.timestamp || Date.now()),
        severity: (signal.strength || 0) > 0.7 ? 'success' : 'info',
      })
    })

    // Add alerts
    urgentAlerts.slice(0, 3).forEach((alert: any) => {
      activities.push({
        id: `alert-${alert.id || Date.now()}`,
        type: 'alert',
        message: alert.message || 'Alert triggered',
        timestamp: new Date(alert.timestamp || Date.now()),
        severity: alert.severity === 'critical' ? 'error' : 'warning',
      })
    })

    // Sort by timestamp and set
    activities.sort((a, b) => b.timestamp.getTime() - a.timestamp.getTime())
    setActivityFeed(activities.slice(0, 10))
  }, [appState.signals, urgentAlerts])

  async function loadDashboardData() {
    try {
      console.log('[CommandCenter] Starting data load...')
      setError(null)
      
      const [
        alertsData,
        signalsData,
        accountsData,
        riskData,
        tradesData,
        marketsData,
        oppsData,
        strategiesData,
        healthData,
      ] = await Promise.all([
        api.getAlertsSummary().catch(() => ({ critical_alerts: [], warning_alerts: [], total: 0 })),
        api.getSignals({ limit: 10 }).catch(() => []),
        api.getAccounts().catch(() => []),
        api.getRiskStatus().catch(() => null),
        api.getTrades({ limit: 100 }).catch(() => []),
        api.getTopQualityMarkets(5).catch(() => ({ markets: [] })),
        api.getOpportunities({ min_confidence: 0.7, limit: 10 }).catch(() => ({ opportunities: [] })),
        api.getStrategies().catch(() => []),
        api.getHealth().catch(() => ({ status: 'unknown' })),
      ])

      // Process urgent alerts
      const urgent = [
        ...(alertsData.critical_alerts || []).map((a: any) => ({ ...a, severity: 'critical' })),
        ...(alertsData.warning_alerts || []).slice(0, 3).map((a: any) => ({ ...a, severity: 'warning' })),
      ]
      setUrgentAlerts(urgent)

      // Process high-quality signals as opportunities
      const highQualitySignals = signalsData.filter((s: any) => (s.strength || 0) > 0.7)
      setOpportunities(highQualitySignals.slice(0, 5))

      // Calculate today's stats
      const totalEquity = accountsData.reduce((sum: number, acc: any) => sum + (acc.equity || 0), 0)
      const totalPnl = accountsData.reduce((sum: number, acc: any) => sum + (acc.realized_pnl || 0) + (acc.unrealized_pnl || 0), 0)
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

      // Get active strategies
      const active = strategiesData.filter((s: any) => {
        const health = s.health || {}
        return health.status === 'circuit_closed' || health.status === 'healthy'
      })
      setActiveStrategies(active)

      // System health
      setSystemHealth(healthData || { status: 'unknown' })

      // Build equity curve from trades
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
        setEquityCurve(curve.slice(-30))
      }

      console.log('[CommandCenter] Data loaded successfully')
      setLoading(false)
    } catch (err) {
      console.error('[CommandCenter] Load error:', err)
      setError(err instanceof Error ? err.message : 'Failed to load dashboard')
      setLoading(false)
    }
  }

  if (loading && !todayStats) {
    return <div className="page"><div className="loading">Loading command center...</div></div>
  }

  if (error && !todayStats) {
    return (
      <div className="page">
        <div className="error-card">
          <h3>Error Loading Command Center</h3>
          <p>{error}</p>
          <button onClick={() => loadDashboardData()}>Retry</button>
        </div>
      </div>
    )
  }

  const systemHealthStatus = systemHealth?.status || 'unknown'
  const systemHealthColor = 
    systemHealthStatus === 'healthy' ? 'success' :
    systemHealthStatus === 'degraded' ? 'warning' :
    systemHealthStatus === 'down' ? 'danger' : 'info'

  return (
    <div className="command-center">
      <div className="command-center-header">
        <h1>Command Center</h1>
        <div className="command-center-status">
          <span className={`status-indicator status-${systemHealthColor}`}></span>
          <span>System: {systemHealthStatus}</span>
          {appState.isConnected && (
            <span className="websocket-status connected">● Live</span>
          )}
        </div>
      </div>

      {/* Key Metrics Row */}
      <div className="metrics-grid">
        <MetricCard
          title="Portfolio Equity"
          value={`$${(todayStats?.equity || 0).toLocaleString(undefined, { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`}
          subtitle={`${todayStats?.accountCount || 0} accounts`}
          trend={todayStats?.pnl >= 0 ? 'up' : 'down'}
          trendValue={`${todayStats?.pnl >= 0 ? '+' : ''}$${(todayStats?.pnl || 0).toFixed(2)}`}
          icon="💰"
          color={todayStats?.pnl >= 0 ? 'success' : 'danger'}
          onClick={() => navigate('/portfolio')}
        />
        <MetricCard
          title="Active Strategies"
          value={activeStrategies.length}
          subtitle={`${(strategiesData || []).length} total strategies`}
          icon="⚙️"
          color="primary"
          onClick={() => navigate('/strategy-management')}
        />
        <MetricCard
          title="Today's Trades"
          value={todayStats?.tradeCount || 0}
          subtitle="Executed today"
          icon="📊"
          color="info"
          onClick={() => navigate('/trade-journal')}
        />
        <MetricCard
          title="Risk Exposure"
          value={`${riskStatus?.portfolio_exposure_pct?.toFixed(0) || 0}%`}
          subtitle={`${riskStatus?.position_count || 0} positions`}
          trend={riskStatus?.portfolio_exposure_pct > 80 ? 'up' : 'neutral'}
          trendValue={riskStatus?.current_drawdown ? `${(riskStatus.current_drawdown * 100).toFixed(1)}% DD` : ''}
          icon="⚠️"
          color={riskStatus?.portfolio_exposure_pct > 80 ? 'danger' : riskStatus?.portfolio_exposure_pct > 60 ? 'warning' : 'success'}
          onClick={() => navigate('/risk')}
        />
        <MetricCard
          title="Urgent Alerts"
          value={urgentAlerts.length}
          subtitle={urgentAlerts.filter(a => a.severity === 'critical').length > 0 ? `${urgentAlerts.filter(a => a.severity === 'critical').length} critical` : 'All clear'}
          icon="🚨"
          color={urgentAlerts.length > 0 ? 'danger' : 'success'}
          onClick={() => navigate('/alerts')}
        />
        <MetricCard
          title="Opportunities"
          value={dashboardOpportunities.length + opportunities.length}
          subtitle="High-quality signals"
          icon="💡"
          color="info"
          onClick={() => navigate('/intelligence')}
        />
      </div>

      {/* Main Content Grid */}
      <div className="command-center-grid">
        {/* Left Column */}
        <div className="command-center-left">
          {/* Quick Actions */}
          <div className="command-section">
            <h2>Quick Actions</h2>
            <div className="quick-actions-grid">
              <QuickActionButton to="/data" icon="🔍" label="Find Markets" />
              <QuickActionButton to="/intelligence" icon="🧠" label="Market Intel" />
              <QuickActionButton to="/analytics/kelly" icon="📐" label="Size Position" />
              <QuickActionButton to="/risk" icon="🛡️" label="Check Risk" />
              <QuickActionButton to="/positions" icon="📍" label="Positions" />
              <QuickActionButton to="/strategy-management" icon="⚙️" label="Strategies" />
              <QuickActionButton to="/analytics/regime" icon="🌡️" label="Regime" />
              <QuickActionButton to="/testing" icon="🧪" label="Test Strategy" />
            </div>
          </div>

          {/* Activity Feed */}
          <div className="command-section">
            <ActivityFeed items={activityFeed} maxItems={8} />
          </div>
        </div>

        {/* Right Column */}
        <div className="command-center-right">
          {/* Equity Curve */}
          {equityCurve.length > 0 && (
            <div className="command-section">
              <h2>Equity Curve</h2>
              <ResponsiveContainer width="100%" height={250}>
                <AreaChart data={equityCurve}>
                  <defs>
                    <linearGradient id="equityGradient" x1="0" y1="0" x2="0" y2="1">
                      <stop offset="5%" stopColor="#4caf50" stopOpacity={0.3}/>
                      <stop offset="95%" stopColor="#4caf50" stopOpacity={0}/>
                    </linearGradient>
                  </defs>
                  <CartesianGrid strokeDasharray="3 3" />
                  <XAxis dataKey="time" />
                  <YAxis />
                  <Tooltip formatter={(value: number) => `$${value.toLocaleString(undefined, { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`} />
                  <Area type="monotone" dataKey="equity" stroke="#4caf50" fillOpacity={1} fill="url(#equityGradient)" />
                </AreaChart>
              </ResponsiveContainer>
            </div>
          )}

          {/* Top Opportunities */}
          {dashboardOpportunities.length > 0 && (
            <div className="command-section">
              <div className="section-header">
                <h2>Top Opportunities</h2>
                <Link to="/intelligence" className="view-all-link">View All →</Link>
              </div>
              <div className="opportunities-list">
                {dashboardOpportunities.slice(0, 3).map((opp: any) => (
                  <Link
                    key={opp.opportunity_id}
                    to={`/trade-decision?market_id=${opp.market_id}&outcome_id=${opp.outcome_id}`}
                    className="opportunity-item"
                  >
                    <div className="opportunity-content">
                      <div className="opportunity-type">{opp.type?.replace('_', ' ').toUpperCase()}</div>
                      <div className="opportunity-market">{opp.market_id?.substring(0, 30)}...</div>
                    </div>
                    <div className="opportunity-metrics">
                      <div className="opportunity-edge">+{(opp.expected_edge * 100).toFixed(1)}%</div>
                      <div className="opportunity-confidence">{(opp.confidence * 100).toFixed(0)}%</div>
                    </div>
                  </Link>
                ))}
              </div>
            </div>
          )}

          {/* Intelligence Widgets */}
          {(topMarkets.length > 0) && (
            <div className="command-section">
              <h2>Market Intelligence</h2>
              <div className="intelligence-widgets">
                {topMarkets[0]?.whale_activity && (
                  <WhaleActivityWidget whaleData={topMarkets[0].whale_activity} />
                )}
                {topMarkets[0]?.insider_risk && (
                  <InsiderRiskWidget insiderData={topMarkets[0].insider_risk} />
                )}
              </div>
            </div>
          )}
        </div>
      </div>
    </div>
  )
}