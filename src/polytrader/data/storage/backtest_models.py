"""
SQLAlchemy models for backtest results persistence.

Stores backtest runs for tracking, comparison, and learning across all agents.
"""

from __future__ import annotations

from datetime import datetime
from typing import Optional
from uuid import uuid4

from sqlalchemy import (
    ARRAY,
    Boolean,
    Column,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    Text,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import relationship

from polytrader.data.storage.models import Base


class BacktestResultModel(Base):
    """SQLAlchemy model for backtest_results table.
    
    Stores complete backtest run results including:
    - Performance metrics (Sharpe, returns, drawdown, etc.)
    - Validation methodology (walk-forward, nested CV)
    - Factor analysis (alpha, exposures)
    - Regime and category performance
    - Learnings and recommendations
    """

    __tablename__ = "backtest_results"

    id = Column(Integer, primary_key=True, autoincrement=True)
    run_id = Column(UUID(as_uuid=True), unique=True, nullable=False, default=uuid4)
    
    # Agent and strategy identification
    agent_name = Column(String(100), nullable=False, index=True)
    strategy_name = Column(String(255), nullable=False, index=True)
    
    # Time range
    start_date = Column(DateTime(timezone=True), nullable=False)
    end_date = Column(DateTime(timezone=True), nullable=False)
    
    # Core performance metrics
    initial_capital = Column(Numeric(20, 8), nullable=False, default=10000)
    final_equity = Column(Numeric(20, 8), nullable=True)
    total_return_pct = Column(Numeric(10, 4), nullable=True)
    sharpe_ratio = Column(Numeric(8, 4), nullable=True)
    sortino_ratio = Column(Numeric(8, 4), nullable=True)
    max_drawdown_pct = Column(Numeric(10, 4), nullable=True)
    win_rate = Column(Numeric(5, 4), nullable=True)
    profit_factor = Column(Numeric(8, 4), nullable=True)
    calmar_ratio = Column(Numeric(8, 4), nullable=True)
    
    # Trade statistics
    total_trades = Column(Integer, default=0)
    winning_trades = Column(Integer, default=0)
    losing_trades = Column(Integer, default=0)
    avg_trade_duration_hours = Column(Numeric(10, 2), nullable=True)
    avg_edge_per_trade = Column(Numeric(8, 4), nullable=True)
    
    # Risk metrics
    var_95 = Column(Numeric(10, 4), nullable=True)
    cvar_95 = Column(Numeric(10, 4), nullable=True)
    skewness = Column(Numeric(8, 4), nullable=True)
    kurtosis = Column(Numeric(8, 4), nullable=True)
    
    # Data context
    resolved_markets_count = Column(Integer, nullable=True)
    total_markets_analyzed = Column(Integer, nullable=True)
    category_filter = Column(JSONB, nullable=True)
    
    # Parameters used
    parameters = Column(JSONB, nullable=False, default=dict)
    
    # Validation methodology
    validation_method = Column(String(50), nullable=True)
    train_sharpe = Column(Numeric(8, 4), nullable=True)
    test_sharpe = Column(Numeric(8, 4), nullable=True)
    overfitting_score = Column(Numeric(5, 4), nullable=True)
    param_stability_score = Column(Numeric(5, 4), nullable=True)
    
    # Confidence intervals
    sharpe_ci_lower = Column(Numeric(8, 4), nullable=True)
    sharpe_ci_upper = Column(Numeric(8, 4), nullable=True)
    return_ci_lower = Column(Numeric(10, 4), nullable=True)
    return_ci_upper = Column(Numeric(10, 4), nullable=True)
    
    # Factor analysis
    alpha = Column(Numeric(10, 4), nullable=True)
    alpha_significant = Column(Boolean, nullable=True)
    factor_exposures = Column(JSONB, nullable=True)
    
    # Regime analysis
    regime_performance = Column(JSONB, nullable=True)
    regime_robust = Column(Boolean, nullable=True)
    
    # Category analysis
    category_performance = Column(JSONB, nullable=True)
    best_categories = Column(ARRAY(Text), nullable=True)
    worst_categories = Column(ARRAY(Text), nullable=True)
    
    # Execution reality
    gross_sharpe = Column(Numeric(8, 4), nullable=True)
    net_sharpe = Column(Numeric(8, 4), nullable=True)
    avg_cost_per_trade = Column(Numeric(8, 4), nullable=True)
    breakeven_edge = Column(Numeric(8, 4), nullable=True)
    
    # Learnings and recommendations
    learnings = Column(JSONB, nullable=True)
    recommendations = Column(JSONB, nullable=True)
    warnings = Column(ARRAY(Text), nullable=True)
    
    # Status and metadata
    status = Column(String(50), default="completed")
    error_message = Column(Text, nullable=True)
    execution_time_seconds = Column(Numeric(10, 2), nullable=True)
    created_at = Column(DateTime(timezone=True), default=datetime.utcnow)
    updated_at = Column(DateTime(timezone=True), default=datetime.utcnow, onupdate=datetime.utcnow)
    notes = Column(Text, nullable=True)
    
    # Relationships
    trades = relationship("BacktestResultTradeModel", back_populates="backtest_result", cascade="all, delete-orphan")
    
    # Indexes
    __table_args__ = (
        Index("idx_backtest_results_agent", "agent_name", "created_at"),
        Index("idx_backtest_results_strategy", "strategy_name", "created_at"),
        Index("idx_backtest_results_agent_strategy", "agent_name", "strategy_name", "created_at"),
        Index("idx_backtest_results_sharpe", "sharpe_ratio"),
        Index("idx_backtest_results_date_range", "start_date", "end_date"),
        Index("idx_backtest_results_validation", "validation_method", "overfitting_score"),
        Index("idx_backtest_results_status", "status", "created_at"),
    )


class BacktestResultTradeModel(Base):
    """SQLAlchemy model for individual trades in a backtest run."""

    __tablename__ = "backtest_result_trades"

    id = Column(Integer, primary_key=True, autoincrement=True)
    backtest_run_id = Column(UUID(as_uuid=True), ForeignKey("backtest_results.run_id", ondelete="CASCADE"), nullable=False)
    trade_id = Column(String(255), nullable=False)
    market_id = Column(String(255), nullable=True)
    outcome_id = Column(String(255), nullable=True)
    entry_time = Column(DateTime(timezone=True), nullable=False)
    exit_time = Column(DateTime(timezone=True), nullable=True)
    entry_price = Column(Numeric(10, 8), nullable=False)
    exit_price = Column(Numeric(10, 8), nullable=True)
    quantity = Column(Numeric(20, 8), nullable=False)
    side = Column(String(10), nullable=False)
    pnl = Column(Numeric(20, 8), nullable=True)
    fee = Column(Numeric(20, 8), nullable=True)
    is_winning = Column(Boolean, nullable=True)
    strategy_name = Column(String(255), nullable=True)
    category = Column(String(100), nullable=True)
    created_at = Column(DateTime(timezone=True), default=datetime.utcnow)
    
    # Relationships
    backtest_result = relationship("BacktestResultModel", back_populates="trades")
    
    # Indexes
    __table_args__ = (
        Index("idx_backtest_trades_run", "backtest_run_id"),
        Index("idx_backtest_trades_market", "market_id"),
        Index("idx_backtest_trades_pnl", "pnl"),
    )
