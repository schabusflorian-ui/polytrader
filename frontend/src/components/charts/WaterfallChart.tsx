import React from 'react'
import { BarChart, Bar, XAxis, YAxis, CartesianGrid, Tooltip, ResponsiveContainer, Cell } from 'recharts'
import './WaterfallChart.css'

interface WaterfallData {
  category: string
  value: number
  cumulative?: number
}

interface WaterfallChartProps {
  data: WaterfallData[]
  title?: string
}

export default function WaterfallChart({ data, title }: WaterfallChartProps) {
  // Calculate cumulative values
  const processedData = data.map((item, index) => {
    const prevCumulative = index > 0 ? processedData[index - 1].cumulative || 0 : 0
    return {
      ...item,
      cumulative: prevCumulative + item.value,
      start: prevCumulative,
      end: prevCumulative + item.value,
    }
  })

  return (
    <div className="waterfall-chart">
      {title && <h3>{title}</h3>}
      <ResponsiveContainer width="100%" height={300}>
        <BarChart data={processedData}>
          <CartesianGrid strokeDasharray="3 3" />
          <XAxis dataKey="category" angle={-45} textAnchor="end" height={100} />
          <YAxis />
          <Tooltip formatter={(value: number) => `$${value.toLocaleString(undefined, { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`} />
          <Bar dataKey="value">
            {processedData.map((entry, index) => (
              <Cell
                key={`cell-${index}`}
                fill={entry.value >= 0 ? '#28a745' : '#f44336'}
              />
            ))}
          </Bar>
        </BarChart>
      </ResponsiveContainer>
    </div>
  )
}