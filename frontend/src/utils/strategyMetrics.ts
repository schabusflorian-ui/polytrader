/**
 * Utility functions for strategy metrics calculations and formatting
 */

/**
 * Calculate Sharpe Ratio from returns
 */
export function calculateSharpeRatio(returns: number[], riskFreeRate: number = 0): number {
  if (returns.length === 0) return 0

  const mean = returns.reduce((a, b) => a + b, 0) / returns.length
  const variance =
    returns.reduce((sum, r) => sum + Math.pow(r - mean, 2), 0) / returns.length
  const stdDev = Math.sqrt(variance)

  if (stdDev === 0) return 0

  return (mean - riskFreeRate) / stdDev
}

/**
 * Calculate max drawdown from equity curve
 */
export function calculateMaxDrawdown(equityCurve: number[]): number {
  if (equityCurve.length === 0) return 0

  let maxDrawdown = 0
  let peak = equityCurve[0]

  for (const value of equityCurve) {
    if (value > peak) {
      peak = value
    }
    const drawdown = (peak - value) / peak
    if (drawdown > maxDrawdown) {
      maxDrawdown = drawdown
    }
  }

  return maxDrawdown
}

/**
 * Format large numbers (1200 -> "$1.2K", 1500000 -> "$1.5M")
 */
export function formatCurrency(value: number, decimals: number = 1): string {
  const absValue = Math.abs(value)
  const sign = value < 0 ? '-' : ''

  if (absValue >= 1e9) {
    return `${sign}$${(absValue / 1e9).toFixed(decimals)}B`
  }
  if (absValue >= 1e6) {
    return `${sign}$${(absValue / 1e6).toFixed(decimals)}M`
  }
  if (absValue >= 1e3) {
    return `${sign}$${(absValue / 1e3).toFixed(decimals)}K`
  }
  return `${sign}$${absValue.toFixed(2)}`
}

/**
 * Calculate win rate
 */
export function calculateWinRate(profitable: number, total: number): number {
  if (total === 0) return 0
  return (profitable / total) * 100
}

/**
 * Determine health status color
 */
export function getHealthStatusColor(status: string): string {
  switch (status) {
    case 'healthy':
      return '#22c55e' // green
    case 'degraded':
      return '#eab308' // yellow
    case 'unhealthy':
      return '#ef4444' // red
    case 'circuit_open':
      return '#9ca3af' // gray
    default:
      return '#6b7280' // default gray
  }
}

/**
 * Get health status icon/emoji
 */
export function getHealthStatusIcon(status: string): string {
  switch (status) {
    case 'healthy':
      return '●'
    case 'degraded':
      return '⚠'
    case 'unhealthy':
      return '✕'
    case 'circuit_open':
      return '○'
    default:
      return '?'
  }
}

/**
 * Format percentage
 */
export function formatPercentage(value: number, decimals: number = 1): string {
  return `${value.toFixed(decimals)}%`
}

/**
 * Format milliseconds to human readable
 */
export function formatLatency(ms: number): string {
  if (ms < 1) return `${(ms * 1000).toFixed(0)}μs`
  if (ms < 1000) return `${ms.toFixed(0)}ms`
  return `${(ms / 1000).toFixed(2)}s`
}

/**
 * Calculate error rate
 */
export function calculateErrorRate(errors: number, total: number): number {
  if (total === 0) return 0
  return (errors / total) * 100
}

/**
 * Format time ago (e.g., "2 mins ago", "3 hours ago")
 */
export function formatTimeAgo(timestamp: string): string {
  const now = new Date()
  const then = new Date(timestamp)
  const seconds = Math.floor((now.getTime() - then.getTime()) / 1000)

  if (seconds < 60) return `${seconds} secs ago`
  if (seconds < 3600) return `${Math.floor(seconds / 60)} mins ago`
  if (seconds < 86400) return `${Math.floor(seconds / 3600)} hours ago`
  return `${Math.floor(seconds / 86400)} days ago`
}

/**
 * Calculate health score (0-100)
 */
export function calculateHealthScore(
  errorRate: number,
  avgLatency: number,
  maxLatency: number = 1000
): number {
  // Error rate component (0-50 points)
  const errorScore = Math.max(0, 50 - errorRate * 5)

  // Latency component (0-50 points)
  const latencyScore = Math.max(0, 50 * (1 - avgLatency / maxLatency))

  return Math.min(100, errorScore + latencyScore)
}
