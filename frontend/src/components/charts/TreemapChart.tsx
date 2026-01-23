import React from 'react'
import { Treemap, ResponsiveContainer, Tooltip } from 'recharts'
import './TreemapChart.css'

interface TreemapData {
  name: string
  value: number
  children?: TreemapData[]
}

interface TreemapChartProps {
  data: TreemapData[]
  title?: string
}

export default function TreemapChart({ data, title }: TreemapChartProps) {
  return (
    <div className="treemap-chart">
      {title && <h3>{title}</h3>}
      <ResponsiveContainer width="100%" height={400}>
        <Treemap
          data={data}
          dataKey="value"
          ratio={4/3}
          stroke="#fff"
          fill="#8884d8"
        >
          <Tooltip formatter={(value: number) => `$${value.toLocaleString()}`} />
        </Treemap>
      </ResponsiveContainer>
    </div>
  )
}