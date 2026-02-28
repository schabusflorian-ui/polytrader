"""
SQLAlchemy models for factor analysis tables.

Based on migration 016: Add Factor Analysis Tables
"""

from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy import (
    CheckConstraint,
    Column,
    Date,
    DateTime,
    Float,
    Index,
    Integer,
    String,
    UniqueConstraint,
)
from sqlalchemy.orm import relationship

from polytrader.data.storage.models import Base


class MarketFactorScoreModel(Base):
    """SQLAlchemy model for market_factor_scores table.
    
    Stores factor scores for individual markets at specific dates.
    """

    __tablename__ = "market_factor_scores"

    id = Column(Integer, primary_key=True, autoincrement=True)
    market_id = Column(String(255), nullable=False)
    score_date = Column(DateTime(timezone=True), nullable=False)
    
    # Raw factor values
    liquidity_factor = Column(Float, nullable=True)
    volume_factor = Column(Float, nullable=True)
    time_to_close_factor = Column(Float, nullable=True)
    
    # Category factors (one-hot encoded, 0 or 1)
    category_politics = Column(Float, nullable=True)
    category_crypto = Column(Float, nullable=True)
    category_sports = Column(Float, nullable=True)
    
    # Derived factors
    momentum_factor = Column(Float, nullable=True)
    volatility_factor = Column(Float, nullable=True)
    
    # Percentile ranks (0-100)
    liquidity_percentile = Column(Float, nullable=True)
    volume_percentile = Column(Float, nullable=True)
    momentum_percentile = Column(Float, nullable=True)
    volatility_percentile = Column(Float, nullable=True)
    
    # Composite scores
    composite_score = Column(Float, nullable=True)

    # Phase 2 Trading Behavior Factors (NEW - enables WhaleFollowingStrategy)
    smart_money_factor = Column(Float, nullable=True)  # 0-1, quality of whale traders
    whale_activity_factor = Column(Float, nullable=True)  # 0-1, whale activity level
    market_profitability_factor = Column(Float, nullable=True)  # Historical edge/Sharpe

    # Phase 2 Quality Factors
    quality_factor = Column(Float, nullable=True)  # 0-1, resolution quality
    manipulation_risk_factor = Column(Float, nullable=True)  # 0-1, suspicious patterns

    # Phase 2 Flow Factors
    flow_imbalance_factor = Column(Float, nullable=True)  # -1 to 1, buy/sell pressure
    orderbook_pressure_factor = Column(Float, nullable=True)  # -1 to 1, bid/ask imbalance

    # Phase 3 Professional Whale Factors
    sentiment_divergence_factor = Column(Float, nullable=True)  # -1 to 1, whale vs retail
    crowding_risk_factor = Column(Float, nullable=True)  # 0-1, position concentration
    smart_money_momentum_factor = Column(Float, nullable=True)  # -1 to 1, recent whale trend
    tier_performance_factor = Column(Float, nullable=True)  # 0-1, whale win rate

    # Market Structure Factors
    market_age_factor = Column(Float, nullable=True)  # log(hours + 1), lower = newer = more mispricing

    # Metadata
    universe_size = Column(Integer, nullable=True)
    calculation_version = Column(String(50), default="1.0")
    created_at = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))
    updated_at = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), onupdate=lambda: datetime.now(timezone.utc))
    
    # Constraints
    __table_args__ = (
        UniqueConstraint("market_id", "score_date", name="market_factor_scores_unique"),
        Index("idx_market_factor_scores_market_id", "market_id"),
        Index("idx_market_factor_scores_score_date", "score_date"),
        Index("idx_market_factor_scores_market_date", "market_id", "score_date"),
        Index("idx_market_factor_scores_composite", "composite_score"),
    )


class DailyFactorReturnModel(Base):
    """SQLAlchemy model for daily_factor_returns table.
    
    Stores daily returns for each factor (long-short portfolio returns).
    """

    __tablename__ = "daily_factor_returns"

    id = Column(Integer, primary_key=True, autoincrement=True)
    return_date = Column(Date, nullable=False, unique=True)
    
    # Market factor
    mkt_rf = Column(Float, nullable=True)
    
    # Polymarket-specific factors
    liq = Column(Float, nullable=True)
    vol_factor = Column(Float, nullable=True)
    mom = Column(Float, nullable=True)
    ttc = Column(Float, nullable=True)
    
    # Category factors
    politics = Column(Float, nullable=True)
    crypto = Column(Float, nullable=True)
    sports = Column(Float, nullable=True)
    
    # Metadata
    universe_size = Column(Integer, nullable=True)
    calculation_method = Column(String(100), default="long_short_terciles")
    created_at = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))
    
    # Constraints
    __table_args__ = (
        UniqueConstraint("return_date", name="daily_factor_returns_unique"),
        Index("idx_daily_factor_returns_date", "return_date"),
    )


class PortfolioFactorExposureModel(Base):
    """SQLAlchemy model for portfolio_factor_exposures table.
    
    Stores portfolio-level factor exposures at specific snapshots.
    """

    __tablename__ = "portfolio_factor_exposures"

    id = Column(Integer, primary_key=True, autoincrement=True)
    portfolio_id = Column(Integer, nullable=True)
    strategy_name = Column(String(255), nullable=True)
    snapshot_date = Column(DateTime(timezone=True), nullable=False)
    
    # Average factor scores (weighted by position size)
    avg_liquidity_score = Column(Float, nullable=True)
    avg_volume_score = Column(Float, nullable=True)
    avg_momentum_score = Column(Float, nullable=True)
    avg_volatility_score = Column(Float, nullable=True)
    
    # Factor tilts (-1 to +1, relative to market neutral)
    liquidity_tilt = Column(Float, nullable=True)
    volume_tilt = Column(Float, nullable=True)
    momentum_tilt = Column(Float, nullable=True)
    volatility_tilt = Column(Float, nullable=True)
    
    # Category exposures (% of portfolio)
    politics_exposure = Column(Float, nullable=True)
    crypto_exposure = Column(Float, nullable=True)
    sports_exposure = Column(Float, nullable=True)
    
    # Portfolio statistics
    position_count = Column(Integer, nullable=True)
    total_notional = Column(Float, nullable=True)
    herfindahl_index = Column(Float, nullable=True)
    
    # Risk metrics
    estimated_beta = Column(Float, nullable=True)
    estimated_alpha = Column(Float, nullable=True)
    r_squared = Column(Float, nullable=True)
    
    # Metadata
    created_at = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))
    updated_at = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), onupdate=lambda: datetime.now(timezone.utc))
    
    # Constraints
    __table_args__ = (
        CheckConstraint(
            "(portfolio_id IS NOT NULL AND strategy_name IS NULL) OR "
            "(portfolio_id IS NULL AND strategy_name IS NOT NULL)",
            name="portfolio_factor_exposures_check"
        ),
        Index("idx_portfolio_factor_exposures_portfolio", "portfolio_id", "snapshot_date"),
        Index("idx_portfolio_factor_exposures_strategy", "strategy_name", "snapshot_date"),
        Index("idx_portfolio_factor_exposures_date", "snapshot_date"),
    )


class MarketFactorExposureModel(Base):
    """SQLAlchemy model for market_factor_exposures table.
    
    Stores factor regression results for individual markets.
    """

    __tablename__ = "market_factor_exposures"

    id = Column(Integer, primary_key=True, autoincrement=True)
    market_id = Column(String(255), nullable=False)
    analysis_date = Column(DateTime(timezone=True), nullable=False)
    lookback_days = Column(Integer, default=30)
    
    # Factor betas (exposure coefficients)
    beta_mkt = Column(Float, nullable=True)
    beta_liq = Column(Float, nullable=True)
    beta_vol = Column(Float, nullable=True)
    beta_mom = Column(Float, nullable=True)
    beta_ttc = Column(Float, nullable=True)
    
    # Regression statistics
    alpha = Column(Float, nullable=True)
    r_squared = Column(Float, nullable=True)
    residual_vol = Column(Float, nullable=True)
    information_ratio = Column(Float, nullable=True)
    
    # Data quality
    observations = Column(Integer, nullable=True)
    
    # Metadata
    created_at = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))
    
    # Constraints
    __table_args__ = (
        UniqueConstraint("market_id", "analysis_date", "lookback_days", name="market_factor_exposures_unique"),
        Index("idx_market_factor_exposures_market", "market_id", "analysis_date"),
        Index("idx_market_factor_exposures_alpha", "alpha"),
    )
