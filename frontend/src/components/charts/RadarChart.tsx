import React from 'react'
import { RadarChart as RechartsRadarChart, PolarGrid, PolarAngleAxis, PolarRadiusAxis, Radar, ResponsiveContainer, Legend, Tooltip } from 'recharts'
import './RadarChart.css'

interface RadarData {
  metric: string
  value: number
}

interface RadarChartProps {
  data: RadarData[]
  title?: string
  maxValue?: number
}

export default function RadarChart({ data, title, maxValue = 1 }: RadarChartProps) {
  return (
    <div className="radar-chart">
      {title && <h3>{title}</h3>}
      <ResponsiveContainer width="100%" height={400}>
        <RechartsRadarChart data={data}>
          <PolarGrid />
          <PolarAngleAxis dataKey="metric" />
          <PolarRadiusAxis angle={90} domain={[0, maxValue]} />
          <Radar
            name="Value"
            dataKey="value"
            stroke="#4caf50"
            fill="#4caf50"
            fillOpacity={0.3}
          />
          <Tooltip />
          <Legend />
        </RechartsRadarChart>
      </ResponsiveContainer>
    </div>
  )
}