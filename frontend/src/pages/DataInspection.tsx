import React, { useState, useEffect } from 'react'
import { api } from '../services/api'
import { Market, Signal, Order, Trade, Position } from '../types/market'
import DataTable from '../components/DataTable'
import StatusBadge from '../components/StatusBadge'
import { LineChart, Line, BarChart, Bar, XAxis, YAxis, CartesianGrid, Tooltip, Legend, ResponsiveContainer } from 'recharts'

type Tab = 'markets' | 'signals' | 'orders' | 'trades' | 'positions'

export default function DataInspection() {
  const [activeTab, setActiveTab] = useState<Tab>('markets')
  const [markets, setMarkets] = useState<Market[]>([])
  const [signals, setSignals] = useState<Signal[]>([])
  const [orders, setOrders] = useState<Order[]>([])
  const [trades, setTrades] = useState<Trade[]>([])
  const [positions, setPositions] = useState<Position[]>([])
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState<string | null>(null)
  
  // Filters
  const [searchQuery, setSearchQuery] = useState('')
  const [statusFilter, setStatusFilter] = useState('')
  const [categoryFilter, setCategoryFilter] = useState('')
  const [sortBy, setSortBy] = useState('')
  const [sortOrder, setSortOrder] = useState<'asc' | 'desc'>('desc')

  useEffect(() => {
    loadData()
  }, [activeTab])

  async function loadData() {
    try {
      setLoading(true)
      setError(null)
      switch (activeTab) {
        case 'markets':
          setMarkets(await api.getMarkets({ limit: 100 }))
          break
        case 'signals':
          setSignals(await api.getSignals({ limit: 100 }))
          break
        case 'orders':
          setOrders(await api.getOrders({ limit: 100 }))
          break
        case 'trades':
          setTrades(await api.getTrades({ limit: 100 }))
          break
        case 'positions':
          setPositions(await api.getPositions())
          break
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to load data')
    } finally {
      setLoading(false)
    }
  }

  const exportToCSV = (data: any[], filename: string) => {
    if (!data.length) return
    
    const headers = Object.keys(data[0]).join(',')
    const rows = data.map(row => Object.values(row).map(v => 
      typeof v === 'object' ? JSON.stringify(v) : v
    ).join(',')).join('\n')
    const csv = `${headers}\n${rows}`
    
    const blob = new Blob([csv], { type: 'text/csv' })
    const url = URL.createObjectURL(blob)
    const link = document.createElement('a')
    link.href = url
    link.download = `${filename}.csv`
    link.click()
    URL.revokeObjectURL(url)
  }

  // Apply filters
  const getFilteredData = () => {
    let data: any[] = []
    
    switch (activeTab) {
      case 'markets':
        data = markets.filter(m => {
          const matchesSearch = !searchQuery || 
            m.question.toLowerCase().includes(searchQuery.toLowerCase()) ||
            m.id.toLowerCase().includes(searchQuery.toLowerCase())
          const matchesStatus = !statusFilter || m.status === statusFilter
          const matchesCategory = !categoryFilter || m.category === categoryFilter
          return matchesSearch && matchesStatus && matchesCategory
        })
        break
      case 'signals':
        data = signals.filter(s => 
          !searchQuery || 
          s.market_id.toLowerCase().includes(searchQuery.toLowerCase()) ||
          s.source.toLowerCase().includes(searchQuery.toLowerCase())
        )
        break
      case 'orders':
        data = orders.filter(o => {
          const matchesSearch = !searchQuery || 
            o.market_id.toLowerCase().includes(searchQuery.toLowerCase()) ||
            o.id.toLowerCase().includes(searchQuery.toLowerCase())
          const matchesStatus = !statusFilter || o.status === statusFilter
          return matchesSearch && matchesStatus
        })
        break
      case 'trades':
        data = trades.filter(t => 
          !searchQuery || 
          t.market_id.toLowerCase().includes(searchQuery.toLowerCase()) ||
          t.id.toLowerCase().includes(searchQuery.toLowerCase())
        )
        break
      case 'positions':
        data = positions.filter(p => 
          !searchQuery || 
          p.market_id.toLowerCase().includes(searchQuery.toLowerCase()) ||
          p.id.toLowerCase().includes(searchQuery.toLowerCase())
        )
        break
    }

    // Apply sorting
    if (sortBy) {
      data = [...data].sort((a, b) => {
        const aVal = (a as any)[sortBy]
        const bVal = (b as any)[sortBy]
        
        if (typeof aVal === 'string') {
          return sortOrder === 'asc' 
            ? aVal.localeCompare(bVal)
            : bVal.localeCompare(aVal)
        }
        
        return sortOrder === 'asc' ? aVal - bVal : bVal - aVal
      })
    }

    return data
  }

  const marketColumns = [
    { key: 'question', label: 'Question' },
    { key: 'status', label: 'Status', render: (item: Market) => <StatusBadge status={item.status} /> },
    { key: 'category', label: 'Category' },
    { key: 'volume_24h', label: 'Volume 24h', render: (item: Market) => item.volume_24h != null && !isNaN(Number(item.volume_24h)) ? Number(item.volume_24h).toFixed(2) : '-' },
    { key: 'liquidity', label: 'Liquidity', render: (item: Market) => item.liquidity != null && !isNaN(Number(item.liquidity)) ? Number(item.liquidity).toFixed(2) : '-' },
  ]

  const signalColumns = [
    { key: 'market_id', label: 'Market ID' },
    { key: 'direction', label: 'Direction' },
    { key: 'strength', label: 'Strength', render: (item: Signal) => item.strength.toFixed(2) },
    { key: 'source', label: 'Source' },
    { key: 'timestamp', label: 'Timestamp', render: (item: Signal) => new Date(item.timestamp).toLocaleString() },
  ]

  const orderColumns = [
    { key: 'market_id', label: 'Market ID' },
    { key: 'side', label: 'Side' },
    { key: 'order_type', label: 'Type' },
    { key: 'quantity', label: 'Quantity', render: (item: Order) => item.quantity.toFixed(2) },
    { key: 'price', label: 'Price', render: (item: Order) => item.price?.toFixed(4) || '-' },
    { key: 'status', label: 'Status', render: (item: Order) => <StatusBadge status={item.status} /> },
    { key: 'timestamp', label: 'Timestamp', render: (item: Order) => new Date(item.timestamp).toLocaleString() },
  ]

  const tradeColumns = [
    { key: 'market_id', label: 'Market ID' },
    { key: 'side', label: 'Side' },
    { key: 'quantity', label: 'Quantity', render: (item: Trade) => item.quantity.toFixed(2) },
    { key: 'price', label: 'Price', render: (item: Trade) => item.price.toFixed(4) },
    { key: 'fee', label: 'Fee', render: (item: Trade) => item.fee.toFixed(4) },
    { key: 'timestamp', label: 'Timestamp', render: (item: Trade) => new Date(item.timestamp).toLocaleString() },
  ]

  const positionColumns = [
    { key: 'market_id', label: 'Market ID' },
    { key: 'quantity', label: 'Quantity', render: (item: Position) => item.quantity.toFixed(2) },
    { key: 'entry_price', label: 'Entry Price', render: (item: Position) => item.entry_price.toFixed(4) },
    { key: 'current_price', label: 'Current Price', render: (item: Position) => item.current_price?.toFixed(4) || '-' },
    { key: 'unrealized_pnl', label: 'Unrealized P&L', render: (item: Position) => item.unrealized_pnl?.toFixed(2) || '-' },
    { key: 'realized_pnl', label: 'Realized P&L', render: (item: Position) => item.realized_pnl?.toFixed(2) || '-' },
  ]

  const filteredData = getFilteredData()
  const uniqueStatuses = activeTab === 'markets' 
    ? [...new Set(markets.map(m => m.status))]
    : activeTab === 'orders'
    ? [...new Set(orders.map(o => o.status))]
    : []
  const uniqueCategories = activeTab === 'markets' 
    ? [...new Set(markets.map(m => m.category).filter(Boolean))]
    : []

  return (
    <div>
      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '1rem' }}>
        <h1>Data Inspection</h1>
        <button onClick={loadData} className="button" disabled={loading}>
          {loading ? 'Loading...' : 'Refresh'}
        </button>
      </div>

      {error && <div className="error">Error: {error}</div>}

      {/* Filters */}
      <div className="card" style={{ marginBottom: '1rem' }}>
        <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(180px, 1fr))', gap: '1rem' }}>
          <div>
            <label style={{ display: 'block', marginBottom: '0.5rem', fontWeight: 600 }}>
              Search
            </label>
            <input
              type="text"
              placeholder="Search..."
              value={searchQuery}
              onChange={(e) => setSearchQuery(e.target.value)}
              style={{ width: '100%', padding: '0.5rem', border: '1px solid #ddd', borderRadius: '4px' }}
            />
          </div>
          {(activeTab === 'markets' || activeTab === 'orders') && (
            <div>
              <label style={{ display: 'block', marginBottom: '0.5rem', fontWeight: 600 }}>
                Status
              </label>
              <select
                value={statusFilter}
                onChange={(e) => setStatusFilter(e.target.value)}
                style={{ width: '100%', padding: '0.5rem', border: '1px solid #ddd', borderRadius: '4px' }}
              >
                <option value="">All</option>
                {uniqueStatuses.map(status => (
                  <option key={status} value={status}>{status}</option>
                ))}
              </select>
            </div>
          )}
          {activeTab === 'markets' && uniqueCategories.length > 0 && (
            <div>
              <label style={{ display: 'block', marginBottom: '0.5rem', fontWeight: 600 }}>
                Category
              </label>
              <select
                value={categoryFilter}
                onChange={(e) => setCategoryFilter(e.target.value)}
                style={{ width: '100%', padding: '0.5rem', border: '1px solid #ddd', borderRadius: '4px' }}
              >
                <option value="">All</option>
                {uniqueCategories.map(cat => (
                  <option key={cat} value={cat}>{cat}</option>
                ))}
              </select>
            </div>
          )}
          <div>
            <label style={{ display: 'block', marginBottom: '0.5rem', fontWeight: 600 }}>
              Sort By
            </label>
            <select
              value={sortBy}
              onChange={(e) => setSortBy(e.target.value)}
              style={{ width: '100%', padding: '0.5rem', border: '1px solid #ddd', borderRadius: '4px' }}
            >
              <option value="">None</option>
              {activeTab === 'markets' && (
                <>
                  <option value="question">Question</option>
                  <option value="volume_24h">Volume 24h</option>
                  <option value="liquidity">Liquidity</option>
                </>
              )}
              {activeTab === 'signals' && (
                <>
                  <option value="strength">Strength</option>
                  <option value="timestamp">Timestamp</option>
                </>
              )}
              {(activeTab === 'orders' || activeTab === 'trades') && (
                <>
                  <option value="price">Price</option>
                  <option value="quantity">Quantity</option>
                  <option value="timestamp">Timestamp</option>
                </>
              )}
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
              <option value="desc">Descending</option>
              <option value="asc">Ascending</option>
            </select>
          </div>
        </div>
        <div style={{ marginTop: '1rem', fontSize: '0.875rem', color: '#666' }}>
          Showing {filteredData.length} of {
            activeTab === 'markets' ? markets.length :
            activeTab === 'signals' ? signals.length :
            activeTab === 'orders' ? orders.length :
            activeTab === 'trades' ? trades.length :
            positions.length
          } items
        </div>
      </div>

      <div className="tabs">
        <button
          className={`tab ${activeTab === 'markets' ? 'active' : ''}`}
          onClick={() => setActiveTab('markets')}
        >
          Markets
        </button>
        <button
          className={`tab ${activeTab === 'signals' ? 'active' : ''}`}
          onClick={() => setActiveTab('signals')}
        >
          Signals
        </button>
        <button
          className={`tab ${activeTab === 'orders' ? 'active' : ''}`}
          onClick={() => setActiveTab('orders')}
        >
          Orders
        </button>
        <button
          className={`tab ${activeTab === 'trades' ? 'active' : ''}`}
          onClick={() => setActiveTab('trades')}
        >
          Trades
        </button>
        <button
          className={`tab ${activeTab === 'positions' ? 'active' : ''}`}
          onClick={() => setActiveTab('positions')}
        >
          Positions
        </button>
      </div>

      {/* Charts for Markets and Trades */}
      {(activeTab === 'markets' || activeTab === 'trades') && filteredData.length > 0 && (
        <div style={{ marginBottom: '2rem', display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(400px, 1fr))', gap: '1rem' }}>
          {activeTab === 'markets' && (
            <>
              <div className="card">
                <h2>Market Volume 24h</h2>
                <ResponsiveContainer width="100%" height={300}>
                  <BarChart data={(filteredData as Market[]).slice(0, 20).map(m => ({ name: m.question.substring(0, 30), volume: typeof m.volume_24h === 'number' ? m.volume_24h : parseFloat(m.volume_24h || '0') }))}>
                    <CartesianGrid strokeDasharray="3 3" />
                    <XAxis dataKey="name" angle={-45} textAnchor="end" height={100} />
                    <YAxis />
                    <Tooltip formatter={(value: number) => value.toLocaleString('en-US', { style: 'currency', currency: 'USD' })} />
                    <Bar dataKey="volume" fill="#8884d8" />
                  </BarChart>
                </ResponsiveContainer>
              </div>
              <div className="card">
                <h2>Market Liquidity</h2>
                <ResponsiveContainer width="100%" height={300}>
                  <BarChart data={(filteredData as Market[]).slice(0, 20).map(m => ({ name: m.question.substring(0, 30), liquidity: typeof m.liquidity === 'number' ? m.liquidity : parseFloat(m.liquidity || '0') }))}>
                    <CartesianGrid strokeDasharray="3 3" />
                    <XAxis dataKey="name" angle={-45} textAnchor="end" height={100} />
                    <YAxis />
                    <Tooltip formatter={(value: number) => value.toLocaleString('en-US', { style: 'currency', currency: 'USD' })} />
                    <Bar dataKey="liquidity" fill="#82ca9d" />
                  </BarChart>
                </ResponsiveContainer>
              </div>
            </>
          )}
          {activeTab === 'trades' && (
            <>
              <div className="card">
                <h2>Trade Volume Over Time</h2>
                <ResponsiveContainer width="100%" height={300}>
                  <LineChart data={(filteredData as Trade[])
                    .slice(0, 50)
                    .sort((a, b) => new Date(a.timestamp).getTime() - new Date(b.timestamp).getTime())
                    .map(t => ({
                      time: new Date(t.timestamp).toLocaleDateString(),
                      value: t.quantity * t.price,
                      quantity: t.quantity,
                    }))}>
                    <CartesianGrid strokeDasharray="3 3" />
                    <XAxis dataKey="time" />
                    <YAxis />
                    <Tooltip formatter={(value: number) => value.toLocaleString('en-US', { style: 'currency', currency: 'USD' })} />
                    <Legend />
                    <Line type="monotone" dataKey="value" stroke="#8884d8" name="Trade Value" />
                    <Line type="monotone" dataKey="quantity" stroke="#82ca9d" name="Quantity" />
                  </LineChart>
                </ResponsiveContainer>
              </div>
              <div className="card">
                <h2>Trade Prices</h2>
                <ResponsiveContainer width="100%" height={300}>
                  <LineChart data={(filteredData as Trade[])
                    .slice(0, 50)
                    .sort((a, b) => new Date(a.timestamp).getTime() - new Date(b.timestamp).getTime())
                    .map(t => ({
                      time: new Date(t.timestamp).toLocaleDateString(),
                      price: t.price,
                      fee: t.fee,
                    }))}>
                    <CartesianGrid strokeDasharray="3 3" />
                    <XAxis dataKey="time" />
                    <YAxis />
                    <Tooltip formatter={(value: number) => value.toFixed(4)} />
                    <Legend />
                    <Line type="monotone" dataKey="price" stroke="#8884d8" name="Price" />
                    <Line type="monotone" dataKey="fee" stroke="#ff7300" name="Fee" />
                  </LineChart>
                </ResponsiveContainer>
              </div>
            </>
          )}
        </div>
      )}

      <div className="card">
        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '1rem' }}>
          <h2 style={{ margin: 0 }}>
            {activeTab.charAt(0).toUpperCase() + activeTab.slice(1)}
          </h2>
          <button
            onClick={() => exportToCSV(filteredData, `${activeTab}-data`)}
            className="button"
            style={{ padding: '0.5rem 1rem' }}
          >
            Export CSV
          </button>
        </div>
        {activeTab === 'markets' && (
          <DataTable data={filteredData} columns={marketColumns} loading={loading} />
        )}
        {activeTab === 'signals' && (
          <DataTable data={filteredData} columns={signalColumns} loading={loading} />
        )}
        {activeTab === 'orders' && (
          <DataTable data={filteredData} columns={orderColumns} loading={loading} />
        )}
        {activeTab === 'trades' && (
          <DataTable data={filteredData} columns={tradeColumns} loading={loading} />
        )}
        {activeTab === 'positions' && (
          <DataTable data={filteredData} columns={positionColumns} loading={loading} />
        )}
      </div>
    </div>
  )
}
