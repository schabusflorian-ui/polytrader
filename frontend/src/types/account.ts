export interface Account {
  account_id: string
  equity: number
  cash: number
  margin_used: number
  margin_available: number
  unrealized_pnl: number
  realized_pnl: number
  updated_at: string
}

export interface CreateAccountRequest {
  account_id: string
  initial_cash: number
}

export interface UpdateAccountRequest {
  equity?: number
  cash?: number
  margin_used?: number
  margin_available?: number
  unrealized_pnl?: number
  realized_pnl?: number
}
