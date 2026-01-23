import React, { useState, useEffect } from 'react'
import { Link, useNavigate } from 'react-router-dom'
import { api } from '../services/api'
import { LineChart, Line, BarChart, Bar, ScatterChart, Scatter, XAxis, YAxis, CartesianGrid, Tooltip, ResponsiveContainer } from 'recharts'
import './StrategyResearch.css'

export default function StrategyResearch() {
  const navigate = useNavigate()
  const [markets, setMarkets] = useState<any[]>([])
  const [backtests, setBacktests] = useState<any[]>([])
  const [correlations, setCorrelations] = useState<any[]>([])
  const [patterns, setPatterns] = useState<any[]>([])
  const [filter, setFilter] = useState({
    category: '',
    minLiquidity: 0,
    minVolume: 0,
  })
  const [loading, setLoading] = useState(true)

  useEffect(() => {
    loadResearchData()
  }, [filter])

  async function loadResearchData() {
    try {
      setLoading(true)
      
      const [marketsData, backtestsData, correlationData] = await Promise.all([
        api.getMarkets({ limit: 100 }),
        api.getBacktestResults(),
        api.getCorrelationMatrixAnalysis('1h', 30, 20),
      ])

      setMarkets(marketsData)
      setBacktests(backtestsData.results || [])

      // Process correlation data
      if (correlationData && correlationData.matrix) {
        const pairs: any[] = []
        Object.entries(correlationData.matrix).forEach(([pair, value]: [string, any]) => {
          if (Math.abs(value) > 0.5) {
            const [market1, market2] = pair.split('-')
            pairs.push({ market1, market2, correlation: value })
          }
        })
        setCorrelations(pairs.slice(0, 20))
      }

      // Simulate pattern detection
      setPatterns([
        { type: 'Mean Reversion', count: 15, avgReturn: 0.12 },
        { type: 'Trend Following', count: 23, avgReturn: 0.18 },
        { type: 'Breakout', count: 8, avgReturn: 0.25 },
      ])

      setLoading(false)
    } catch (err) {
      console.error('[StrategyResearch] Load error:', err)
      setLoading(false)
    }
  }

  const filteredMarkets = markets.filter(m => {
    if (filter.category && m.category !== filter.category) return false
    if (filter.minLiquidity && (m.liquidity || 0) < filter.minLiquidity) return false
    if (filter.minVolume && (m.volume_24h || 0) < filter.minVolume) return false
    return true
  })

  return (
    <div className="strategy-research">
      <div className="research-header">
        <h1>Strategy Research Hub</h1>
        <p className="research-subtitle">Explore markets, patterns, and backtest results to develop new strategies</p>
      </div>

      {/* Filters */}
      <div className="research-filters">
        <div className="filter-group">
          <label>Category</label>
          <select
            value={filter.category}
            onChange={e => setFilter(prev => ({ ...prev, category: e.target.value }))}
          >
            <option value="">All Categories</option>
            <option value="crypto">Crypto</option>
            <option value="sports">Sports</option>
            <option value="politics">Politics</option>
          </select>
        </div>
        <div className="filter-group">
          <label>Min Liquidity ($)</label>
          <input
            type="number"
            value={filter.minLiquidity}
            onChange={e => setFilter(prev => ({ ...prev, minLiquidity: parseFloat(e.target.value) || 0 }))}
            min="0"
          />
        </div>
        <div className="filter-group">
          <label>Min Volume 24h ($)</label>
          <input
            type="number"
            value={filter.minVolume}
            onChange={e => setFilter(prev => ({ ...prev, minVolume: parseFloat(e.target.value) || 0 }))}
            min="0"
          />
        </div>
      </div>

      <div className="research-grid">
        {/* Market Explorer */}
        <div className="research-section">
          <h2>Market Explorer</h2>
          <div className="markets-list">
            {filteredMarkets.slice(0, 20).map((market, idx) => (
              <Link
                key={idx}
                to={`/markets/${market.id}`}
                className="market-item"
              >
                <div className="market-header">
                  <span className="market-name">{market.question || market.id}</span>
                  <span className="market-price">${(market.current_price || 0).toFixed(4)}</span>
                </div>
                <div className="market-metrics">
                  <span>Vol: ${(market.volume_24h || 0).toLocaleString()}</span>
                  <span>Liq: ${(market.liquidity || 0).toLocaleString()}</span>
                </div>
              </Link>
            ))}
          </div>
        </div>

        {/* Pattern Analysis */}
        <div className="research-section">
          <h2>Pattern Analysis</h2>
          <div className="patterns-chart">
            <ResponsiveContainer width="100%" height={300}>
              <BarChart data={patterns}>
                <CartesianGrid strokeDasharray="3 3" />
                <XAxis dataKey="type" />
                <YAxis />
                <Tooltip />
                <Bar dataKey="count" fill="#4caf50" name="Occurrences" />
                <Bar dataKey="avgReturn" fill="#2196F3" name="Avg Return" />
              </BarChart>
            </ResponsiveContainer>
          </div>
        </div>

        {/* Correlation Explorer */}
        {correlations.length > 0 && (
          <div className="research-section">
            <h2>Market Correlations</h2>
            <div className="correlations-list">
              {correlations.slice(0, 10).map((corr, idx) => (
                <div key={idx} className="correlation-item">
                  <span className="correlation-pair">
                    {corr.market1.substring(0, 15)}... / {corr.market2.substring(0, 15)}...
                  </span>
                  <span className={`correlation-value ${Math.abs(corr.correlation) > 0.7 ? 'high' : ''}`}>
                    {corr.correlation.toFixed(2)}
                  </span>
                </div>
              ))}
            </div>
          </div>
        )}

        {/* Backtest Browser */}
        <div className="research-section">
          <h2>Backtest Results Browser</h2>
          <div className="backtests-list">
            {backtests.slice(0, 10).map((backtest, idx) => (
              <div
                key={idx}
                className="backtest-item"
                onClick={() => navigate(`/analytics/backtest?backtest_id=${backtest.id}`)}
              >
                <div className="backtest-header">
                  <span className="backtest-strategy">{backtest.strategy_name || 'Unknown'}</span>
                  <span className={`backtest-pnl ${backtest.total_pnl >= 0 ? 'positive' : 'negative'}`}>
                    ${backtest.total_pnl?.toFixed(2) || '0.00'}
                  </span>
                </div>
                <div className="backtest-metrics">
                  <span>Sharpe: {backtest.sharpe_ratio?.toFixed(2) || 'N/A'}</span>
                  <span>Win Rate: {((backtest.win_rate || 0) * 100).toFixed(1)}%</span>
                </div>
              </div>
            ))}
          </div>
        </div>
      </div>
    </div>
  )
}