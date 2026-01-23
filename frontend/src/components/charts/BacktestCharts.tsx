import React from 'react'
import { LineChart, Line, AreaChart, Area, BarChart, Bar, XAxis, YAxis, CartesianGrid, Tooltip, ResponsiveContainer, ComposedChart } from 'recharts'
import './BacktestCharts.css'

interface BacktestData {
  date: string
  equity: number
  drawdown: number
  sharpe?: number
  trades?: number
}

interface BacktestChartsProps {
  data: BacktestData[]
  title?: string
}

export default function BacktestCharts({ data, title }: BacktestChartsProps) {
  return (
    <div className="backtest-charts">
      {title && <h3>{title}</h3>}
      
      {/* Equity Curve with Drawdown */}
      <div className="chart-container">
        <h4>Equity Curve & Drawdown</h4>
        <ResponsiveContainer width="100%" height={400}>
          <ComposedChart data={data}>
            <defs>
              <linearGradient id="equityGradient" x1="0" y1="0" x2="0" y2="1">
                <stop offset="5%" stopColor="#4caf50" stopOpacity={0.3}/>
                <stop offset="95%" stopColor="#4caf50" stopOpacity={0}/>
              </linearGradient>
              <linearGradient id="drawdownGradient" x1="0" y1="0" x2="0" y2="1">
                <stop offset="5%" stopColor="#f44336" stopOpacity={0.3}/>
                <stop offset="95%" stopColor="#f44336" stopOpacity={0}/>
              </linearGradient>
            </defs>
            <CartesianGrid strokeDasharray="3 3" />
            <XAxis dataKey="date" />
            <YAxis yAxisId="left" />
            <YAxis yAxisId="right" orientation="right" />
            <Tooltip />
            <Area
              yAxisId="left"
              type="monotone"
              dataKey="equity"
              stroke="#4caf50"
              fillOpacity={1}
              fill="url(#equityGradient)"
              name="Equity"
            />
            <Area
              yAxisId="right"
              type="monotone"
              dataKey="drawdown"
              stroke="#f44336"
              fillOpacity={1}
              fill="url(#drawdownGradient)"
              name="Drawdown"
            />
          </ComposedChart>
        </ResponsiveContainer>
      </div>

      {/* Rolling Metrics */}
      {data.some(d => d.sharpe !== undefined) && (
        <div className="chart-container">
          <h4>Rolling Sharpe Ratio</h4>
          <ResponsiveContainer width="100%" height={300}>
            <LineChart data={data}>
              <CartesianGrid strokeDasharray="3 3" />
              <XAxis dataKey="date" />
              <YAxis />
              <Tooltip />
              <Line type="monotone" dataKey="sharpe" stroke="#2196F3" strokeWidth={2} name="Sharpe Ratio" />
            </LineChart>
          </ResponsiveContainer>
        </div>
      )}

      {/* Trade Distribution */}
      {data.some(d => d.trades !== undefined) && (
        <div className="chart-container">
          <h4>Trade Distribution</h4>
          <ResponsiveContainer width="100%" height={300}>
            <BarChart data={data}>
              <CartesianGrid strokeDasharray="3 3" />
              <XAxis dataKey="date" />
              <YAxis />
              <Tooltip />
              <Bar dataKey="trades" fill="#4caf50" name="Trades" />
            </BarChart>
          </ResponsiveContainer>
        </div>
      )}
    </div>
  )
}