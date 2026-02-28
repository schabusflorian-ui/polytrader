"""
Repository for strategy-related operations (performance, health, results, execution, state).
"""

from __future__ import annotations

from datetime import datetime, timezone
from decimal import Decimal
from typing import Optional

from sqlalchemy import desc
from sqlalchemy.orm import Session

from polytrader.core.logging import get_logger
from polytrader.data.storage.models import (
    StrategyExecutionModel,
    StrategyHealthModel,
    StrategyPerformanceModel,
    StrategyResultModel,
    StrategyStateModel,
)

logger = get_logger(__name__)


class StrategyPerformanceRepository:
    """Repository for strategy performance operations."""

    def __init__(self, session: Session) -> None:
        """Initialize repository with session.

        Args:
            session: Database session.
        """
        self.session = session

    def get(self, strategy_name: str) -> Optional[StrategyPerformanceModel]:
        """Get performance metrics for strategy.

        Args:
            strategy_name: Strategy name.

        Returns:
            Performance model or None if not found.
        """
        return self.session.query(StrategyPerformanceModel).filter(
            StrategyPerformanceModel.strategy_name == strategy_name
        ).first()

    def get_or_create(self, strategy_name: str) -> StrategyPerformanceModel:
        """Get or create performance metrics.

        Args:
            strategy_name: Strategy name.

        Returns:
            Performance model.
        """
        perf = self.get(strategy_name)
        if not perf:
            perf = StrategyPerformanceModel(strategy_name=strategy_name)
            self.session.add(perf)
        return perf

    def update(
        self,
        strategy_name: str,
        total_signals: Optional[int] = None,
        total_trades: Optional[int] = None,
        profitable_trades: Optional[int] = None,
        total_pnl: Optional[Decimal] = None,
        win_rate: Optional[float] = None,
        average_pnl: Optional[Decimal] = None,
        last_signal_time: Optional[datetime] = None,
        last_trade_time: Optional[datetime] = None,
        performance_by_condition: Optional[dict] = None,
    ) -> StrategyPerformanceModel:
        """Update performance metrics.

        Args:
            strategy_name: Strategy name.
            total_signals: Total signals (optional).
            total_trades: Total trades (optional).
            profitable_trades: Profitable trades (optional).
            total_pnl: Total P&L (optional).
            win_rate: Win rate (optional).
            average_pnl: Average P&L (optional).
            last_signal_time: Last signal time (optional).
            last_trade_time: Last trade time (optional).
            performance_by_condition: Performance by condition (optional).

        Returns:
            Updated performance model.
        """
        perf = self.get_or_create(strategy_name)

        if total_signals is not None:
            perf.total_signals = total_signals
        if total_trades is not None:
            perf.total_trades = total_trades
        if profitable_trades is not None:
            perf.profitable_trades = profitable_trades
        if total_pnl is not None:
            perf.total_pnl = total_pnl
        if win_rate is not None:
            perf.win_rate = Decimal(str(win_rate))
        if average_pnl is not None:
            perf.average_pnl = average_pnl
        if last_signal_time is not None:
            perf.last_signal_time = last_signal_time
        if last_trade_time is not None:
            perf.last_trade_time = last_trade_time
        if performance_by_condition is not None:
            perf.performance_by_condition = performance_by_condition

        perf.updated_at = datetime.now(timezone.utc)
        return perf

    def get_all(self) -> list[StrategyPerformanceModel]:
        """Get all performance metrics.

        Returns:
            List of performance models.
        """
        return self.session.query(StrategyPerformanceModel).all()

    def get_top_by_win_rate(self, limit: int = 10) -> list[StrategyPerformanceModel]:
        """Get top strategies by win rate.

        Args:
            limit: Maximum number of results.

        Returns:
            List of performance models.
        """
        return (
            self.session.query(StrategyPerformanceModel)
            .filter(StrategyPerformanceModel.total_trades > 0)
            .order_by(desc(StrategyPerformanceModel.win_rate))
            .limit(limit)
            .all()
        )


class StrategyHealthRepository:
    """Repository for strategy health operations."""

    def __init__(self, session: Session) -> None:
        """Initialize repository with session.

        Args:
            session: Database session.
        """
        self.session = session

    def get(self, strategy_name: str) -> Optional[StrategyHealthModel]:
        """Get health metrics for strategy.

        Args:
            strategy_name: Strategy name.

        Returns:
            Health model or None if not found.
        """
        return self.session.query(StrategyHealthModel).filter(
            StrategyHealthModel.strategy_name == strategy_name
        ).first()

    def get_or_create(self, strategy_name: str) -> StrategyHealthModel:
        """Get or create health metrics.

        Args:
            strategy_name: Strategy name.

        Returns:
            Health model.
        """
        health = self.get(strategy_name)
        if not health:
            health = StrategyHealthModel(strategy_name=strategy_name)
            self.session.add(health)
        return health

    def update(
        self,
        strategy_name: str,
        status: Optional[str] = None,
        total_executions: Optional[int] = None,
        error_count: Optional[int] = None,
        success_count: Optional[int] = None,
        average_latency_ms: Optional[float] = None,
        last_error_time: Optional[datetime] = None,
        last_success_time: Optional[datetime] = None,
        circuit_breaker_opened_at: Optional[datetime] = None,
    ) -> StrategyHealthModel:
        """Update health metrics.

        Args:
            strategy_name: Strategy name.
            status: Health status (optional).
            total_executions: Total executions (optional).
            error_count: Error count (optional).
            success_count: Success count (optional).
            average_latency_ms: Average latency (optional).
            last_error_time: Last error time (optional).
            last_success_time: Last success time (optional).
            circuit_breaker_opened_at: Circuit breaker opened time (optional).

        Returns:
            Updated health model.
        """
        health = self.get_or_create(strategy_name)

        if status is not None:
            health.status = status
        if total_executions is not None:
            health.total_executions = total_executions
        if error_count is not None:
            health.error_count = error_count
        if success_count is not None:
            health.success_count = success_count
        if average_latency_ms is not None:
            health.average_latency_ms = Decimal(str(average_latency_ms))
        if last_error_time is not None:
            health.last_error_time = last_error_time
        if last_success_time is not None:
            health.last_success_time = last_success_time
        if circuit_breaker_opened_at is not None:
            health.circuit_breaker_opened_at = circuit_breaker_opened_at

        health.updated_at = datetime.now(timezone.utc)
        return health

    def get_all(self) -> list[StrategyHealthModel]:
        """Get all health metrics.

        Returns:
            List of health models.
        """
        return self.session.query(StrategyHealthModel).all()

    def get_unhealthy(self) -> list[StrategyHealthModel]:
        """Get unhealthy strategies.

        Returns:
            List of unhealthy health models.
        """
        return (
            self.session.query(StrategyHealthModel)
            .filter(StrategyHealthModel.status.in_(["degraded", "unhealthy", "circuit_open"]))
            .all()
        )


class StrategyResultRepository:
    """Repository for strategy result operations."""

    def __init__(self, session: Session) -> None:
        """Initialize repository with session.

        Args:
            session: Database session.
        """
        self.session = session

    def create(self, result) -> StrategyResultModel:
        """Create strategy result.

        Args:
            result: StrategyResult object.

        Returns:
            Created result model.
        """
        db_result = StrategyResultModel(
            strategy_name=result.strategy_name,
            market_id=result.signals[0].market_id if result.signals else None,
            outcome_id=result.signals[0].outcome_id if result.signals else None,
            signals_generated=len(result.signals),
            confidence=Decimal(str(result.confidence)),
            market_conditions=result.market_conditions if result.market_conditions else None,
            metadata=result.metadata if result.metadata else None,
            execution_latency_ms=Decimal(str(result.execution_latency_ms)),
            timestamp=result.timestamp,
        )
        self.session.add(db_result)
        return db_result

    def bulk_create(self, results: list) -> list[StrategyResultModel]:
        """Bulk create strategy results (optimized for high-frequency writes).

        Args:
            results: List of StrategyResult objects.

        Returns:
            List of created result models.
        """
        db_results = []
        for result in results:
            db_result = StrategyResultModel(
                strategy_name=result.strategy_name,
                market_id=result.signals[0].market_id if result.signals else None,
                outcome_id=result.signals[0].outcome_id if result.signals else None,
                signals_generated=len(result.signals),
                confidence=Decimal(str(result.confidence)),
                market_conditions=result.market_conditions if result.market_conditions else None,
                metadata=result.metadata if result.metadata else None,
                execution_latency_ms=Decimal(str(result.execution_latency_ms)),
                timestamp=result.timestamp,
            )
            db_results.append(db_result)

        self.session.bulk_save_objects(db_results)
        return db_results

    def get_recent(
        self,
        strategy_name: Optional[str] = None,
        market_id: Optional[str] = None,
        limit: int = 100,
        since: Optional[datetime] = None,
    ) -> list[StrategyResultModel]:
        """Get recent strategy results.

        Args:
            strategy_name: Strategy name (optional).
            market_id: Market ID (optional).
            limit: Maximum number of results.
            since: Get results since this time (optional).

        Returns:
            List of result models.
        """
        query = self.session.query(StrategyResultModel)

        if strategy_name:
            query = query.filter(StrategyResultModel.strategy_name == strategy_name)
        if market_id:
            query = query.filter(StrategyResultModel.market_id == market_id)
        if since:
            query = query.filter(StrategyResultModel.timestamp >= since)

        return query.order_by(desc(StrategyResultModel.timestamp)).limit(limit).all()


class StrategyExecutionRepository:
    """Repository for strategy execution history operations."""

    def __init__(self, session: Session) -> None:
        """Initialize repository with session.

        Args:
            session: Database session.
        """
        self.session = session

    def create(
        self,
        strategy_name: str,
        execution_time_ms: float,
        success: bool,
        market_id: Optional[str] = None,
        outcome_id: Optional[str] = None,
        error_message: Optional[str] = None,
        error_type: Optional[str] = None,
        signals_generated: int = 0,
    ) -> StrategyExecutionModel:
        """Create execution record.

        Args:
            strategy_name: Strategy name.
            execution_time_ms: Execution time in milliseconds.
            success: Whether execution succeeded.
            market_id: Market ID (optional).
            outcome_id: Outcome ID (optional).
            error_message: Error message (optional).
            error_type: Error type (optional).
            signals_generated: Number of signals generated.

        Returns:
            Created execution model.
        """
        db_execution = StrategyExecutionModel(
            strategy_name=strategy_name,
            market_id=market_id,
            outcome_id=outcome_id,
            execution_time_ms=Decimal(str(execution_time_ms)),
            success=success,
            error_message=error_message,
            error_type=error_type,
            signals_generated=signals_generated,
            timestamp=datetime.now(timezone.utc),
        )
        self.session.add(db_execution)
        return db_execution

    def bulk_create(self, executions: list[dict]) -> list[StrategyExecutionModel]:
        """Bulk create execution records (optimized for high-frequency writes).

        Args:
            executions: List of execution dictionaries.

        Returns:
            List of created execution models.
        """
        db_executions = []
        for exec_data in executions:
            db_execution = StrategyExecutionModel(
                strategy_name=exec_data["strategy_name"],
                market_id=exec_data.get("market_id"),
                outcome_id=exec_data.get("outcome_id"),
                execution_time_ms=Decimal(str(exec_data["execution_time_ms"])),
                success=exec_data["success"],
                error_message=exec_data.get("error_message"),
                error_type=exec_data.get("error_type"),
                signals_generated=exec_data.get("signals_generated", 0),
                timestamp=exec_data.get("timestamp", datetime.now(timezone.utc)),
            )
            db_executions.append(db_execution)

        self.session.bulk_save_objects(db_executions)
        return db_executions

    def get_recent(
        self,
        strategy_name: Optional[str] = None,
        market_id: Optional[str] = None,
        success: Optional[bool] = None,
        limit: int = 100,
        since: Optional[datetime] = None,
    ) -> list[StrategyExecutionModel]:
        """Get recent execution records.

        Args:
            strategy_name: Strategy name (optional).
            market_id: Market ID (optional).
            success: Success filter (optional).
            limit: Maximum number of results.
            since: Get executions since this time (optional).

        Returns:
            List of execution models.
        """
        query = self.session.query(StrategyExecutionModel)

        if strategy_name:
            query = query.filter(StrategyExecutionModel.strategy_name == strategy_name)
        if market_id:
            query = query.filter(StrategyExecutionModel.market_id == market_id)
        if success is not None:
            query = query.filter(StrategyExecutionModel.success == success)
        if since:
            query = query.filter(StrategyExecutionModel.timestamp >= since)

        return query.order_by(desc(StrategyExecutionModel.timestamp)).limit(limit).all()

    def get_error_rate(
        self,
        strategy_name: str,
        since: Optional[datetime] = None,
    ) -> float:
        """Get error rate for strategy.

        Args:
            strategy_name: Strategy name.
            since: Calculate since this time (optional).

        Returns:
            Error rate (0.0 to 1.0).
        """
        query = self.session.query(StrategyExecutionModel).filter(
            StrategyExecutionModel.strategy_name == strategy_name
        )

        if since:
            query = query.filter(StrategyExecutionModel.timestamp >= since)

        total = query.count()
        if total == 0:
            return 0.0

        errors = query.filter(StrategyExecutionModel.success == False).count()
        return errors / total


class StrategyStateRepository:
    """Repository for strategy state persistence."""

    def __init__(self, session: Session) -> None:
        """Initialize repository with session.

        Args:
            session: Database session.
        """
        self.session = session

    def save_state(
        self,
        strategy_name: str,
        strategy_version: str,
        state_data: dict,
        state_version: str = "1.0.0",
    ) -> StrategyStateModel:
        """Save or update strategy state.

        Args:
            strategy_name: Strategy name.
            strategy_version: Strategy version.
            state_data: Strategy-specific state data (must be JSON-serializable).
            state_version: State schema version for migration support.

        Returns:
            Saved strategy state model.
        """
        existing = (
            self.session.query(StrategyStateModel)
            .filter(
                StrategyStateModel.strategy_name == strategy_name,
                StrategyStateModel.strategy_version == strategy_version,
            )
            .first()
        )

        if existing:
            existing.state_data = state_data
            existing.state_version = state_version
            existing.updated_at = datetime.now(timezone.utc)
            return existing
        else:
            new_state = StrategyStateModel(
                strategy_name=strategy_name,
                strategy_version=strategy_version,
                state_data=state_data,
                state_version=state_version,
            )
            self.session.add(new_state)
            return new_state

    def load_state(
        self,
        strategy_name: str,
        strategy_version: str,
    ) -> Optional[dict]:
        """Load strategy state.

        Args:
            strategy_name: Strategy name.
            strategy_version: Strategy version.

        Returns:
            State data dictionary or None if not found.
        """
        state = (
            self.session.query(StrategyStateModel)
            .filter(
                StrategyStateModel.strategy_name == strategy_name,
                StrategyStateModel.strategy_version == strategy_version,
            )
            .first()
        )

        if state:
            return state.state_data
        return None

    def delete_state(
        self,
        strategy_name: str,
        strategy_version: str,
    ) -> bool:
        """Delete strategy state.

        Args:
            strategy_name: Strategy name.
            strategy_version: Strategy version.

        Returns:
            True if deleted, False if not found.
        """
        state = (
            self.session.query(StrategyStateModel)
            .filter(
                StrategyStateModel.strategy_name == strategy_name,
                StrategyStateModel.strategy_version == strategy_version,
            )
            .first()
        )

        if state:
            self.session.delete(state)
            return True
        return False

    def list_states(self, strategy_name: Optional[str] = None) -> list[StrategyStateModel]:
        """List all strategy states.

        Args:
            strategy_name: Filter by strategy name (optional).

        Returns:
            List of strategy state models.
        """
        query = self.session.query(StrategyStateModel)
        if strategy_name:
            query = query.filter(StrategyStateModel.strategy_name == strategy_name)
        return query.order_by(desc(StrategyStateModel.updated_at)).all()
