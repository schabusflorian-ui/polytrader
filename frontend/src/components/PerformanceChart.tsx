import React from 'react'
import { LineChart, Line, XAxis, YAxis, CartesianGrid, Tooltip, Legend, ResponsiveContainer } from 'recharts'

interface PerformanceChartProps {
  data: Array<{ name: string; value: number }>
  title?: string
}

export default function PerformanceChart({ data, title }: PerformanceChartProps) {
  if (data.length === 0) {
    return <div className="loading">No data available for chart</div>
  }

  return (
    <div className="card">
      {title && <h2>{title}</h2>}
      <ResponsiveContainer width="100%" height={300}>
        <LineChart data={data}>
          <CartesianGrid strokeDasharray="3 3" />
          <XAxis dataKey="name" />
          <YAxis />
          <Tooltip />
          <Legend />
          <Line type="monotone" dataKey="value" stroke="#0066cc" strokeWidth={2} />
        </LineChart>
      </ResponsiveContainer>
    </div>
  )
}
