"""
SQLAlchemy models for Information Coefficient (IC) metrics tables.

Based on migration 025: Add IC Metrics Table
"""

from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Column,
    DateTime,
    Float,
    Index,
    Integer,
    String,
    UniqueConstraint,
)

from polytrader.data.storage.models import Base


class StrategyICMetricModel(Base):
    """SQLAlchemy model for strategy_ic_metrics table.
    
    Stores Information Coefficient metrics for strategy validation.
    """

    __tablename__ = "strategy_ic_metrics"

    id = Column(Integer, primary_key=True, autoincrement=True)
    strategy_name = Column(String(255), nullable=False)
    analysis_timestamp = Column(DateTime(timezone=True), nullable=False)
    lookback_days = Column(Integer, nullable=False, default=90)
    
    # Core IC metrics
    ic = Column(Float, nullable=False)  # Information Coefficient (Spearman correlation)
    ic_pvalue = Column(Float, nullable=False)  # Statistical significance (p-value)
    ic_pvalue_adjusted = Column(Float, nullable=True)  # FDR-adjusted p-value
    is_significant = Column(Boolean, nullable=False)  # Whether IC is statistically significant
    is_significant_adjusted = Column(Boolean, nullable=True)  # Whether IC is significant after FDR correction
    
    # Enhanced metrics
    mutual_info = Column(Float, default=0.0)  # Mutual information (non-linear dependency)
    combined_score = Column(Float, default=0.0)  # Combined IC + MI score
    ic_std = Column(Float, default=0.0)  # Standard deviation of IC
    icir = Column(Float, default=0.0)  # IC Information Ratio (IC / std(IC))
    
    # Performance metrics
    num_signals = Column(Integer, nullable=False)  # Number of signals analyzed
    mean_return = Column(Float, nullable=False)  # Average return
    win_rate = Column(Float, nullable=False)  # Win rate
    sharpe_ratio = Column(Float, nullable=False)  # Sharpe ratio
    
    # Classification
    status = Column(String(50), nullable=False)  # STRONG | WEAK | NEGATIVE | INSUFFICIENT_DATA | NOT_SIGNIFICANT
    
    # Metadata
    created_at = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))
    
    # Constraints
    __table_args__ = (
        UniqueConstraint("strategy_name", "analysis_timestamp", "lookback_days", name="strategy_ic_metrics_unique"),
        Index("idx_strategy_ic_metrics_strategy", "strategy_name", "analysis_timestamp"),
        Index("idx_strategy_ic_metrics_timestamp", "analysis_timestamp"),
        Index("idx_strategy_ic_metrics_ic", "ic", postgresql_where="is_significant = TRUE"),
        Index("idx_strategy_ic_metrics_status", "status", "strategy_name"),
        Index("idx_strategy_ic_metrics_icir", "icir", postgresql_where="icir IS NOT NULL"),
    )


class StrategyICDecayModel(Base):
    """SQLAlchemy model for strategy_ic_decay table.
    
    Stores IC calculated over multiple time windows for decay detection.
    """

    __tablename__ = "strategy_ic_decay"

    id = Column(Integer, primary_key=True, autoincrement=True)
    strategy_name = Column(String(255), nullable=False)
    analysis_timestamp = Column(DateTime(timezone=True), nullable=False)
    
    # IC by window
    ic_30d = Column(Float, nullable=True)  # IC over last 30 days
    ic_90d = Column(Float, nullable=True)  # IC over last 90 days
    ic_180d = Column(Float, nullable=True)  # IC over last 180 days
    
    # Sample sizes
    signals_30d = Column(Integer, nullable=True)
    signals_90d = Column(Integer, nullable=True)
    signals_180d = Column(Integer, nullable=True)
    
    # Decay metrics
    decay_rate = Column(Float, nullable=True)  # Linear decay rate (IC_30d - IC_180d) / 150 days
    is_decaying = Column(Boolean, nullable=True)  # Whether IC is declining
    
    # Metadata
    created_at = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))
    
    # Constraints
    __table_args__ = (
        UniqueConstraint("strategy_name", "analysis_timestamp", name="strategy_ic_decay_unique"),
        Index("idx_strategy_ic_decay_strategy", "strategy_name", "analysis_timestamp"),
        Index("idx_strategy_ic_decay_decaying", "is_decaying", "strategy_name", postgresql_where="is_decaying = TRUE"),
    )
