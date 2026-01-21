import React, { useEffect, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { api } from '../services/api'
import StrategyStatusBadge from '../components/strategy/StrategyStatusBadge'
import { formatCurrency, formatPercentage, calculateWinRate } from '../utils/strategyMetrics'
import type { StrategyComparisonItem } from '../types/strategy'
import '../styles/strategy-portfolio.css'

export default function StrategyPortfolio() {
  const navigate = useNavigate()
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)
  const [strategies, setStrategies] = useState<StrategyComparisonItem[]>([])
  const [sortBy, setSortBy] = useState<'name' | 'win_rate' | 'pnl' | 'signals'>('win_rate')
  const [sortOrder, setSortOrder] = useState<'asc' | 'desc'>('desc')
  const [statusFilter, setStatusFilter] = useState<'all' | 'healthy' | 'degraded' | 'unhealthy'>('all')

  useEffect(() => {
    loadPortfolioData()
    const interval = setInterval(loadPortfolioData, 60000) // Refresh every minute
    return () => clearInterval(interval)
  }, [])

  const loadPortfolioData = async () => {
    try {
      setLoading(true)
      setError(null)

      // Get all strategies
      const allStrategies = await api.getStrategies()
      
      if (allStrategies.length === 0) {
        setStrategies([])
        return
      }

      // Get comparison data
      const strategyNames = allStrategies.map((s: any) => s.name)
      const comparisonData = await api.compareStrategies(strategyNames, { days_back: 30 })

      setStrategies(comparisonData)
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to load portfolio data')
    } finally {
      setLoading(false)
    }
  }

  const handleSort = (column: typeof sortBy) => {
    if (sortBy === column) {
      setSortOrder(sortOrder === 'asc' ? 'desc' : 'asc')
    } else {
      setSortBy(column)
      setSortOrder('desc')
    }
  }

  const getSortedStrategies = () => {
    let filtered = strategies

    // Apply status filter
    if (statusFilter !== 'all') {
      filtered = filtered.filter((s) => s.status === statusFilter)
    }

    // Apply sorting
    return [...filtered].sort((a, b) => {
      let aVal: number | string = 0
      let bVal: number | string = 0

      switch (sortBy) {
        case 'name':
          aVal = a.strategy_name
          bVal = b.strategy_name
          break
        case 'win_rate':
          aVal = a.win_rate
          bVal = b.win_rate
          break
        case 'pnl':
          aVal = a.total_pnl
          bVal = b.total_pnl
          break
        case 'signals':
          aVal = a.total_signals
          bVal = b.total_signals
          break
      }

      if (typeof aVal === 'string' && typeof bVal === 'string') {
        return sortOrder === 'asc' ? aVal.localeCompare(bVal) : bVal.localeCompare(aVal)
      }

      return sortOrder === 'asc' ? (aVal as number) - (bVal as number) : (bVal as number) - (aVal as number)
    })
  }

  const calculatePortfolioSummary = () => {
    if (strategies.length === 0) {
      return { totalPnL: 0, avgWinRate: 0, activeCount: 0, healthyCount: 0 }
    }

    const totalPnL = strategies.reduce((sum, s) => sum + s.total_pnl, 0)
    const avgWinRate = strategies.reduce((sum, s) => sum + s.win_rate, 0) / strategies.length
    const activeCount = strategies.length
    const healthyCount = strategies.filter((s) => s.status === 'healthy').length

    return { totalPnL, avgWinRate, activeCount, healthyCount }
  }

  const summary = calculatePortfolioSummary()
  const sortedStrategies = getSortedStrategies()

  if (loading && strategies.length === 0) {
    return (
      <div className="strategy-portfolio">
        <div className="loading-state">Loading portfolio...</div>
      </div>
    )
  }

  return (
    <div className="strategy-portfolio">
      <div className="strategy-portfolio__header">
        <h1>Strategy Portfolio</h1>
        <button className="refresh-button" onClick={loadPortfolioData} disabled={loading}>
          {loading ? '⟳ Refreshing...' : '↻ Refresh'}
        </button>
      </div>

      {error && (
        <div className="error-banner">
          <span>⚠ {error}</span>
          <button onClick={loadPortfolioData}>Retry</button>
        </div>
      )}

      {/* Portfolio Summary */}
      <div className="portfolio-summary">
        <div className="summary-card">
          <div className="summary-card__label">Total P&L</div>
          <div className={`summary-card__value ${summary.totalPnL >= 0 ? 'positive' : 'negative'}`}>
            {formatCurrency(summary.totalPnL)}
          </div>
        </div>
        <div className="summary-card">
          <div className="summary-card__label">Avg Win Rate</div>
          <div className="summary-card__value">{formatPercentage(summary.avgWinRate, 1)}</div>
        </div>
        <div className="summary-card">
          <div className="summary-card__label">Active Strategies</div>
          <div className="summary-card__value">{summary.activeCount}</div>
        </div>
        <div className="summary-card">
          <div className="summary-card__label">Healthy</div>
          <div className="summary-card__value">
            {summary.healthyCount} / {summary.activeCount}
          </div>
        </div>
      </div>

      {/* Filters */}
      <div className="portfolio-filters">
        <div className="filter-group">
          <label>Status:</label>
          <select value={statusFilter} onChange={(e) => setStatusFilter(e.target.value as any)}>
            <option value="all">All</option>
            <option value="healthy">Healthy</option>
            <option value="degraded">Degraded</option>
            <option value="unhealthy">Unhealthy</option>
          </select>
        </div>
      </div>

      {/* Strategy Table */}
      <div className="strategy-table-container">
        <table className="strategy-table">
          <thead>
            <tr>
              <th onClick={() => handleSort('name')} className="sortable">
                Strategy {sortBy === 'name' && (sortOrder === 'asc' ? '↑' : '↓')}
              </th>
              <th onClick={() => handleSort('win_rate')} className="sortable">
                Win Rate {sortBy === 'win_rate' && (sortOrder === 'asc' ? '↑' : '↓')}
              </th>
              <th onClick={() => handleSort('pnl')} className="sortable">
                P&L {sortBy === 'pnl' && (sortOrder === 'asc' ? '↑' : '↓')}
              </th>
              <th onClick={() => handleSort('signals')} className="sortable">
                Signals {sortBy === 'signals' && (sortOrder === 'asc' ? '↑' : '↓')}
              </th>
              <th>Trades</th>
              <th>Latency</th>
              <th>Status</th>
              <th>Actions</th>
            </tr>
          </thead>
          <tbody>
            {sortedStrategies.length === 0 ? (
              <tr>
                <td colSpan={8} className="empty-cell">
                  {statusFilter !== 'all'
                    ? `No ${statusFilter} strategies found`
                    : 'No strategies available'}
                </td>
              </tr>
            ) : (
              sortedStrategies.map((strategy) => (
                <tr
                  key={strategy.strategy_name}
                  className="clickable-row"
                  onClick={() => navigate(`/strategies/${strategy.strategy_name}`)}
                >
                  <td className="strategy-name">{strategy.strategy_name}</td>
                  <td className="metric-cell">
                    <span className={strategy.win_rate >= 60 ? 'positive' : strategy.win_rate >= 50 ? 'neutral' : 'negative'}>
                      {formatPercentage(strategy.win_rate, 1)}
                    </span>
                  </td>
                  <td className="metric-cell">
                    <span className={strategy.total_pnl >= 0 ? 'positive' : 'negative'}>
                      {formatCurrency(strategy.total_pnl)}
                    </span>
                  </td>
                  <td className="metric-cell">{strategy.total_signals}</td>
                  <td className="metric-cell">{strategy.total_trades}</td>
                  <td className="metric-cell">{strategy.avg_latency_ms.toFixed(0)}ms</td>
                  <td>
                    <StrategyStatusBadge status={strategy.status} size="small" />
                  </td>
                  <td className="actions-cell" onClick={(e) => e.stopPropagation()}>
                    <button
                      className="action-button"
                      onClick={() => navigate(`/strategies/${strategy.strategy_name}/signals`)}
                    >
                      Signals
                    </button>
                  </td>
                </tr>
              ))
            )}
          </tbody>
        </table>
      </div>

      {strategies.length > 0 && (
        <div className="portfolio-footer">
          <span>Showing {sortedStrategies.length} of {strategies.length} strategies</span>
        </div>
      )}
    </div>
  )
}
