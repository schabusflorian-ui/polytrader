"""
SQLAlchemy models for expert metrics tables.

Based on critical review from:
- Jim Simons (Renaissance Technologies) - Statistical rigor
- Nassim Taleb (Black Swan) - Tail risk & ruin protection
- Ed Thorp (Beat the Dealer) - Edge verification
- Professional Gamblers - Performance tracking

These models support production-grade quantitative trading metrics.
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
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import relationship

from polytrader.data.storage.models import Base


class BetCLVTrackingModel(Base):
    """SQLAlchemy model for bet_clv_tracking table (Ed Thorp methodology).
    
    Tracks Closing Line Value - the gold standard for edge verification.
    """

    __tablename__ = "bet_clv_tracking"

    id = Column(Integer, primary_key=True)
    bet_id = Column(String(255), unique=True, nullable=False)
    market_id = Column(String(255), ForeignKey("markets.id", ondelete="CASCADE"), nullable=False)
    outcome_id = Column(String(255), nullable=True)
    bet_price = Column(Numeric(5, 4), nullable=False)
    closing_price = Column(Numeric(5, 4), nullable=False)
    bet_size = Column(Numeric(20, 8), nullable=False)
    side = Column(String(10), nullable=False)
    clv = Column(Numeric(10, 6), nullable=False)
    clv_percentage = Column(Numeric(10, 4), nullable=False)
    clv_dollars = Column(Numeric(20, 8), nullable=False)
    positive_clv = Column(Boolean, nullable=False)
    category = Column(String(100), nullable=True)
    strategy_name = Column(String(100), nullable=True)
    timestamp = Column(DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc))
    created_at = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))

    # Relationships
    market = relationship("MarketModel")

    # Constraints and Indexes
    __table_args__ = (
        Index("idx_clv_market_id", "market_id"),
        Index("idx_clv_outcome_id", "outcome_id"),
        Index("idx_clv_timestamp", "timestamp"),
        Index("idx_clv_strategy", "strategy_name"),
        Index("idx_clv_positive", "positive_clv", "timestamp"),
        CheckConstraint("bet_price >= 0 AND bet_price <= 1", name="check_clv_bet_price_range"),
        CheckConstraint("closing_price >= 0 AND closing_price <= 1", name="check_clv_closing_price_range"),
        CheckConstraint("bet_size > 0", name="check_clv_bet_size"),
        CheckConstraint("side IN ('buy', 'sell')", name="check_clv_side"),
    )


class BetResultModel(Base):
    """SQLAlchemy model for bet_results table (Professional Gamblers methodology).
    
    Tracks actual betting results for performance measurement.
    """

    __tablename__ = "bet_results"

    id = Column(Integer, primary_key=True)
    bet_id = Column(String(255), unique=True, nullable=False)
    market_id = Column(String(255), ForeignKey("markets.id", ondelete="CASCADE"), nullable=False)
    outcome_id = Column(String(255), nullable=True)
    bet_size = Column(Numeric(20, 8), nullable=False)
    bet_price = Column(Numeric(5, 4), nullable=False)
    outcome = Column(Boolean, nullable=False)  # True = won, False = lost
    profit_loss = Column(Numeric(20, 8), nullable=False)
    realized_return = Column(Numeric(10, 4), nullable=True)
    category = Column(String(100), nullable=True)
    strategy_name = Column(String(100), nullable=True)
    bet_timestamp = Column(DateTime(timezone=True), nullable=False)
    resolution_timestamp = Column(DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc))
    days_to_resolution = Column(Integer, nullable=True)
    created_at = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))

    # Relationships
    market = relationship("MarketModel")

    # Constraints and Indexes
    __table_args__ = (
        Index("idx_bet_results_market_id", "market_id"),
        Index("idx_bet_results_outcome_id", "outcome_id"),
        Index("idx_bet_results_resolution_ts", "resolution_timestamp"),
        Index("idx_bet_results_strategy", "strategy_name"),
        Index("idx_bet_results_category", "category"),
        Index("idx_bet_results_outcome", "outcome", "resolution_timestamp"),
        Index("idx_bet_results_category_outcome", "category", "outcome"),
        CheckConstraint("bet_size > 0", name="check_bet_result_size"),
        CheckConstraint("bet_price >= 0 AND bet_price <= 1", name="check_bet_result_price_range"),
    )


class StrategyCalibrationModel(Base):
    """SQLAlchemy model for strategy_calibration table (Jim Simons methodology).
    
    Tracks probability calibration metrics for strategies.
    """

    __tablename__ = "strategy_calibration"

    id = Column(Integer, primary_key=True)
    strategy_name = Column(String(100), nullable=False)
    calculation_date = Column(DateTime(timezone=True), nullable=False)
    brier_score = Column(Numeric(5, 4), nullable=True)
    log_score = Column(Numeric(10, 4), nullable=True)
    expected_calibration_error = Column(Numeric(5, 4), nullable=True)
    n_predictions = Column(Integer, nullable=False)
    n_bins = Column(Integer, default=10)
    calibration_curve = Column(JSONB, nullable=True)
    is_well_calibrated = Column(Boolean, nullable=True)
    simons_approved = Column(Boolean, nullable=True)
    created_at = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))

    # Constraints and Indexes
    __table_args__ = (
        UniqueConstraint("strategy_name", "calculation_date", name="uq_strategy_calibration"),
        Index("idx_calibration_strategy", "strategy_name", "calculation_date"),
        Index("idx_calibration_date", "calculation_date"),
        Index("idx_calibration_well_calibrated", "is_well_calibrated", "calculation_date"),
        CheckConstraint("brier_score >= 0 AND brier_score <= 1", name="check_brier_range"),
        CheckConstraint("expected_calibration_error >= 0 AND expected_calibration_error <= 1", name="check_ece_range"),
        CheckConstraint("n_predictions > 0", name="check_n_predictions"),
    )


class StrategyPredictionModel(Base):
    """SQLAlchemy model for strategy_predictions table.
    
    Stores individual strategy predictions for calibration analysis.
    """

    __tablename__ = "strategy_predictions"

    id = Column(Integer, primary_key=True)
    strategy_name = Column(String(100), nullable=False)
    market_id = Column(String(255), ForeignKey("markets.id", ondelete="CASCADE"), nullable=False)
    outcome_id = Column(String(255), nullable=True)
    predicted_probability = Column(Numeric(5, 4), nullable=False)
    actual_outcome = Column(Boolean, nullable=True)  # NULL if not yet resolved
    prediction_timestamp = Column(DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc))
    resolution_timestamp = Column(DateTime(timezone=True), nullable=True)
    category = Column(String(100), nullable=True)

    # Relationships
    market = relationship("MarketModel")

    # Constraints and Indexes
    __table_args__ = (
        Index("idx_predictions_strategy", "strategy_name", "prediction_timestamp"),
        Index("idx_predictions_market", "market_id"),
        Index("idx_predictions_resolved", "actual_outcome"),
        Index("idx_predictions_pending", "prediction_timestamp"),
        Index("idx_predictions_for_calibration", "strategy_name", "resolution_timestamp", "actual_outcome"),
        CheckConstraint("predicted_probability >= 0 AND predicted_probability <= 1", name="check_predicted_prob_range"),
    )


class PortfolioCorrelationModel(Base):
    """SQLAlchemy model for portfolio_correlations table.
    
    Tracks correlations between positions for portfolio risk management.
    """

    __tablename__ = "portfolio_correlations"

    id = Column(Integer, primary_key=True)
    position_id_1 = Column(String(255), nullable=False)
    position_id_2 = Column(String(255), nullable=False)
    correlation = Column(Numeric(5, 4), nullable=False)
    calculation_timestamp = Column(DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc))
    lookback_hours = Column(Integer, nullable=False, default=168)
    n_observations = Column(Integer, nullable=False)
    p_value = Column(Numeric(10, 6), nullable=True)
    is_significant = Column(Boolean, nullable=True)

    # Constraints and Indexes
    __table_args__ = (
        UniqueConstraint("position_id_1", "position_id_2", "calculation_timestamp", name="uq_portfolio_correlation"),
        Index("idx_corr_position_1", "position_id_1", "calculation_timestamp"),
        Index("idx_corr_position_2", "position_id_2", "calculation_timestamp"),
        Index("idx_corr_timestamp", "calculation_timestamp"),
        CheckConstraint("correlation >= -1 AND correlation <= 1", name="check_correlation_range"),
        CheckConstraint("position_id_1 < position_id_2", name="check_position_ordering"),
    )


class ActivePositionModel(Base):
    """SQLAlchemy model for active_positions table.
    
    Snapshot of current portfolio positions.
    """

    __tablename__ = "active_positions"

    id = Column(Integer, primary_key=True)
    position_id = Column(String(255), unique=True, nullable=False)
    market_id = Column(String(255), ForeignKey("markets.id", ondelete="CASCADE"), nullable=False)
    outcome_id = Column(String(255), nullable=True)
    position_size = Column(Numeric(20, 8), nullable=False)
    entry_price = Column(Numeric(5, 4), nullable=False)
    current_price = Column(Numeric(5, 4), nullable=True)
    unrealized_pnl = Column(Numeric(20, 8), nullable=True)
    position_std = Column(Numeric(10, 6), nullable=True)
    category = Column(String(100), nullable=True)
    strategy_name = Column(String(100), nullable=True)
    opened_at = Column(DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc))
    last_updated = Column(DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc), onupdate=lambda: datetime.now(timezone.utc))

    # Relationships
    market = relationship("MarketModel")

    # Constraints and Indexes
    __table_args__ = (
        Index("idx_active_positions_market", "market_id"),
        Index("idx_active_positions_strategy", "strategy_name"),
        Index("idx_active_positions_category", "category"),
        Index("idx_active_positions_size", "position_size"),
        CheckConstraint("position_size > 0", name="check_position_size"),
        CheckConstraint("entry_price >= 0 AND entry_price <= 1", name="check_entry_price_range"),
        CheckConstraint("current_price IS NULL OR (current_price >= 0 AND current_price <= 1)", name="check_current_price_range"),
    )
