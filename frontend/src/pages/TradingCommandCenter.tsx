import React, { useEffect, useState } from 'react'
import { Link, useNavigate } from 'react-router-dom'
import { api } from '../services/api'
import { useApp } from '../contexts/AppContext'
import { LineChart, Line, XAxis, YAxis, CartesianGrid, Tooltip, ResponsiveContainer, BarChart, Bar } from 'recharts'
import MetricCard from '../components/shared/MetricCard'
import QuickActionButton from '../components/shared/QuickActionButton'
import './TradingCommandCenter.css'

export default function TradingCommandCenter() {
  const navigate = useNavigate()
  const { state: appState } = useApp()
  const [signals, setSignals] = useState<any[]>([])
  const [positions, setPositions] = useState<any[]>([])
  const [orders, setOrders] = useState<any[]>([])
  const [riskMetrics, setRiskMetrics] = useState<any>(null)
  const [performance, setPerformance] = useState<any>(null)
  const [loading, setLoading] = useState(true)

  useEffect(() => {
    loadData()
    const interval = setInterval(loadData, 10000) // Refresh every 10s
    return () => clearInterval(interval)
  }, [])

  // Use real-time data from context
  useEffect(() => {
    if (appState.positions.length > 0) {
      setPositions(appState.positions)
    }
    if (appState.orders.length > 0) {
      setOrders(appState.orders)
    }
    if (appState.riskMetrics) {
      setRiskMetrics(appState.riskMetrics)
    }
    if (appState.signals.length > 0) {
      setSignals(appState.signals.slice(-20)) // Last 20 signals
    }
  }, [appState])

  async function loadData() {
    try {
      const [signalsData, positionsData, ordersData, riskData, perfData] = await Promise.all([
        api.getSignals({ limit: 20 }).catch(() => []),
        api.getPositions().catch(() => []),
        api.getOrders({ status: 'pending' }).catch(() => []),
        api.getRiskStatus().catch(() => null),
        api.getPortfolioSummary().catch(() => null),
      ])

      setSignals(signalsData)
      setPositions(positionsData)
      setOrders(ordersData)
      setRiskMetrics(riskData)
      setPerformance(perfData)
      setLoading(false)
    } catch (err) {
      console.error('[TradingCenter] Load error:', err)
      setLoading(false)
    }
  }

  const totalPnl = positions.reduce((sum, p) => sum + (p.unrealized_pnl || 0), 0)
  const activeSignals = signals.filter(s => s.status === 'active' || !s.status)
  const pendingOrders = orders.filter(o => o.status === 'pending' || o.status === 'open')

  // Risk heatmap data
  const riskHeatmapData = positions.map(p => ({
    market: p.market_id?.substring(0, 10) || 'Unknown',
    exposure: Math.abs(p.quantity * (p.current_price || 0)),
    pnl: p.unrealized_pnl || 0,
  }))

  return (
    <div className="trading-command-center">
      <div className="trading-center-header">
        <h1>Trading Command Center</h1>
        <div className="trading-status">
          <span className={`status-indicator ${appState.isConnected ? 'connected' : 'disconnected'}`}></span>
          {appState.isConnected ? 'Live' : 'Disconnected'}
        </div>
      </div>

      {/* Key Metrics */}
      <div className="trading-metrics-grid">
        <MetricCard
          title="Total P&L"
          value={`$${totalPnl.toLocaleString(undefined, { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`}
          trend={totalPnl >= 0 ? 'up' : 'down'}
          trendValue={`${totalPnl >= 0 ? '+' : ''}$${totalPnl.toFixed(2)}`}
          icon="💰"
          color={totalPnl >= 0 ? 'success' : 'danger'}
          onClick={() => navigate('/positions')}
        />
        <MetricCard
          title="Active Positions"
          value={positions.length}
          subtitle={`$${positions.reduce((sum, p) => sum + Math.abs(p.quantity * (p.current_price || 0)), 0).toFixed(2)} exposure`}
          icon="📍"
          color="primary"
          onClick={() => navigate('/positions')}
        />
        <MetricCard
          title="Live Signals"
          value={activeSignals.length}
          subtitle={`${signals.length} total`}
          icon="📡"
          color="info"
          onClick={() => navigate('/signals/live')}
        />
        <MetricCard
          title="Pending Orders"
          value={pendingOrders.length}
          subtitle="Awaiting execution"
          icon="⏳"
          color={pendingOrders.length > 0 ? 'warning' : 'success'}
          onClick={() => navigate('/positions')}
        />
        <MetricCard
          title="Risk Exposure"
          value={`${riskMetrics?.portfolio_exposure_pct?.toFixed(0) || 0}%`}
          subtitle={`${riskMetrics?.position_count || 0} positions`}
          icon="⚠️"
          color={riskMetrics?.portfolio_exposure_pct > 80 ? 'danger' : riskMetrics?.portfolio_exposure_pct > 60 ? 'warning' : 'success'}
          onClick={() => navigate('/risk')}
        />
      </div>

      {/* Main Grid */}
      <div className="trading-center-grid">
        {/* Left Column - Signals & Orders */}
        <div className="trading-center-left">
          {/* Live Signal Feed */}
          <div className="trading-section">
            <div className="section-header">
              <h2>Live Signal Feed</h2>
              <Link to="/signals/live" className="view-all-link">View All →</Link>
            </div>
            <div className="signals-list">
              {activeSignals.length === 0 ? (
                <div className="empty-state">No active signals</div>
              ) : (
                activeSignals.slice(0, 10).map((signal, idx) => (
                  <div key={idx} className="signal-item">
                    <div className="signal-header">
                      <span className="signal-strength" style={{
                        background: `rgba(76, 175, 80, ${signal.strength || 0})`,
                        color: (signal.strength || 0) > 0.5 ? '#fff' : '#333'
                      }}>
                        {((signal.strength || 0) * 100).toFixed(0)}%
                      </span>
                      <span className="signal-type">{signal.direction?.toUpperCase() || 'SIGNAL'}</span>
                      <span className="signal-time">{new Date(signal.timestamp || Date.now()).toLocaleTimeString()}</span>
                    </div>
                    <div className="signal-market">{signal.market_id?.substring(0, 40)}...</div>
                    <div className="signal-actions">
                      <button className="btn-small" onClick={() => navigate(`/trade-decision?market_id=${signal.market_id}`)}>
                        Review
                      </button>
                    </div>
                  </div>
                ))
              )}
            </div>
          </div>

          {/* Pending Orders */}
          <div className="trading-section">
            <h2>Pending Orders</h2>
            <div className="orders-list">
              {pendingOrders.length === 0 ? (
                <div className="empty-state">No pending orders</div>
              ) : (
                pendingOrders.slice(0, 5).map((order, idx) => (
                  <div key={idx} className="order-item">
                    <div className="order-header">
                      <span className={`order-side ${order.side?.toLowerCase()}`}>{order.side}</span>
                      <span className="order-status">{order.status}</span>
                    </div>
                    <div className="order-details">
                      <span>{order.quantity} @ ${order.price}</span>
                      <span className="order-market">{order.market_id?.substring(0, 20)}...</span>
                    </div>
                  </div>
                ))
              )}
            </div>
          </div>
        </div>

        {/* Right Column - Positions & Risk */}
        <div className="trading-center-right">
          {/* Active Positions */}
          <div className="trading-section">
            <div className="section-header">
              <h2>Active Positions</h2>
              <Link to="/positions" className="view-all-link">View All →</Link>
            </div>
            <div className="positions-list">
              {positions.length === 0 ? (
                <div className="empty-state">No active positions</div>
              ) : (
                positions.slice(0, 8).map((position, idx) => (
                  <div key={idx} className="position-item">
                    <div className="position-header">
                      <span className={`position-side ${position.side?.toLowerCase()}`}>{position.side}</span>
                      <span className={`position-pnl ${(position.unrealized_pnl || 0) >= 0 ? 'positive' : 'negative'}`}>
                        ${(position.unrealized_pnl || 0).toFixed(2)}
                      </span>
                    </div>
                    <div className="position-details">
                      <span>{position.quantity} @ ${(position.current_price || 0).toFixed(4)}</span>
                      <span className="position-market">{position.market_id?.substring(0, 25)}...</span>
                    </div>
                  </div>
                ))
              )}
            </div>
          </div>

          {/* Risk Heatmap */}
          {riskHeatmapData.length > 0 && (
            <div className="trading-section">
              <h2>Exposure Heatmap</h2>
              <ResponsiveContainer width="100%" height={200}>
                <BarChart data={riskHeatmapData.slice(0, 10)}>
                  <CartesianGrid strokeDasharray="3 3" />
                  <XAxis dataKey="market" angle={-45} textAnchor="end" height={80} />
                  <YAxis />
                  <Tooltip formatter={(value: number) => `$${value.toFixed(2)}`} />
                  <Bar dataKey="exposure" fill="#4caf50" />
                </BarChart>
              </ResponsiveContainer>
            </div>
          )}

          {/* Quick Actions */}
          <div className="trading-section">
            <h2>Quick Actions</h2>
            <div className="quick-actions-grid">
              <QuickActionButton to="/data" icon="🔍" label="Find Market" />
              <QuickActionButton to="/analytics/kelly" icon="📐" label="Size Position" />
              <QuickActionButton to="/risk" icon="🛡️" label="Check Risk" />
              <QuickActionButton to="/strategy-management" icon="⚙️" label="Strategies" />
            </div>
          </div>
        </div>
      </div>
    </div>
  )
}