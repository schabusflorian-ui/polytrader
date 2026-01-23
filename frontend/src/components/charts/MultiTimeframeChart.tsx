import React, { useState } from 'react'
import { LineChart, Line, AreaChart, Area, XAxis, YAxis, CartesianGrid, Tooltip, ResponsiveContainer } from 'recharts'
import './MultiTimeframeChart.css'

interface ChartData {
  timestamp: string | number
  price: number
  volume?: number
}

interface MultiTimeframeChartProps {
  data: ChartData[]
  timeframes?: string[]
  showVolume?: boolean
  showIndicators?: boolean
}

export default function MultiTimeframeChart({
  data,
  timeframes = ['1m', '5m', '1h', '1d'],
  showVolume = false,
  showIndicators = false,
}: MultiTimeframeChartProps) {
  const [selectedTimeframe, setSelectedTimeframe] = useState(timeframes[0])
  const [showIndicatorsState, setShowIndicatorsState] = useState(showIndicators)

  // Aggregate data based on selected timeframe
  const aggregatedData = React.useMemo(() => {
    // In real implementation, this would aggregate based on timeframe
    return data
  }, [data, selectedTimeframe])

  return (
    <div className="multi-timeframe-chart">
      <div className="chart-controls">
        <div className="timeframe-selector">
          {timeframes.map(tf => (
            <button
              key={tf}
              className={`timeframe-btn ${selectedTimeframe === tf ? 'active' : ''}`}
              onClick={() => setSelectedTimeframe(tf)}
            >
              {tf}
            </button>
          ))}
        </div>
        <div className="chart-options">
          {showVolume && (
            <label>
              <input
                type="checkbox"
                checked={showIndicatorsState}
                onChange={e => setShowIndicatorsState(e.target.checked)}
              />
              Show Indicators
            </label>
          )}
        </div>
      </div>

      <div className="chart-container">
        <ResponsiveContainer width="100%" height={400}>
          <AreaChart data={aggregatedData}>
            <defs>
              <linearGradient id="priceGradient" x1="0" y1="0" x2="0" y2="1">
                <stop offset="5%" stopColor="#4caf50" stopOpacity={0.3}/>
                <stop offset="95%" stopColor="#4caf50" stopOpacity={0}/>
              </linearGradient>
            </defs>
            <CartesianGrid strokeDasharray="3 3" />
            <XAxis dataKey="timestamp" />
            <YAxis yAxisId="left" />
            {showVolume && <YAxis yAxisId="right" orientation="right" />}
            <Tooltip formatter={(value: number) => `$${value.toFixed(4)}`} />
            <Area
              yAxisId="left"
              type="monotone"
              dataKey="price"
              stroke="#4caf50"
              fillOpacity={1}
              fill="url(#priceGradient)"
            />
            {showIndicatorsState && (
              <>
                <Line
                  yAxisId="left"
                  type="monotone"
                  dataKey="sma20"
                  stroke="#2196F3"
                  strokeDasharray="5 5"
                  name="SMA 20"
                />
                <Line
                  yAxisId="left"
                  type="monotone"
                  dataKey="sma50"
                  stroke="#FF9800"
                  strokeDasharray="5 5"
                  name="SMA 50"
                />
              </>
            )}
          </AreaChart>
        </ResponsiveContainer>
      </div>
    </div>
  )
}