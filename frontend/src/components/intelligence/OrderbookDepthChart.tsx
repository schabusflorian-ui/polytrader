import { BarChart, Bar, XAxis, YAxis, CartesianGrid, Tooltip, ResponsiveContainer, ReferenceLine } from 'recharts'
import './OrderbookDepthChart.css'

interface OrderbookData {
  bids: Array<{ price: number, size: number }>
  asks: Array<{ price: number, size: number }>
  spread: number
  mid_price: number
  imbalance_ratio?: number
  informed_trading_score?: number
}

interface OrderbookDepthChartProps {
  data: OrderbookData | null
  loading?: boolean
}

export default function OrderbookDepthChart({ data, loading }: OrderbookDepthChartProps) {
  if (loading) {
    return (
      <div className="orderbook-depth-chart loading">
        <h3>📊 Orderbook Depth</h3>
        <p>Loading orderbook...</p>
      </div>
    )
  }

  if (!data || (!data.bids?.length && !data.asks?.length)) {
    return (
      <div className="orderbook-depth-chart empty">
        <h3>📊 Orderbook Depth</h3>
        <p>No orderbook data available</p>
      </div>
    )
  }

  // Prepare depth chart data
  const prepareDepthData = () => {
    const chartData: Array<{ price: number, bidDepth: number, askDepth: number }> = []
    
    // Aggregate bids (cumulative)
    let bidCumulative = 0
    const bids = [...(data.bids || [])].sort((a, b) => b.price - a.price).slice(0, 10)
    bids.forEach(bid => {
      bidCumulative += bid.size
      chartData.push({ price: bid.price, bidDepth: bidCumulative, askDepth: 0 })
    })
    
    // Aggregate asks (cumulative)
    let askCumulative = 0
    const asks = [...(data.asks || [])].sort((a, b) => a.price - b.price).slice(0, 10)
    asks.forEach(ask => {
      askCumulative += ask.size
      const existing = chartData.find(d => d.price === ask.price)
      if (existing) {
        existing.askDepth = askCumulative
      } else {
        chartData.push({ price: ask.price, bidDepth: 0, askDepth: askCumulative })
      }
    })
    
    return chartData.sort((a, b) => a.price - b.price)
  }

  const chartData = prepareDepthData()
  const spreadPercent = (data.spread * 100).toFixed(2)
  const imbalance = data.imbalance_ratio || 0
  const imbalancePercent = (Math.abs(imbalance) * 100).toFixed(1)
  const imbalanceDirection = imbalance > 0 ? 'BUY' : 'SELL'

  return (
    <div className="orderbook-depth-chart">
      <h3>📊 Orderbook Depth</h3>

      {/* Metrics Row */}
      <div className="orderbook-metrics">
        <div className="orderbook-metric">
          <span className="metric-label">Spread</span>
          <span className="metric-value">{spreadPercent}%</span>
        </div>

        <div className="orderbook-metric">
          <span className="metric-label">Mid Price</span>
          <span className="metric-value">{(data.mid_price * 100).toFixed(1)}¢</span>
        </div>

        {data.imbalance_ratio !== undefined && (
          <div className="orderbook-metric">
            <span className="metric-label">Imbalance</span>
            <span 
              className={`metric-value ${imbalance > 0 ? 'positive' : 'negative'}`}
              style={{ color: imbalance > 0 ? '#28a745' : '#dc3545' }}
            >
              {imbalancePercent}% {imbalanceDirection}
            </span>
          </div>
        )}

        {data.informed_trading_score !== undefined && (
          <div className="orderbook-metric">
            <span className="metric-label">Informed Score</span>
            <span className="metric-value">
              {(data.informed_trading_score * 100).toFixed(0)}%
            </span>
          </div>
        )}
      </div>

      {/* Depth Chart */}
      <div className="depth-chart-container">
        <ResponsiveContainer width="100%" height={250}>
          <BarChart data={chartData}>
            <CartesianGrid strokeDasharray="3 3" />
            <XAxis 
              dataKey="price" 
              tickFormatter={(value) => `${(value * 100).toFixed(0)}¢`}
              fontSize={12}
            />
            <YAxis 
              label={{ value: 'Cumulative Size', angle: -90, position: 'insideLeft' }}
              fontSize={12}
            />
            <Tooltip 
              formatter={(value: number) => value.toFixed(2)}
              labelFormatter={(label) => `Price: ${(label * 100).toFixed(1)}¢`}
            />
            <ReferenceLine 
              x={data.mid_price} 
              stroke="#666" 
              strokeDasharray="3 3" 
              label={{ value: 'Mid', position: 'top', fontSize: 10 }}
            />
            <Bar dataKey="bidDepth" fill="#28a745" name="Bids" />
            <Bar dataKey="askDepth" fill="#dc3545" name="Asks" />
          </BarChart>
        </ResponsiveContainer>
      </div>

      {/* Legend */}
      <div className="chart-legend">
        <div className="legend-item">
          <span className="legend-color bid"></span>
          <span>Bids (Buy Orders)</span>
        </div>
        <div className="legend-item">
          <span className="legend-color ask"></span>
          <span>Asks (Sell Orders)</span>
        </div>
      </div>
    </div>
  )
}
