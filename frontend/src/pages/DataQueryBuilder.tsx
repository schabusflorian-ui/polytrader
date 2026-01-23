import React, { useState, useEffect } from 'react'
import { api } from '../services/api'
import { LineChart, Line, BarChart, Bar, XAxis, YAxis, CartesianGrid, Tooltip, ResponsiveContainer } from 'recharts'
import './DataQueryBuilder.css'

interface SavedQuery {
  id: string
  name: string
  query: any
  createdAt: Date
}

export default function DataQueryBuilder() {
  const [queryType, setQueryType] = useState<'markets' | 'trades' | 'signals'>('markets')
  const [filters, setFilters] = useState<any>({})
  const [results, setResults] = useState<any[]>([])
  const [savedQueries, setSavedQueries] = useState<SavedQuery[]>([])
  const [queryName, setQueryName] = useState('')
  const [loading, setLoading] = useState(false)

  useEffect(() => {
    loadSavedQueries()
  }, [])

  const loadSavedQueries = () => {
    const saved = localStorage.getItem('saved_queries')
    if (saved) {
      setSavedQueries(JSON.parse(saved))
    }
  }

  const handleRunQuery = async () => {
    setLoading(true)
    try {
      let data: any[] = []
      
      if (queryType === 'markets') {
        data = await api.getMarkets({ limit: 1000, ...filters })
      } else if (queryType === 'trades') {
        data = await api.getTrades({ limit: 1000, ...filters })
      } else if (queryType === 'signals') {
        data = await api.getSignals({ limit: 1000, ...filters })
      }

      setResults(data)
    } catch (err) {
      console.error('[DataQueryBuilder] Query error:', err)
    } finally {
      setLoading(false)
    }
  }

  const handleSaveQuery = () => {
    if (!queryName) {
      alert('Please enter a query name')
      return
    }

    const query: SavedQuery = {
      id: Date.now().toString(),
      name: queryName,
      query: { type: queryType, filters },
      createdAt: new Date(),
    }

    const updated = [...savedQueries, query]
    setSavedQueries(updated)
    localStorage.setItem('saved_queries', JSON.stringify(updated))
    setQueryName('')
  }

  const handleLoadQuery = (query: SavedQuery) => {
    setQueryType(query.query.type)
    setFilters(query.query.filters)
  }

  const handleExport = () => {
    const csv = convertToCSV(results)
    const blob = new Blob([csv], { type: 'text/csv' })
    const url = window.URL.createObjectURL(blob)
    const a = document.createElement('a')
    a.href = url
    a.download = `query_results_${Date.now()}.csv`
    a.click()
  }

  const convertToCSV = (data: any[]): string => {
    if (data.length === 0) return ''
    const headers = Object.keys(data[0]).join(',')
    const rows = data.map(row => Object.values(row).join(','))
    return [headers, ...rows].join('\n')
  }

  return (
    <div className="data-query-builder">
      <div className="query-header">
        <h1>Data Query Builder</h1>
        <p className="query-subtitle">Build custom queries to explore your trading data</p>
      </div>

      <div className="query-builder-grid">
        {/* Left: Query Configuration */}
        <div className="query-section">
          <h2>Query Configuration</h2>

          <div className="query-type-selector">
            <label>Data Type</label>
            <select value={queryType} onChange={e => setQueryType(e.target.value as any)}>
              <option value="markets">Markets</option>
              <option value="trades">Trades</option>
              <option value="signals">Signals</option>
            </select>
          </div>

          <div className="query-filters">
            <h3>Filters</h3>
            <div className="filter-inputs">
              {queryType === 'markets' && (
                <>
                  <div className="filter-field">
                    <label>Category</label>
                    <input
                      type="text"
                      value={filters.category || ''}
                      onChange={e => setFilters(prev => ({ ...prev, category: e.target.value }))}
                      placeholder="e.g., crypto, sports"
                    />
                  </div>
                  <div className="filter-field">
                    <label>Min Liquidity</label>
                    <input
                      type="number"
                      value={filters.minLiquidity || ''}
                      onChange={e => setFilters(prev => ({ ...prev, minLiquidity: parseFloat(e.target.value) || 0 }))}
                    />
                  </div>
                </>
              )}
              {queryType === 'trades' && (
                <>
                  <div className="filter-field">
                    <label>Market ID</label>
                    <input
                      type="text"
                      value={filters.market_id || ''}
                      onChange={e => setFilters(prev => ({ ...prev, market_id: e.target.value }))}
                    />
                  </div>
                  <div className="filter-field">
                    <label>Since (ISO date)</label>
                    <input
                      type="text"
                      value={filters.since || ''}
                      onChange={e => setFilters(prev => ({ ...prev, since: e.target.value }))}
                      placeholder="2024-01-01T00:00:00Z"
                    />
                  </div>
                </>
              )}
              {queryType === 'signals' && (
                <>
                  <div className="filter-field">
                    <label>Source</label>
                    <input
                      type="text"
                      value={filters.source || ''}
                      onChange={e => setFilters(prev => ({ ...prev, source: e.target.value }))}
                    />
                  </div>
                  <div className="filter-field">
                    <label>Min Strength</label>
                    <input
                      type="number"
                      step="0.1"
                      min="0"
                      max="1"
                      value={filters.minStrength || ''}
                      onChange={e => setFilters(prev => ({ ...prev, minStrength: parseFloat(e.target.value) || 0 }))}
                    />
                  </div>
                </>
              )}
            </div>
          </div>

          <div className="query-actions">
            <button className="btn-primary" onClick={handleRunQuery} disabled={loading}>
              {loading ? 'Running Query...' : 'Run Query'}
            </button>
            <button className="btn-secondary" onClick={handleExport} disabled={results.length === 0}>
              Export CSV
            </button>
          </div>

          <div className="save-query">
            <h3>Save Query</h3>
            <div className="save-inputs">
              <input
                type="text"
                placeholder="Query name"
                value={queryName}
                onChange={e => setQueryName(e.target.value)}
              />
              <button className="btn-secondary" onClick={handleSaveQuery}>
                Save
              </button>
            </div>
          </div>

          <div className="saved-queries">
            <h3>Saved Queries</h3>
            <div className="queries-list">
              {savedQueries.map(query => (
                <div key={query.id} className="saved-query-item">
                  <span className="query-name">{query.name}</span>
                  <button className="btn-small" onClick={() => handleLoadQuery(query)}>
                    Load
                  </button>
                </div>
              ))}
            </div>
          </div>
        </div>

        {/* Right: Results */}
        <div className="query-section">
          <h2>Query Results ({results.length})</h2>
          {results.length > 0 ? (
            <div className="results-container">
              <div className="results-table">
                <table>
                  <thead>
                    <tr>
                      {Object.keys(results[0]).slice(0, 5).map(key => (
                        <th key={key}>{key}</th>
                      ))}
                    </tr>
                  </thead>
                  <tbody>
                    {results.slice(0, 50).map((row, idx) => (
                      <tr key={idx}>
                        {Object.values(row).slice(0, 5).map((val, i) => (
                          <td key={i}>{String(val).substring(0, 30)}</td>
                        ))}
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </div>
          ) : (
            <div className="empty-state">
              <p>Run a query to see results</p>
            </div>
          )}
        </div>
      </div>
    </div>
  )
}