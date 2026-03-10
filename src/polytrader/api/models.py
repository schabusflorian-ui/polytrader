"""
Pydantic response models for API endpoints.
"""

from datetime import datetime
from decimal import Decimal
from typing import Any, Optional

from pydantic import BaseModel, Field


class StrategyResponse(BaseModel):
    """Strategy information response."""

    name: str
    version: str
    is_stateful: bool
    description: Optional[str] = None
    tags: list[str] = Field(default_factory=list)


class PerformanceMetrics(BaseModel):
    """Strategy performance metrics."""

    strategy_name: Optional[str] = None
    total_signals: int = 0
    total_trades: int = 0
    profitable_trades: int = 0
    total_pnl: Decimal = Decimal("0")
    win_rate: float = 0.0
    average_pnl: Decimal = Decimal("0")
    last_signal_time: Optional[datetime] = None
    last_trade_time: Optional[datetime] = None


class HealthMetrics(BaseModel):
    """Strategy health metrics."""

    strategy_name: Optional[str] = None
    status: str = "healthy"  # healthy, degraded, unhealthy, circuit_open
    total_executions: int = 0
    error_count: int = 0
    success_count: int = 0
    average_latency_ms: float = 0.0
    last_error_time: Optional[datetime] = None
    last_success_time: Optional[datetime] = None
    circuit_breaker_opened_at: Optional[datetime] = None


class StrategyDetailResponse(BaseModel):
    """Detailed strategy response with performance and health."""

    name: str
    version: str
    is_stateful: bool
    description: Optional[str] = None
    tags: list[str] = Field(default_factory=list)
    performance: Optional[PerformanceMetrics] = None
    health: Optional[HealthMetrics] = None


class MarketResponse(BaseModel):
    """Market information response."""

    id: str
    slug: Optional[str] = None
    question: str
    description: Optional[str] = None
    category: Optional[str] = None
    status: str
    market_type: Optional[str] = None
    start_date: Optional[datetime] = None
    end_date: Optional[datetime] = None
    resolution_date: Optional[datetime] = None
    resolved_outcome_id: Optional[str] = None
    volume_total: Optional[float] = None
    volume_24h: Optional[float] = None
    liquidity: Optional[float] = None


class SignalResponse(BaseModel):
    """Signal information response."""

    id: Optional[int] = None
    market_id: Optional[str] = None  # Optional to align with core model
    outcome_id: Optional[str] = None
    direction: str  # LONG, SHORT
    strength: float
    source: str
    timestamp: datetime
    metadata: Optional[dict[str, Any]] = None


class OrderResponse(BaseModel):
    """Order information response."""

    id: Optional[str] = None  # Optional for new orders that haven't been assigned an ID yet
    market_id: Optional[str] = None  # Optional to align with core model
    outcome_id: Optional[str] = None
    side: str  # BUY, SELL
    order_type: str  # LIMIT, MARKET
    quantity: Decimal
    price: Optional[Decimal] = None
    status: str
    filled_quantity: Decimal = Decimal("0")
    error_message: Optional[str] = None
    timestamp: datetime
    filled_at: Optional[datetime] = None


class TradeResponse(BaseModel):
    """Trade information response."""

    id: Optional[str] = None
    order_id: Optional[str] = None
    market_id: Optional[str] = None  # Optional to align with core model
    outcome_id: Optional[str] = None
    side: str
    quantity: Decimal
    price: Decimal
    fee: Decimal
    timestamp: datetime


class PositionResponse(BaseModel):
    """Position information response."""

    id: Optional[str] = None
    market_id: Optional[str] = None  # Optional to align with core model
    outcome_id: Optional[str] = None
    quantity: Decimal
    entry_price: Decimal
    current_price: Optional[Decimal] = None
    unrealized_pnl: Optional[Decimal] = None
    realized_pnl: Optional[Decimal] = None
    timestamp: datetime
    updated_at: datetime


class StrategyResultResponse(BaseModel):
    """Strategy result response."""

    id: int
    strategy_name: str
    market_id: Optional[str] = None
    outcome_id: Optional[str] = None
    signals_generated: int
    confidence: float
    market_conditions: Optional[dict[str, Any]] = None
    metadata: Optional[dict[str, Any]] = None
    execution_latency_ms: float
    timestamp: datetime


class TestStrategyRequest(BaseModel):
    """Request to test a strategy."""

    strategy_name: str
    market_id: str
    config: Optional[dict[str, Any]] = None


class TestStrategyResponse(BaseModel):
    """Response from strategy test."""

    strategy_name: str
    market_id: str
    result: dict[str, Any]
    signals: list[SignalResponse]
    execution_time_ms: float


class TestSignalGenerationRequest(BaseModel):
    """Request to test signal generation."""

    market_ids: list[str]
    strategy_names: list[str]
    config: Optional[dict[str, Any]] = None


class TestSignalGenerationResponse(BaseModel):
    """Response from signal generation test."""

    results: list[StrategyResultResponse]
    execution_time_ms: float


class TestTradePlanningRequest(BaseModel):
    """Request to test trade planning."""

    account_equity: Decimal
    max_trades: int = 10
    min_signal_strength: float = 0.6
    market_filters: Optional[dict[str, Any]] = None


class TestTradePlanningResponse(BaseModel):
    """Response from trade planning test."""

    orders: list[OrderResponse]
    execution_time_ms: float


class AlertResponse(BaseModel):
    """Alert information response."""

    id: int
    severity: str  # critical, warning, info
    title: str
    message: str
    strategy_name: Optional[str] = None
    component: Optional[str] = None
    alert_rule: Optional[str] = None
    metadata: Optional[dict[str, Any]] = None
    acknowledged: bool = False
    acknowledged_at: Optional[str] = None
    resolved: bool = False
    resolved_at: Optional[str] = None
    created_at: str


class AccountResponse(BaseModel):
    """Account information response."""

    account_id: str
    equity: float
    cash: float
    margin_used: float
    margin_available: float
    unrealized_pnl: float
    realized_pnl: float
    updated_at: datetime


class StrategyStateResponse(BaseModel):
    """Strategy state information response."""

    id: int
    strategy_name: str
    strategy_version: str
    state_data: dict[str, Any]
    state_version: str
    created_at: datetime
    updated_at: datetime


class OrderbookSignalsResponse(BaseModel):
    """Orderbook microstructure signals response."""
    
    market_id: str
    outcome_id: str
    timestamp: datetime
    
    # Spread metrics
    spread_pct: float
    spread_percentile: Optional[float] = None
    
    # Depth metrics
    imbalance_ratio: float
    total_depth: float
    depth_concentration: Optional[float] = None
    
    # Flow metrics
    buy_pressure: float
    sell_pressure: float
    net_flow: float
    flow_momentum: Optional[float] = None
    
    # Informed trading
    informed_score: float
    large_order_count: int
    whale_direction: Optional[str] = None
    
    # Slippage estimates
    slippage_100: Optional[float] = None
    slippage_1000: Optional[float] = None
    
    # Combined signal
    signal_strength: float
    confidence: float


class ICAnalysisResponse(BaseModel):
    """IC (Information Coefficient) analysis response."""
    
    strategy_name: str
    ic: float
    ic_pvalue: float
    num_signals: int
    time_period_days: int
    mean_return: float
    win_rate: float
    sharpe_ratio: float
    status: str
    timestamp: Optional[datetime] = None


class RollingICDataPoint(BaseModel):
    """Rolling IC data point."""
    
    date: datetime
    ic: float
    num_signals: int
    win_rate: float


class ICStrategySummaryResponse(BaseModel):
    """Summary of IC metrics for all strategies."""
    
    strategies: list[ICAnalysisResponse]
    total_strategies: int
    strong_count: int
    weak_count: int
    negative_count: int
    analysis_timestamp: datetime


class SignalEvaluationResponse(BaseModel):
    """Signal evaluation response."""
    
    signal_id: str
    strategy_name: str
    market_id: str
    timestamp: datetime
    
    # Edge metrics
    strategy_probability: float
    market_price: float
    true_edge: float
    is_value_bet: bool
    
    # Kelly sizing
    kelly_fraction: Optional[float] = None
    calibrated_probability: Optional[float] = None
    
    # Risk metrics
    tail_risk_impact: Optional[float] = None
    
    # Recommendation
    recommended_action: str
    confidence_score: float
    recommended_position_size: Optional[float] = None
    
    # Metadata
    evaluation_metadata: dict


class SignalEvaluationSummaryResponse(BaseModel):
    """Summary of recent signal evaluations."""
    
    evaluations: list[SignalEvaluationResponse]
    total_count: int
    take_count: int
    skip_count: int
    reduce_count: int
    avg_edge: float
    avg_confidence: float
