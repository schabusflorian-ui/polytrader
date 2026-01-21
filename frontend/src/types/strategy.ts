/**
 * Type definitions for strategy management system
 */

export interface StrategyPerformance {
  strategy_name: string
  total_signals: number
  total_trades: number
  profitable_trades: number
  total_pnl: number
  win_rate: number
  average_pnl: number
  sharpe_ratio?: number
  max_drawdown?: number
  last_signal_time?: string
  last_trade_time?: string
}

export interface StrategyHealth {
  strategy_name: string
  status: 'healthy' | 'degraded' | 'unhealthy' | 'circuit_open'
  total_executions: number
  error_count: number
  success_count: number
  average_latency_ms: number
  last_error_time?: string
  last_success_time?: string
  circuit_breaker_opened_at?: string
}

export interface StrategyTimeSeriesPoint {
  timestamp: string
  win_rate: number
  pnl: number
  sharpe_ratio?: number
  signals_count: number
}

export interface SignalLifecycle {
  signal_id: number
  strategy_name: string
  market_id: string
  direction: string
  strength: number
  timestamp: string
  trade_id?: number
  trade_outcome?: 'win' | 'loss' | 'pending'
  pnl?: number
}

export interface ExecutionTimelinePoint {
  timestamp: string
  execution_time_ms: number
  success: boolean
  error_message?: string
  signals_generated: number
}

export interface RegimePerformance {
  regime: string
  win_rate: number
  total_trades: number
  total_pnl: number
  avg_pnl: number
}

export interface SignalQualityMetrics {
  strategy_name: string
  total_signals: number
  signals_with_trades: number
  signal_to_trade_rate: number
  winning_signals: number
  losing_signals: number
  precision: number
  avg_confidence: number
  avg_win_rate: number
}

export interface StrategyComparisonItem {
  strategy_name: string
  win_rate: number
  total_pnl: number
  total_signals: number
  total_trades: number
  avg_latency_ms: number
  status: string
}

export interface LiveStatus {
  strategy_name: string
  status: string
  active_signals: number
  active_positions: number
  last_execution?: string
  circuit_breaker_active: boolean
  current_pnl: number
  health_score: number
}

export interface RiskLimits {
  max_position_size?: number
  max_daily_loss?: number
  max_concurrent_signals?: number
  max_leverage?: number
}

export interface ControlActionResponse {
  success: boolean
  strategy_name: string
  action: string
  timestamp: string
  message: string
  previous_state?: any
  new_state?: any
}
