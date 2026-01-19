export interface Strategy {
  name: string
  version: string
  is_stateful: boolean
  description?: string
  tags: string[]
}

export interface PerformanceMetrics {
  total_signals: number
  total_trades: number
  profitable_trades: number
  total_pnl: number
  win_rate: number
  average_pnl: number
  last_signal_time?: string
  last_trade_time?: string
}

export interface HealthMetrics {
  status: 'healthy' | 'degraded' | 'unhealthy' | 'circuit_open'
  total_executions: number
  error_count: number
  success_count: number
  average_latency_ms: number
  last_error_time?: string
  last_success_time?: string
  circuit_breaker_opened_at?: string
}

export interface StrategyDetail extends Strategy {
  performance?: PerformanceMetrics
  health?: HealthMetrics
}
