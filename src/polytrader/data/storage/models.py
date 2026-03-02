"""
SQLAlchemy models for database tables.

These models map to the database schema and provide ORM functionality.
"""

from __future__ import annotations

from datetime import datetime, timezone
from decimal import Decimal

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Column,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.dialects.postgresql import ARRAY, JSONB, UUID
from sqlalchemy.orm import declarative_base, relationship

Base = declarative_base()


class MarketModel(Base):
    """SQLAlchemy model for markets table."""

    __tablename__ = "markets"

    id = Column(String(255), primary_key=True)
    slug = Column(String(255), unique=True, nullable=True)
    question = Column(Text, nullable=False)
    description = Column(Text, nullable=True)
    category = Column(String(255), nullable=True)
    status = Column(String(50), nullable=False, default="open")
    market_type = Column(String(50), nullable=True)
    condition_id = Column(String(255), nullable=True, index=True)  # Ethereum address for OHLCV matching
    start_date = Column(DateTime(timezone=True), nullable=True)
    end_date = Column(DateTime(timezone=True), nullable=True)
    resolution_date = Column(DateTime(timezone=True), nullable=True)
    resolved_outcome_id = Column(String(255), ForeignKey("outcomes.id"), nullable=True)
    volume_total = Column(Numeric(20, 8), default=0)
    volume_24h = Column(Numeric(20, 8), default=0)
    liquidity = Column(Numeric(20, 8), default=0)
    created_at = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))
    updated_at = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), onupdate=lambda: datetime.now(timezone.utc))

    # Relationships
    outcomes = relationship(
        "OutcomeModel",
        back_populates="market",
        cascade="all, delete-orphan",
        primaryjoin="MarketModel.id == OutcomeModel.market_id",  # Explicit join condition
    )
    # Use lazy="noload" to prevent MissingGreenlet errors in async contexts
    resolved_outcome = relationship("OutcomeModel", foreign_keys=[resolved_outcome_id], lazy="noload")

    # Constraints
    __table_args__ = (
        CheckConstraint(
            "end_date IS NULL OR start_date IS NULL OR end_date > start_date",
            name="check_market_dates"
        ),
        CheckConstraint(
            "resolution_date IS NULL OR end_date IS NULL OR resolution_date >= end_date",
            name="check_market_resolution_date"
        ),
    )


class MarketAliasModel(Base):
    """SQLAlchemy model for market_aliases table. Maps alternate IDs to canonical markets.id."""

    __tablename__ = "market_aliases"

    canonical_market_id = Column(String(255), ForeignKey("markets.id", ondelete="CASCADE"), nullable=False)
    alias_id = Column(String(255), primary_key=True)
    alias_type = Column(String(32), nullable=True)
    created_at = Column(DateTime(timezone=True), nullable=False, server_default=text("CURRENT_TIMESTAMP"))


class OutcomeModel(Base):
    """SQLAlchemy model for outcomes table."""

    __tablename__ = "outcomes"

    id = Column(String(255), primary_key=True)
    market_id = Column(String(255), ForeignKey("markets.id", ondelete="CASCADE"), nullable=False)
    name = Column(String(255), nullable=False)
    clob_token_id = Column(String(255), nullable=True)
    price = Column(Numeric(5, 4), default=0)
    resolved_price = Column(Numeric(5, 4), nullable=True)
    is_winning = Column(Boolean, nullable=True)
    created_at = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))
    updated_at = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), onupdate=lambda: datetime.now(timezone.utc))

    # Relationships - use lazy="noload" to prevent MissingGreenlet errors in async contexts
    # When loading outcomes via Market.outcomes, we already have the market
    market = relationship(
        "MarketModel",
        back_populates="outcomes",
        primaryjoin="OutcomeModel.market_id == MarketModel.id",  # Explicit join condition
        lazy="noload",
    )

    # Constraints
    __table_args__ = (
        UniqueConstraint("market_id", "name", name="uq_outcomes_market_name"),
        Index("idx_outcomes_market_id", "market_id"),  # Standalone FK index
        CheckConstraint("price >= 0 AND price <= 1", name="check_outcome_price_range"),
        CheckConstraint(
            "resolved_price IS NULL OR (resolved_price >= 0 AND resolved_price <= 1)",
            name="check_outcome_resolved_price_range"
        ),
    )


class OrderbookSnapshotModel(Base):
    """SQLAlchemy model for orderbook_snapshots table."""

    __tablename__ = "orderbook_snapshots"

    id = Column(Integer, primary_key=True, autoincrement=True)
    market_id = Column(String(255), ForeignKey("markets.id", ondelete="CASCADE"), nullable=False)
    outcome_id = Column(String(255), ForeignKey("outcomes.id", ondelete="CASCADE"), nullable=False)
    timestamp = Column(DateTime(timezone=True), nullable=False)
    best_bid_price = Column(Numeric(5, 4), nullable=True)
    best_bid_size = Column(Numeric(20, 8), nullable=True)
    best_ask_price = Column(Numeric(5, 4), nullable=True)
    best_ask_size = Column(Numeric(20, 8), nullable=True)
    midpoint = Column(Numeric(5, 4), nullable=True)
    spread = Column(Numeric(5, 4), nullable=True)
    bids = Column(JSONB, nullable=True)
    asks = Column(JSONB, nullable=True)
    created_at = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))

    # Indexes (defined in migration, but can add here for documentation)
    __table_args__ = (
        Index("idx_orderbook_snapshots_market_outcome_timestamp", "market_id", "outcome_id", "timestamp"),
        Index("idx_orderbook_snapshots_outcome_id", "outcome_id"),  # Standalone FK index
        CheckConstraint(
            "(best_bid_price IS NULL OR (best_bid_price >= 0 AND best_bid_price <= 1)) AND "
            "(best_ask_price IS NULL OR (best_ask_price >= 0 AND best_ask_price <= 1)) AND "
            "(midpoint IS NULL OR (midpoint >= 0 AND midpoint <= 1))",
            name="check_orderbook_price_range"
        ),
        CheckConstraint("spread IS NULL OR spread >= 0", name="check_orderbook_spread"),
    )

    @property
    def imbalance_ratio(self) -> float | None:
        """Calculate bid/ask imbalance ratio from orderbook levels.

        Returns:
            Ratio of total bid depth to total ask depth.
            > 1.0 means more buy pressure, < 1.0 means more sell pressure.
            Returns None if data is unavailable.
        """
        try:
            bid_total = 0.0
            ask_total = 0.0

            if self.bids:
                for level in self.bids:
                    size = level.get("size") or level.get("s") or 0
                    bid_total += float(size)

            if self.asks:
                for level in self.asks:
                    size = level.get("size") or level.get("s") or 0
                    ask_total += float(size)

            if ask_total > 0:
                return bid_total / ask_total
            return None
        except (TypeError, ValueError):
            return None

    @property
    def bid_depth(self) -> float:
        """Calculate total bid depth from orderbook levels.

        Returns:
            Total bid depth as sum of all bid sizes.
        """
        try:
            total = 0.0
            if self.bids:
                for level in self.bids:
                    size = level.get("size") or level.get("s") or 0
                    total += float(size)
            return total
        except (TypeError, ValueError):
            return 0.0

    @property
    def ask_depth(self) -> float:
        """Calculate total ask depth from orderbook levels.

        Returns:
            Total ask depth as sum of all ask sizes.
        """
        try:
            total = 0.0
            if self.asks:
                for level in self.asks:
                    size = level.get("size") or level.get("s") or 0
                    total += float(size)
            return total
        except (TypeError, ValueError):
            return 0.0

    @property
    def total_depth(self) -> float:
        """Calculate total orderbook depth (bids + asks).

        Returns:
            Total depth as sum of all bid and ask sizes.
        """
        return self.bid_depth + self.ask_depth


class OHLCVBarModel(Base):
    """SQLAlchemy model for ohlcv_bars table."""

    __tablename__ = "ohlcv_bars"

    id = Column(Integer, primary_key=True, autoincrement=True)
    symbol = Column(String(255), nullable=True)  # Legacy
    market_id = Column(String(255), ForeignKey("markets.id", ondelete="CASCADE"), nullable=True)
    outcome_id = Column(String(255), ForeignKey("outcomes.id", ondelete="CASCADE"), nullable=True)
    timestamp = Column(DateTime(timezone=True), nullable=False)
    timeframe = Column(String(50), nullable=False)
    open = Column(Numeric(20, 8), nullable=False)
    high = Column(Numeric(20, 8), nullable=False)
    low = Column(Numeric(20, 8), nullable=False)
    close = Column(Numeric(20, 8), nullable=False)
    volume = Column(Numeric(20, 8), default=0)
    created_at = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))

    # Constraints
    __table_args__ = (
        UniqueConstraint(
            "market_id", "outcome_id", "timestamp", "timeframe",
            name="uq_ohlcv_bars_market_outcome_time",
        ),
        CheckConstraint(
            "(symbol IS NOT NULL AND market_id IS NULL AND outcome_id IS NULL) OR "
            "(symbol IS NULL AND market_id IS NOT NULL AND outcome_id IS NOT NULL)",
            name="check_identifier",
        ),
        Index("idx_ohlcv_bars_market_outcome_timeframe_timestamp", "market_id", "outcome_id", "timeframe", "timestamp"),
        Index("idx_ohlcv_bars_outcome_id", "outcome_id"),  # Standalone FK index
        CheckConstraint("open > 0 AND high > 0 AND low > 0 AND close > 0", name="check_ohlcv_positive_prices"),
        CheckConstraint(
            "high >= low AND high >= open AND high >= close AND low <= open AND low <= close",
            name="check_ohlcv_consistency"
        ),
        CheckConstraint("volume >= 0", name="check_ohlcv_volume"),
    )


class OrderModel(Base):
    """SQLAlchemy model for orders table."""

    __tablename__ = "orders"

    id = Column(String(255), primary_key=True)
    symbol = Column(String(255), nullable=True)  # Legacy
    market_id = Column(String(255), ForeignKey("markets.id", ondelete="CASCADE"), nullable=True)
    outcome_id = Column(String(255), ForeignKey("outcomes.id", ondelete="CASCADE"), nullable=True)
    side = Column(String(10), nullable=False)  # 'BUY' or 'SELL'
    order_type = Column(String(20), nullable=False)
    quantity = Column(Numeric(20, 8), nullable=False)
    price = Column(Numeric(20, 8), nullable=True)
    status = Column(String(50), nullable=False, default="PENDING")
    created_at = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))
    filled_quantity = Column(Numeric(20, 8), default=0)
    filled_price = Column(Numeric(20, 8), nullable=True)
    broker_order_id = Column(String(255), nullable=True)
    error_message = Column(Text, nullable=True)
    strategy_id = Column(String(255), nullable=True, index=True)  # Strategy/agent that created order
    filled_at = Column(DateTime(timezone=True), nullable=True)  # Execution telemetry: time of fill

    # Constraints
    __table_args__ = (
        CheckConstraint(
            "(symbol IS NOT NULL AND market_id IS NULL AND outcome_id IS NULL) OR "
            "(symbol IS NULL AND market_id IS NOT NULL AND outcome_id IS NOT NULL)",
            name="check_order_identifier",
        ),
        Index("idx_orders_market_outcome_status", "market_id", "outcome_id", "status", "created_at"),
        Index("idx_orders_outcome_id_fk", "outcome_id"),  # Standalone FK index
        CheckConstraint("price IS NULL OR price > 0", name="check_order_price_positive"),
        CheckConstraint("quantity > 0", name="check_order_quantity_positive"),
    )


class PositionModel(Base):
    """SQLAlchemy model for positions table."""

    __tablename__ = "positions"

    id = Column(Integer, primary_key=True, autoincrement=True)
    symbol = Column(String(255), nullable=True)  # Legacy
    market_id = Column(String(255), ForeignKey("markets.id", ondelete="CASCADE"), nullable=True)
    outcome_id = Column(String(255), ForeignKey("outcomes.id", ondelete="CASCADE"), nullable=True)
    quantity = Column(Numeric(20, 8), default=0)
    outcome_token_quantity = Column(Numeric(20, 8), nullable=True)  # For Polymarket
    entry_price = Column(Numeric(20, 8), nullable=True)
    current_price = Column(Numeric(20, 8), nullable=True)
    updated_at = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), onupdate=lambda: datetime.now(timezone.utc))
    strategy_id = Column(String(255), nullable=True, index=True)  # Strategy/agent that opened position

    # Constraints
    __table_args__ = (
        CheckConstraint(
            "(symbol IS NOT NULL AND market_id IS NULL AND outcome_id IS NULL) OR "
            "(symbol IS NULL AND market_id IS NOT NULL AND outcome_id IS NOT NULL)",
            name="check_position_identifier",
        ),
        Index("idx_positions_market_id_fk", "market_id"),  # Standalone FK index
        Index("idx_positions_outcome_id_fk", "outcome_id"),  # Standalone FK index
    )


class TradeModel(Base):
    """SQLAlchemy model for trades table."""

    __tablename__ = "trades"

    id = Column(String(255), primary_key=True)
    order_id = Column(String(255), nullable=False)
    symbol = Column(String(255), nullable=True)  # Legacy
    market_id = Column(String(255), ForeignKey("markets.id", ondelete="CASCADE"), nullable=True)
    outcome_id = Column(String(255), ForeignKey("outcomes.id", ondelete="CASCADE"), nullable=True)
    side = Column(String(10), nullable=False)
    quantity = Column(Numeric(20, 8), nullable=False)
    price = Column(Numeric(20, 8), nullable=False)
    fee = Column(Numeric(20, 8), default=0)
    timestamp = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))
    broker_trade_id = Column(String(255), nullable=True)
    strategy_id = Column(String(255), nullable=True, index=True)  # Strategy/agent that executed trade
    # Execution telemetry (nullable — populated when slippage tracker is active)
    expected_price = Column(Numeric(20, 8), nullable=True)
    slippage_bps = Column(Float, nullable=True)

    # Constraints
    __table_args__ = (
        CheckConstraint(
            "(symbol IS NOT NULL AND market_id IS NULL AND outcome_id IS NULL) OR "
            "(symbol IS NULL AND market_id IS NOT NULL AND outcome_id IS NOT NULL)",
            name="check_trade_identifier",
        ),
        Index("idx_trades_market_outcome_timestamp", "market_id", "outcome_id", "timestamp"),
        Index("idx_trades_order_id", "order_id"),
        Index("idx_trades_outcome_id", "outcome_id"),  # Standalone FK index
        CheckConstraint("price > 0", name="check_trade_price_positive"),
        CheckConstraint("quantity > 0", name="check_trade_quantity_positive"),
    )


class SignalModel(Base):
    """SQLAlchemy model for signals table."""

    __tablename__ = "signals"

    id = Column(Integer, primary_key=True, autoincrement=True)
    symbol = Column(String(255), nullable=True)  # Legacy
    market_id = Column(String(255), ForeignKey("markets.id", ondelete="CASCADE"), nullable=True)
    outcome_id = Column(String(255), ForeignKey("outcomes.id", ondelete="CASCADE"), nullable=True)
    outcome_direction = Column(String(50), nullable=True)  # For Polymarket
    direction = Column(Integer, nullable=False)  # 1 (LONG), -1 (SHORT), 0 (NEUTRAL)
    strength = Column(Numeric(3, 2), nullable=False)  # 0.00 to 1.00
    timestamp = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))
    source = Column(String(255), nullable=True)
    signal_metadata = Column(JSONB, name="metadata", nullable=True)  # Column name is 'metadata' in DB
    # Time bucket for deduplication (configurable via signal_dedup_bucket_minutes)
    signal_bucket = Column(DateTime(timezone=True), nullable=False)

    # Constraints
    __table_args__ = (
        CheckConstraint(
            "(symbol IS NOT NULL AND market_id IS NULL AND outcome_id IS NULL) OR "
            "(symbol IS NULL AND market_id IS NOT NULL AND outcome_id IS NOT NULL)",
            name="check_signal_identifier",
        ),
        # Unique constraint for deduplication: one signal per market/outcome/source per bucket
        UniqueConstraint(
            "market_id", "outcome_id", "source", "signal_bucket",
            name="uq_signals_market_outcome_source_bucket",
        ),
        Index("idx_signals_market_outcome_timestamp", "market_id", "outcome_id", "timestamp"),
        Index("idx_signals_outcome_id", "outcome_id"),  # Standalone FK index
        Index("idx_signals_bucket", "signal_bucket"),
        Index("idx_signals_market_source_bucket", "market_id", "source", "signal_bucket"),
    )


class StrategyPerformanceModel(Base):
    """SQLAlchemy model for strategy performance metrics."""

    __tablename__ = "strategy_performance"

    strategy_name = Column(String(255), primary_key=True)
    total_signals = Column(Integer, default=0, nullable=False)
    total_trades = Column(Integer, default=0, nullable=False)
    profitable_trades = Column(Integer, default=0, nullable=False)
    total_pnl = Column(Numeric(20, 8), default=0, nullable=False)
    win_rate = Column(Numeric(5, 4), default=0, nullable=False)
    average_pnl = Column(Numeric(20, 8), default=0, nullable=False)
    last_signal_time = Column(DateTime(timezone=True), nullable=True)
    last_trade_time = Column(DateTime(timezone=True), nullable=True)
    performance_by_condition = Column(JSONB, nullable=True)  # Market condition breakdown
    created_at = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))
    updated_at = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), onupdate=lambda: datetime.now(timezone.utc))

    # Indexes for querying
    __table_args__ = (
        Index("idx_strategy_performance_win_rate", "win_rate"),
        Index("idx_strategy_performance_total_pnl", "total_pnl"),
    )


class StrategyHealthModel(Base):
    """SQLAlchemy model for strategy health metrics."""

    __tablename__ = "strategy_health"

    strategy_name = Column(String(255), primary_key=True)
    status = Column(String(50), nullable=False, default="healthy")  # healthy, degraded, unhealthy, circuit_open
    total_executions = Column(Integer, default=0, nullable=False)
    error_count = Column(Integer, default=0, nullable=False)
    success_count = Column(Integer, default=0, nullable=False)
    average_latency_ms = Column(Numeric(10, 2), default=0, nullable=False)
    last_error_time = Column(DateTime(timezone=True), nullable=True)
    last_success_time = Column(DateTime(timezone=True), nullable=True)
    circuit_breaker_opened_at = Column(DateTime(timezone=True), nullable=True)
    created_at = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))
    updated_at = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), onupdate=lambda: datetime.now(timezone.utc))

    # Indexes for querying
    __table_args__ = (
        Index("idx_strategy_health_status", "status"),
        Index("idx_strategy_health_latency", "average_latency_ms"),
    )


class StrategyResultModel(Base):
    """SQLAlchemy model for strategy execution results."""

    __tablename__ = "strategy_results"

    id = Column(Integer, primary_key=True, autoincrement=True)
    strategy_name = Column(String(255), nullable=False, index=True)
    market_id = Column(String(255), ForeignKey("markets.id", ondelete="CASCADE"), nullable=True, index=True)
    outcome_id = Column(String(255), ForeignKey("outcomes.id", ondelete="CASCADE"), nullable=True)
    signals_generated = Column(Integer, default=0, nullable=False)
    confidence = Column(Numeric(5, 4), nullable=False)
    market_conditions = Column(JSONB, nullable=True)
    result_metadata = Column(JSONB, name="metadata", nullable=True)  # Column name is 'metadata' in DB
    execution_latency_ms = Column(Numeric(10, 2), nullable=False)
    timestamp = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), nullable=False, index=True)

    # Indexes for common queries
    __table_args__ = (
        Index("idx_strategy_results_strategy_timestamp", "strategy_name", "timestamp"),
        Index("idx_strategy_results_market_timestamp", "market_id", "timestamp"),
        Index("idx_strategy_results_confidence", "confidence"),
    )


class StrategyExecutionModel(Base):
    """SQLAlchemy model for strategy execution history."""

    __tablename__ = "strategy_executions"

    id = Column(Integer, primary_key=True, autoincrement=True)
    strategy_name = Column(String(255), nullable=False, index=True)
    market_id = Column(String(255), ForeignKey("markets.id", ondelete="CASCADE"), nullable=True, index=True)
    outcome_id = Column(String(255), ForeignKey("outcomes.id", ondelete="CASCADE"), nullable=True)
    execution_time_ms = Column(Numeric(10, 2), nullable=False)
    success = Column(Boolean, nullable=False, default=True)
    error_message = Column(Text, nullable=True)
    error_type = Column(String(255), nullable=True)
    signals_generated = Column(Integer, default=0, nullable=False)
    timestamp = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), nullable=False, index=True)

    # Indexes for common queries
    __table_args__ = (
        Index("idx_strategy_executions_strategy_timestamp", "strategy_name", "timestamp"),
        Index("idx_strategy_executions_success", "success"),
        Index("idx_strategy_executions_market_timestamp", "market_id", "timestamp"),
    )


class KellyBetSizingHistoryModel(Base):
    """SQLAlchemy model for Kelly bet sizing history."""

    __tablename__ = "kelly_bet_sizing_history"

    id = Column(Integer, primary_key=True, autoincrement=True)
    bet_id = Column(String(255), nullable=False)  # market_id + outcome_id
    market_id = Column(String(255), ForeignKey("markets.id", ondelete="CASCADE"), nullable=False)
    outcome_id = Column(String(255), ForeignKey("outcomes.id", ondelete="CASCADE"), nullable=False)
    timestamp = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), nullable=False)
    
    # Inputs
    raw_probability = Column(Numeric(5, 4), nullable=False)
    calibrated_probability = Column(Numeric(5, 4), nullable=False)
    uncertainty = Column(Numeric(5, 4), nullable=False)
    strategy_confidence = Column(Numeric(3, 2), nullable=False)
    entry_price = Column(Numeric(20, 8), nullable=False)
    account_equity = Column(Numeric(20, 8), nullable=False)
    
    # Outputs
    kelly_fraction_full = Column(Numeric(5, 4), nullable=False)
    kelly_fraction_scaled = Column(Numeric(5, 4), nullable=False)
    kelly_fraction_final = Column(Numeric(5, 4), nullable=False)
    recommended_size = Column(Numeric(20, 8), nullable=False)
    
    # Additional data
    calculation_method = Column(String(50), nullable=False)
    risk_metrics = Column(JSONB, nullable=True)
    warnings = Column(JSONB, nullable=True)
    calibration_method = Column(String(50), nullable=True)
    
    # Constraints
    __table_args__ = (
        Index("idx_kelly_history_bet_timestamp", "bet_id", "timestamp"),
        Index("idx_kelly_history_market_outcome", "market_id", "outcome_id"),
    )


class KellyCorrelationCacheModel(Base):
    """SQLAlchemy model for Kelly correlation cache."""

    __tablename__ = "kelly_correlation_cache"

    id = Column(Integer, primary_key=True, autoincrement=True)
    bet_id_1 = Column(String(255), nullable=False)
    bet_id_2 = Column(String(255), nullable=False)
    correlation = Column(Numeric(5, 4), nullable=False)  # -1.0 to 1.0
    last_updated = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), nullable=False)
    correlation_metadata = Column(JSONB, name="metadata", nullable=True)  # Additional correlation metadata, column name is 'metadata' in DB
    
    # Constraints
    __table_args__ = (
        UniqueConstraint("bet_id_1", "bet_id_2", name="uq_correlation_bet_pair"),
        Index("idx_correlation_cache_bet1", "bet_id_1", "last_updated"),
        Index("idx_correlation_cache_bet2", "bet_id_2", "last_updated"),
    )


class FactorWeightHistoryModel(Base):
    """SQLAlchemy model for factor weight history."""

    __tablename__ = "factor_weight_history"

    id = Column(Integer, primary_key=True, autoincrement=True)
    factor_name = Column(Text, nullable=False)
    weight = Column(Numeric(10, 6), nullable=False)
    version = Column(Integer, nullable=False)
    category = Column(Text, nullable=True)  # NULL for global, specific for category-level
    optimization_run_id = Column(UUID(as_uuid=True), nullable=True)
    reason = Column(Text, nullable=True)  # ic_improvement, daily_recalib, category_adjustment
    extra_metadata = Column(JSONB, name="metadata", nullable=True)  # Optimization metrics, IC values
    created_at = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), nullable=False)

    __table_args__ = (
        Index("idx_factor_weight_time", "factor_name", "created_at"),
        Index("idx_factor_category", "category", "created_at"),
        Index("idx_factor_version", "factor_name", "version"),
        Index("idx_optimization_run", "optimization_run_id"),
    )


class RecalibrationEventModel(Base):
    """SQLAlchemy model for recalibration events."""

    __tablename__ = "recalibration_events"

    id = Column(Integer, primary_key=True, autoincrement=True)
    event_type = Column(Text, nullable=False)  # ic_check, weight_update, retirement, etc.
    details = Column(JSONB, nullable=True)  # Event-specific data
    changes_made = Column(JSONB, nullable=True)  # What changed
    timestamp = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), nullable=False)
    success = Column(Boolean, nullable=False, default=True)
    error_message = Column(Text, nullable=True)
    extra_metadata = Column(JSONB, name="metadata", nullable=True)  # Additional context

    __table_args__ = (
        Index("idx_recal_time", "timestamp"),
        Index("idx_recal_type_time", "event_type", "timestamp"),
        Index("idx_recal_success", "success", "timestamp"),
    )


class AlertModel(Base):
    """SQLAlchemy model for alerts table."""

    __tablename__ = "alerts"

    id = Column(Integer, primary_key=True, autoincrement=True)
    severity = Column(String(20), nullable=False)  # critical, warning, info
    title = Column(String(255), nullable=False)
    message = Column(Text, nullable=False)
    strategy_name = Column(String(255), nullable=True)
    component = Column(String(100), nullable=True)
    alert_rule = Column(String(255), nullable=True)
    alert_metadata = Column(JSONB, name="metadata", nullable=True)  # Column name is 'metadata' in DB
    acknowledged = Column(Boolean, nullable=False, default=False)
    acknowledged_at = Column(DateTime(timezone=True), nullable=True)
    resolved = Column(Boolean, nullable=False, default=False)
    resolved_at = Column(DateTime(timezone=True), nullable=True)
    created_at = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), nullable=False)
    updated_at = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), onupdate=lambda: datetime.now(timezone.utc))

    # Indexes for common queries
    __table_args__ = (
        CheckConstraint(
            "severity IN ('critical', 'warning', 'info')",
            name="check_alert_severity",
        ),
        Index("idx_alerts_severity", "severity"),
        Index("idx_alerts_strategy", "strategy_name"),
        Index("idx_alerts_component", "component"),
        Index("idx_alerts_created", "created_at"),
        Index("idx_alerts_active", "resolved", "acknowledged", "created_at"),
    )


class StrategyStateModel(Base):
    """SQLAlchemy model for strategy state persistence."""

    __tablename__ = "strategy_state"

    id = Column(Integer, primary_key=True, autoincrement=True)
    strategy_name = Column(String(255), nullable=False)
    strategy_version = Column(String(50), nullable=False)
    state_data = Column(JSONB, nullable=False)  # Strategy-specific state data
    state_version = Column(String(50), nullable=False, default="1.0.0")  # For state schema migration
    created_at = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), nullable=False)
    updated_at = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), onupdate=lambda: datetime.now(timezone.utc))

    # Indexes
    __table_args__ = (
        UniqueConstraint("strategy_name", "strategy_version", name="uq_strategy_state_name_version"),
        Index("idx_strategy_state_name", "strategy_name"),
        Index("idx_strategy_state_updated", "updated_at"),
    )


class AccountModel(Base):
    """SQLAlchemy model for accounts table."""

    __tablename__ = "accounts"

    account_id = Column(String(255), primary_key=True)
    equity = Column(Numeric(20, 8), nullable=False, default=0)
    cash = Column(Numeric(20, 8), nullable=False, default=0)
    margin_used = Column(Numeric(20, 8), nullable=False, default=0)
    margin_available = Column(Numeric(20, 8), nullable=False, default=0)
    unrealized_pnl = Column(Numeric(20, 8), nullable=False, default=0)
    realized_pnl = Column(Numeric(20, 8), nullable=False, default=0)
    updated_at = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), onupdate=lambda: datetime.now(timezone.utc), nullable=False)

    # Indexes
    __table_args__ = (
        Index("idx_accounts_updated_at", "updated_at"),
    )


class AccountTransactionModel(Base):
    """SQLAlchemy model for account transactions table."""

    __tablename__ = "account_transactions"

    id = Column(Integer, primary_key=True, autoincrement=True)
    account_id = Column(String(255), nullable=False, index=True)
    transaction_type = Column(String(50), nullable=False)  # 'TRADE', 'RESOLUTION', 'DEPOSIT', 'WITHDRAWAL', 'EQUITY_UPDATE'
    amount = Column(Numeric(20, 8), nullable=False)
    balance_before = Column(Numeric(20, 8), nullable=False)
    balance_after = Column(Numeric(20, 8), nullable=False)
    equity_before = Column(Numeric(20, 8), nullable=True)
    equity_after = Column(Numeric(20, 8), nullable=True)
    reference_id = Column(String(255), nullable=True, index=True)  # order_id, trade_id, market_id
    description = Column(Text, nullable=True)
    transaction_metadata = Column(JSONB, name="metadata", nullable=True)  # Column name is 'metadata' in DB
    created_at = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), nullable=False, index=True)

    # Indexes
    __table_args__ = (
        Index("idx_account_transactions_account_created", "account_id", "created_at"),
        Index("idx_account_transactions_type", "transaction_type"),
        Index("idx_account_transactions_reference", "reference_id"),
    )


class RiskControlModel(Base):
    """SQLAlchemy model for risk_controls table."""

    __tablename__ = "risk_controls"

    control_id = Column(String(255), primary_key=True)
    position_id = Column(String(255), nullable=False, index=True)
    market_id = Column(String(255), nullable=False)
    outcome_id = Column(String(255), nullable=False)
    control_type = Column(String(50), nullable=False)  # 'stop_loss', 'take_profit', 'trailing_stop', etc.
    
    # Trigger conditions
    trigger_price = Column(Numeric(20, 8), nullable=True)
    trigger_pnl_pct = Column(Numeric(10, 6), nullable=True)
    trailing_distance = Column(Numeric(20, 8), nullable=True)
    trailing_high_water_mark = Column(Numeric(20, 8), nullable=True)
    time_based_exit_at = Column(DateTime(timezone=True), nullable=True)
    
    # Status and lifecycle
    status = Column(String(50), nullable=False, default="active")  # 'active', 'triggered', 'cancelled', 'expired'
    created_at = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), nullable=False)
    triggered_at = Column(DateTime(timezone=True), nullable=True)
    trigger_reason = Column(Text, nullable=True)
    exit_order_id = Column(String(255), nullable=True)
    
    # Metadata
    record_metadata = Column(JSONB, name="metadata", nullable=True)  # Column name is 'metadata' in DB
    
    # Indexes
    __table_args__ = (
        Index("idx_risk_controls_active", "status", "position_id"),
        Index("idx_risk_controls_position", "position_id"),
        Index("idx_risk_controls_market", "market_id", "outcome_id"),
        Index("idx_risk_controls_type", "control_type"),
        Index("idx_risk_controls_created", "created_at"),
        Index("idx_risk_controls_triggered", "triggered_at"),
    )


class MarketMetricsModel(Base):
    """SQLAlchemy model for market_metrics table.
    
    Stores calculated metrics for prediction markets, analogous to fundamental
    ratios (P/E, ROI, etc.) in stock trading.
    """

    __tablename__ = "market_metrics"

    id = Column(Integer, primary_key=True, autoincrement=True)
    market_id = Column(String(255), ForeignKey("markets.id", ondelete="CASCADE"), nullable=False)
    outcome_id = Column(String(255), ForeignKey("outcomes.id", ondelete="CASCADE"), nullable=True)
    timestamp = Column(DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc))
    timeframe = Column(String(50), nullable=False)
    
    # Liquidity Metrics
    spread_bps = Column(Numeric(10, 4), nullable=True)  # Bid-ask spread in basis points
    liquidity_score = Column(Numeric(5, 2), nullable=True)  # 0-100 score
    market_depth = Column(Numeric(20, 8), nullable=True)  # Total size within 5% of mid
    market_impact_1k = Column(Numeric(10, 6), nullable=True)  # Price impact for $1000 trade
    
    # Volatility Metrics
    atr_14 = Column(Numeric(20, 8), nullable=True)  # 14-period Average True Range
    volatility_30d = Column(Numeric(10, 6), nullable=True)  # 30-day historical volatility
    price_velocity = Column(Numeric(10, 6), nullable=True)  # Rate of price change
    momentum_score = Column(Numeric(6, 2), nullable=True)  # -100 to +100
    
    # Value Metrics (like P/E, ROI for prediction markets)
    implied_probability = Column(Numeric(5, 4), nullable=True)  # Market-implied probability (price)
    true_probability_estimate = Column(Numeric(5, 4), nullable=True)  # Model-estimated true probability
    edge = Column(Numeric(5, 4), nullable=True)  # true_prob - implied_prob
    mispricing_score = Column(Numeric(5, 2), nullable=True)  # Confidence in mispricing (0-100)
    value_ratio = Column(Numeric(10, 4), nullable=True)  # true_prob / implied_prob (like P/E)
    
    # Efficiency Metrics
    information_ratio = Column(Numeric(10, 4), nullable=True)  # Signal to noise ratio
    price_discovery_speed = Column(Numeric(10, 6), nullable=True)  # How fast price reflects info
    arbitrage_opportunity = Column(Numeric(10, 6), nullable=True)  # Cross-market arbitrage potential
    
    # Risk Metrics
    var_95 = Column(Numeric(20, 8), nullable=True)  # Value at Risk (95th percentile)
    cvar_95 = Column(Numeric(20, 8), nullable=True)  # Conditional VaR
    sharpe_ratio = Column(Numeric(10, 4), nullable=True)  # Risk-adjusted return
    sortino_ratio = Column(Numeric(10, 4), nullable=True)  # Downside risk-adjusted return
    max_drawdown = Column(Numeric(10, 6), nullable=True)  # Maximum observed drawdown
    kelly_fraction = Column(Numeric(5, 4), nullable=True)  # Optimal bet size per Kelly criterion
    
    # Resolution Metrics
    calibration_accuracy = Column(Numeric(5, 4), nullable=True)  # How accurate past predictions were
    category_win_rate = Column(Numeric(5, 4), nullable=True)  # Historical win rate for this category
    resolution_confidence = Column(Numeric(5, 4), nullable=True)  # Confidence in predicted outcome
    days_to_resolution = Column(Integer, nullable=True)  # Days until market resolves
    
    # Metadata
    created_at = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), nullable=False)
    updated_at = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), onupdate=lambda: datetime.now(timezone.utc), nullable=False)
    
    # Relationships - use lazy="noload" to prevent MissingGreenlet errors in async contexts
    # If these relationships are needed, use joinedload() explicitly in queries
    market = relationship("MarketModel", foreign_keys=[market_id], lazy="noload")
    outcome = relationship("OutcomeModel", foreign_keys=[outcome_id], lazy="noload")
    
    # Constraints and Indexes
    __table_args__ = (
        CheckConstraint(
            "(liquidity_score IS NULL OR (liquidity_score >= 0 AND liquidity_score <= 100))",
            name="check_liquidity_score"
        ),
        CheckConstraint(
            "(momentum_score IS NULL OR (momentum_score >= -100 AND momentum_score <= 100))",
            name="check_momentum_score"
        ),
        CheckConstraint(
            "(mispricing_score IS NULL OR (mispricing_score >= 0 AND mispricing_score <= 100))",
            name="check_mispricing_score"
        ),
        CheckConstraint(
            "(implied_probability IS NULL OR (implied_probability >= 0 AND implied_probability <= 1)) AND "
            "(true_probability_estimate IS NULL OR (true_probability_estimate >= 0 AND true_probability_estimate <= 1)) AND "
            "(calibration_accuracy IS NULL OR (calibration_accuracy >= 0 AND calibration_accuracy <= 1)) AND "
            "(category_win_rate IS NULL OR (category_win_rate >= 0 AND category_win_rate <= 1)) AND "
            "(resolution_confidence IS NULL OR (resolution_confidence >= 0 AND resolution_confidence <= 1)) AND "
            "(kelly_fraction IS NULL OR (kelly_fraction >= 0 AND kelly_fraction <= 1))",
            name="check_probabilities"
        ),
        # Indexes for fast queries
        Index("idx_market_metrics_market_timestamp", "market_id", "timestamp"),
        Index("idx_market_metrics_outcome_timeframe_timestamp", "outcome_id", "timeframe", "timestamp"),
        Index("idx_market_metrics_timestamp", "timestamp"),
        Index("idx_market_metrics_market_id", "market_id"),
        Index("idx_market_metrics_outcome_id", "outcome_id"),
    )


class UnifiedSignalModel(Base):
    """SQLAlchemy model for unified_signals table.
    
    Stores unified signals from multi-source signal fusion with rich metadata,
    composition tracking, and human-readable explanations.
    """
    
    __tablename__ = "unified_signals"
    
    signal_id = Column(String(36), primary_key=True)  # UUID
    market_id = Column(String(255), nullable=False)
    outcome_id = Column(String(255), nullable=False)
    created_at = Column(DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc))
    
    # Core signal
    direction = Column(String(10), nullable=False)  # BUY, SELL, NEUTRAL
    strength = Column(Numeric(4, 3), nullable=False)  # 0.0-1.0
    confidence = Column(Numeric(4, 3), nullable=False)  # 0.0-1.0
    
    # Signal composition
    contributing_signals = Column(JSONB, nullable=False)  # Map of source_id → score
    signal_weights = Column(JSONB, nullable=False)  # Map of source_id → weight
    
    # Staleness tracking
    signal_age = Column(Numeric(10, 2), nullable=True)  # Age in seconds
    is_stale = Column(Boolean, default=False)
    
    # Context
    expected_edge = Column(Numeric(6, 4), nullable=True)  # Expected profit percentage
    risk_score = Column(Numeric(4, 3), nullable=True)  # 0.0-1.0
    time_horizon = Column(String(20), nullable=True)  # immediate, short_term, medium_term
    
    # Explanation
    primary_reason = Column(Text, nullable=True)
    supporting_reasons = Column(JSONB, nullable=True)  # Array of strings
    contrary_signals = Column(JSONB, nullable=True)  # Array of strings
    
    # Metadata
    signal_quality = Column(String(10), nullable=True)  # high, medium, low
    recommended_position_size = Column(Numeric(6, 4), nullable=True)
    expires_at = Column(DateTime(timezone=True), nullable=True)
    signal_record_metadata = Column(JSONB, name="metadata", nullable=True)  # Column name is 'metadata' in DB

    # Audit trail columns (for easy querying of signal composition)
    num_contributing_sources = Column(Integer, nullable=True, default=1)
    is_single_trusted_source = Column(Boolean, nullable=True, default=False)
    primary_source = Column(String(255), nullable=True)

    # Relationships (via back_populates)
    outcomes = relationship("SignalOutcomeModel", back_populates="signal", cascade="all, delete-orphan")
    
    # Constraints and Indexes
    __table_args__ = (
        CheckConstraint("direction IN ('BUY', 'SELL', 'NEUTRAL')", name="check_direction"),
        CheckConstraint("strength >= 0 AND strength <= 1", name="check_strength"),
        CheckConstraint("confidence >= 0 AND confidence <= 1", name="check_confidence"),
        CheckConstraint("risk_score IS NULL OR (risk_score >= 0 AND risk_score <= 1)", name="check_risk_score"),
        CheckConstraint("time_horizon IS NULL OR time_horizon IN ('immediate', 'short_term', 'medium_term')", name="check_time_horizon"),
        CheckConstraint("signal_quality IS NULL OR signal_quality IN ('high', 'medium', 'low')", name="check_signal_quality"),
        Index("idx_unified_signals_market_time", "market_id", "created_at"),
        Index("idx_unified_signals_quality", "signal_quality", "confidence"),
        Index("idx_unified_signals_expires", "expires_at"),
        Index("idx_unified_signals_direction", "direction", "created_at"),
        Index("idx_unified_signals_source_count", "num_contributing_sources"),
        Index("idx_unified_signals_single_trusted", "is_single_trusted_source", postgresql_where=text("is_single_trusted_source = TRUE")),
        Index("idx_unified_signals_primary_source", "primary_source"),
    )


class SignalOutcomeModel(Base):
    """SQLAlchemy model for signal_outcomes table.
    
    Tracks actual outcomes of acting on unified signals for performance analysis
    and validation of signal sources.
    """
    
    __tablename__ = "signal_outcomes"
    
    id = Column(String(36), primary_key=True)  # UUID
    signal_id = Column(String(36), ForeignKey("unified_signals.signal_id", ondelete="CASCADE"), nullable=False)
    trade_id = Column(String(36), nullable=True)  # Link to trade if executed
    executed_at = Column(DateTime(timezone=True), nullable=True)
    closed_at = Column(DateTime(timezone=True), nullable=True)
    realized_pnl = Column(Numeric(20, 8), nullable=True)
    actual_edge = Column(Numeric(6, 4), nullable=True)  # Realized edge
    was_profitable = Column(Boolean, nullable=True)
    created_at = Column(DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc))
    
    # Relationships
    signal = relationship("UnifiedSignalModel", back_populates="outcomes")
    
    # Indexes
    __table_args__ = (
        Index("idx_signal_outcomes_signal", "signal_id"),
        Index("idx_signal_outcomes_executed", "executed_at"),
        Index("idx_signal_outcomes_profitability", "was_profitable", "closed_at"),
    )


# ============================================
# ALTERNATIVE DATA MODELS
# ============================================

class NewsEventModel(Base):
    """SQLAlchemy model for news_events table."""
    
    __tablename__ = "news_events"
    
    id = Column(UUID(as_uuid=True), primary_key=True, server_default=text("gen_random_uuid()"))
    market_id = Column(String, ForeignKey("markets.id"), nullable=True)
    published_at = Column(DateTime(timezone=True), nullable=False)
    collected_at = Column(DateTime(timezone=True), nullable=False, server_default=text("NOW()"))
    
    # Content
    title = Column(String, nullable=False)
    description = Column(String, nullable=True)
    source = Column(String, nullable=False)
    url = Column(String, unique=True, nullable=True)
    author = Column(String, nullable=True)
    
    # Sentiment
    sentiment_score = Column(Float, nullable=True)
    sentiment_label = Column(String, nullable=True)
    confidence = Column(Float, nullable=True)
    
    # Quality scores
    credibility_score = Column(Float, nullable=True, default=0.5)
    quality_score = Column(Float, nullable=True, default=0.5)
    
    # Metadata
    entity_tags = Column(ARRAY(String), nullable=True)
    keywords = Column(ARRAY(String), nullable=True)
    is_breaking = Column(Boolean, default=False)
    impact_score = Column(Float, nullable=True)
    raw_content = Column(JSONB, nullable=True)


class SocialSentimentModel(Base):
    """SQLAlchemy model for social_sentiment table."""
    
    __tablename__ = "social_sentiment"
    
    id = Column(UUID(as_uuid=True), primary_key=True, server_default=text("gen_random_uuid()"))
    market_id = Column(String, ForeignKey("markets.id"), nullable=True)
    
    # Source info
    source = Column(String, nullable=False)
    post_id = Column(String, nullable=False)
    subreddit = Column(String, nullable=True)
    thread_id = Column(String, nullable=True)
    
    # Timestamps
    timestamp = Column(DateTime(timezone=True), nullable=False)
    collected_at = Column(DateTime(timezone=True), nullable=False, server_default=text("NOW()"))
    
    # Content
    content = Column(String, nullable=True)
    title = Column(String, nullable=True)
    url = Column(String, nullable=True)
    
    # Sentiment
    sentiment_score = Column(Float, nullable=True)
    sentiment_label = Column(String, nullable=True)
    confidence = Column(Float, nullable=True)
    
    # Engagement
    engagement_score = Column(Float, nullable=True)
    comment_count = Column(Integer, default=0)
    share_count = Column(Integer, default=0)
    
    # Author
    author = Column(String, nullable=True)
    author_karma = Column(Integer, nullable=True)
    is_influential = Column(Boolean, default=False)
    
    # Quality scores
    author_credibility_score = Column(Float, nullable=True, default=0.5)
    quality_score = Column(Float, nullable=True, default=0.5)
    
    # Special features
    has_rockets = Column(Integer, default=0)
    mentions_buy = Column(Boolean, default=False)
    mentions_sell = Column(Boolean, default=False)
    is_dd = Column(Boolean, default=False)
    is_yolo = Column(Boolean, default=False)
    
    # Metadata
    sentiment_metadata = Column(JSONB, name="metadata", nullable=True)  # Column name is 'metadata' in DB
    
    __table_args__ = (
        UniqueConstraint("source", "post_id", name="unique_source_post"),
    )


class CrossPlatformMarketModel(Base):
    """SQLAlchemy model for cross_platform_markets table."""
    
    __tablename__ = "cross_platform_markets"
    
    id = Column(UUID(as_uuid=True), primary_key=True, server_default=text("gen_random_uuid()"))
    polymarket_market_id = Column(String, ForeignKey("markets.id"), nullable=True)
    platform = Column(String, nullable=False)
    platform_market_id = Column(String, nullable=False)
    platform_ticker = Column(String, nullable=True)
    
    # Matching info
    question_similarity = Column(Float, nullable=True)
    match_method = Column(String, nullable=True)
    
    # Timestamps
    first_matched_at = Column(DateTime(timezone=True), nullable=False, server_default=text("NOW()"))
    last_synced_at = Column(DateTime(timezone=True), nullable=True)
    
    __table_args__ = (
        UniqueConstraint("platform", "platform_market_id", name="unique_platform_market"),
    )


class CrossPlatformPriceModel(Base):
    """SQLAlchemy model for cross_platform_prices table."""
    
    __tablename__ = "cross_platform_prices"
    
    id = Column(UUID(as_uuid=True), primary_key=True, server_default=text("gen_random_uuid()"))
    cross_platform_market_id = Column(UUID(as_uuid=True), ForeignKey("cross_platform_markets.id"), nullable=False)
    timestamp = Column(DateTime(timezone=True), nullable=False, server_default=text("NOW()"))
    
    # Price data
    price = Column(Numeric, nullable=True)
    volume_24h = Column(Numeric, nullable=True)
    open_interest = Column(Numeric, nullable=True)
    liquidity = Column(Numeric, nullable=True)
    
    # Arbitrage metrics
    price_differential = Column(Numeric, nullable=True)
    
    # Metadata
    platform_metadata = Column(JSONB, name="metadata", nullable=True)  # Column name is 'metadata' in DB


# ============================================================================
# UMA Resolution Intelligence Models
# ============================================================================


class UMADisputeModel(Base):
    """SQLAlchemy model for uma_disputes table."""

    __tablename__ = "uma_disputes"

    dispute_id = Column(String(255), primary_key=True)
    market_id = Column(String(255), nullable=False)
    disputed_at = Column(DateTime(timezone=True), nullable=False)
    resolved_at = Column(DateTime(timezone=True), nullable=True)

    # Parties and outcomes
    disputer_address = Column(String(255), nullable=True)
    original_outcome = Column(String(255), nullable=True)
    disputed_outcome = Column(String(255), nullable=True)
    final_outcome = Column(String(255), nullable=True)
    bond_amount = Column(Numeric(20, 8), nullable=True)

    # Status
    status = Column(String(50), nullable=False)
    voting_ends_at = Column(DateTime(timezone=True), nullable=True)

    # Vote tallies
    total_votes_for = Column(Numeric(20, 8), default=0)
    total_votes_against = Column(Numeric(20, 8), default=0)
    votes_revealed = Column(Integer, default=0)
    votes_unrevealed = Column(Integer, default=0)

    # Evidence
    evidence_for = Column(Text, nullable=True)
    evidence_against = Column(Text, nullable=True)

    # Metadata
    dispute_metadata = Column(JSONB, name="metadata", nullable=True)  # Column name is 'metadata' in DB

    created_at = Column(DateTime(timezone=True), nullable=False, server_default=text("NOW()"))
    updated_at = Column(DateTime(timezone=True), nullable=False, server_default=text("NOW()"))

    __table_args__ = (
        Index("idx_uma_disputes_market", "market_id"),
        Index("idx_uma_disputes_status", "status"),
        Index("idx_uma_disputes_disputed_at", "disputed_at"),
    )


class UMAVoteModel(Base):
    """SQLAlchemy model for uma_votes table."""

    __tablename__ = "uma_votes"

    vote_id = Column(String(255), primary_key=True)
    dispute_id = Column(String(255), ForeignKey("uma_disputes.dispute_id"), nullable=False)
    voter_address = Column(String(255), nullable=False)

    # Timing
    voted_at = Column(DateTime(timezone=True), nullable=False)
    revealed_at = Column(DateTime(timezone=True), nullable=True)

    # Vote details
    vote_direction = Column(String(50), nullable=True)
    vote_amount = Column(Numeric(20, 8), nullable=True)
    is_revealed = Column(Boolean, default=False)
    was_with_majority = Column(Boolean, nullable=True)
    outcome = Column(String(50), nullable=True)

    created_at = Column(DateTime(timezone=True), nullable=False, server_default=text("NOW()"))
    updated_at = Column(DateTime(timezone=True), nullable=False, server_default=text("NOW()"))

    __table_args__ = (
        Index("idx_uma_votes_dispute", "dispute_id"),
        Index("idx_uma_votes_voter", "voter_address"),
        Index("idx_uma_votes_voted_at", "voted_at"),
    )


class UMAVoterModel(Base):
    """SQLAlchemy model for uma_voters table."""

    __tablename__ = "uma_voters"

    voter_address = Column(String(255), primary_key=True)

    # Token holdings
    uma_token_balance = Column(Numeric(20, 8), default=0)
    voting_power = Column(Float, default=0)

    # Voting statistics
    total_votes_cast = Column(Integer, default=0)
    total_votes_revealed = Column(Integer, default=0)
    total_votes_won = Column(Integer, default=0)
    reveal_rate = Column(Float, default=0)
    alignment_with_majority = Column(Float, default=0)

    # Classification
    is_whale = Column(Boolean, default=False)
    is_delegate = Column(Boolean, default=False)
    likely_polymarket_affiliated = Column(Boolean, default=False)

    # Behavioral metrics
    avg_time_to_vote_seconds = Column(Integer, nullable=True)

    last_updated = Column(DateTime(timezone=True), nullable=False, server_default=text("NOW()"))
    created_at = Column(DateTime(timezone=True), nullable=False, server_default=text("NOW()"))

    __table_args__ = (
        Index("idx_uma_voters_whale", "is_whale"),
        Index("idx_uma_voters_voting_power", "voting_power"),
    )


class ResolutionRiskAssessmentModel(Base):
    """SQLAlchemy model for resolution_risk_assessments table."""

    __tablename__ = "resolution_risk_assessments"

    id = Column(String(255), primary_key=True)
    market_id = Column(String(255), nullable=False)
    assessed_at = Column(DateTime(timezone=True), nullable=False)

    # Risk scores
    dispute_probability = Column(Float, nullable=False)
    ambiguity_score = Column(Float, nullable=False)
    controversy_level = Column(String(50), nullable=False)

    # Prediction
    predicted_outcome = Column(String(255), nullable=True)
    outcome_confidence = Column(Float, default=0)

    # Risk factors and actions
    risk_factors = Column(ARRAY(String), nullable=True)
    protective_actions = Column(ARRAY(String), nullable=True)

    # Detailed scores
    objectivity_score = Column(Float, default=0.5)
    measurability_score = Column(Float, default=0.5)
    data_availability_score = Column(Float, default=0.5)
    precedent_score = Column(Float, default=0.5)

    # Metadata
    risk_metadata = Column(JSONB, name="metadata", nullable=True)  # Column name is 'metadata' in DB

    created_at = Column(DateTime(timezone=True), nullable=False, server_default=text("NOW()"))

    __table_args__ = (
        Index("idx_risk_assessments_market", "market_id"),
        Index("idx_risk_assessments_assessed_at", "assessed_at"),
        Index("idx_risk_assessments_dispute_prob", "dispute_probability"),
    )


class StrategyMarketAffinityModel(Base):
    """SQLAlchemy model for strategy_market_affinity table.

    Tracks strategy performance across market categories and regimes.
    Updated after backtest runs, queried during market selection.
    """

    __tablename__ = "strategy_market_affinity"

    id = Column(Integer, primary_key=True, autoincrement=True)
    strategy_name = Column(String(255), nullable=False)
    category = Column(String(255), nullable=False)
    regime = Column(String(100), nullable=False)

    # Performance metrics (EMA-smoothed across backtest windows)
    sharpe_ratio = Column(Float, default=0.0)
    win_rate = Column(Float, default=0.0)
    avg_pnl = Column(Float, default=0.0)
    total_trades = Column(Integer, default=0)
    profit_factor = Column(Float, default=0.0)
    max_drawdown_pct = Column(Float, default=0.0)
    avg_edge = Column(Float, default=0.0)

    # Statistical confidence
    sample_size = Column(Integer, default=0)
    confidence_score = Column(Float, default=0.0)

    # Decay tracking
    recent_sharpe = Column(Float, default=0.0)
    baseline_sharpe = Column(Float, default=0.0)
    edge_decay_rate = Column(Float, default=0.0)

    # Timestamps
    last_updated = Column(DateTime(timezone=True), nullable=False, server_default=text("NOW()"))
    created_at = Column(DateTime(timezone=True), nullable=False, server_default=text("NOW()"))

    __table_args__ = (
        UniqueConstraint("strategy_name", "category", "regime", name="uq_strategy_category_regime"),
        Index("idx_affinity_strategy", "strategy_name"),
        Index("idx_affinity_category", "category"),
        Index("idx_affinity_sharpe", "sharpe_ratio"),
        Index("idx_affinity_decay", "edge_decay_rate"),
    )


# ============================================================================
# Market Intelligence Models (Migration 009)
# ============================================================================


class MarketIntelligenceModel(Base):
    """SQLAlchemy model for market_intelligence table.

    Stores computed market intelligence including quality scores,
    trading characteristics, and analysis metadata.

    Note: Table created by migration 009_add_intelligence_tables.sql
    """

    __tablename__ = "market_intelligence"

    id = Column(Integer, primary_key=True, autoincrement=True)
    market_id = Column(String(255), unique=True, nullable=False)

    # Quality scores (0-1)
    quality_score = Column(Float, nullable=False)
    liquidity_score = Column(Float, nullable=False)
    efficiency_score = Column(Float, nullable=False)

    # Market characteristics
    volatility = Column(Float, nullable=False)
    spread = Column(Float, nullable=False)
    volume_24h = Column(Float, nullable=False)
    liquidity = Column(Float, nullable=False)
    price_trend = Column(String(50), nullable=False)  # bullish, bearish, neutral

    # Extended data
    structural_features = Column(JSONB, nullable=True)
    intel_metadata = Column(JSONB, name="metadata", nullable=True)  # Column name is 'metadata' in DB

    # Timestamps
    last_updated = Column(DateTime(timezone=True), nullable=False, server_default=text("NOW()"))
    created_at = Column(DateTime(timezone=True), nullable=False, server_default=text("NOW()"))
    updated_at = Column(DateTime(timezone=True), nullable=False, server_default=text("NOW()"))

    __table_args__ = (
        Index("idx_market_intelligence_market_id", "market_id"),
        Index("idx_market_intelligence_quality_score", "quality_score"),
        Index("idx_market_intelligence_last_updated", "last_updated"),
    )


class TradingOpportunityModel(Base):
    """SQLAlchemy model for trading_opportunities table.

    Stores detected trading opportunities with confidence scores,
    expected edge, and expiration tracking.

    Note: Table created by migration 009_add_intelligence_tables.sql
    """

    __tablename__ = "trading_opportunities"

    id = Column(Integer, primary_key=True, autoincrement=True)
    opportunity_id = Column(String(255), unique=True, nullable=False)

    # Opportunity details
    type = Column(String(50), nullable=False)  # arbitrage, mispricing, momentum, etc.
    market_id = Column(String(255), nullable=False)
    outcome_id = Column(String(255), nullable=False)

    # Signal strength
    confidence = Column(Float, nullable=False)
    expected_edge = Column(Float, nullable=False)
    recommended_side = Column(String(10), nullable=False)  # buy, sell

    # Pricing
    current_price = Column(Float, nullable=True)
    fair_value = Column(Float, nullable=True)

    # Analysis
    reasons = Column(JSONB, nullable=True)
    opp_metadata = Column(JSONB, name="metadata", nullable=True)  # Column name is 'metadata' in DB

    # Timing
    detected_at = Column(DateTime(timezone=True), nullable=False)
    expires_at = Column(DateTime(timezone=True), nullable=True)
    created_at = Column(DateTime(timezone=True), nullable=False, server_default=text("NOW()"))

    __table_args__ = (
        Index("idx_opportunities_market_id", "market_id"),
        Index("idx_opportunities_type", "type"),
        Index("idx_opportunities_confidence", "confidence"),
        Index("idx_opportunities_detected_at", "detected_at"),
    )
