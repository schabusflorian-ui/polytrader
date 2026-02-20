import { useMemo } from 'react'
import {
  ComposedChart,
  Area,
  XAxis,
  YAxis,
  CartesianGrid,
  Tooltip,
  ResponsiveContainer,
  Legend,
  ReferenceLine,
} from 'recharts'
import './EquityCurve.css'

interface EquityDataPoint {
  date: string
  pnl?: number
  cumulative_pnl?: number
  equity?: number
}

interface EquityCurveProps {
  data: EquityDataPoint[]
  title?: string
  height?: number
  showDrawdown?: boolean
  showDailyPnL?: boolean
  initialCapital?: number
  strategyName?: string
  color?: string
}

/**
 * Equity Curve with Drawdown
 *
 * Professional P&L visualization showing:
 * - Cumulative equity curve
 * - Underwater equity (drawdown) as shaded area
 * - Daily P&L bars (optional)
 * - Key statistics
 */
export default function EquityCurve({
  data,
  title = 'Equity Curve',
  height = 400,
  showDrawdown = true,
  showDailyPnL = false,
  initialCapital = 10000,
  strategyName,
  color = '#4caf50',
}: EquityCurveProps) {
  // Silence unused prop warning (for future implementation)
  void showDailyPnL

  // Process data and calculate drawdown
  const processedData = useMemo(() => {
    if (!data || data.length === 0) return []

    let runningPnL = 0
    let peakEquity = initialCapital

    return data.map((point) => {
      const pnl = point.pnl || 0
      runningPnL += pnl
      const equity = point.equity || point.cumulative_pnl || runningPnL
      const currentEquity = initialCapital + equity

      // Track peak and calculate drawdown
      if (currentEquity > peakEquity) {
        peakEquity = currentEquity
      }
      const drawdown = ((peakEquity - currentEquity) / peakEquity) * 100
      const drawdownDollars = peakEquity - currentEquity

      return {
        date: point.date,
        equity: currentEquity,
        pnl: pnl,
        cumPnL: equity,
        drawdown: -drawdown, // Negative for display below axis
        drawdownDollars: -drawdownDollars,
        peak: peakEquity,
      }
    })
  }, [data, initialCapital])

  // Calculate statistics
  const stats = useMemo(() => {
    if (!processedData || processedData.length === 0) return null

    const finalEquity = processedData[processedData.length - 1]?.equity || initialCapital
    const totalReturn = ((finalEquity - initialCapital) / initialCapital) * 100
    const maxDrawdown = Math.min(...processedData.map((d) => d.drawdown))
    const maxDrawdownDollars = Math.min(...processedData.map((d) => d.drawdownDollars))

    // Calculate current drawdown
    const currentDrawdown = processedData[processedData.length - 1]?.drawdown || 0

    // Find peak date
    const peakIndex = processedData.findIndex((d) => d.equity === processedData[processedData.length - 1]?.peak)
    const daysSincePeak = processedData.length - 1 - peakIndex

    // Win rate (days)
    const winningDays = processedData.filter((d) => d.pnl > 0).length
    const winRate = (winningDays / processedData.length) * 100

    return {
      finalEquity,
      totalReturn,
      maxDrawdown: Math.abs(maxDrawdown),
      maxDrawdownDollars: Math.abs(maxDrawdownDollars),
      currentDrawdown: Math.abs(currentDrawdown),
      daysSincePeak,
      winRate,
      tradingDays: processedData.length,
    }
  }, [processedData, initialCapital])

  // Custom tooltip
  const CustomTooltip = ({ active, payload, label }: any) => {
    if (active && payload && payload.length) {
      const d = payload[0].payload
      return (
        <div className="equity-tooltip">
          <p className="tooltip-date">{label}</p>
          <p>
            <span className="tooltip-label">Equity:</span>{' '}
            <span className="tooltip-value">${d.equity?.toLocaleString(undefined, { minimumFractionDigits: 2 })}</span>
          </p>
          <p>
            <span className="tooltip-label">Daily P&L:</span>{' '}
            <span className={`tooltip-value ${d.pnl >= 0 ? 'positive' : 'negative'}`}>
              ${d.pnl?.toLocaleString(undefined, { minimumFractionDigits: 2 })}
            </span>
          </p>
          <p>
            <span className="tooltip-label">Drawdown:</span>{' '}
            <span className="tooltip-value negative">
              {Math.abs(d.drawdown).toFixed(2)}%
            </span>
          </p>
        </div>
      )
    }
    return null
  }

  if (!data || data.length === 0) {
    return (
      <div className="equity-curve empty">
        <h4>{title}</h4>
        <p>No data available</p>
      </div>
    )
  }

  return (
    <div className="equity-curve">
      <div className="equity-header">
        <h4>{strategyName ? `${title}: ${strategyName}` : title}</h4>
        {stats && (
          <div className="equity-badges">
            <span className={`badge ${stats.totalReturn >= 0 ? 'positive' : 'negative'}`}>
              {stats.totalReturn >= 0 ? '+' : ''}{stats.totalReturn.toFixed(2)}% Total
            </span>
            <span className="badge warning">
              {stats.maxDrawdown.toFixed(2)}% Max DD
            </span>
          </div>
        )}
      </div>

      <ResponsiveContainer width="100%" height={height}>
        <ComposedChart data={processedData} margin={{ top: 20, right: 30, left: 20, bottom: 20 }}>
          <defs>
            <linearGradient id="equityGradient" x1="0" y1="0" x2="0" y2="1">
              <stop offset="5%" stopColor={color} stopOpacity={0.3} />
              <stop offset="95%" stopColor={color} stopOpacity={0} />
            </linearGradient>
            <linearGradient id="drawdownGradient" x1="0" y1="1" x2="0" y2="0">
              <stop offset="5%" stopColor="#f44336" stopOpacity={0.3} />
              <stop offset="95%" stopColor="#f44336" stopOpacity={0} />
            </linearGradient>
          </defs>

          <CartesianGrid strokeDasharray="3 3" opacity={0.3} />
          <XAxis dataKey="date" tick={{ fontSize: 11 }} />
          <YAxis
            yAxisId="left"
            tickFormatter={(v) => `$${(v / 1000).toFixed(0)}k`}
            domain={['auto', 'auto']}
          />
          {showDrawdown && (
            <YAxis
              yAxisId="right"
              orientation="right"
              tickFormatter={(v) => `${Math.abs(v).toFixed(0)}%`}
              domain={['auto', 0]}
            />
          )}
          <Tooltip content={<CustomTooltip />} />
          <Legend />

          {/* Initial capital reference */}
          <ReferenceLine
            yAxisId="left"
            y={initialCapital}
            stroke="#888"
            strokeDasharray="5 5"
            label={{ value: 'Initial', position: 'right', fill: '#888' }}
          />

          {/* Drawdown area */}
          {showDrawdown && (
            <Area
              yAxisId="right"
              type="monotone"
              dataKey="drawdown"
              stroke="#f44336"
              fill="url(#drawdownGradient)"
              name="Drawdown %"
            />
          )}

          {/* Equity line */}
          <Area
            yAxisId="left"
            type="monotone"
            dataKey="equity"
            stroke={color}
            strokeWidth={2}
            fill="url(#equityGradient)"
            name="Equity"
          />
        </ComposedChart>
      </ResponsiveContainer>

      {stats && (
        <div className="equity-summary">
          <div className="summary-item">
            <span className="summary-label">Final Equity</span>
            <span className={`summary-value ${stats.totalReturn >= 0 ? 'positive' : 'negative'}`}>
              ${stats.finalEquity.toLocaleString(undefined, { minimumFractionDigits: 2 })}
            </span>
          </div>
          <div className="summary-item">
            <span className="summary-label">Total Return</span>
            <span className={`summary-value ${stats.totalReturn >= 0 ? 'positive' : 'negative'}`}>
              {stats.totalReturn >= 0 ? '+' : ''}{stats.totalReturn.toFixed(2)}%
            </span>
          </div>
          <div className="summary-item">
            <span className="summary-label">Max Drawdown</span>
            <span className="summary-value negative">
              -{stats.maxDrawdown.toFixed(2)}%
            </span>
          </div>
          <div className="summary-item">
            <span className="summary-label">Current DD</span>
            <span className={`summary-value ${stats.currentDrawdown > 10 ? 'negative' : ''}`}>
              -{stats.currentDrawdown.toFixed(2)}%
            </span>
          </div>
          <div className="summary-item">
            <span className="summary-label">Days Since Peak</span>
            <span className="summary-value">
              {stats.daysSincePeak}
            </span>
          </div>
          <div className="summary-item">
            <span className="summary-label">Win Rate (Days)</span>
            <span className={`summary-value ${stats.winRate >= 50 ? 'positive' : 'negative'}`}>
              {stats.winRate.toFixed(1)}%
            </span>
          </div>
        </div>
      )}
    </div>
  )
}
