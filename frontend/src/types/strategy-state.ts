export interface StrategyState {
  id: number
  strategy_name: string
  strategy_version: string
  state_data: Record<string, any>
  state_version: string
  created_at: string
  updated_at: string
}

export interface SaveStateRequest {
  strategy_version: string
  state_data: Record<string, any>
  state_version?: string
}
