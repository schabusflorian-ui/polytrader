import React, { useEffect, useState } from 'react'
import { BarChart, Bar, XAxis, YAxis, CartesianGrid, Tooltip, ResponsiveContainer, LineChart, Line } from 'recharts'
import { api } from '../../services/api'
import './LiveOrderbook.css'

interface OrderbookSnapshot {
  bids: Array<{ price: number; size: number }>
  asks: Array<{ price: number; size: number }>
  spread: number
  midPrice: number
  timestamp: Date
}

export default function LiveOrderbook({ marketId }: { marketId: string }) {
  const [orderbook, setOrderbook] = useState<OrderbookSnapshot | null>(null)
  const [spreadHistory, setSpreadHistory] = useState<any[]>([])
  const [loading, setLoading] = useState(true)

  useEffect(() => {
    if (marketId) {
      loadOrderbook()
      const interval = setInterval(loadOrderbook, 2000) // Refresh every 2s
      return () => clearInterval(interval)
    }
  }, [marketId])

  async function loadOrderbook() {
    try {
      const data = await api.getOrderbook(marketId)
      if (data) {
        const snapshot: OrderbookSnapshot = {
          bids: data.bids || [],
          asks: data.asks || [],
          spread: data.spread || 0,
          midPrice: data.mid_price || 0,
          timestamp: new Date(),
        }
        setOrderbook(snapshot)

        // Add to spread history
        setSpreadHistory(prev => [
          ...prev,
          {
            time: snapshot.timestamp.toLocaleTimeString(),
            spread: snapshot.spread,
            midPrice: snapshot.midPrice,
          },
        ].slice(-50))
      }
      setLoading(false)
    } catch (err) {
      console.error('[LiveOrderbook] Load error:', err)
      setLoading(false)
    }
  }

  if (loading && !orderbook) {
    return <div className="loading">Loading orderbook...</div>
  }

  if (!orderbook) {
    return <div className="empty-state">No orderbook data available</div>
  }

  // Prepare depth chart data
  const depthData = [
    ...orderbook.bids.slice(0, 10).reverse().map((bid, idx) => ({
      price: bid.price,
      bidDepth: bid.size,
      askDepth: 0,
      level: idx + 1,
    })),
    ...orderbook.asks.slice(0, 10).map((ask, idx) => ({
      price: ask.price,
      bidDepth: 0,
      askDepth: ask.size,
      level: orderbook.bids.length + idx + 1,
    })),
  ]

  const totalBidDepth = orderbook.bids.reduce((sum, b) => sum + b.size, 0)
  const totalAskDepth = orderbook.asks.reduce((sum, a) => sum + a.size, 0)
  const imbalance = totalBidDepth > 0 ? (totalBidDepth - totalAskDepth) / (totalBidDepth + totalAskDepth) : 0

  return (
    <div className="live-orderbook">
      <div className="orderbook-header">
        <h3>Live Orderbook</h3>
        <div className="orderbook-metrics">
          <span className="metric">
            Spread: <strong>${orderbook.spread.toFixed(4)}</strong>
          </span>
          <span className="metric">
            Mid: <strong>${orderbook.midPrice.toFixed(4)}</strong>
          </span>
          <span className={`metric ${imbalance > 0.2 ? 'bullish' : imbalance < -0.2 ? 'bearish' : ''}`}>
            Imbalance: <strong>{(imbalance * 100).toFixed(1)}%</strong>
          </span>
        </div>
      </div>

      {/* Depth Chart */}
      <div className="depth-chart">
        <ResponsiveContainer width="100%" height={300}>
          <BarChart data={depthData} layout="vertical">
            <CartesianGrid strokeDasharray="3 3" />
            <XAxis type="number" />
            <YAxis dataKey="price" type="number" domain={['dataMin', 'dataMax']} />
            <Tooltip formatter={(value: number) => `$${value.toFixed(2)}`} />
            <Bar dataKey="bidDepth" stackId="depth" fill="#28a745" name="Bids" />
            <Bar dataKey="askDepth" stackId="depth" fill="#f44336" name="Asks" />
          </BarChart>
        </ResponsiveContainer>
      </div>

      {/* Orderbook Table */}
      <div className="orderbook-table">
        <div className="orderbook-side">
          <h4>Asks (Sell)</h4>
          <div className="orderbook-list">
            {orderbook.asks.slice(0, 10).map((ask, idx) => (
              <div key={idx} className="orderbook-row ask">
                <span className="orderbook-price">${ask.price.toFixed(4)}</span>
                <span className="orderbook-size">${ask.size.toFixed(2)}</span>
              </div>
            ))}
          </div>
        </div>
        <div className="orderbook-side">
          <h4>Bids (Buy)</h4>
          <div className="orderbook-list">
            {orderbook.bids.slice(0, 10).map((bid, idx) => (
              <div key={idx} className="orderbook-row bid">
                <span className="orderbook-price">${bid.price.toFixed(4)}</span>
                <span className="orderbook-size">${bid.size.toFixed(2)}</span>
              </div>
            ))}
          </div>
        </div>
      </div>

      {/* Spread Tracking */}
      {spreadHistory.length > 0 && (
        <div className="spread-chart">
          <h4>Spread Over Time</h4>
          <ResponsiveContainer width="100%" height={150}>
            <LineChart data={spreadHistory}>
              <CartesianGrid strokeDasharray="3 3" />
              <XAxis dataKey="time" />
              <YAxis />
              <Tooltip formatter={(value: number) => `$${value.toFixed(4)}`} />
              <Line type="monotone" dataKey="spread" stroke="#FF9800" strokeWidth={2} />
            </LineChart>
          </ResponsiveContainer>
        </div>
      )}
    </div>
  )
}