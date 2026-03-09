"""
Maximum Drawdown Protector.

Portfolio-level drawdown protection with automatic position closing on breach.
Implements hard stop-loss at maximum drawdown threshold.
"""

from __future__ import annotations

import concurrent.futures
import json
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from typing import Optional, TYPE_CHECKING

from polytrader.core.account_service import AccountService
from polytrader.core.logging import get_logger
from polytrader.data.storage import Database, PositionRepository, get_database
from polytrader.data.storage.repositories import SystemStateRepository
from polytrader.data.storage.repositories.account_repository import (
    AccountRepository,
    AccountTransactionRepository,
)
from polytrader.risk.polymarket.drawdown_protection import DrawdownProtection, DrawdownStatus, DrawdownState
from polytrader.risk.polymarket.drawdown_protection_error import (
    DrawdownProtectionError,
    PositionClosureError,
)

if TYPE_CHECKING:
    from polytrader.execution.polymarket.execution_service import PolymarketExecutionService
    from polytrader.analytics.regime.integration import PositionLifecycleManager

logger = get_logger(__name__)


class MaximumDrawdownProtector:
    """Portfolio-level drawdown protection with automatic position closing.

    Monitors portfolio equity and automatically closes all positions when
    drawdown threshold is breached. Implements hard stop-loss protection.
    """

    def __init__(
        self,
        drawdown_protection: Optional[DrawdownProtection] = None,
        account_service: Optional[AccountService] = None,
        execution_service: Optional[PolymarketExecutionService] = None,
        database: Optional[Database] = None,
        account_id: str = "default",
        lifecycle_manager: Optional["PositionLifecycleManager"] = None,
        require_execution_service: bool = True,
        paper_trading: bool = False,
    ):
        """Initialize drawdown protector.

        Args:
            drawdown_protection: Drawdown protection instance (creates default if None).
            account_service: Account service (creates default if None).
            execution_service: Execution service for closing positions.
            database: Database instance (uses global if None).
            account_id: Account identifier.
            lifecycle_manager: Position lifecycle manager for state tracking (optional).
            require_execution_service: If True, raises exception if execution_service is None.
                Set to False ONLY for testing. For production, ALWAYS leave as True.
            paper_trading: If True, auto-reset after successful position closure
                instead of requiring manual intervention. Bankruptcy events are
                still recorded for analysis.

        Raises:
            DrawdownProtectionError: If require_execution_service=True and execution_service is None.
        """
        # CRITICAL: Validate execution service is provided (fail fast)
        if require_execution_service and execution_service is None:
            raise DrawdownProtectionError(
                "CRITICAL: execution_service is REQUIRED for drawdown protection. "
                "Without an execution service, positions CANNOT be closed automatically "
                "during drawdown breaches, which defeats the entire purpose of drawdown protection. "
                "This is a misconfiguration that could result in catastrophic losses. "
                "If you are testing, set require_execution_service=False explicitly."
            )

        # CRITICAL: Initialize database FIRST so it can be passed to DrawdownProtection
        self.database = database or get_database()
        self.account_id = account_id

        # CRITICAL: Pass database to DrawdownProtection for state persistence
        # This ensures drawdown state (peak equity, breach time, cooldown) survives restarts
        self.drawdown_protection = drawdown_protection or DrawdownProtection(
            database=self.database,
        )
        self.account_service = account_service or AccountService(database=self.database)
        self.execution_service = execution_service
        self.lifecycle_manager = lifecycle_manager
        self.paper_trading = paper_trading
        self._positions_closed = False
        self._last_check_time = None
        # Emergency halt is now stored in database (persistent across restarts)

    def check_and_protect(self) -> DrawdownState:
        """Check drawdown and protect if necessary.

        Monitors current equity, checks drawdown status, and automatically
        closes positions if drawdown threshold is breached.

        Returns:
            Current DrawdownState.
        """
        # Get current equity
        try:
            account = self.account_service.get_account(self.account_id)
            current_equity = account.equity
        except Exception as e:
            logger.error("failed_to_get_account_equity", error=str(e), account_id=self.account_id)
            # Return current state without updating
            return self.drawdown_protection.update_equity(Decimal("0"))

        # Update drawdown protection
        drawdown_state = self.drawdown_protection.update_equity(current_equity)

        # Check if positions should be closed
        if self.drawdown_protection.should_close_positions(drawdown_state):
            if not self._positions_closed:
                logger.critical(
                    "drawdown_threshold_breached_closing_positions",
                    current_drawdown=drawdown_state.current_drawdown,
                    threshold=drawdown_state.max_drawdown_threshold,
                    equity=float(current_equity),
                )
                self._close_all_positions(
                    peak_equity=drawdown_state.peak_equity,
                    equity_at_breach=current_equity,
                    drawdown_pct=drawdown_state.current_drawdown,
                )
                self._positions_closed = True

        # Reset flag if recovered
        if drawdown_state.status in [DrawdownStatus.NORMAL, DrawdownStatus.RECOVERED]:
            if self._positions_closed:
                logger.info(
                    "drawdown_recovered_positions_can_resume",
                    current_drawdown=drawdown_state.current_drawdown,
                )
                self._positions_closed = False

        return drawdown_state

    # Bankruptcy event tracking key in system_state
    BANKRUPTCY_EVENTS_KEY = "bankruptcy_events"

    # Position closure configuration
    # CRITICAL: Reduced from 30s to 10s for faster emergency liquidation
    # 30s per position was too slow (100 positions = 50 minutes!)
    # 10s is still enough for market order execution while reducing total time
    POSITION_CLOSURE_TIMEOUT_SECONDS = 10  # Timeout per position (reduced from 30s)
    POSITION_CLOSURE_MAX_RETRIES = 2  # Retry failed closures
    PARTIAL_FAILURE_THRESHOLD = 0.5  # Set emergency halt if more than 50% fail

    def _record_bankruptcy_event(
        self,
        peak_equity: Decimal,
        equity_at_breach: Decimal,
        drawdown_pct: float,
        positions_total: int,
        positions_closed: int,
        positions_failed: int,
        auto_reset: bool = False,
        reset_capital: Optional[Decimal] = None,
        position_detail: Optional[list[dict]] = None,
    ) -> None:
        """Record a bankruptcy/drawdown breach event for post-mortem analysis.

        Appends event to a JSON array in system_state. Events persist permanently
        so we can analyze drawdown history across the lifetime of the system.

        Args:
            peak_equity: Peak equity before the drawdown.
            equity_at_breach: Equity when breach was triggered.
            drawdown_pct: Drawdown as percentage (e.g., 0.38 for 38%).
            positions_total: Total positions that needed closing.
            positions_closed: Positions successfully closed.
            positions_failed: Positions that failed to close.
            auto_reset: Whether the account was automatically reset.
            reset_capital: Capital after reset (if auto_reset=True).
            position_detail: Per-position breakdown for post-mortem analysis.
        """
        event = {
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "peak_equity": str(peak_equity),
            "equity_at_breach": str(equity_at_breach),
            "drawdown_pct": round(drawdown_pct, 4),
            "positions_total": positions_total,
            "positions_closed": positions_closed,
            "positions_failed": positions_failed,
            "paper_trading": self.paper_trading,
        }

        if auto_reset:
            event["auto_reset"] = True
            event["reset_capital"] = str(reset_capital) if reset_capital else None

        if position_detail:
            event["position_detail"] = position_detail

        try:
            with self.database.session() as session:
                repo = SystemStateRepository(session)
                existing = repo.get(self.BANKRUPTCY_EVENTS_KEY)

                events: list = []
                if existing:
                    try:
                        events = json.loads(existing)
                    except (json.JSONDecodeError, TypeError):
                        events = []

                events.append(event)

                repo.set(
                    key=self.BANKRUPTCY_EVENTS_KEY,
                    value=json.dumps(events),
                    value_type="json",
                    description="Bankruptcy/drawdown breach events history",
                    updated_by="max_drawdown_protector",
                )

                logger.critical(
                    "bankruptcy_event_recorded",
                    event_number=len(events),
                    peak_equity=str(peak_equity),
                    equity_at_breach=str(equity_at_breach),
                    drawdown_pct=f"{drawdown_pct:.1%}",
                    positions_total=positions_total,
                    positions_closed=positions_closed,
                    positions_failed=positions_failed,
                    paper_trading=self.paper_trading,
                )

        except Exception as e:
            # Non-fatal: don't let recording failure block position closure
            logger.error(
                "failed_to_record_bankruptcy_event",
                error=str(e),
                exc_info=True,
            )

    def _close_all_positions(
        self,
        peak_equity: Decimal = Decimal("0"),
        equity_at_breach: Decimal = Decimal("0"),
        drawdown_pct: float = 0.0,
    ) -> None:
        """Close all open positions with timeout, retries, and aggressive failure handling.

        Attempts to close all positions via execution service.
        Each position closure has a timeout to prevent hanging.
        Failed closures are retried up to MAX_RETRIES times.
        Sets emergency halt if failure rate exceeds threshold.
        Records a bankruptcy event for post-mortem analysis.
        In paper trading mode, auto-resets drawdown state after successful closure.

        Args:
            peak_equity: Peak equity before drawdown (for bankruptcy recording).
            equity_at_breach: Current equity at time of breach.
            drawdown_pct: Current drawdown percentage.

        Raises:
            PositionClosureError: If positions cannot be closed during drawdown breach.
        """
        # ── Paper trading fast path ──────────────────────────────────────
        # In paper trading, positions are just DB rows. Skip fragile market
        # order execution and delete them directly. This eliminates ALL failure
        # modes (CLOB unavailable, market not found, cash constraint, timeout).
        if self.paper_trading:
            self._close_all_positions_paper(
                peak_equity=peak_equity,
                equity_at_breach=equity_at_breach,
                drawdown_pct=drawdown_pct,
            )
            return

        # ── Live trading path (market order execution) ──────────────────
        if not self.execution_service:
            error_msg = (
                "CRITICAL: execution_service is None - cannot close positions! "
                "Drawdown protection has FAILED. Manual intervention required."
            )
            logger.critical("cannot_close_positions_no_execution_service", message=error_msg)
            self._set_emergency_halt(True, reason="Execution service is None - cannot close positions")
            raise DrawdownProtectionError(error_msg)

        # Track closure results for audit trail
        total_positions = 0
        closed_successfully = 0
        failed_positions: list[tuple[int, str]] = []

        try:
            with self.database.session() as session:
                position_repo = PositionRepository(session)
                positions = position_repo.get_all_active_positions()

                total_positions = len(positions)

                if not positions:
                    logger.info("no_positions_to_close")
                    return

                logger.critical(
                    "closing_all_positions_for_drawdown_breach",
                    count=total_positions,
                    timeout_per_position=self.POSITION_CLOSURE_TIMEOUT_SECONDS,
                    max_retries=self.POSITION_CLOSURE_MAX_RETRIES,
                    message="EMERGENCY: Closing all positions due to drawdown breach"
                )

                # Close each position with timeout and retry
                for position in positions:
                    success = self._close_single_position_with_retry(
                        position, session, failed_positions
                    )
                    if success:
                        closed_successfully += 1

        except Exception as e:
            logger.critical(
                "failed_to_close_positions_exception",
                error=str(e),
                total_positions=total_positions,
                closed_successfully=closed_successfully,
                exc_info=True,
            )

        # Log final results
        failed_count = len(failed_positions)
        success_rate = (closed_successfully / total_positions * 100) if total_positions > 0 else 0
        logger.critical(
            "position_closure_complete",
            total=total_positions,
            closed=closed_successfully,
            failed=failed_count,
            success_rate=f"{success_rate:.1f}%"
        )

        # Record bankruptcy event (even on failure — we want the data)
        self._record_bankruptcy_event(
            peak_equity=peak_equity,
            equity_at_breach=equity_at_breach,
            drawdown_pct=drawdown_pct,
            positions_total=total_positions,
            positions_closed=closed_successfully,
            positions_failed=failed_count,
        )

        # CRITICAL: Raise exception if we failed to close ANY positions
        if total_positions > 0 and closed_successfully == 0:
            error_msg = (
                f"CATASTROPHIC FAILURE: Failed to close ANY positions during drawdown breach! "
                f"{total_positions} positions remain open. EMERGENCY TRADING HALT ACTIVATED. "
                f"Manual intervention required immediately."
            )
            logger.critical("catastrophic_position_closure_failure", message=error_msg)
            self._set_emergency_halt(
                True,
                reason="Catastrophic position closure failure - no positions closed",
                metadata={
                    "total_positions": total_positions,
                    "closed_successfully": closed_successfully,
                    "failed_count": failed_count,
                }
            )
            raise PositionClosureError(
                error_msg,
                total_positions=total_positions,
                closed_successfully=closed_successfully,
                failed_positions=failed_positions,
            )

        # CRITICAL: During drawdown breach, ANY failure to close positions is unacceptable
        # Even 1 failed position means we have uncontrolled exposure during a crisis
        failure_rate = failed_count / total_positions if total_positions > 0 else 0

        if failed_count > 0:
            # Determine severity based on failure rate
            if failure_rate > self.PARTIAL_FAILURE_THRESHOLD:
                error_msg = (
                    f"HIGH FAILURE RATE: {failed_count}/{total_positions} positions failed to close "
                    f"({failure_rate:.0%} > {self.PARTIAL_FAILURE_THRESHOLD:.0%} threshold). "
                    f"EMERGENCY TRADING HALT ACTIVATED."
                )
                logger.critical("high_position_closure_failure_rate", message=error_msg)
            else:
                error_msg = (
                    f"PARTIAL FAILURE: {failed_count}/{total_positions} positions failed to close "
                    f"({failure_rate:.0%}). During drawdown breach, any failure is critical. "
                    f"EMERGENCY TRADING HALT ACTIVATED."
                )
                logger.critical("partial_position_closure_failure", message=error_msg)

            # Set emergency halt for ANY failures during drawdown
            self._set_emergency_halt(
                True,
                reason=f"Position closure failure during drawdown: {failed_count}/{total_positions} failed ({failure_rate:.0%})",
                metadata={
                    "total_positions": total_positions,
                    "closed_successfully": closed_successfully,
                    "failed_count": failed_count,
                    "failure_rate": failure_rate,
                    "failed_positions": [pos_id for pos_id, _ in failed_positions],
                }
            )

            # CRITICAL: Always raise exception when ANY positions fail during drawdown
            # The trading loop must know that position closure was incomplete
            raise PositionClosureError(
                error_msg,
                total_positions=total_positions,
                closed_successfully=closed_successfully,
                failed_positions=failed_positions,
            )

    def _close_all_positions_paper(
        self,
        peak_equity: Decimal,
        equity_at_breach: Decimal,
        drawdown_pct: float,
    ) -> None:
        """Paper trading fast path: delete positions directly and reset account.

        Skips market order execution entirely. Positions are just DB rows —
        delete them, record PnL for learning, and reset the account.

        Args:
            peak_equity: Peak equity before drawdown.
            equity_at_breach: Equity when breach triggered.
            drawdown_pct: Current drawdown percentage.
        """
        from polytrader.data.storage.models import PositionModel

        reset_capital = Decimal("10000")
        position_detail: list[dict] = []
        total_positions = 0

        try:
            with self.database.session() as session:
                # 1. Fetch all positions and build detail for learning
                position_repo = PositionRepository(session)
                positions = position_repo.get_all_active_positions()
                total_positions = len(positions)

                if not positions:
                    logger.info("paper_trading_no_positions_to_close")
                    return

                for pos in positions:
                    qty = pos.outcome_token_quantity or pos.quantity or Decimal("0")
                    entry = pos.entry_price or Decimal("0")
                    current = pos.current_price or entry
                    pnl = (current - entry) * qty

                    position_detail.append({
                        "position_id": pos.id,
                        "market_id": pos.market_id,
                        "outcome_id": pos.outcome_id,
                        "strategy_id": pos.strategy_id,
                        "quantity": str(qty),
                        "entry_price": str(entry),
                        "close_price": str(current),
                        "realized_pnl": str(round(pnl, 4)),
                    })

                    logger.info(
                        "paper_position_closed",
                        position_id=pos.id,
                        market_id=pos.market_id,
                        strategy_id=pos.strategy_id,
                        quantity=str(qty),
                        pnl=str(round(pnl, 4)),
                    )

                # 2. Bulk delete all positions
                session.query(PositionModel).filter(
                    PositionModel.id.in_([p.id for p in positions])
                ).delete(synchronize_session="fetch")

                # 3. Reset account (bypasses Pydantic cash >= 0 constraint)
                account_repo = AccountRepository(session)
                balance_before = Decimal("0")
                try:
                    db_account = account_repo.get(self.account_id)
                    if db_account:
                        balance_before = db_account.cash or Decimal("0")
                except Exception:
                    pass

                account_repo.reset(self.account_id, reset_capital)

                # 4. Record BANKRUPTCY_RESET transaction for audit trail
                tx_repo = AccountTransactionRepository(session)
                tx_repo.create(
                    account_id=self.account_id,
                    transaction_type="BANKRUPTCY_RESET",
                    amount=reset_capital,
                    balance_before=balance_before,
                    balance_after=reset_capital,
                    equity_before=equity_at_breach,
                    equity_after=reset_capital,
                    description=f"Paper trading bankruptcy reset: {total_positions} positions closed",
                    metadata={
                        "peak_equity": str(peak_equity),
                        "equity_at_breach": str(equity_at_breach),
                        "drawdown_pct": round(drawdown_pct, 4),
                        "positions_closed": total_positions,
                    },
                )

                session.commit()

            logger.critical(
                "paper_trading_bankruptcy_reset_complete",
                positions_closed=total_positions,
                reset_capital=str(reset_capital),
                peak_equity=str(peak_equity),
                equity_at_breach=str(equity_at_breach),
                drawdown_pct=f"{drawdown_pct:.1%}",
            )

        except Exception as e:
            logger.critical(
                "paper_trading_bankruptcy_reset_failed",
                error=str(e),
                exc_info=True,
            )
            self._set_emergency_halt(
                True,
                reason=f"Paper trading bankruptcy reset failed: {e}",
            )
            raise DrawdownProtectionError(
                f"Paper trading bankruptcy reset failed: {e}"
            ) from e

        # Record enriched bankruptcy event (outside the session)
        self._record_bankruptcy_event(
            peak_equity=peak_equity,
            equity_at_breach=equity_at_breach,
            drawdown_pct=drawdown_pct,
            positions_total=total_positions,
            positions_closed=total_positions,
            positions_failed=0,
            auto_reset=True,
            reset_capital=reset_capital,
            position_detail=position_detail,
        )

        # Store post-bankruptcy cooldown in system_state (database)
        # paper_execution.py checks this before every order — reliable across instances
        try:
            with self.database.session() as session:
                cooldown_until = datetime.now(timezone.utc) + timedelta(minutes=15)
                SystemStateRepository(session).set(
                    key="bankruptcy_cooldown_until",
                    value=cooldown_until.isoformat(),
                    value_type="string",
                    description="Post-bankruptcy trading cooldown — no new orders until this time",
                    updated_by="max_drawdown_protector",
                )
                logger.warning(
                    "bankruptcy_cooldown_set",
                    cooldown_until=cooldown_until.isoformat(),
                    cooldown_minutes=15,
                )
        except Exception as e:
            logger.error("failed_to_set_bankruptcy_cooldown", error=str(e))

        # Reset drawdown state (peak_equity=None → next equity update sets new baseline)
        self.drawdown_protection.reset()
        self._positions_closed = False
        # Clear emergency halt
        self._set_emergency_halt(
            False,
            reason="Paper trading auto-reset after bankruptcy",
        )

    def _close_single_position_with_retry(
        self,
        position,
        session,
        failed_positions: list[tuple[int, str]],
    ) -> bool:
        """Close a single position with timeout and retry logic.

        Args:
            position: Position to close.
            session: Database session.
            failed_positions: List to append failures to.

        Returns:
            True if position closed successfully, False otherwise.
        """
        from polytrader.core.models import Order
        from polytrader.core.types import OrderSide, OrderType
        from polytrader.data.storage.repositories import MarketRepository
        from polytrader.core.models_polymarket import Market, MarketStatus, MarketType

        # Get market first (this should be fast)
        market_repo = MarketRepository(session)
        db_market = market_repo.get(position.market_id)

        if not db_market:
            error_msg = f"Market not found: {position.market_id}"
            logger.error(
                "market_not_found_for_position",
                position_id=position.id,
                market_id=position.market_id,
            )
            failed_positions.append((position.id, error_msg))
            return False

        # Convert ORM MarketModel to Pydantic Market domain model
        market_model = Market(
            id=str(db_market.id),
            slug=db_market.slug,
            question=db_market.question or "",
            description=db_market.description,
            category=db_market.category,
            status=MarketStatus(db_market.status) if db_market.status else MarketStatus.OPEN,
            market_type=MarketType(db_market.market_type) if db_market.market_type else MarketType.BINARY,
            start_date=db_market.start_date,
            end_date=db_market.end_date,
            resolution_date=db_market.resolution_date,
            resolved_outcome_id=db_market.resolved_outcome_id,
            volume_total=db_market.volume_total or Decimal("0"),
            volume_24h=db_market.volume_24h or Decimal("0"),
            liquidity=db_market.liquidity or Decimal("0"),
            condition_id=db_market.condition_id,
            created_at=db_market.created_at or datetime.now(timezone.utc),
            updated_at=db_market.updated_at or datetime.now(timezone.utc),
        )

        # Create close order
        close_side = OrderSide.SELL if position.quantity > 0 else OrderSide.BUY
        close_order = Order(
            market_id=position.market_id,
            outcome_id=position.outcome_id,
            side=close_side,
            order_type=OrderType.MARKET,
            quantity=abs(position.quantity),
            price=position.current_price if position.current_price else None,
        )

        # Retry loop with timeout
        last_error = None
        for attempt in range(self.POSITION_CLOSURE_MAX_RETRIES + 1):
            try:
                # Execute with timeout
                with concurrent.futures.ThreadPoolExecutor(max_workers=1) as executor:
                    future = executor.submit(
                        self.execution_service.execute_order,
                        close_order,
                        market_model,
                    )
                    try:
                        future.result(timeout=self.POSITION_CLOSURE_TIMEOUT_SECONDS)
                    except concurrent.futures.TimeoutError:
                        raise TimeoutError(
                            f"Position closure timed out after {self.POSITION_CLOSURE_TIMEOUT_SECONDS}s"
                        )

                # Success!
                if self.lifecycle_manager:
                    try:
                        position_id = f"{position.market_id}_{position.outcome_id}"
                        self.lifecycle_manager.trigger_stop_loss(position_id)
                    except Exception as lifecycle_err:
                        logger.warning(
                            "position_lifecycle_update_failed",
                            position_id=position.id,
                            error=str(lifecycle_err),
                        )

                logger.info(
                    "position_closed_for_drawdown",
                    position_id=position.id,
                    market_id=position.market_id,
                    quantity=str(position.quantity),
                    attempt=attempt + 1,
                )
                return True

            except Exception as e:
                last_error = str(e)
                if attempt < self.POSITION_CLOSURE_MAX_RETRIES:
                    logger.warning(
                        "position_closure_retry",
                        position_id=position.id,
                        attempt=attempt + 1,
                        max_retries=self.POSITION_CLOSURE_MAX_RETRIES,
                        error=last_error,
                    )
                else:
                    logger.error(
                        "failed_to_close_position_after_retries",
                        position_id=position.id,
                        attempts=attempt + 1,
                        error=last_error,
                        exc_info=True,
                    )

        # All retries failed
        failed_positions.append((position.id, last_error or "Unknown error"))
        return False

    def get_status(self) -> DrawdownState:
        """Get current drawdown status.

        Returns:
            Current DrawdownState.
        """
        try:
            account = self.account_service.get_account(self.account_id)
            return self.drawdown_protection.update_equity(account.equity)
        except (ValueError, KeyError, AttributeError) as e:
            logger.warning("drawdown_status_equity_retrieval_failed", account_id=self.account_id, error=str(e))
            return self.drawdown_protection.update_equity(Decimal("0"))

    def _get_emergency_halt(self) -> bool:
        """Get emergency halt state from database.

        Returns:
            True if emergency halt is active.
        """
        try:
            with self.database.session() as session:
                repo = SystemStateRepository(session)
                return repo.get_bool("emergency_halt", default=False)
        except Exception as e:
            logger.error("failed_to_read_emergency_halt_state", error=str(e))
            # FAIL-SAFE: If we can't read the state, assume halt IS active
            # This is the correct fail-safe behavior - halt trading when uncertain
            # Trading should NOT continue if we can't verify emergency halt status
            return True

    def _set_emergency_halt(self, active: bool, reason: str = "", metadata: Optional[dict] = None) -> None:
        """Set emergency halt state in database.

        Args:
            active: Whether emergency halt should be active.
            reason: Reason for setting the halt.
            metadata: Optional metadata about the halt.
        """
        try:
            with self.database.session() as session:
                repo = SystemStateRepository(session)
                halt_metadata = metadata or {}
                halt_metadata["reason"] = reason
                halt_metadata["timestamp"] = str(datetime.now(timezone.utc))
                repo.set_bool("emergency_halt", active, updated_by="max_drawdown_protector", metadata=halt_metadata)
                logger.critical(
                    "emergency_halt_state_changed",
                    active=active,
                    reason=reason,
                    metadata=halt_metadata,
                )
        except Exception as e:
            logger.critical("failed_to_set_emergency_halt_state", active=active, error=str(e), exc_info=True)
            # This is critical - if we can't set the halt state, we need to fail loudly
            raise DrawdownProtectionError(f"CRITICAL: Failed to set emergency halt state: {e}") from e

    def should_allow_trading(self) -> bool:
        """Check if trading should be allowed.

        Returns:
            True if trading is allowed, False if emergency halt is active or drawdown breach.
        """
        # CRITICAL: Check emergency halt first (now from database - persistent)
        if self._get_emergency_halt():
            logger.warning(
                "trading_blocked_emergency_halt",
                message="Trading blocked due to emergency halt from position closure failure"
            )
            return False

        state = self.get_status()
        return self.drawdown_protection.should_allow_new_positions(state)

    def is_emergency_halt_active(self) -> bool:
        """Check if emergency trading halt is active.

        Emergency halt is activated when position closure fails catastrophically.
        State is now persistent in database.

        Returns:
            True if emergency halt is active.
        """
        return self._get_emergency_halt()

    def clear_emergency_halt(self) -> None:
        """Clear emergency trading halt.

        WARNING: Only call this after manually verifying all positions are closed
        and the system is safe to resume trading.

        Use with extreme caution.
        """
        if self._get_emergency_halt():
            logger.warning(
                "emergency_halt_cleared",
                account_id=self.account_id,
                message="Emergency halt cleared - trading may resume"
            )
        self._set_emergency_halt(False, reason="Manual emergency halt clear")

    def reset(self) -> None:
        """Reset drawdown protection state.

        Use with caution - only for testing or manual intervention.
        """
        self.drawdown_protection.reset()
        self._positions_closed = False
        logger.warning("drawdown_protector_reset", account_id=self.account_id)
