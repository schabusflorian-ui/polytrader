"""
Resolution monitoring and settlement service.

Monitors market resolutions and calculates realized P&L.
"""

from __future__ import annotations

from decimal import Decimal
from typing import Optional, TYPE_CHECKING

from polytrader.core.account_service import AccountService
from polytrader.core.exceptions import DataNotFoundError
from polytrader.core.logging import get_logger, log_state_change
from polytrader.core.models import Account, Position, Signal, Trade
from polytrader.core.models_polymarket import Market, MarketStatus, Outcome
from polytrader.core.types import SignalDirection
from polytrader.data.polymarket import GammaClient
from polytrader.data.storage import Database, MarketRepository, OutcomeRepository, PositionRepository, get_database
from polytrader.data.storage.models import PositionModel, SignalModel
from polytrader.data.storage.repositories.signal_repository import SignalRepository
from polytrader.orchestration.outcome_tracker import get_outcome_tracker
from polytrader.risk.polymarket.clv_service import get_clv_service, CLVService
from datetime import datetime, timedelta, timezone

# PHASE 1: Agent self-learning integration
from polytrader.execution.trade_lifecycle import (
    get_trade_lifecycle_manager,
    TradeMetadata,
    PositionClosure,
)
from polytrader.agents.learning_manager import get_learning_manager

if TYPE_CHECKING:
    from polytrader.risk.polymarket.bet_sizing_interface import BetSizingEngine

logger = get_logger(__name__)


class ResolutionMonitor:
    """Service for monitoring market resolutions and settling positions."""

    def __init__(
        self, 
        database: Optional[Database] = None, 
        gamma_client: Optional[GammaClient] = None,
        kelly_engine: Optional["BetSizingEngine"] = None,
        clv_service: Optional[CLVService] = None,
    ) -> None:
        """Initialize resolution monitor.

        Args:
            database: Database instance (uses global if None).
            gamma_client: Gamma API client (creates new if None).
            kelly_engine: Kelly bet sizing engine for learning from outcomes (optional).
            clv_service: CLV service for edge tracking (uses global if None).
        """
        self.database = database or get_database()
        self.gamma_client = gamma_client or GammaClient()
        self.account_service = AccountService(database=self.database)
        self.kelly_engine = kelly_engine
        self.clv_service = clv_service or get_clv_service()

    def _is_valid_market_id(self, market_id: str) -> bool:
        """Validate that market ID is in correct format.

        Polymarket Gamma API expects numeric market IDs, not slugs or condition IDs.

        Args:
            market_id: Market ID to validate.

        Returns:
            True if valid numeric ID, False otherwise.
        """
        if not market_id:
            return False

        # Reject condition IDs (hex strings starting with 0x)
        if str(market_id).startswith("0x"):
            return False

        # Reject slugs (contain hyphens or lowercase letters with hyphens)
        if "-" in str(market_id):
            return False

        # Must be numeric or alphanumeric without hyphens
        # Valid: "123456789", "abc123"
        # Invalid: "will-khabib-win-his-ufc-254-fight"
        try:
            # If it's all digits, it's definitely valid
            int(market_id)
            return True
        except ValueError:
            # If not pure numeric, reject slugs and condition IDs
            # (already checked for 0x and hyphens above)
            return False

    def _infer_resolved_outcome_id(
        self, market_data: dict, market_id: str, session
    ) -> Optional[str]:
        """Infer the winning outcome ID from Gamma outcomePrices + clobTokenIds.

        Gamma API frequently omits resolvedOutcomeId even for fully resolved markets.
        The winner is always encoded in outcomePrices — the entry with price "1" won.
        We cross-reference that entry's clobTokenIds value with our DB outcome records.

        Args:
            market_data: Raw Gamma API response dict.
            market_id: Our DB market ID.
            session: Active SQLAlchemy session.

        Returns:
            Winning outcome ID from our DB, or None if not determinable.
        """
        import json as _json

        try:
            outcome_prices_raw = market_data.get("outcomePrices", [])
            clob_token_ids_raw = market_data.get("clobTokenIds", [])

            # Both fields arrive as JSON strings or as lists
            if isinstance(outcome_prices_raw, str):
                outcome_prices_raw = _json.loads(outcome_prices_raw)
            if isinstance(clob_token_ids_raw, str):
                clob_token_ids_raw = _json.loads(clob_token_ids_raw)

            # Find the index of the winning outcome (price == 1.0)
            winner_idx = None
            for i, price_str in enumerate(outcome_prices_raw):
                try:
                    if float(price_str) >= 0.99:
                        winner_idx = i
                        break
                except (ValueError, TypeError):
                    pass

            if winner_idx is None:
                logger.debug(
                    "outcome_winner_not_determinable",
                    market_id=market_id,
                    outcome_prices=outcome_prices_raw,
                )
                return None

            if winner_idx >= len(clob_token_ids_raw):
                logger.debug(
                    "clob_token_ids_too_short",
                    market_id=market_id,
                    winner_idx=winner_idx,
                    clob_token_ids_len=len(clob_token_ids_raw),
                )
                return None

            winner_clob_token = str(clob_token_ids_raw[winner_idx])

            # Look up the corresponding outcome in our DB
            outcome_repo = OutcomeRepository(session)
            outcomes = outcome_repo.get_by_market(market_id)
            for outcome in outcomes:
                if outcome.clob_token_id and str(outcome.clob_token_id) == winner_clob_token:
                    logger.info(
                        "resolved_outcome_inferred_from_prices",
                        market_id=market_id,
                        outcome_id=outcome.id,
                        winner_idx=winner_idx,
                        clob_token=winner_clob_token[:20] + "...",
                    )
                    return outcome.id

            logger.debug(
                "winner_clob_token_not_in_db",
                market_id=market_id,
                winner_clob_token=winner_clob_token[:20] + "...",
                outcomes_checked=len(outcomes),
            )
            return None

        except Exception as e:
            logger.debug(
                "infer_resolved_outcome_failed",
                market_id=market_id,
                error=str(e),
            )
            return None

    def _resolve_to_numeric_market_id(self, market_id: str) -> Optional[str]:
        """Resolve market_id to numeric form for Gamma API using shared resolver.

        Delegates to MarketRepository.resolve_to_db_market_id so behavior matches
        orderbook ingestion, position sync, and other writers.
        """
        if not market_id:
            return None
        try:
            with self.database.session() as session:
                market_repo = MarketRepository(session)
                return market_repo.resolve_to_db_market_id(market_id)
        except Exception as e:
            logger.debug(
                "resolution_market_id_resolve_failed",
                market_id=market_id[:32] + "..." if len(str(market_id)) > 32 else market_id,
                error=str(e),
            )
            return None

    def _get_original_signal(
        self,
        market_id: str,
        outcome_id: str,
        position_entry_time: Optional[datetime] = None,
        tolerance_seconds: int = 3600,
    ) -> Optional[Signal]:
        """Retrieve original signal that led to a position.
        
        Searches for signals within a time window around position entry.
        Used for IC (Information Coefficient) analysis.
        
        Args:
            market_id: Market ID to search for.
            outcome_id: Outcome ID to search for.
            position_entry_time: When the position was entered (optional).
            tolerance_seconds: Time window to search (default: 1 hour).
            
        Returns:
            The original Signal if found, None otherwise.
        """
        try:
            with self.database.session() as session:
                signal_repo = SignalRepository(session)
                
                # Determine search window
                if position_entry_time:
                    since = position_entry_time - timedelta(seconds=tolerance_seconds)
                else:
                    # Fall back to last 24 hours
                    since = datetime.now(timezone.utc) - timedelta(hours=24)
                
                # Get recent signals for this market/outcome
                signal_models = signal_repo.get_recent(
                    market_id=market_id,
                    outcome_id=outcome_id,
                    since=since,
                    limit=20,
                )
                
                if not signal_models:
                    logger.debug(
                        "no_signals_found_for_position",
                        market_id=market_id,
                        outcome_id=outcome_id,
                    )
                    return None
                
                # Find the signal closest to position entry (before entry)
                best_signal: Optional[SignalModel] = None
                for sig_model in signal_models:
                    if position_entry_time is None or sig_model.timestamp <= position_entry_time:
                        if best_signal is None or sig_model.timestamp > best_signal.timestamp:
                            best_signal = sig_model
                
                if best_signal is None:
                    # Fall back to most recent signal
                    best_signal = signal_models[0]
                
                # Convert SignalModel to Signal
                return Signal(
                    market_id=best_signal.market_id,
                    outcome_id=best_signal.outcome_id,
                    direction=SignalDirection(best_signal.direction) if best_signal.direction else SignalDirection.LONG,
                    strength=float(best_signal.strength) if best_signal.strength else 0.5,
                    timestamp=best_signal.timestamp,
                    source=best_signal.source or "unknown",
                )
                
        except Exception as e:
            logger.warning(
                "failed_to_retrieve_original_signal",
                market_id=market_id,
                outcome_id=outcome_id,
                error=str(e),
            )
            return None

    def check_market_resolution(self, market_id: str) -> bool:
        """Check if a market has resolved and process settlement.

        Args:
            market_id: Market ID to check (numeric or slug; slug is resolved via DB).

        Returns:
            True if market was resolved and processed.
        """
        # Resolve slug to numeric so Gamma API and DB use consistent id
        effective_id = self._resolve_to_numeric_market_id(market_id)
        market_from_slug = None  # When set, we already have market data from get_market_by_slug
        # If not in DB but looks like slug, try Gamma API by slug (avoids invalid_market_id_format for slugs)
        if not effective_id and market_id and "-" in str(market_id) and not str(market_id).startswith("0x"):
            try:
                slug_data = self.gamma_client.get_market_by_slug(market_id)
                if slug_data:
                    market_from_slug = self.gamma_client.parse_market(slug_data)
                    # Gamma get_market() expects numeric id only; never use conditionId/condition_id
                    raw_id = getattr(market_from_slug, "id", None) or slug_data.get("id") or slug_data.get("event_id") or slug_data.get("market_id")
                    if raw_id and self._is_valid_market_id(str(raw_id)):
                        effective_id = str(raw_id)
                    else:
                        effective_id = None
            except Exception as e:
                logger.debug("resolution_slug_lookup_failed", market_id=market_id, error=str(e))
        if not effective_id:
            # Hex (condition_id) not yet in DB or not canonicalized: log at DEBUG to reduce noise
            if market_id and str(market_id).strip().lower().startswith("0x"):
                logger.debug(
                    "condition_id_unresolvable",
                    market_id=market_id[:32] + "..." if len(str(market_id)) > 32 else market_id,
                )
            else:
                logger.warning(
                    "invalid_market_id_format",
                    market_id=market_id,
                    reason="Market ID must be numeric or resolvable slug",
                )
            return False

        logger.info("checking_market_resolution", market_id=effective_id, original_id=market_id if market_id != effective_id else None)

        # Gamma get_market() expects numeric id; DB may have stored slug as id (legacy) -> 422 "id is invalid"
        if market_from_slug is None and not self._is_valid_market_id(effective_id):
            if market_id and "-" in str(market_id) and not str(market_id).startswith("0x"):
                try:
                    slug_data = self.gamma_client.get_market_by_slug(market_id)
                    if slug_data:
                        market_from_slug = self.gamma_client.parse_market(slug_data)
                        raw_id = getattr(market_from_slug, "id", None) or slug_data.get("id") or slug_data.get("event_id") or slug_data.get("market_id")
                        if raw_id and self._is_valid_market_id(str(raw_id)):
                            effective_id = str(raw_id)
                        else:
                            effective_id = None
                except Exception as e:
                    logger.debug("resolution_slug_lookup_failed", market_id=market_id, error=str(e))
            if market_from_slug is None:
                logger.warning(
                    "invalid_market_id_for_gamma",
                    market_id=market_id,
                    effective_id=effective_id,
                    reason="Gamma API requires numeric id; DB may have slug as id",
                )
                return False

        failure_stage = "unknown"
        market_data: Optional[dict] = None  # Raw Gamma response; needed for outcome inference
        try:
            if market_from_slug is not None:
                market = market_from_slug
            else:
                failure_stage = "gamma_fetch"
                market_data = self.gamma_client.get_market(effective_id)
                market = self.gamma_client.parse_market(market_data)

            # Check if market is resolved
            if market.status != MarketStatus.RESOLVED:
                return False

            # Check if we've already processed this resolution
            failure_stage = "db_lookup"
            with self.database.session() as session:
                market_repo = MarketRepository(session)
                db_market = market_repo.get(effective_id)

                if not db_market and market_id != effective_id:
                    # Fallback: row may be findable by original id (e.g. alias or different session)
                    db_market = market_repo.get(market_id)
                    if db_market:
                        logger.debug(
                            "market_found_by_original_id",
                            market_id=market_id,
                            effective_id=effective_id,
                        )

                if not db_market:
                    # List comes from DB, so row existed when we built it; can be missing here due to
                    # deletion between get_pending_resolutions and this check, or replication lag.
                    logger.debug("market_not_found", market_id=effective_id)
                    return False

                # If already resolved in DB, skip
                if db_market.status == "resolved" and db_market.resolved_outcome_id:
                    logger.debug("market_already_resolved", market_id=effective_id)
                    return False

                # If Gamma didn't return resolvedOutcomeId, infer winner from outcomePrices.
                # Gamma consistently omits this field even for fully resolved markets;
                # the winner is always the outcome with outcomePrices entry == "1".
                if market.resolved_outcome_id is None and market_data is not None:
                    inferred = self._infer_resolved_outcome_id(
                        market_data, db_market.id, session
                    )
                    if inferred:
                        market.resolved_outcome_id = inferred

                # Update market in database
                market_repo.update(market)

                failure_stage = "settlement"
                # Process settlement for all positions
                self._settle_positions(effective_id, market.resolved_outcome_id)

                log_state_change(
                    logger,
                    event="market_resolved",
                    old_state="open",
                    new_state="resolved",
                    market_id=effective_id,
                    resolved_outcome_id=market.resolved_outcome_id,
                )

            logger.info("market_resolution_processed", market_id=effective_id)
            return True

        except DataNotFoundError as e:
            # Gamma no longer has this market (old/delisted); skip without full traceback
            logger.debug(
                "resolution_market_not_in_gamma",
                market_id=effective_id,
                error=str(e),
            )
            return False
        except Exception as e:
            logger.error(
                "resolution_check_failed",
                market_id=effective_id,
                failure_stage=failure_stage,
                error=str(e),
                exc_info=True,
            )
            return False

    def _settle_positions(self, market_id: str, resolved_outcome_id: Optional[str]) -> None:
        """Settle all positions for a resolved market.

        Args:
            market_id: Market ID.
            resolved_outcome_id: ID of winning outcome.
        """
        logger.info("settling_positions", market_id=market_id, resolved_outcome_id=resolved_outcome_id)

        with self.database.session() as session:
            position_repo = PositionRepository(session)
            outcome_repo = OutcomeRepository(session)

            # Get all positions for this market
            # Note: This is simplified - would need to query by market_id
            # For now, we'll get positions individually

            if not resolved_outcome_id:
                logger.warning("no_resolved_outcome", market_id=market_id)
                return

            # Get resolved outcome
            resolved_outcome = outcome_repo.get(resolved_outcome_id)
            if not resolved_outcome:
                logger.warning("resolved_outcome_not_found", outcome_id=resolved_outcome_id)
                return

            # Resolved price is 1.0 for winning outcome, 0.0 for losing
            resolved_price = Decimal("1.0") if resolved_outcome.is_winning else Decimal("0.0")

            # Update all outcomes with resolved prices
            outcomes = outcome_repo.get_by_market(market_id)
            for outcome in outcomes:
                if outcome.id == resolved_outcome_id:
                    outcome.resolved_price = Decimal("1.0")
                    outcome.is_winning = True
                else:
                    outcome.resolved_price = Decimal("0.0")
                    outcome.is_winning = False
                outcome_repo.update_price(outcome.id, outcome.resolved_price)

            # Get all positions for this market
            positions = position_repo.get_by_market(market_id)

            total_realized_pnl = Decimal("0")
            total_cash_credit = Decimal("0")
            position_ids_to_delete = []

            # Calculate realized P&L for each position
            for position in positions:
                if not position.outcome_token_quantity or not position.entry_price:
                    continue

                # Determine if this position's outcome won
                position_outcome = outcome_repo.get(position.outcome_id or "")
                if not position_outcome:
                    continue

                # Resolved price is 1.0 for winning outcome, 0.0 for losing
                position_resolved_price = Decimal("1.0") if position_outcome.is_winning else Decimal("0.0")

                # Calculate realized P&L
                realized_pnl = (position_resolved_price - position.entry_price) * position.outcome_token_quantity
                total_realized_pnl += realized_pnl

                # Credit cash with resolved value
                cash_credit = position_resolved_price * position.outcome_token_quantity
                total_cash_credit += cash_credit

                logger.info(
                    "position_settled",
                    market_id=market_id,
                    outcome_id=position.outcome_id,
                    entry_price=str(position.entry_price),
                    resolved_price=str(position_resolved_price),
                    quantity=str(position.outcome_token_quantity),
                    realized_pnl=str(realized_pnl),
                    cash_credit=str(cash_credit),
                )
                
                # Record CLV in unified CLV service
                if self.clv_service and position.entry_price and position.outcome_id:
                    try:
                        strategy_name = getattr(position, 'strategy_id', None) or "unknown"
                        bet_size = position.outcome_token_quantity or position.quantity or Decimal("0")
                        
                        self.clv_service.record_clv(
                            bet_id=f"{market_id}_{position.outcome_id}",
                            market_id=market_id,
                            outcome_id=position.outcome_id,
                            strategy_name=strategy_name,
                            entry_price=position.entry_price,
                            closing_price=position_resolved_price,
                            bet_size=bet_size * position.entry_price,
                            side="buy" if position.quantity > 0 else "sell",
                            category=getattr(position, 'category', None),
                        )
                        
                        logger.debug(
                            "clv_recorded_on_resolution",
                            market_id=market_id,
                            outcome_id=position.outcome_id,
                            strategy=strategy_name,
                        )
                    except Exception as clv_err:
                        logger.warning(
                            "clv_recording_failed_on_resolution",
                            error=str(clv_err),
                            market_id=market_id,
                        )
                
                # Notify Kelly engine of bet settlement (for learning loop)
                if self.kelly_engine and position.outcome_id:
                    try:
                        bet_id = f"{market_id}_{position.outcome_id}"
                        closing_price = position_resolved_price
                        was_profitable = position_outcome.is_winning and position.entry_price < closing_price
                        
                        # Calculate return
                        if position.entry_price and position.entry_price > 0:
                            final_return = float((closing_price - position.entry_price) / position.entry_price)
                        else:
                            final_return = 0.0
                        
                        self.kelly_engine.update_bet_settlement(
                            bet_id=bet_id,
                            closing_price=closing_price,
                            was_profitable=was_profitable,
                            final_return=final_return,
                        )
                        
                        logger.info(
                            "kelly_settlement_updated",
                            bet_id=bet_id,
                            closing_price=str(closing_price),
                            was_profitable=was_profitable,
                            final_return=f"{final_return:.4f}",
                        )
                    except Exception as e:
                        logger.warning(
                            "kelly_settlement_failed",
                            bet_id=f"{market_id}_{position.outcome_id}",
                            error=str(e),
                            continuing_without_kelly_update=True,
                        )
                
                # Record outcome for Agent 10 (edge estimation adaptive learning)
                if self.kelly_engine and hasattr(self.kelly_engine, 'edge_integration'):
                    try:
                        # Get strategy_id from position
                        strategy_name = position.strategy_id or "unknown"
                        
                        # Calculate realized P&L and position size
                        position_size = float(position.outcome_token_quantity or position.quantity or 0)
                        realized_pnl = float(realized_pnl)
                        
                        # Try to get edge estimate from Kelly engine's active bets
                        edge_estimate = None
                        if hasattr(self.kelly_engine, '_active_bets'):
                            bet_id = f"{market_id}_{position.outcome_id}"
                            active_bet = self.kelly_engine._active_bets.get(bet_id)
                            if active_bet and hasattr(active_bet, 'edge_estimate'):
                                edge_estimate = active_bet.edge_estimate
                        
                        # If no edge estimate from active bets, use a default or skip
                        # (edge estimate should ideally be stored with position/order)
                        if edge_estimate is None:
                            # Estimate from entry price vs market price (rough approximation)
                            if position.entry_price and position.entry_price > 0:
                                # Rough edge estimate: assume we had some edge at entry
                                # This is a fallback - ideally edge should be stored
                                edge_estimate = 0.02  # Default 2% edge assumption
                            else:
                                edge_estimate = 0.0
                        
                        # Get current regime (default to normal if not available)
                        regime = "normal"
                        if hasattr(self.kelly_engine, 'regime_detector'):
                            regime = self.kelly_engine.regime_detector.get_current_regime()
                        
                        # Record bet outcome for Agent 10 adaptive learning
                        self.kelly_engine.edge_integration.record_bet_outcome(
                            strategy_name=strategy_name,
                            estimated_edge=edge_estimate,
                            realized_pnl=realized_pnl,
                            position_size=position_size,
                            regime=regime,
                        )
                        
                        logger.debug(
                            "agent10_outcome_recorded",
                            strategy=strategy_name,
                            estimated_edge=f"{edge_estimate:.4f}",
                            realized_pnl=f"{realized_pnl:.2f}",
                            regime=regime,
                        )
                    except Exception as e:
                        logger.warning(
                            "agent10_outcome_recording_failed",
                            market_id=market_id,
                            outcome_id=position.outcome_id,
                            error=str(e),
                            continuing_without_agent10_update=True,
                        )
                
                # Record outcome for Agent 10 & 12 (adaptive learning & IC analysis)
                outcome_tracker = get_outcome_tracker()
                if outcome_tracker is not None:
                    try:
                        # Try to get edge estimate from Kelly engine's active bets
                        edge_estimate = None
                        if self.kelly_engine and hasattr(self.kelly_engine, '_active_bets'):
                            bet_id = f"{market_id}_{position.outcome_id}"
                            active_bet = self.kelly_engine._active_bets.get(bet_id)
                            if active_bet and hasattr(active_bet, 'edge_estimate'):
                                edge_estimate = active_bet.edge_estimate
                        
                        # Create Trade object for outcome recording
                        trade = Trade(
                            id=f"trade_{position.id}",
                            market_id=market_id,
                            outcome_id=position.outcome_id or "",
                            entry_price=position.entry_price,
                            exit_price=position_resolved_price,
                            quantity=position.outcome_token_quantity,
                            pnl=realized_pnl,
                            exit_timestamp=datetime.now(timezone.utc),
                            strategy_name=getattr(position, 'strategy_name', 'unknown'),
                        )
                        
                        # Retrieve original signal for IC analysis
                        position_entry_time = getattr(position, 'entry_timestamp', None)
                        if position_entry_time is None:
                            position_entry_time = getattr(position, 'created_at', None)
                        
                        original_signal = self._get_original_signal(
                            market_id=market_id,
                            outcome_id=position.outcome_id or "",
                            position_entry_time=position_entry_time,
                        )
                        
                        # Record outcome (for both Agent 10 edge learning and Agent 12 IC)
                        outcome_tracker.record_trade_outcome(
                            trade=trade,
                            original_signal=original_signal,
                            position=position,
                            edge_estimate=edge_estimate,  # Retrieved from Kelly engine
                        )
                        
                        logger.debug(
                            "outcome_recorded_for_agents",
                            market_id=market_id,
                            pnl=str(realized_pnl),
                            agents=["Agent 10", "Agent 12"],
                            edge_estimate_recorded=edge_estimate is not None,
                        )
                    except Exception as e:
                        logger.warning(
                            "outcome_recording_failed",
                            error=str(e),
                            market_id=market_id,
                        )

                # PHASE 1: Wire trade outcome to LearningManager for agent self-learning
                try:
                    lifecycle_manager = get_trade_lifecycle_manager()
                    learning_manager = get_learning_manager()

                    # Extract agent_name and strategy_name from position
                    agent_name = getattr(position, 'agent_name', None) or "unknown"
                    strategy_name = getattr(position, 'strategy_name', None) or getattr(position, 'strategy_id', None) or "unknown"

                    # Get entry timestamp
                    entry_timestamp = getattr(position, 'entry_timestamp', None) or getattr(position, 'created_at', datetime.now(timezone.utc))

                    # Get regime (if available)
                    regime = getattr(position, 'regime', None)

                    # Create TradeMetadata
                    metadata = TradeMetadata(
                        strategy_name=strategy_name,
                        agent_name=agent_name,
                        original_signal=original_signal or Signal(
                            market_id=market_id,
                            outcome_id=position.outcome_id or "",
                            direction=SignalDirection.LONG,
                            strength=0.5,
                            source=strategy_name,
                        ),
                        entry_timestamp=entry_timestamp,
                        entry_price=position.entry_price or Decimal("0"),
                        position_size=position.outcome_token_quantity or Decimal("0"),
                        market_id=market_id,
                        outcome_id=position.outcome_id or "",
                        regime=regime,
                    )

                    # Create PositionClosure
                    closure = PositionClosure(
                        metadata=metadata,
                        exit_timestamp=datetime.now(timezone.utc),
                        exit_price=position_resolved_price,
                        realized_pnl=realized_pnl,
                        was_profitable=realized_pnl > 0,
                    )

                    # Call lifecycle manager (which persists and triggers learning)
                    trade_outcome = lifecycle_manager.on_trade_closed(closure)

                    # Call learning manager directly for learning checks
                    learning_manager.on_trade_closed(
                        agent_name=agent_name,
                        strategy_name=strategy_name,
                        closure=closure,
                    )

                    logger.info(
                        "agent_learning_feedback_triggered",
                        agent_name=agent_name,
                        strategy_name=strategy_name,
                        market_id=market_id,
                        pnl=str(realized_pnl),
                        profitable=realized_pnl > 0,
                    )

                except Exception as e:
                    logger.warning(
                        "agent_learning_feedback_failed",
                        error=str(e),
                        market_id=market_id,
                        position_id=position.id,
                        continuing_without_learning_update=True,
                    )

                # Mark position for deletion
                position_ids_to_delete.append(position.id)

            # Delete positions
            for position_id in position_ids_to_delete:
                position = position_repo.session.query(PositionModel).filter(PositionModel.id == position_id).first()
                if position:
                    position_repo.session.delete(position)

            logger.info("positions_settled", market_id=market_id, positions_count=len(positions))

            # Update account with realized P&L and cash credit (outside session)
        if total_cash_credit > 0:
            try:
                # Credit cash
                self.account_service.update_cash(
                    account_id="default",
                    delta=total_cash_credit,
                    reason=f"Market resolution: {market_id}",
                    transaction_type="RESOLUTION",
                    reference_id=market_id,
                    metadata={
                        "market_id": market_id,
                        "resolved_outcome_id": resolved_outcome_id,
                        "realized_pnl": str(total_realized_pnl),
                        "positions_settled": len(positions),
                    },
                )

                # Update realized P&L
                account = self.account_service.get_account("default")
                account.realized_pnl += total_realized_pnl
                self.account_service.update_equity(
                    "default",
                    account.equity,
                    reason=f"Equity update after resolution: {market_id}",
                    reference_id=market_id,
                )

                logger.info(
                    "account_settled",
                    market_id=market_id,
                    total_realized_pnl=str(total_realized_pnl),
                    total_cash_credit=str(total_cash_credit),
                )
            except Exception as e:
                logger.error(
                    "account_settlement_failed",
                    market_id=market_id,
                    error=str(e),
                    exc_info=True,
                )

    def monitor_resolutions(self, market_ids: list[str]) -> int:
        """Monitor multiple markets for resolution.

        Args:
            market_ids: List of market IDs to monitor.

        Returns:
            Number of markets that were resolved.
        """
        resolved_count = 0

        for market_id in market_ids:
            if self.check_market_resolution(market_id):
                resolved_count += 1

        logger.info("resolution_monitoring_completed", checked=len(market_ids), resolved=resolved_count)
        return resolved_count

    def get_pending_resolutions(
        self, lookback_days: int = 30, max_per_cycle: int = 25
    ) -> list[str]:
        """Get list of market IDs that are pending resolution check.

        Only checks markets that closed within the lookback period to avoid
        querying stale/legacy markets that no longer exist in the API.

        Args:
            lookback_days: Only check markets that closed within this many days.
            max_per_cycle: Maximum markets to return per cycle. Prevents serial
                Gamma API calls from timing out when many markets are pending.
                Missed markets are picked up on the next cycle.

        Returns:
            List of market IDs that should be checked for resolution.
        """
        with self.database.session() as session:
            from polytrader.data.storage.models import MarketModel
            from sqlalchemy import and_, or_

            now = datetime.now(timezone.utc)
            # Cutoff date - only check markets that closed recently
            cutoff_date = now - timedelta(days=lookback_days)

            # Bucket 1: markets already in closed/resolved state but not yet settled
            # (data-collection updated status before the resolution monitor could settle it)
            closed_markets = (
                session.query(MarketModel)
                .filter(
                    and_(
                        MarketModel.status.in_(["closed", "resolved"]),  # Include "resolved" to catch edge cases
                        MarketModel.resolved_outcome_id.is_(None),
                        # Only check recently closed markets
                        or_(
                            MarketModel.end_date >= cutoff_date,
                            MarketModel.updated_at >= cutoff_date,
                        ),
                    )
                )
                .all()
            )

            # Bucket 2: zombie markets — still status="open" in DB but past their end_date
            # and have at least one open position. These fall through data-collection's
            # active=true&closed=false sync (market drops off that endpoint once resolved)
            # and are excluded from list_open() (which filters end_date > now). Without
            # this bucket they would never be checked for resolution.
            #
            # Query starts from the positions table (O(positions) rows, typically <100)
            # rather than scanning all markets with a correlated EXISTS subquery (O(34k)).
            markets_with_positions = {
                row[0]
                for row in session.query(PositionModel.market_id).distinct()
                if row[0]
            }
            if markets_with_positions:
                zombie_markets = (
                    session.query(MarketModel)
                    .filter(
                        and_(
                            MarketModel.status == "open",
                            MarketModel.resolved_outcome_id.is_(None),
                            MarketModel.end_date.isnot(None),
                            MarketModel.end_date < now,
                            MarketModel.id.in_(markets_with_positions),
                        )
                    )
                    .all()
                )
            else:
                zombie_markets = []

            if zombie_markets:
                logger.info(
                    "zombie_markets_detected",
                    count=len(zombie_markets),
                    market_ids=[m.id for m in zombie_markets],
                )

            # Return all matched markets — check_market_resolution() has its own guard
            # that skips markets with both status="resolved" AND resolved_outcome_id set.
            # Cap at max_per_cycle to bound the number of serial Gamma API calls per run.
            # Any markets not processed this cycle will be picked up on the next cycle.
            all_pending = list({m.id for m in closed_markets + zombie_markets})
            pending = all_pending[:max_per_cycle]

            logger.info(
                "pending_resolutions_found",
                count=len(pending),
                total_pending=len(all_pending),
                closed_bucket=len(closed_markets),
                zombie_bucket=len(zombie_markets),
                max_per_cycle=max_per_cycle,
                lookback_days=lookback_days,
                deferred=max(0, len(all_pending) - len(pending)),
            )
            return pending

    def close(self) -> None:
        """Close API client connections."""
        self.gamma_client.close()
