import { useState, useEffect } from 'react'
import { api } from '../services/api'

function PortfolioMonitor() {
  const [summary, setSummary] = useState<any>(null)
  const [positions, setPositions] = useState<any[]>([])
  const [loading, setLoading] = useState(true)

  useEffect(() => {
    loadPortfolioData()
    const interval = setInterval(loadPortfolioData, 30000) // Refresh every 30s
    return () => clearInterval(interval)
  }, [])

  const loadPortfolioData = async () => {
    try {
      const [summaryData, positionsData] = await Promise.all([
        api.getPortfolioSummary(),
        api.getActivePositions(),
      ])
      setSummary(summaryData)
      setPositions(positionsData)
    } catch (err) {
      console.error(err)
    } finally {
      setLoading(false)
    }
  }

  if (loading) return <div className="page"><h1>Portfolio Monitor</h1><p>Loading...</p></div>

  return (
    <div className="page">
      <h1>💼 Live Portfolio Monitor</h1>
      <p className="subtitle">Real-time position tracking and correlation analysis</p>

      {summary && (
        <>
          <div className="card">
            <h3>Portfolio Summary</h3>
            <div className="metric-grid">
              <div className="metric-card">
                <div className="metric-label">Total Positions</div>
                <div className="metric-value">{summary.total_positions}</div>
              </div>
              <div className="metric-card">
                <div className="metric-label">Total Value</div>
                <div className="metric-value">${summary.total_position_value.toFixed(2)}</div>
              </div>
              <div className="metric-card">
                <div className="metric-label">Unrealized P&L</div>
                <div className={`metric-value ${summary.total_unrealized_pnl >= 0 ? 'positive' : 'negative'}`}>
                  ${summary.total_unrealized_pnl.toFixed(2)}
                </div>
              </div>
            </div>
          </div>

          {summary.by_strategy && Object.keys(summary.by_strategy).length > 0 && (
            <div className="card">
              <h3>Positions by Strategy</h3>
              <table>
                <thead><tr><th>Strategy</th><th>Positions</th><th>Total Value</th><th>Unrealized P&L</th></tr></thead>
                <tbody>
                  {Object.entries(summary.by_strategy).map(([name, data]: [string, any]) => (
                    <tr key={name}>
                      <td>{name}</td>
                      <td>{data.count}</td>
                      <td>${data.total_value.toFixed(2)}</td>
                      <td className={data.unrealized_pnl >= 0 ? 'positive' : 'negative'}>${data.unrealized_pnl.toFixed(2)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </>
      )}

      {positions.length > 0 && (
        <div className="card">
          <h3>Active Positions ({positions.length})</h3>
          <div style={{ maxHeight: '500px', overflowY: 'auto' }}>
            <table>
              <thead>
                <tr>
                  <th>Position ID</th>
                  <th>Strategy</th>
                  <th>Size</th>
                  <th>Entry Price</th>
                  <th>Current Price</th>
                  <th>Unrealized P&L</th>
                  <th>Opened</th>
                </tr>
              </thead>
              <tbody>
                {positions.map((pos) => (
                  <tr key={pos.position_id}>
                    <td style={{ fontSize: '0.85em' }}>{pos.position_id.substring(0, 8)}...</td>
                    <td>{pos.strategy_name || 'N/A'}</td>
                    <td>${pos.position_size.toFixed(2)}</td>
                    <td>{pos.entry_price.toFixed(3)}</td>
                    <td>{pos.current_price?.toFixed(3) || 'N/A'}</td>
                    <td className={pos.unrealized_pnl >= 0 ? 'positive' : 'negative'}>
                      ${pos.unrealized_pnl?.toFixed(2) || '0.00'}
                    </td>
                    <td style={{ fontSize: '0.85em' }}>{new Date(pos.opened_at).toLocaleString()}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}
    </div>
  )
}

export default PortfolioMonitor
