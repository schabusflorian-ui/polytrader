"""
SQLAlchemy models for trader analysis tables.

Based on migration 017: Add Trader Profiling and Quality Analysis Tables
"""

from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Column,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import ARRAY
from sqlalchemy.orm import relationship

from polytrader.data.storage.models import Base


class TraderProfileModel(Base):
    """SQLAlchemy model for trader_profiles table.
    
    Tracks trader activity, P&L, behavior metrics, and classification.
    """

    __tablename__ = "trader_profiles"

    id = Column(Integer, primary_key=True, autoincrement=True)
    trader_id = Column(String(255), unique=True, nullable=False)
    
    # Basic Trading Metrics
    total_trades = Column(Integer, default=0)
    profitable_trades = Column(Integer, default=0)
    losing_trades = Column(Integer, default=0)
    win_rate = Column(Numeric(5, 4), nullable=True)
    
    # P&L Metrics
    total_pnl = Column(Numeric(20, 8), default=0)
    realized_pnl = Column(Numeric(20, 8), default=0)
    unrealized_pnl = Column(Numeric(20, 8), default=0)
    max_profit = Column(Numeric(20, 8), nullable=True)
    max_loss = Column(Numeric(20, 8), nullable=True)
    
    # Position Sizing
    avg_position_size = Column(Numeric(20, 8), nullable=True)
    max_position_size = Column(Numeric(20, 8), nullable=True)
    total_volume_traded = Column(Numeric(20, 8), nullable=True)
    
    # Behavioral Metrics
    avg_hold_duration_hours = Column(Numeric(10, 2), nullable=True)
    median_hold_duration_hours = Column(Numeric(10, 2), nullable=True)
    trade_frequency_per_day = Column(Numeric(10, 2), nullable=True)
    preferred_categories = Column(ARRAY(Text), nullable=True)
    
    # Classification
    trader_tier = Column(String(20), nullable=True)  # 'whale', 'profitable', 'average', 'novice'
    risk_profile = Column(String(20), nullable=True)  # 'conservative', 'moderate', 'aggressive'
    trading_style = Column(String(20), nullable=True)  # 'scalper', 'day_trader', 'swing_trader', 'investor'
    quality_score = Column(Numeric(3, 2), nullable=True)  # Quality score from 0.0 to 1.0
    
    # Timestamps
    first_trade_date = Column(DateTime(timezone=True), nullable=True)
    last_trade_date = Column(DateTime(timezone=True), nullable=True)
    created_at = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))
    updated_at = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), onupdate=lambda: datetime.now(timezone.utc))
    
    # Constraints
    __table_args__ = (
        CheckConstraint("win_rate IS NULL OR (win_rate >= 0 AND win_rate <= 1)", name="check_win_rate"),
        Index("idx_trader_profiles_tier", "trader_tier"),
        Index("idx_trader_profiles_volume", "total_volume_traded"),
        Index("idx_trader_profiles_pnl", "total_pnl"),
        Index("idx_trader_profiles_last_trade", "last_trade_date"),
    )


class TraderMarketActivityModel(Base):
    """SQLAlchemy model for trader_market_activity table.
    
    Tracks which traders are active in which markets.
    """

    __tablename__ = "trader_market_activity"

    id = Column(Integer, primary_key=True, autoincrement=True)
    trader_id = Column(String(255), nullable=False)
    market_id = Column(String(255), ForeignKey("markets.id", ondelete="CASCADE"), nullable=False)
    
    # Activity Metrics
    total_trades = Column(Integer, default=0)
    total_volume = Column(Numeric(20, 8), nullable=True)
    net_position = Column(Numeric(20, 8), nullable=True)
    realized_pnl = Column(Numeric(20, 8), nullable=True)
    unrealized_pnl = Column(Numeric(20, 8), nullable=True)
    
    # Entry/Exit
    first_trade_timestamp = Column(DateTime(timezone=True), nullable=True)
    last_trade_timestamp = Column(DateTime(timezone=True), nullable=True)
    avg_entry_price = Column(Numeric(10, 6), nullable=True)
    is_active = Column(Boolean, default=True)
    
    # Timestamps
    updated_at = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), onupdate=lambda: datetime.now(timezone.utc))
    
    # Relationships
    market = relationship("MarketModel", foreign_keys=[market_id])
    
    # Constraints
    __table_args__ = (
        UniqueConstraint("trader_id", "market_id", name="uq_trader_market"),
        Index("idx_trader_market_trader", "trader_id"),
        Index("idx_trader_market_market", "market_id"),
        Index("idx_trader_market_volume", "total_volume"),
    )


class MarketSuccessMetricsModel(Base):
    """SQLAlchemy model for market_success_metrics table.
    
    Tracks market quality indicators, trader participation, and resolution metrics.
    """

    __tablename__ = "market_success_metrics"

    id = Column(Integer, primary_key=True, autoincrement=True)
    market_id = Column(String(255), ForeignKey("markets.id", ondelete="CASCADE"), nullable=False)
    
    # Trader Participation
    total_traders = Column(Integer, default=0)
    unique_traders = Column(Integer, default=0)
    whale_traders = Column(Integer, default=0)
    profitable_traders = Column(Integer, default=0)
    losing_traders = Column(Integer, default=0)
    
    # P&L Distribution
    avg_trader_pnl = Column(Numeric(20, 8), nullable=True)
    median_trader_pnl = Column(Numeric(20, 8), nullable=True)
    stddev_trader_pnl = Column(Numeric(20, 8), nullable=True)
    max_trader_profit = Column(Numeric(20, 8), nullable=True)
    max_trader_loss = Column(Numeric(20, 8), nullable=True)
    
    # Volume Analysis
    total_volume = Column(Numeric(20, 8), nullable=True)
    whale_volume = Column(Numeric(20, 8), nullable=True)
    whale_volume_pct = Column(Numeric(5, 2), nullable=True)
    retail_volume_pct = Column(Numeric(5, 2), nullable=True)
    
    # Market Quality Indicators
    resolution_date = Column(DateTime(timezone=True), nullable=True)
    resolution_quality_score = Column(Numeric(3, 2), nullable=True)
    was_disputed = Column(Boolean, default=False)
    dispute_duration_hours = Column(Integer, nullable=True)
    manipulation_score = Column(Numeric(3, 2), nullable=True)
    price_manipulation_events = Column(Integer, default=0)
    
    # Trading Difficulty
    sharpe_ratio = Column(Numeric(10, 4), nullable=True)
    profit_factor = Column(Numeric(10, 4), nullable=True)
    win_rate_all_traders = Column(Numeric(5, 4), nullable=True)
    
    # Metadata
    calculation_date = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))
    updated_at = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), onupdate=lambda: datetime.now(timezone.utc))
    
    # Relationships
    market = relationship("MarketModel", foreign_keys=[market_id])
    
    # Constraints
    __table_args__ = (
        CheckConstraint("resolution_quality_score IS NULL OR (resolution_quality_score >= 0 AND resolution_quality_score <= 1)", name="check_quality_score"),
        CheckConstraint("manipulation_score IS NULL OR (manipulation_score >= 0 AND manipulation_score <= 1)", name="check_manipulation_score"),
        Index("idx_market_success_market_id", "market_id"),
        Index("idx_market_success_quality", "resolution_quality_score"),
        Index("idx_market_success_whale_pct", "whale_volume_pct"),
        Index("idx_market_success_sharpe", "sharpe_ratio"),
    )


class MarketFlowMetricsModel(Base):
    """SQLAlchemy model for market_flow_metrics table.
    
    Tracks order flow, whale activity, and orderbook microstructure.
    """

    __tablename__ = "market_flow_metrics"

    id = Column(Integer, primary_key=True, autoincrement=True)
    market_id = Column(String(255), ForeignKey("markets.id", ondelete="CASCADE"), nullable=False)
    outcome_id = Column(String(255), ForeignKey("outcomes.id", ondelete="CASCADE"), nullable=False)
    timestamp = Column(DateTime(timezone=True), nullable=False)
    
    # Order Flow
    buy_volume = Column(Numeric(20, 8), nullable=True)
    sell_volume = Column(Numeric(20, 8), nullable=True)
    total_volume = Column(Numeric(20, 8), nullable=True)
    net_flow = Column(Numeric(20, 8), nullable=True)
    flow_imbalance = Column(Numeric(5, 4), nullable=True)
    
    # Trade Size Distribution
    small_trade_count = Column(Integer, nullable=True)
    medium_trade_count = Column(Integer, nullable=True)
    large_trade_count = Column(Integer, nullable=True)
    whale_trade_count = Column(Integer, nullable=True)
    
    # Whale Flow Analysis
    whale_buy_volume = Column(Numeric(20, 8), nullable=True)
    whale_sell_volume = Column(Numeric(20, 8), nullable=True)
    whale_net_flow = Column(Numeric(20, 8), nullable=True)
    whale_imbalance = Column(Numeric(5, 4), nullable=True)
    
    # Order Book Microstructure
    orderbook_imbalance = Column(Numeric(5, 4), nullable=True)
    bid_depth = Column(Numeric(20, 8), nullable=True)
    ask_depth = Column(Numeric(20, 8), nullable=True)
    spread_bps = Column(Integer, nullable=True)
    effective_spread_bps = Column(Integer, nullable=True)
    
    # Price Impact
    price_impact_1k = Column(Numeric(10, 6), nullable=True)
    price_impact_10k = Column(Numeric(10, 6), nullable=True)
    
    # Metadata
    interval_minutes = Column(Integer, default=5)
    created_at = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))
    
    # Relationships
    market = relationship("MarketModel", foreign_keys=[market_id])
    outcome = relationship("OutcomeModel", foreign_keys=[outcome_id])
    
    # Constraints
    __table_args__ = (
        UniqueConstraint("market_id", "outcome_id", "timestamp", name="uq_flow_market_outcome_time"),
        CheckConstraint("flow_imbalance IS NULL OR (flow_imbalance >= -1 AND flow_imbalance <= 1)", name="check_flow_imbalance"),
        Index("idx_flow_market_time", "market_id", "timestamp"),
        Index("idx_flow_outcome_time", "outcome_id", "timestamp"),
        Index("idx_flow_whale_imbalance", "whale_imbalance"),
        Index("idx_flow_timestamp", "timestamp"),
    )


class CrossMarketCorrelationModel(Base):
    """SQLAlchemy model for cross_market_correlations table.
    
    Tracks correlations between markets for diversification and pair trading.
    """

    __tablename__ = "cross_market_correlations"

    id = Column(Integer, primary_key=True, autoincrement=True)
    market_id_1 = Column(String(255), ForeignKey("markets.id", ondelete="CASCADE"), nullable=False)
    market_id_2 = Column(String(255), ForeignKey("markets.id", ondelete="CASCADE"), nullable=False)
    
    # Rolling Correlation Windows
    correlation_1d = Column(Numeric(5, 4), nullable=True)
    correlation_7d = Column(Numeric(5, 4), nullable=True)
    correlation_30d = Column(Numeric(5, 4), nullable=True)
    correlation_90d = Column(Numeric(5, 4), nullable=True)
    
    # Statistical Significance
    p_value = Column(Numeric(6, 4), nullable=True)
    observations_count = Column(Integer, nullable=True)
    
    # Clustering
    cluster_id = Column(Integer, nullable=True)
    cluster_strength = Column(Numeric(5, 4), nullable=True)
    
    # Causality
    granger_causality_1_to_2 = Column(Numeric(5, 4), nullable=True)
    granger_causality_2_to_1 = Column(Numeric(5, 4), nullable=True)
    lead_lag_hours = Column(Numeric(6, 2), nullable=True)
    
    # Relationship Type
    relationship_type = Column(String(20), nullable=True)  # 'positive', 'negative', 'none', 'non_linear'
    relationship_strength = Column(String(20), nullable=True)  # 'strong', 'moderate', 'weak'
    
    # Metadata
    calculation_date = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))
    updated_at = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), onupdate=lambda: datetime.now(timezone.utc))
    
    # Relationships
    market_1 = relationship("MarketModel", foreign_keys=[market_id_1])
    market_2 = relationship("MarketModel", foreign_keys=[market_id_2])
    
    # Constraints
    __table_args__ = (
        UniqueConstraint("market_id_1", "market_id_2", name="uq_market_correlation"),
        Index("idx_correlations_market1", "market_id_1"),
        Index("idx_correlations_market2", "market_id_2"),
        Index("idx_correlations_cluster", "cluster_id"),
        Index("idx_correlations_30d", "correlation_30d"),
    )


class WhaleAlertModel(Base):
    """SQLAlchemy model for whale_alerts table.
    
    Real-time whale activity monitoring and alerting.
    """

    __tablename__ = "whale_alerts"

    id = Column(Integer, primary_key=True, autoincrement=True)
    trader_id = Column(String(255), nullable=False)
    market_id = Column(String(255), ForeignKey("markets.id", ondelete="CASCADE"), nullable=False)
    outcome_id = Column(String(255), ForeignKey("outcomes.id", ondelete="CASCADE"), nullable=False)
    
    # Alert Details
    alert_type = Column(String(50), nullable=True)  # 'large_buy', 'large_sell', 'position_reversal', 'new_entry', 'exit'
    trade_size = Column(Numeric(20, 8), nullable=True)
    trade_price = Column(Numeric(10, 6), nullable=True)
    position_change = Column(Numeric(20, 8), nullable=True)
    
    # Context
    trader_win_rate = Column(Numeric(5, 4), nullable=True)
    trader_tier = Column(String(20), nullable=True)  # 'mega_whale', 'whale', 'large_trader'
    
    # Timestamps
    timestamp = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))
    
    # Notification Status
    notified = Column(Boolean, default=False)
    notification_channels = Column(ARRAY(Text), nullable=True)
    
    # Relationships
    market = relationship("MarketModel", foreign_keys=[market_id])
    outcome = relationship("OutcomeModel", foreign_keys=[outcome_id])
    
    # Constraints
    __table_args__ = (
        Index("idx_whale_alerts_timestamp", "timestamp"),
        Index("idx_whale_alerts_market", "market_id", "timestamp"),
        Index("idx_whale_alerts_trader", "trader_id", "timestamp"),
        Index("idx_whale_alerts_notified", "notified"),
    )
