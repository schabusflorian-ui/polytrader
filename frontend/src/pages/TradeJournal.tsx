import React, { useEffect, useState } from 'react'
import { api } from '../services/api'
import { BarChart, Bar, LineChart, Line, PieChart, Pie, Cell, XAxis, YAxis, CartesianGrid, Tooltip, Legend, ResponsiveContainer } from 'recharts'

interface Trade {
  id: string
  order_id: string
  market_id: string
  outcome_id?: string
  side: string
  quantity: number
  price: number
  fee: number
  timestamp: string
}

const COLORS = ['#22c55e', '#ef4444', '#8884d8', '#82ca9d']

export default function TradeJournal() {
  const [trades, setTrades] = useState<Trade[]>([])
  const [markets, setMarkets] = useState<Map<string, any>>(new Map())
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)
  
  // Filters
  const [marketFilter, setMarketFilter] = useState('')
  const [sideFilter, setSideFilter] = useState('')
  const [dateRange, setDateRange] = useState(7) // days
  const [sortBy, setSortBy] = useState('timestamp')
  const [sortOrder, setSortOrder] = useState<'asc' | 'desc'>('desc')

  useEffect(() => {
    loadData()
  }, [dateRange])

  async function loadData() {
    try {
      setLoading(true)
      setError(null)
      
      const since = new Date()
      since.setDate(since.getDate() - dateRange)
      
      const tradesData = await api.getTrades({
        limit: 1000,
        since: since.toISOString(),
      })
      
      setTrades(tradesData)

      // Load market data
      const marketIds = [...new Set(tradesData.map(t => t.market_id))]
      const marketPromises = marketIds.map(id => 
        api.getMarket(id).catch(() => null)
      )
      const marketsData = await Promise.all(marketPromises)
      
      const marketMap = new Map()
      marketsData.forEach(market => {
        if (market) marketMap.set(market.id, market)
      })
      setMarkets(marketMap)
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to load trades')
    } finally {
      setLoading(false)
    }
  }

  const exportToCSV = () => {
    if (!filteredTrades.length) return
    
    const headers = 'Date,Market,Side,Quantity,Price,Value,Fee,Net'
    const rows = filteredTrades.map(trade => {
      const market = markets.get(trade.market_id)
      const value = trade.quantity * trade.price
      const net = trade.side === 'buy' ? -(value + trade.fee) : value - trade.fee
      return `${new Date(trade.timestamp).toISOString()},${market?.question || trade.market_id},${trade.side},${trade.quantity},${trade.price},${value},${trade.fee},${net}`
    }).join('\n')
    
    const csv = `${headers}\n${rows}`
    const blob = new Blob([csv], { type: 'text/csv' })
    const url = URL.createObjectURL(blob)
    const link = document.createElement('a')
    link.href = url
    link.download = `trades-${new Date().toISOString().split('T')[0]}.csv`
    link.click()
    URL.revokeObjectURL(url)
  }

  if (loading && !trades.length) {
    return <div className="loading">Loading trade journal...</div>
  }

  if (error && !trades.length) {
    return <div className="error">Error: {error}</div>
  }

  // Apply filters
  let filteredTrades = trades.filter(trade => {
    const matchesMarket = !marketFilter || 
      trade.market_id.toLowerCase().includes(marketFilter.toLowerCase()) ||
      markets.get(trade.market_id)?.question?.toLowerCase().includes(marketFilter.toLowerCase())
    const matchesSide = !sideFilter || trade.side === sideFilter
    return matchesMarket && matchesSide
  })

  // Apply sorting
  filteredTrades = [...filteredTrades].sort((a, b) => {
    const aVal = (a as any)[sortBy]
    const bVal = (b as any)[sortBy]
    
    if (sortBy === 'timestamp') {
      const aTime = new Date(aVal).getTime()
      const bTime = new Date(bVal).getTime()
      return sortOrder === 'asc' ? aTime - bTime : bTime - aTime
    }
    
    return sortOrder === 'asc' ? aVal - bVal : bVal - aVal
  })

  // Analytics
  const totalTrades = filteredTrades.length
  const buyTrades = filteredTrades.filter(t => t.side === 'buy').length
  const sellTrades = filteredTrades.filter(t => t.side === 'sell').length
  const totalVolume = filteredTrades.reduce((sum, t) => sum + t.quantity * t.price, 0)
  const totalFees = filteredTrades.reduce((sum, t) => sum + t.fee, 0)
  const avgTradeSize = totalTrades > 0 ? totalVolume / totalTrades : 0

  // Group trades by date
  const tradesByDate = filteredTrades.reduce((acc, trade) => {
    const date = new Date(trade.timestamp).toLocaleDateString()
    if (!acc[date]) {
      acc[date] = { date, count: 0, volume: 0, fees: 0, buys: 0, sells: 0 }
    }
    acc[date].count++
    acc[date].volume += trade.quantity * trade.price
    acc[date].fees += trade.fee
    if (trade.side === 'buy') acc[date].buys++
    else acc[date].sells++
    return acc
  }, {} as Record<string, any>)

  const tradesTimeSeriesData = Object.values(tradesByDate).sort((a: any, b: any) => 
    new Date(a.date).getTime() - new Date(b.date).getTime()
  )

  // Group trades by market
  const tradesByMarket = filteredTrades.reduce((acc, trade) => {
    const market = markets.get(trade.market_id)
    const marketName = market?.question?.substring(0, 30) || trade.market_id
    if (!acc[marketName]) {
      acc[marketName] = { count: 0, volume: 0 }
    }
    acc[marketName].count++
    acc[marketName].volume += trade.quantity * trade.price
    return acc
  }, {} as Record<string, { count: number; volume: number }>)

  const marketChartData = Object.entries(tradesByMarket)
    .map(([market, data]) => ({ market, ...data }))
    .sort((a, b) => b.volume - a.volume)
    .slice(0, 10)

  const formatCurrency = (value: number) => {
    return new Intl.NumberFormat('en-US', {
      style: 'currency',
      currency: 'USD',
      minimumFractionDigits: 2,
      maximumFractionDigits: 2,
    }).format(value)
  }

  return (
    <div>
      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '1rem' }}>
        <h1>Trade Journal</h1>
        <div style={{ display: 'flex', gap: '1rem', alignItems: 'center' }}>
          <select
            value={dateRange}
            onChange={(e) => setDateRange(Number(e.target.value))}
            style={{ padding: '0.5rem', border: '1px solid #ddd', borderRadius: '4px' }}
          >
            <option value={1}>Last 24 Hours</option>
            <option value={7}>Last 7 Days</option>
            <option value={30}>Last 30 Days</option>
            <option value={90}>Last 90 Days</option>
          </select>
          <button onClick={loadData} className="button" disabled={loading}>
            {loading ? 'Loading...' : 'Refresh'}
          </button>
          <button onClick={exportToCSV} className="button">
            Export CSV
          </button>
        </div>
      </div>

      {error && <div className="error" style={{ marginBottom: '1rem' }}>Error: {error}</div>}

      {/* Analytics Summary */}
      <div className="stats-grid" style={{ marginBottom: '2rem' }}>
        <div className="stat-card">
          <h3>Total Trades</h3>
          <div className="value">{totalTrades}</div>
          <div style={{ fontSize: '0.875rem', color: '#666', marginTop: '0.5rem' }}>
            {buyTrades} buys, {sellTrades} sells
          </div>
        </div>
        <div className="stat-card">
          <h3>Total Volume</h3>
          <div className="value">{formatCurrency(totalVolume)}</div>
        </div>
        <div className="stat-card">
          <h3>Total Fees</h3>
          <div className="value">{formatCurrency(totalFees)}</div>
          <div style={{ fontSize: '0.875rem', color: '#666', marginTop: '0.5rem' }}>
            {totalVolume > 0 ? `${((totalFees / totalVolume) * 100).toFixed(3)}%` : 'N/A'} of volume
          </div>
        </div>
        <div className="stat-card">
          <h3>Avg Trade Size</h3>
          <div className="value">{formatCurrency(avgTradeSize)}</div>
        </div>
      </div>

      {/* Charts */}
      {tradesTimeSeriesData.length > 0 && (
        <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(400px, 1fr))', gap: '1rem', marginBottom: '2rem' }}>
          <div className="card">
            <h2>Trading Activity Over Time</h2>
            <ResponsiveContainer width="100%" height={300}>
              <LineChart data={tradesTimeSeriesData}>
                <CartesianGrid strokeDasharray="3 3" />
                <XAxis dataKey="date" />
                <YAxis yAxisId="left" />
                <YAxis yAxisId="right" orientation="right" />
                <Tooltip />
                <Legend />
                <Line yAxisId="left" type="monotone" dataKey="count" stroke="#8884d8" name="Trade Count" />
                <Line yAxisId="right" type="monotone" dataKey="volume" stroke="#82ca9d" name="Volume ($)" />
              </LineChart>
            </ResponsiveContainer>
          </div>

          <div className="card">
            <h2>Buy vs Sell</h2>
            <ResponsiveContainer width="100%" height={300}>
              <PieChart>
                <Pie
                  data={[
                    { name: 'Buy', value: buyTrades },
                    { name: 'Sell', value: sellTrades },
                  ]}
                  cx="50%"
                  cy="50%"
                  labelLine={false}
                  label={({ name, value }) => `${name}: ${value} (${((value / totalTrades) * 100).toFixed(1)}%)`}
                  outerRadius={80}
                  fill="#8884d8"
                  dataKey="value"
                >
                  <Cell fill={COLORS[0]} />
                  <Cell fill={COLORS[1]} />
                </Pie>
                <Tooltip />
              </PieChart>
            </ResponsiveContainer>
          </div>

          <div className="card">
            <h2>Volume by Market (Top 10)</h2>
            <ResponsiveContainer width="100%" height={300}>
              <BarChart data={marketChartData}>
                <CartesianGrid strokeDasharray="3 3" />
                <XAxis dataKey="market" angle={-45} textAnchor="end" height={100} />
                <YAxis />
                <Tooltip formatter={(value: number) => formatCurrency(value)} />
                <Bar dataKey="volume" fill="#8884d8" />
              </BarChart>
            </ResponsiveContainer>
          </div>

          <div className="card">
            <h2>Fees Over Time</h2>
            <ResponsiveContainer width="100%" height={300}>
              <BarChart data={tradesTimeSeriesData}>
                <CartesianGrid strokeDasharray="3 3" />
                <XAxis dataKey="date" />
                <YAxis />
                <Tooltip formatter={(value: number) => formatCurrency(value)} />
                <Bar dataKey="fees" fill="#ff7300" name="Fees" />
              </BarChart>
            </ResponsiveContainer>
          </div>
        </div>
      )}

      {/* Filters */}
      <div className="card" style={{ marginBottom: '1rem' }}>
        <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(180px, 1fr))', gap: '1rem' }}>
          <div>
            <label style={{ display: 'block', marginBottom: '0.5rem', fontWeight: 600 }}>
              Search Market
            </label>
            <input
              type="text"
              placeholder="Search..."
              value={marketFilter}
              onChange={(e) => setMarketFilter(e.target.value)}
              style={{ width: '100%', padding: '0.5rem', border: '1px solid #ddd', borderRadius: '4px' }}
            />
          </div>
          <div>
            <label style={{ display: 'block', marginBottom: '0.5rem', fontWeight: 600 }}>
              Side
            </label>
            <select
              value={sideFilter}
              onChange={(e) => setSideFilter(e.target.value)}
              style={{ width: '100%', padding: '0.5rem', border: '1px solid #ddd', borderRadius: '4px' }}
            >
              <option value="">All</option>
              <option value="buy">Buy</option>
              <option value="sell">Sell</option>
            </select>
          </div>
          <div>
            <label style={{ display: 'block', marginBottom: '0.5rem', fontWeight: 600 }}>
              Sort By
            </label>
            <select
              value={sortBy}
              onChange={(e) => setSortBy(e.target.value)}
              style={{ width: '100%', padding: '0.5rem', border: '1px solid #ddd', borderRadius: '4px' }}
            >
              <option value="timestamp">Time</option>
              <option value="quantity">Quantity</option>
              <option value="price">Price</option>
              <option value="fee">Fee</option>
            </select>
          </div>
          <div>
            <label style={{ display: 'block', marginBottom: '0.5rem', fontWeight: 600 }}>
              Order
            </label>
            <select
              value={sortOrder}
              onChange={(e) => setSortOrder(e.target.value as 'asc' | 'desc')}
              style={{ width: '100%', padding: '0.5rem', border: '1px solid #ddd', borderRadius: '4px' }}
            >
              <option value="desc">Newest First</option>
              <option value="asc">Oldest First</option>
            </select>
          </div>
        </div>
        <div style={{ marginTop: '1rem', fontSize: '0.875rem', color: '#666' }}>
          Showing {filteredTrades.length} of {trades.length} trades
        </div>
      </div>

      {/* Trades Table */}
      <div className="card">
        <h2>Trade History</h2>
        {filteredTrades.length > 0 ? (
          <table className="table">
            <thead>
              <tr>
                <th>Date & Time</th>
                <th>Market</th>
                <th>Side</th>
                <th>Quantity</th>
                <th>Price</th>
                <th>Value</th>
                <th>Fee</th>
                <th>Net</th>
              </tr>
            </thead>
            <tbody>
              {filteredTrades.map(trade => {
                const market = markets.get(trade.market_id)
                const value = trade.quantity * trade.price
                const net = trade.side === 'buy' ? -(value + trade.fee) : value - trade.fee
                
                return (
                  <tr key={trade.id}>
                    <td>
                      <div>{new Date(trade.timestamp).toLocaleDateString()}</div>
                      <div style={{ fontSize: '0.875rem', color: '#666' }}>
                        {new Date(trade.timestamp).toLocaleTimeString()}
                      </div>
                    </td>
                    <td>
                      <div style={{ maxWidth: '300px' }}>
                        {market?.question || trade.market_id}
                      </div>
                    </td>
                    <td>
                      <span className={`badge ${trade.side === 'buy' ? 'badge-success' : 'badge-error'}`}>
                        {trade.side.toUpperCase()}
                      </span>
                    </td>
                    <td>{trade.quantity.toFixed(4)}</td>
                    <td>${trade.price.toFixed(4)}</td>
                    <td>{formatCurrency(value)}</td>
                    <td>{formatCurrency(trade.fee)}</td>
                    <td style={{ color: net >= 0 ? '#22c55e' : '#ef4444', fontWeight: 600 }}>
                      {formatCurrency(net)}
                    </td>
                  </tr>
                )
              })}
            </tbody>
          </table>
        ) : (
          <p>No trades found</p>
        )}
      </div>
    </div>
  )
}
