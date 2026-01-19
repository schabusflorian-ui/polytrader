export interface Market {
  id: string
  slug?: string
  question: string
  description?: string
  category?: string
  status: string
  market_type?: string
  start_date?: string
  end_date?: string
  resolution_date?: string
  resolved_outcome_id?: string
  volume_total?: number
  volume_24h?: number
  liquidity?: number
}

export interface Signal {
  id?: number
  market_id: string
  outcome_id?: string
  direction: string
  strength: number
  source: string
  timestamp: string
  metadata?: Record<string, any>
}

export interface Order {
  id: string
  market_id: string
  outcome_id?: string
  side: string
  order_type: string
  quantity: number
  price?: number
  status: string
  filled_quantity: number
  timestamp: string
  filled_at?: string
}

export interface Trade {
  id: string
  order_id: string
  market_id: string
  outcome_id?: string
  side: string
  quantity: number
  price: number
  fee: number
  timestamp: string
}

export interface Position {
  id: string
  market_id: string
  outcome_id?: string
  quantity: number
  entry_price: number
  current_price?: number
  unrealized_pnl?: number
  realized_pnl?: number
  timestamp: string
  updated_at: string
}
