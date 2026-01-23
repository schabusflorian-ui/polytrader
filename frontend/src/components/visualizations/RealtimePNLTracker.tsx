import React, { useEffect, useState } from 'react'
import { useApp } from '../../contexts/AppContext'
import { LineChart, Line, AreaChart, Area, XAxis, YAxis, CartesianGrid, Tooltip, ResponsiveContainer } from 'recharts'
import { api } from '../../services/api'
import './RealtimePNLTracker.css'

interface PNLPoint {
  timestamp: Date
  totalPnl: number
  realizedPnl: number
  unrealizedPnl: number
  strategyPnl: Record<string, number>
}

export default function RealtimePNLTracker() {
  const { state: appState } = useApp()
  const [pnlHistory, setPnlHistory] = useState<PNLPoint[]>([])
  const [currentPnl, setCurrentPnl] = useState<any>(null)
  const [strategyAttribution, setStrategyAttribution] = useState<Record<string, number>>({})

  useEffect(() => {
    loadInitialPnl()
    const interval = setInterval(loadInitialPnl, 5000) // Refresh every 5s
    return () => clearInterval(interval)
  }, [])

  useEffect(() => {
    // Update from real-time WebSocket data
    if (appState.pnl) {
      setCurrentPnl(appState.pnl)
      addPnlPoint(appState.pnl)
    }
  }, [appState.pnl])

  async function loadInitialPnl() {
    try {
      const positions = await api.getPositions()
      const accounts = await api.getAccounts()
      
      const totalPnl = accounts.reduce((sum: number, acc: any) => 
        sum + (acc.realized_pnl || 0) + (acc.unrealized_pnl || 0), 0
      )
      
      const realizedPnl = accounts.reduce((sum: number, acc: any) => 
        sum + (acc.realized_pnl || 0), 0
      )
      
      const unrealizedPnl = positions.reduce((sum: number, pos: any) => 
        sum + (pos.unrealized_pnl || 0), 0
      )

      // Calculate strategy attribution
      const strategyPnl: Record<string, number> = {}
      positions.forEach((pos: any) => {
        const strategy = pos.strategy_name || 'unknown'
        strategyPnl[strategy] = (strategyPnl[strategy] || 0) + (pos.unrealized_pnl || 0)
      })

      const pnlData = {
        totalPnl,
        realizedPnl,
        unrealizedPnl,
        strategyPnl,
        timestamp: new Date(),
      }

      setCurrentPnl(pnlData)
      setStrategyAttribution(strategyPnl)
      addPnlPoint(pnlData)
    } catch (err) {
      console.error('[RealtimePNLTracker] Load error:', err)
    }
  }

  const addPnlPoint = (pnlData: any) => {
    setPnlHistory(prev => {
      const newPoint: PNLPoint = {
        timestamp: new Date(),
        totalPnl: pnlData.totalPnl || 0,
        realizedPnl: pnlData.realizedPnl || 0,
        unrealizedPnl: pnlData.unrealizedPnl || 0,
        strategyPnl: pnlData.strategyPnl || {},
      }
      return [...prev, newPoint].slice(-100) // Keep last 100 points
    })
  }

  const chartData = pnlHistory.map(point => ({
    time: point.timestamp.toLocaleTimeString(),
    total: point.totalPnl,
    realized: point.realizedPnl,
    unrealized: point.unrealizedPnl,
  }))

  return (
    <div className="realtime-pnl-tracker">
      <div className="pnl-header">
        <h2>Real-Time P&L Tracker</h2>
        <div className="pnl-status">
          <span className={`status-indicator ${appState.isConnected ? 'connected' : 'disconnected'}`}></span>
          {appState.isConnected ? 'Live' : 'Disconnected'}
        </div>
      </div>

      {/* Current P&L Metrics */}
      {currentPnl && (
        <div className="pnl-metrics">
          <div className="pnl-metric">
            <div className="metric-label">Total P&L</div>
            <div className={`metric-value ${currentPnl.totalPnl >= 0 ? 'positive' : 'negative'}`}>
              ${currentPnl.totalPnl.toLocaleString(undefined, { minimumFractionDigits: 2, maximumFractionDigits: 2 })}
            </div>
          </div>
          <div className="pnl-metric">
            <div className="metric-label">Realized</div>
            <div className={`metric-value ${currentPnl.realizedPnl >= 0 ? 'positive' : 'negative'}`}>
              ${currentPnl.realizedPnl.toLocaleString(undefined, { minimumFractionDigits: 2, maximumFractionDigits: 2 })}
            </div>
          </div>
          <div className="pnl-metric">
            <div className="metric-label">Unrealized</div>
            <div className={`metric-value ${currentPnl.unrealizedPnl >= 0 ? 'positive' : 'negative'}`}>
              ${currentPnl.unrealizedPnl.toLocaleString(undefined, { minimumFractionDigits: 2, maximumFractionDigits: 2 })}
            </div>
          </div>
        </div>
      )}

      {/* Live Equity Curve */}
      {chartData.length > 0 && (
        <div className="pnl-chart">
          <ResponsiveContainer width="100%" height={300}>
            <AreaChart data={chartData}>
              <defs>
                <linearGradient id="totalPnlGradient" x1="0" y1="0" x2="0" y2="1">
                  <stop offset="5%" stopColor="#4caf50" stopOpacity={0.3}/>
                  <stop offset="95%" stopColor="#4caf50" stopOpacity={0}/>
                </linearGradient>
              </defs>
              <CartesianGrid strokeDasharray="3 3" />
              <XAxis dataKey="time" />
              <YAxis />
              <Tooltip formatter={(value: number) => `$${value.toLocaleString(undefined, { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`} />
              <Area
                type="monotone"
                dataKey="total"
                stroke="#4caf50"
                fillOpacity={1}
                fill="url(#totalPnlGradient)"
                name="Total P&L"
              />
              <Line
                type="monotone"
                dataKey="realized"
                stroke="#2196F3"
                strokeDasharray="5 5"
                name="Realized"
              />
              <Line
                type="monotone"
                dataKey="unrealized"
                stroke="#FF9800"
                strokeDasharray="5 5"
                name="Unrealized"
              />
            </AreaChart>
          </ResponsiveContainer>
        </div>
      )}

      {/* Strategy Attribution */}
      {Object.keys(strategyAttribution).length > 0 && (
        <div className="strategy-attribution">
          <h3>P&L by Strategy</h3>
          <div className="attribution-list">
            {Object.entries(strategyAttribution)
              .sort(([, a], [, b]) => b - a)
              .map(([strategy, pnl]) => (
                <div key={strategy} className="attribution-item">
                  <span className="strategy-name">{strategy}</span>
                  <span className={`strategy-pnl ${pnl >= 0 ? 'positive' : 'negative'}`}>
                    ${pnl.toLocaleString(undefined, { minimumFractionDigits: 2, maximumFractionDigits: 2 })}
                  </span>
                </div>
              ))}
          </div>
        </div>
      )}
    </div>
  )
}