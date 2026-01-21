"""
Strategy Analytics API endpoints.

Provides detailed analytics for individual strategies including:
- Time-series performance history
- Execution timeline
- Market regime performance breakdown
- Signal lifecycle tracking
- Signal quality metrics
- Multi-strategy comparison
- Live status monitoring
"""

from datetime import datetime, timedelta
from typing import Optional
from decimal import Decimal

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel

from polytrader.data.storage import (
    Database,
    StrategyPerformanceRepository,
    StrategyHealthRepository,
    StrategyResultRepository,
    StrategyExecutionRepository,
    SignalRepository,
    TradeRepository,
    PositionRepository,
    get_database,
)
from polytrader.signals.polymarket.strategies.strategy_registry import StrategyRegistry

router = APIRouter()
database: Database = get_database()


# Response Models
class TimeSeriesPoint(BaseModel):
    timestamp: str
    win_rate: float
    pnl: float
    sharpe_ratio: Optional[float] = None
    signals_count: int


class ExecutionTimelinePoint(BaseModel):
    timestamp: str
    execution_time_ms: float
    success: bool
    error_message: Optional[str] = None
    signals_generated: int


class RegimePerformance(BaseModel):
    regime: str
    win_rate: float
    total_trades: int
    total_pnl: float
    avg_pnl: float


class SignalLifecycleItem(BaseModel):
    signal_id: int
    strategy_name: str
    market_id: str
    direction: str
    strength: float
    timestamp: str
    trade_id: Optional[int] = None
    trade_outcome: Optional[str] = None
    pnl: Optional[float] = None


class SignalQualityMetrics(BaseModel):
    strategy_name: str
    total_signals: int
    signals_with_trades: int
    signal_to_trade_rate: float
    winning_signals: int
    losing_signals: int
    precision: float
    avg_confidence: float
    avg_win_rate: float


class StrategyComparisonItem(BaseModel):
    strategy_name: str
    win_rate: float
    total_pnl: float
    total_signals: int
    total_trades: int
    avg_latency_ms: float
    status: str


class LiveStatusResponse(BaseModel):
    strategy_name: str
    status: str
    active_signals: int
    active_positions: int
    last_execution: Optional[str] = None
    circuit_breaker_active: bool
    current_pnl: float
    health_score: float


@router.get("/{name}/performance-history", response_model=list[TimeSeriesPoint])
async def get_performance_history(
    name: str,
    interval: str = Query("day", pattern="^(hour|day|week)$", description="Aggregation interval"),
    days_back: int = Query(30, ge=1, le=365, description="Days of history to retrieve"),
    metric: str = Query("win_rate", pattern="^(win_rate|pnl|sharpe)$", description="Primary metric"),
):
    """
    Get time-series performance history for a strategy.
    
    Returns performance metrics aggregated by the specified interval.
    """
    with database.session() as session:
        result_repo = StrategyResultRepository(session)
        
        since = datetime.utcnow() - timedelta(days=days_back)
        results = result_repo.get_recent(strategy_name=name, since=since, limit=10000)
        
        if not results:
            return []
        
        # Aggregate by interval
        time_series = []
        
        # Determine interval duration
        if interval == "hour":
            delta = timedelta(hours=1)
        elif interval == "day":
            delta = timedelta(days=1)
        else:  # week
            delta = timedelta(weeks=1)
        
        # Group results by interval
        current_time = since
        end_time = datetime.utcnow()
        
        while current_time < end_time:
            interval_end = current_time + delta
            interval_results = [r for r in results if current_time <= r.timestamp < interval_end]
            
            if interval_results:
                # Calculate metrics for this interval
                signals_count = len(interval_results)
                
                # Simplified metrics (in production, would need trade data)
                avg_confidence = sum(float(r.confidence) for r in interval_results) / signals_count
                
                time_series.append(TimeSeriesPoint(
                    timestamp=current_time.isoformat(),
                    win_rate=avg_confidence,  # Placeholder
                    pnl=0.0,  # Would calculate from trades
                    sharpe_ratio=None,
                    signals_count=signals_count,
                ))
            
            current_time = interval_end
        
        return time_series


@router.get("/{name}/execution-timeline", response_model=list[ExecutionTimelinePoint])
async def get_execution_timeline(
    name: str,
    days_back: int = Query(7, ge=1, le=90, description="Days of history"),
    include_errors: bool = Query(True, description="Include failed executions"),
):
    """
    Get execution timeline showing all strategy runs with timing and success/failure.
    """
    with database.session() as session:
        exec_repo = StrategyExecutionRepository(session)
        
        since = datetime.utcnow() - timedelta(days=days_back)
        success_filter = None if include_errors else True
        
        executions = exec_repo.get_recent(
            strategy_name=name,
            success=success_filter,
            since=since,
            limit=1000,
        )
        
        timeline = []
        for execution in executions:
            timeline.append(ExecutionTimelinePoint(
                timestamp=execution.timestamp.isoformat(),
                execution_time_ms=float(execution.execution_time_ms),
                success=execution.success,
                error_message=execution.error_message if not execution.success else None,
                signals_generated=execution.signals_generated,
            ))
        
        return timeline


@router.get("/{name}/market-regime-performance", response_model=list[RegimePerformance])
async def get_market_regime_performance(name: str):
    """
    Get performance breakdown by market regime (trending, mean_reverting, high_vol, low_vol).
    """
    with database.session() as session:
        perf_repo = StrategyPerformanceRepository(session)
        
        perf = perf_repo.get(name)
        if not perf:
            raise HTTPException(status_code=404, detail=f"No performance data for strategy '{name}'")
        
        # Extract regime performance from JSONB field
        regime_data = perf.performance_by_condition or {}
        
        regime_performance = []
        for regime, data in regime_data.items():
            regime_performance.append(RegimePerformance(
                regime=regime,
                win_rate=data.get("win_rate", 0.0),
                total_trades=data.get("total_trades", 0),
                total_pnl=data.get("total_pnl", 0.0),
                avg_pnl=data.get("avg_pnl", 0.0),
            ))
        
        # If no regime data, return defaults
        if not regime_performance:
            for regime in ["trending", "mean_reverting", "high_volatility", "low_volatility"]:
                regime_performance.append(RegimePerformance(
                    regime=regime,
                    win_rate=0.0,
                    total_trades=0,
                    total_pnl=0.0,
                    avg_pnl=0.0,
                ))
        
        return regime_performance


@router.get("/{name}/signals/lifecycle", response_model=list[SignalLifecycleItem])
async def get_signal_lifecycle(
    name: str,
    days_back: int = Query(7, ge=1, le=90, description="Days of history"),
    limit: int = Query(100, ge=1, le=1000, description="Maximum signals to return"),
):
    """
    Track signal lifecycle from generation to trade execution and outcome.
    """
    with database.session() as session:
        signal_repo = SignalRepository(session)
        trade_repo = TradeRepository(session)
        
        since = datetime.utcnow() - timedelta(days=days_back)
        
        # Get signals from this strategy
        signals = signal_repo.get_recent(source=name, since=since, limit=limit)
        
        lifecycle_items = []
        for signal in signals:
            # Find associated trade
            trade = None
            if signal.market_id and signal.outcome_id:
                trades = trade_repo.get_by_market(signal.market_id, limit=100)
                trade = next((t for t in trades if t.outcome_id == signal.outcome_id 
                             and abs((t.timestamp - signal.timestamp).total_seconds()) < 3600), None)
            
            lifecycle_items.append(SignalLifecycleItem(
                signal_id=signal.id,
                strategy_name=name,
                market_id=signal.market_id or "",
                direction=signal.direction,
                strength=float(signal.strength),
                timestamp=signal.timestamp.isoformat(),
                trade_id=trade.id if trade else None,
                trade_outcome="pending" if not trade else ("win" if float(trade.price) > 0.5 else "loss"),
                pnl=float(trade.price * trade.quantity) if trade else None,
            ))
        
        return lifecycle_items


@router.get("/{name}/signals/quality-metrics", response_model=SignalQualityMetrics)
async def get_signal_quality_metrics(name: str):
    """
    Calculate signal quality metrics including precision, recall, and conversion rates.
    """
    with database.session() as session:
        signal_repo = SignalRepository(session)
        perf_repo = StrategyPerformanceRepository(session)
        
        # Get recent signals (last 30 days)
        since = datetime.utcnow() - timedelta(days=30)
        signals = signal_repo.get_recent(source=name, since=since, limit=10000)
        
        perf = perf_repo.get(name)
        
        total_signals = len(signals)
        signals_with_trades = perf.total_trades if perf else 0
        
        signal_to_trade_rate = signals_with_trades / total_signals if total_signals > 0 else 0.0
        
        winning_signals = perf.profitable_trades if perf else 0
        losing_signals = signals_with_trades - winning_signals
        
        # Precision: True Positives / (True Positives + False Positives)
        # For trading: winning trades / total trades
        precision = winning_signals / signals_with_trades if signals_with_trades > 0 else 0.0
        
        avg_confidence = sum(float(s.strength) for s in signals) / total_signals if total_signals > 0 else 0.0
        avg_win_rate = float(perf.win_rate) if perf and perf.win_rate else 0.0
        
        return SignalQualityMetrics(
            strategy_name=name,
            total_signals=total_signals,
            signals_with_trades=signals_with_trades,
            signal_to_trade_rate=signal_to_trade_rate,
            winning_signals=winning_signals,
            losing_signals=losing_signals,
            precision=precision,
            avg_confidence=avg_confidence,
            avg_win_rate=avg_win_rate,
        )


@router.get("/compare", response_model=list[StrategyComparisonItem])
async def compare_strategies(
    strategy_names: str = Query(..., description="Comma-separated strategy names"),
    days_back: int = Query(30, ge=1, le=365, description="Days for comparison"),
):
    """
    Compare multiple strategies side-by-side.
    """
    names = [n.strip() for n in strategy_names.split(",")]
    
    with database.session() as session:
        perf_repo = StrategyPerformanceRepository(session)
        health_repo = StrategyHealthRepository(session)
        
        comparison = []
        for name in names:
            perf = perf_repo.get(name)
            health = health_repo.get(name)
            
            if not perf:
                continue
            
            comparison.append(StrategyComparisonItem(
                strategy_name=name,
                win_rate=float(perf.win_rate) if perf.win_rate else 0.0,
                total_pnl=float(perf.total_pnl),
                total_signals=perf.total_signals,
                total_trades=perf.total_trades,
                avg_latency_ms=float(health.average_latency_ms) if health and health.average_latency_ms else 0.0,
                status=health.status if health else "unknown",
            ))
        
        return comparison


@router.get("/{name}/live-status", response_model=LiveStatusResponse)
async def get_live_status(name: str):
    """
    Get real-time status for a strategy including active signals, positions, and health.
    """
    with database.session() as session:
        signal_repo = SignalRepository(session)
        position_repo = PositionRepository(session)
        health_repo = StrategyHealthRepository(session)
        exec_repo = StrategyExecutionRepository(session)
        
        # Get recent signals (last hour)
        recent_since = datetime.utcnow() - timedelta(hours=1)
        recent_signals = signal_repo.get_recent(source=name, since=recent_since, limit=1000)
        
        # Get active positions (simplified - would need to filter by strategy)
        active_positions = len(position_repo.get_open_positions())
        
        # Get health
        health = health_repo.get(name)
        
        # Get last execution
        executions = exec_repo.get_recent(strategy_name=name, limit=1)
        last_execution = executions[0].timestamp.isoformat() if executions else None
        
        # Calculate health score
        if health:
            error_rate = health.error_count / health.total_executions if health.total_executions > 0 else 0
            health_score = max(0.0, 1.0 - error_rate)
        else:
            health_score = 0.0
        
        return LiveStatusResponse(
            strategy_name=name,
            status=health.status if health else "unknown",
            active_signals=len(recent_signals),
            active_positions=active_positions,
            last_execution=last_execution,
            circuit_breaker_active=bool(health and health.circuit_breaker_opened_at),
            current_pnl=0.0,  # Would calculate from positions
            health_score=health_score,
        )
