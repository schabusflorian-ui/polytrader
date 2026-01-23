import React, { useEffect, useState, useRef } from 'react'
import { useApp } from '../../contexts/AppContext'
import { LineChart, Line, AreaChart, Area, XAxis, YAxis, CartesianGrid, Tooltip, ResponsiveContainer } from 'recharts'
import './RealtimePNL.css'

interface PNLPoint {
  timestamp: Date
  totalPnl: number
  realizedPnl: number
  unrealizedPnl: number
  equity: number
}

export default function RealtimePNL() {
  const { state: appState } = useApp()
  const [pnlHistory, setPnlHistory] = useState<PNLPoint[]>([])
  const maxPoints = 100
  const intervalRef = useRef<NodeJS.Timeout | null>(null)

  useEffect(() => {
    // Update P&L history from real-time data
    if (appState.pnl) {
      const newPoint: PNLPoint = {
        timestamp: new Date(),
        totalPnl: appState.pnl.total_pnl || 0,
        realizedPnl: appState.pnl.realized_pnl || 0,
        unrealizedPnl: appState.pnl.unrealized_pnl || 0,
        equity: appState.pnl.equity || 0,
      }

      setPnlHistory(prev => {
        const updated = [...prev, newPoint]
        return updated.slice(-maxPoints)
      })
    }

    // Also calculate from positions if available
    if (appState.positions.length > 0) {
      const totalPnl = appState.positions.reduce((sum, p) => sum + (p.unrealized_pnl || 0), 0)
      const equity = appState.positions.reduce((sum, p) => sum + (p.quantity * (p.current_price || 0)), 0)

      const newPoint: PNLPoint = {
        timestamp: new Date(),
        totalPnl,
        realizedPnl: 0, // Would come from closed positions
        unrealizedPnl: totalPnl,
        equity,
      }

      setPnlHistory(prev => {
        const updated = [...prev, newPoint]
        // Deduplicate by timestamp (keep only latest per second)
        const deduplicated = updated.reduce((acc, point) => {
          const existing = acc.find(p => 
            Math.abs(p.timestamp.getTime() - point.timestamp.getTime()) < 1000
          )
          if (!existing) {
            acc.push(point)
          } else if (point.timestamp > existing.timestamp) {
            const index = acc.indexOf(existing)
            acc[index] = point
          }
          return acc
        }, [] as PNLPoint[])
        return deduplicated.slice(-maxPoints)
      })
    }
  }, [appState.pnl, appState.positions])

  const chartData = pnlHistory.map(point => ({
    time: point.timestamp.toLocaleTimeString(),
    equity: point.equity,
    totalPnl: point.totalPnl,
    realizedPnl: point.realizedPnl,
    unrealizedPnl: point.unrealizedPnl,
  }))

  const currentPnl = pnlHistory.length > 0 ? pnlHistory[pnlHistory.length - 1] : null

  return (
    <div className="realtime-pnl">
      <div className="pnl-header">
        <h3>Real-Time P&L Tracker</h3>
        {currentPnl && (
          <div className="pnl-summary">
            <span className={`pnl-value ${currentPnl.totalPnl >= 0 ? 'positive' : 'negative'}`}>
              ${currentPnl.totalPnl.toFixed(2)}
            </span>
            <span className="pnl-label">Total P&L</span>
          </div>
        )}
      </div>

      {chartData.length > 0 ? (
        <ResponsiveContainer width="100%" height={300}>
          <AreaChart data={chartData}>
            <defs>
              <linearGradient id="equityGradient" x1="0" y1="0" x2="0" y2="1">
                <stop offset="5%" stopColor="#4caf50" stopOpacity={0.3}/>
                <stop offset="95%" stopColor="#4caf50" stopOpacity={0}/>
              </linearGradient>
            </defs>
            <CartesianGrid strokeDasharray="3 3" />
            <XAxis dataKey="time" />
            <YAxis />
            <Tooltip formatter={(value: number) => `$${value.toFixed(2)}`} />
            <Area
              type="monotone"
              dataKey="equity"
              stroke="#4caf50"
              fillOpacity={1}
              fill="url(#equityGradient)"
              name="Equity"
            />
            <Line
              type="monotone"
              dataKey="totalPnl"
              stroke="#2196F3"
              strokeWidth={2}
              name="Total P&L"
            />
          </AreaChart>
        </ResponsiveContainer>
      ) : (
        <div className="empty-state">
          <p>Waiting for P&L data...</p>
        </div>
      )}

      {currentPnl && (
        <div className="pnl-breakdown">
          <div className="breakdown-item">
            <span className="breakdown-label">Realized P&L:</span>
            <span className={`breakdown-value ${currentPnl.realizedPnl >= 0 ? 'positive' : 'negative'}`}>
              ${currentPnl.realizedPnl.toFixed(2)}
            </span>
          </div>
          <div className="breakdown-item">
            <span className="breakdown-label">Unrealized P&L:</span>
            <span className={`breakdown-value ${currentPnl.unrealizedPnl >= 0 ? 'positive' : 'negative'}`}>
              ${currentPnl.unrealizedPnl.toFixed(2)}
            </span>
          </div>
        </div>
      )}
    </div>
  )
}