import React, { useEffect, useState } from 'react'
import { useParams, Link } from 'react-router-dom'
import { api } from '../services/api'
import { LineChart, Line, AreaChart, Area, BarChart, Bar, XAxis, YAxis, CartesianGrid, Tooltip, ResponsiveContainer } from 'recharts'
import MetricCard from '../components/shared/MetricCard'
import './MarketDeepDive.css'

export default function MarketDeepDive() {
  const { id: marketId } = useParams<{ id: string }>()
  const [market, setMarket] = useState<any>(null)
  const [priceHistory, setPriceHistory] = useState<any[]>([])
  const [orderbook, setOrderbook] = useState<any>(null)
  const [signals, setSignals] = useState<any[]>([])
  const [strategyPerformance, setStrategyPerformance] = useState<any[]>([])
  const [intelligence, setIntelligence] = useState<any>(null)
  const [loading, setLoading] = useState(true)

  useEffect(() => {
    if (marketId) {
      loadMarketData()
      const interval = setInterval(loadMarketData, 30000) // Refresh every 30s
      return () => clearInterval(interval)
    }
  }, [marketId])

  async function loadMarketData() {
    if (!marketId) return

    try {
      setLoading(true)
      
      const [
        marketData,
        intelligenceData,
        signalsData,
        orderbookData,
      ] = await Promise.all([
        api.getMarket(marketId).catch(() => null),
        api.getMarketIntelligence(marketId).catch(() => null),
        api.getSignals({ market_id: marketId, limit: 50 }).catch(() => []),
        api.getOrderbook(marketId).catch(() => null),
      ])

      setMarket(marketData)
      setIntelligence(intelligenceData)

      // Build price history from market data
      if (marketData && marketData.price_history) {
        setPriceHistory(marketData.price_history)
      }

      setSignals(signalsData)
      setOrderbook(orderbookData)

      // Calculate strategy performance on this market
      if (signalsData.length > 0) {
        const strategyPerf: Record<string, any> = {}
        signalsData.forEach((signal: any) => {
          const strategy = signal.source || 'unknown'
          if (!strategyPerf[strategy]) {
            strategyPerf[strategy] = {
              signals: 0,
              wins: 0,
              pnl: 0,
            }
          }
          strategyPerf[strategy].signals += 1
          if (signal.outcome === 'win' || signal.pnl > 0) {
            strategyPerf[strategy].wins += 1
          }
          strategyPerf[strategy].pnl += signal.pnl || 0
        })

        setStrategyPerformance(
          Object.entries(strategyPerf).map(([name, data]: [string, any]) => ({
            name,
            ...data,
            winRate: data.signals > 0 ? data.wins / data.signals : 0,
          }))
        )
      }

      setLoading(false)
    } catch (err) {
      console.error('[MarketDeepDive] Load error:', err)
      setLoading(false)
    }
  }

  if (loading) {
    return <div className="page"><div className="loading">Loading market data...</div></div>
  }

  if (!market && !intelligence) {
    return <div className="page"><div className="error">Market not found</div></div>
  }

  const currentPrice = market?.current_price || intelligence?.current_price || 0
  const volume24h = market?.volume_24h || intelligence?.volume_24h || 0
  const liquidity = market?.liquidity || intelligence?.liquidity || 0

  return (
    <div className="market-deepdive">
      <div className="market-header">
        <div>
          <h1>{market?.question || intelligence?.market_name || marketId}</h1>
          <p className="market-id">Market ID: {marketId}</p>
        </div>
        <div className="header-actions">
          <Link to="/data" className="btn-secondary">Back to Markets</Link>
          <Link to={`/trade-decision?market_id=${marketId}`} className="btn-primary">
            Trade This Market
          </Link>
        </div>
      </div>

      {/* Key Metrics */}
      <div className="market-metrics">
        <MetricCard
          title="Current Price"
          value={`$${currentPrice.toFixed(4)}`}
          icon="💰"
          color="primary"
        />
        <MetricCard
          title="Volume 24h"
          value={`$${volume24h.toLocaleString()}`}
          icon="📊"
          color="info"
        />
        <MetricCard
          title="Liquidity"
          value={`$${liquidity.toLocaleString()}`}
          icon="💧"
          color="success"
        />
        <MetricCard
          title="Signals"
          value={signals.length}
          subtitle={`${strategyPerformance.length} strategies`}
          icon="📡"
          color="info"
        />
      </div>

      {/* Price History */}
      {priceHistory.length > 0 && (
        <div className="market-section">
          <h2>Price History</h2>
          <ResponsiveContainer width="100%" height={400}>
            <AreaChart data={priceHistory}>
              <defs>
                <linearGradient id="priceGradient" x1="0" y1="0" x2="0" y2="1">
                  <stop offset="5%" stopColor="#4caf50" stopOpacity={0.3}/>
                  <stop offset="95%" stopColor="#4caf50" stopOpacity={0}/>
                </linearGradient>
              </defs>
              <CartesianGrid strokeDasharray="3 3" />
              <XAxis dataKey="timestamp" />
              <YAxis />
              <Tooltip formatter={(value: number) => `$${value.toFixed(4)}`} />
              <Area
                type="monotone"
                dataKey="price"
                stroke="#4caf50"
                fillOpacity={1}
                fill="url(#priceGradient)"
              />
            </AreaChart>
          </ResponsiveContainer>
        </div>
      )}

      {/* Orderbook Depth */}
      {orderbook && (
        <div className="market-section">
          <h2>Orderbook Depth</h2>
          <div className="orderbook-grid">
            <div className="orderbook-side">
              <h3>Bids</h3>
              <div className="orderbook-list">
                {orderbook.bids?.slice(0, 10).map((bid: any, idx: number) => (
                  <div key={idx} className="orderbook-row bid">
                    <span className="orderbook-price">${bid.price.toFixed(4)}</span>
                    <span className="orderbook-size">${bid.size.toFixed(2)}</span>
                  </div>
                ))}
              </div>
            </div>
            <div className="orderbook-side">
              <h3>Asks</h3>
              <div className="orderbook-list">
                {orderbook.asks?.slice(0, 10).map((ask: any, idx: number) => (
                  <div key={idx} className="orderbook-row ask">
                    <span className="orderbook-price">${ask.price.toFixed(4)}</span>
                    <span className="orderbook-size">${ask.size.toFixed(2)}</span>
                  </div>
                ))}
              </div>
            </div>
          </div>
        </div>
      )}

      {/* Signal History */}
      {signals.length > 0 && (
        <div className="market-section">
          <h2>Signal History</h2>
          <div className="signals-list">
            {signals.slice(0, 10).map((signal, idx) => (
              <div key={idx} className="signal-item">
                <div className="signal-header">
                  <span className="signal-source">{signal.source || 'Unknown'}</span>
                  <span className="signal-time">
                    {new Date(signal.timestamp || Date.now()).toLocaleString()}
                  </span>
                </div>
                <div className="signal-details">
                  <span className={`signal-direction ${signal.direction?.toLowerCase()}`}>
                    {signal.direction?.toUpperCase()}
                  </span>
                  <span className="signal-strength">
                    Strength: {((signal.strength || 0) * 100).toFixed(0)}%
                  </span>
                  {signal.pnl !== null && (
                    <span className={`signal-pnl ${signal.pnl >= 0 ? 'positive' : 'negative'}`}>
                      P&L: ${signal.pnl.toFixed(2)}
                    </span>
                  )}
                </div>
              </div>
            ))}
          </div>
        </div>
      )}

      {/* Strategy Performance */}
      {strategyPerformance.length > 0 && (
        <div className="market-section">
          <h2>Strategy Performance on This Market</h2>
          <ResponsiveContainer width="100%" height={300}>
            <BarChart data={strategyPerformance}>
              <CartesianGrid strokeDasharray="3 3" />
              <XAxis dataKey="name" angle={-45} textAnchor="end" height={100} />
              <YAxis />
              <Tooltip />
              <Bar dataKey="winRate" fill="#4caf50" name="Win Rate" />
              <Bar dataKey="pnl" fill="#2196F3" name="P&L" />
            </BarChart>
          </ResponsiveContainer>
        </div>
      )}

      {/* Market Intelligence */}
      {intelligence && (
        <div className="market-section">
          <h2>Market Intelligence</h2>
          <div className="intelligence-grid">
            {intelligence.quality_score && (
              <MetricCard
                title="Quality Score"
                value={intelligence.quality_score.toFixed(2)}
                icon="⭐"
                color="success"
              />
            )}
            {intelligence.whale_activity && (
              <div className="intelligence-item">
                <h3>Whale Activity</h3>
                <p>{intelligence.whale_activity.summary || 'No significant whale activity'}</p>
              </div>
            )}
            {intelligence.insider_risk && (
              <div className="intelligence-item">
                <h3>Insider Risk</h3>
                <p>{intelligence.insider_risk.summary || 'No insider risk detected'}</p>
              </div>
            )}
          </div>
        </div>
      )}
    </div>
  )
}