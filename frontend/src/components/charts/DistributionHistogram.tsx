import React, { useMemo } from 'react'
import {
  BarChart,
  Bar,
  XAxis,
  YAxis,
  CartesianGrid,
  Tooltip,
  ResponsiveContainer,
  Cell,
  ReferenceLine,
} from 'recharts'
import './DistributionHistogram.css'

interface DistributionHistogramProps {
  data: number[]
  title?: string
  height?: number
  bins?: number
  xLabel?: string
  yLabel?: string
  showMean?: boolean
  showMedian?: boolean
  positiveColor?: string
  negativeColor?: string
  formatValue?: (value: number) => string
}

/**
 * Distribution Histogram
 *
 * Displays the distribution of values (e.g., CLV percentages)
 * with automatic binning and color-coding for positive/negative.
 */
export default function DistributionHistogram({
  data,
  title = 'Distribution',
  height = 300,
  bins = 20,
  xLabel = 'Value',
  yLabel = 'Frequency',
  showMean = true,
  showMedian = true,
  positiveColor = '#4caf50',
  negativeColor = '#f44336',
  formatValue = (v) => v.toFixed(2),
}: DistributionHistogramProps) {
  // Calculate histogram bins
  const histogramData = useMemo(() => {
    if (!data || data.length === 0) return []

    const min = Math.min(...data)
    const max = Math.max(...data)
    const range = max - min || 1
    const binWidth = range / bins

    // Initialize bins
    const binCounts: { binStart: number; binEnd: number; count: number; midpoint: number }[] = []
    for (let i = 0; i < bins; i++) {
      const binStart = min + i * binWidth
      const binEnd = min + (i + 1) * binWidth
      binCounts.push({
        binStart,
        binEnd,
        midpoint: (binStart + binEnd) / 2,
        count: 0,
      })
    }

    // Count values in each bin
    data.forEach((value) => {
      const binIndex = Math.min(Math.floor((value - min) / binWidth), bins - 1)
      if (binIndex >= 0 && binIndex < bins) {
        binCounts[binIndex].count++
      }
    })

    return binCounts.map((bin) => ({
      ...bin,
      label: formatValue(bin.midpoint),
      percentage: (bin.count / data.length) * 100,
      isPositive: bin.midpoint >= 0,
    }))
  }, [data, bins, formatValue])

  // Calculate statistics
  const stats = useMemo(() => {
    if (!data || data.length === 0) return null

    const sorted = [...data].sort((a, b) => a - b)
    const sum = data.reduce((a, b) => a + b, 0)
    const mean = sum / data.length
    const median = sorted.length % 2 === 0
      ? (sorted[sorted.length / 2 - 1] + sorted[sorted.length / 2]) / 2
      : sorted[Math.floor(sorted.length / 2)]
    const positiveCount = data.filter((v) => v >= 0).length
    const positiveRate = (positiveCount / data.length) * 100

    return { mean, median, positiveRate, count: data.length }
  }, [data])

  // Custom tooltip
  const CustomTooltip = ({ active, payload }: any) => {
    if (active && payload && payload.length) {
      const d = payload[0].payload
      return (
        <div className="histogram-tooltip">
          <p className="tooltip-range">
            {formatValue(d.binStart)} to {formatValue(d.binEnd)}
          </p>
          <p>
            <span className="tooltip-label">Count:</span>{' '}
            <span className="tooltip-value">{d.count.toLocaleString()}</span>
          </p>
          <p>
            <span className="tooltip-label">Percentage:</span>{' '}
            <span className="tooltip-value">{d.percentage.toFixed(1)}%</span>
          </p>
        </div>
      )
    }
    return null
  }

  if (!data || data.length === 0) {
    return (
      <div className="distribution-histogram empty">
        <h4>{title}</h4>
        <p>No data available</p>
      </div>
    )
  }

  return (
    <div className="distribution-histogram">
      <div className="histogram-header">
        <h4>{title}</h4>
        {stats && (
          <div className="histogram-stats">
            <span className={`stat positive-rate ${stats.positiveRate >= 50 ? 'good' : 'warning'}`}>
              {stats.positiveRate.toFixed(1)}% positive
            </span>
          </div>
        )}
      </div>

      <ResponsiveContainer width="100%" height={height}>
        <BarChart data={histogramData} margin={{ top: 20, right: 30, left: 20, bottom: 30 }}>
          <CartesianGrid strokeDasharray="3 3" opacity={0.3} />
          <XAxis
            dataKey="label"
            tick={{ fontSize: 10 }}
            interval="preserveStartEnd"
            label={{ value: xLabel, position: 'bottom', offset: 10 }}
          />
          <YAxis
            label={{ value: yLabel, angle: -90, position: 'insideLeft' }}
          />
          <Tooltip content={<CustomTooltip />} />

          {/* Reference line at zero */}
          <ReferenceLine x={0} stroke="#888" strokeDasharray="3 3" />

          {/* Mean reference line */}
          {showMean && stats && (
            <ReferenceLine
              x={formatValue(stats.mean)}
              stroke="#2196f3"
              strokeWidth={2}
              label={{ value: `Mean: ${formatValue(stats.mean)}`, position: 'top', fill: '#2196f3' }}
            />
          )}

          {/* Median reference line */}
          {showMedian && stats && (
            <ReferenceLine
              x={formatValue(stats.median)}
              stroke="#9c27b0"
              strokeWidth={2}
              strokeDasharray="5 5"
              label={{ value: `Median: ${formatValue(stats.median)}`, position: 'top', fill: '#9c27b0' }}
            />
          )}

          <Bar dataKey="count" name="Frequency">
            {histogramData.map((entry, index) => (
              <Cell
                key={`cell-${index}`}
                fill={entry.isPositive ? positiveColor : negativeColor}
                opacity={0.8}
              />
            ))}
          </Bar>
        </BarChart>
      </ResponsiveContainer>

      {stats && (
        <div className="histogram-summary">
          <div className="summary-item">
            <span className="summary-label">Count</span>
            <span className="summary-value">{stats.count.toLocaleString()}</span>
          </div>
          <div className="summary-item">
            <span className="summary-label">Mean</span>
            <span className={`summary-value ${stats.mean >= 0 ? 'positive' : 'negative'}`}>
              {formatValue(stats.mean)}
            </span>
          </div>
          <div className="summary-item">
            <span className="summary-label">Median</span>
            <span className={`summary-value ${stats.median >= 0 ? 'positive' : 'negative'}`}>
              {formatValue(stats.median)}
            </span>
          </div>
          <div className="summary-item">
            <span className="summary-label">Positive Rate</span>
            <span className={`summary-value ${stats.positiveRate >= 50 ? 'positive' : 'negative'}`}>
              {stats.positiveRate.toFixed(1)}%
            </span>
          </div>
        </div>
      )}
    </div>
  )
}
