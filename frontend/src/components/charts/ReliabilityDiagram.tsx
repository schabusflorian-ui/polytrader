import React from 'react'
import {
  ComposedChart,
  Line,
  Bar,
  XAxis,
  YAxis,
  CartesianGrid,
  Tooltip,
  ResponsiveContainer,
  ReferenceLine,
  Legend,
} from 'recharts'
import './ReliabilityDiagram.css'

interface CalibrationPoint {
  bin_start: number
  bin_end: number
  predicted_probability: number
  actual_frequency: number
  count: number
}

interface ReliabilityDiagramProps {
  data: CalibrationPoint[]
  title?: string
  height?: number
  showCount?: boolean
  strategyName?: string
}

/**
 * Reliability Diagram (Calibration Curve)
 *
 * THE critical visualization for probability calibration.
 * Perfect calibration = points along the diagonal.
 *
 * - X-axis: Predicted probability (binned)
 * - Y-axis: Actual frequency of positive outcomes in that bin
 * - Diagonal line: Perfect calibration reference
 * - Bars: Number of predictions in each bin (optional)
 */
export default function ReliabilityDiagram({
  data,
  title = 'Reliability Diagram',
  height = 350,
  showCount = true,
  strategyName,
}: ReliabilityDiagramProps) {
  // Format data for display
  const chartData = data.map((point) => ({
    bin: `${(point.bin_start * 100).toFixed(0)}-${(point.bin_end * 100).toFixed(0)}%`,
    binMid: (point.bin_start + point.bin_end) / 2,
    predicted: point.predicted_probability,
    actual: point.actual_frequency,
    count: point.count,
    // Calculate calibration error for this bin
    error: Math.abs(point.actual_frequency - point.predicted_probability),
  }))

  // Calculate overall metrics
  const totalPredictions = chartData.reduce((sum, d) => sum + d.count, 0)
  const weightedError = chartData.reduce(
    (sum, d) => sum + d.error * d.count,
    0
  ) / (totalPredictions || 1)

  // Determine calibration quality
  const isWellCalibrated = weightedError < 0.05
  const calibrationLabel = isWellCalibrated ? 'Well Calibrated' : 'Needs Improvement'
  const calibrationColor = isWellCalibrated ? '#4caf50' : '#ff9800'

  // Custom tooltip
  const CustomTooltip = ({ active, payload, label }: any) => {
    if (active && payload && payload.length) {
      const data = payload[0].payload
      return (
        <div className="reliability-tooltip">
          <p className="tooltip-title">{label}</p>
          <p>
            <span className="tooltip-label">Predicted:</span>{' '}
            <span className="tooltip-value">{(data.predicted * 100).toFixed(1)}%</span>
          </p>
          <p>
            <span className="tooltip-label">Actual:</span>{' '}
            <span className="tooltip-value">{(data.actual * 100).toFixed(1)}%</span>
          </p>
          <p>
            <span className="tooltip-label">Error:</span>{' '}
            <span className={`tooltip-value ${data.error > 0.05 ? 'error' : 'good'}`}>
              {(data.error * 100).toFixed(1)}%
            </span>
          </p>
          <p>
            <span className="tooltip-label">Predictions:</span>{' '}
            <span className="tooltip-value">{data.count.toLocaleString()}</span>
          </p>
        </div>
      )
    }
    return null
  }

  return (
    <div className="reliability-diagram">
      <div className="reliability-header">
        <h4>{strategyName ? `${title}: ${strategyName}` : title}</h4>
        <span className={`calibration-badge ${isWellCalibrated ? 'good' : 'warning'}`}>
          {calibrationLabel} (ECE: {(weightedError * 100).toFixed(2)}%)
        </span>
      </div>

      <ResponsiveContainer width="100%" height={height}>
        <ComposedChart data={chartData} margin={{ top: 20, right: 30, left: 20, bottom: 20 }}>
          <CartesianGrid strokeDasharray="3 3" opacity={0.3} />
          <XAxis
            dataKey="bin"
            tick={{ fontSize: 11 }}
            label={{ value: 'Predicted Probability', position: 'bottom', offset: 0 }}
          />
          <YAxis
            yAxisId="left"
            domain={[0, 1]}
            tickFormatter={(v) => `${(v * 100).toFixed(0)}%`}
            label={{ value: 'Actual Frequency', angle: -90, position: 'insideLeft' }}
          />
          {showCount && (
            <YAxis
              yAxisId="right"
              orientation="right"
              tickFormatter={(v) => v.toLocaleString()}
              label={{ value: 'Count', angle: 90, position: 'insideRight' }}
            />
          )}
          <Tooltip content={<CustomTooltip />} />
          <Legend />

          {/* Perfect calibration reference line (diagonal) */}
          <ReferenceLine
            yAxisId="left"
            segment={[
              { x: '0-10%', y: 0.05 },
              { x: '90-100%', y: 0.95 },
            ]}
            stroke="#888"
            strokeDasharray="5 5"
            label={{ value: 'Perfect', position: 'insideTopRight', fill: '#888' }}
          />

          {/* Prediction count bars */}
          {showCount && (
            <Bar
              yAxisId="right"
              dataKey="count"
              fill="#e3f2fd"
              opacity={0.5}
              name="Predictions"
            />
          )}

          {/* Actual frequency line */}
          <Line
            yAxisId="left"
            type="monotone"
            dataKey="actual"
            stroke="#2196f3"
            strokeWidth={3}
            dot={{ r: 6, fill: '#2196f3' }}
            activeDot={{ r: 8 }}
            name="Actual"
          />

          {/* Predicted probability line (for reference) */}
          <Line
            yAxisId="left"
            type="monotone"
            dataKey="predicted"
            stroke="#9e9e9e"
            strokeWidth={2}
            strokeDasharray="5 5"
            dot={false}
            name="Predicted (Perfect)"
          />
        </ComposedChart>
      </ResponsiveContainer>

      <div className="reliability-summary">
        <div className="summary-item">
          <span className="summary-label">Total Predictions</span>
          <span className="summary-value">{totalPredictions.toLocaleString()}</span>
        </div>
        <div className="summary-item">
          <span className="summary-label">Avg Calibration Error</span>
          <span className={`summary-value ${weightedError > 0.05 ? 'error' : 'good'}`}>
            {(weightedError * 100).toFixed(2)}%
          </span>
        </div>
      </div>
    </div>
  )
}
