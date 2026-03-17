"""
Signal-to-order pipeline.

Converts signals to executable orders with bet sizing and risk validation.
"""

from __future__ import annotations

import uuid
from datetime import datetime, timezone
from typing import Optional

from typing import TYPE_CHECKING

from polytrader.core.logging import get_logger
from polytrader.core.models import Order, Position
from polytrader.core.types import OrderSide, OrderType

if TYPE_CHECKING:
    from polytrader.execution.polymarket import PolymarketExecutionService
    from polytrader.risk.polymarket import PolymarketRiskManager
    from polytrader.risk.polymarket.bet_sizing_interface import BetSizingEngine
    from polytrader.signals.polymarket.integrated_strategy_evaluator import (
        IntegratedStrategyEvaluator,
    )

from polytrader.signals.polymarket.signal_aggregator import AggregatedSignal
from polytrader.signals.polymarket.strategies.strategy_result import StrategyResult
from polytrader.execution.polymarket.line_shopper import LineShopper

logger = get_logger(__name__)


def _order_metadata_from_strategy_result(
    strategy_result: Optional[StrategyResult],
) -> dict:
    """Build order metadata from strategy result (e.g. max_hold_hours -> recommend_exit_time).

    Also sets strategy_name and urgency so execution service can use adaptive execution
    for arbitrage strategies (sliced orders by urgency).

    AGENT ATTRIBUTION: Extracts agent_name from signal metadata for performance tracking.
    """
    from datetime import datetime, timedelta, timezone

    out = {}
    if not strategy_result:
        return out
    out["strategy_name"] = getattr(strategy_result, "strategy_name", None) or ""

    # AGENT ATTRIBUTION: Extract agent_name from signal metadata
    agent_name = None
    if getattr(strategy_result, "signals", None):
        for s in strategy_result.signals:
            if getattr(s, "metadata", None) and s.metadata.get("agent_name"):
                agent_name = s.metadata["agent_name"]
                break

    if agent_name:
        out["agent_name"] = agent_name

    # Urgency from strategy result metadata or first signal metadata (e.g. EdgeDecayModel)
    urgency = (getattr(strategy_result, "metadata", None) or {}).get("urgency")
    if urgency is None and getattr(strategy_result, "signals", None):
        for s in strategy_result.signals:
            if getattr(s, "metadata", None) and s.metadata.get("urgency"):
                urgency = s.metadata["urgency"]
                break
    out["urgency"] = (urgency or "MEDIUM").upper() if isinstance(urgency, str) else "MEDIUM"

    meta = getattr(strategy_result, "metadata", None) or {}
    max_hold = meta.get("max_hold_hours")
    if max_hold is not None:
        try:
            hours = float(max_hold)
            if hours > 0:
                exit_at = datetime.now(timezone.utc) + timedelta(hours=hours)
                out["recommend_exit_time"] = exit_at.isoformat()
                out["recommend_exit_reason"] = "max_hold_hours"
        except (TypeError, ValueError):
            pass
    return out


def get_representative_strategy_result(
    aggregated_signal: AggregatedSignal,
    strategy_results: list[StrategyResult],
) -> Optional[StrategyResult]:
    """Pick the best-matching strategy result for integrated evaluation.

    Used so that Agent 4 and other strategies pass through IntegratedStrategyEvaluator
    (value-bet filter + Kelly sizing). Picks the result with highest confidence among
    contributors that have a signal matching this aggregated signal's market/outcome/direction.

    Args:
        aggregated_signal: The aggregated signal we are converting to an order.
        strategy_results: List of strategy results that were aggregated.

    Returns:
        The strategy result with highest confidence among contributors, or None.
    """
    if not strategy_results or not aggregated_signal.contributing_strategies:
        return None
    best: Optional[StrategyResult] = None
    best_confidence = -1.0
    mid = aggregated_signal.market_id or ""
    oid = aggregated_signal.outcome_id or ""
    direction = aggregated_signal.direction
    for result in strategy_results:
        if result.strategy_name not in aggregated_signal.contributing_strategies:
            continue
        for sig in result.signals:
            if (
                (sig.market_id or "") == mid
                and (sig.outcome_id or "") == oid
                and sig.direction == direction
            ):
                if result.confidence > best_confidence:
                    best_confidence = result.confidence
                    best = result
                break
    return best


class SignalToOrderPipeline:
    """Convert signals to executable orders.
    
    This pipeline:
    1. Takes signals from strategies
    2. Evaluates with integrated strategy evaluator (edge, calibration, value betting)
    3. Calculates position size using bet sizing engine (Kelly criterion)
    4. Validates against risk limits
    5. Creates orders
    6. Optionally executes orders
    
    Flow:
        Signal + Strategy Result → Integrated Evaluator → Edge/Value Check
        Edge/Value → Bet Sizing Engine → Position Size
        Position Size → Risk Manager → Validated Size
        Validated Size → Order Creation → Execution Service
    """

    def __init__(
        self,
        bet_sizing_engine: Optional["BetSizingEngine"],
        risk_manager: "PolymarketRiskManager",
        execution_service: Optional["PolymarketExecutionService"] = None,
        integrated_evaluator: Optional["IntegratedStrategyEvaluator"] = None,
        use_integrated_evaluation: bool = True,
        line_shopper: Optional[LineShopper] = None,
        use_line_shopping: bool = True,
    ):
        """Initialize pipeline.
        
        Args:
            bet_sizing_engine: Optional bet sizing engine (Kelly criterion).
                If None, uses risk manager's position sizing.
            risk_manager: Risk manager for validation.
            execution_service: Optional execution service. If None, only creates orders.
            integrated_evaluator: Optional integrated strategy evaluator (world-class features).
            use_integrated_evaluation: Whether to use integrated evaluation (default: True).
            line_shopper: Optional line shopper for price comparison (creates default if None).
            use_line_shopping: Whether to use line shopping (default: True).
        """
        self.bet_sizing_engine = bet_sizing_engine
        self.risk_manager = risk_manager
        self.execution_service = execution_service
        self.integrated_evaluator = integrated_evaluator
        self.use_integrated_evaluation = use_integrated_evaluation
        self.line_shopper = line_shopper or LineShopper()
        self.use_line_shopping = use_line_shopping
        # Diagnostic: reason for the last rejected order (set to None after a successful order)
        self.last_rejection_reason: Optional[str] = None

    def process_signal(
        self,
        signal: AggregatedSignal,
        account_equity: float,
        current_positions: dict[str, Position],
        market,
        entry_price: float,
        strategy_result: Optional[StrategyResult] = None,
        reference_time: Optional[datetime] = None,
    ) -> Optional[Order]:
        """Process signal with integrated evaluation (if enabled).

        If integrated evaluation is enabled, this will:
        1. Evaluate signal with edge calculation, probability calibration, value betting
        2. Filter out non-value bets
        3. Use recommended position size from evaluation

        Otherwise, falls back to original logic.

        Args:
            reference_time: Simulation timestamp for backtesting (overrides wall-clock in risk checks).
        """
        # Use integrated evaluation if enabled
        if self.use_integrated_evaluation and self.integrated_evaluator and strategy_result:
            return self._process_with_integrated_evaluation(
                signal, account_equity, current_positions, market, entry_price, strategy_result,
                reference_time=reference_time,
            )

        # Fall back to original logic
        return self._process_signal_original(
            signal, account_equity, current_positions, market, entry_price, strategy_result,
            reference_time=reference_time,
        )

    def _process_with_integrated_evaluation(
        self,
        signal: AggregatedSignal,
        account_equity: float,
        current_positions: dict[str, Position],
        market,
        entry_price: float,
        strategy_result: StrategyResult,
        reference_time: Optional[datetime] = None,
    ) -> Optional[Order]:
        """Process signal using integrated strategy evaluator."""
        from decimal import Decimal
        from polytrader.core.models import Signal as CoreSignal
        from polytrader.signals.polymarket.integrated_strategy_evaluator import (
            IntegratedStrategyEvaluator,
        )

        # Convert AggregatedSignal to Signal for evaluation
        core_signal = CoreSignal(
            market_id=signal.market_id,
            outcome_id=signal.outcome_id,
            direction=signal.direction,
            strength=signal.strength,
            source="aggregated",
        )
        
        # Extract orderbook from strategy result if available
        orderbook_snapshot = None
        if strategy_result and hasattr(strategy_result, 'market_data') and strategy_result.market_data:
            orderbook_snapshot = strategy_result.market_data.orderbook

        # Evaluate with integrated evaluator
        evaluation = self.integrated_evaluator.evaluate_strategy_signal(
            signal=core_signal,
            strategy_result=strategy_result,
            market=market,
            entry_price=Decimal(str(entry_price)),
            current_positions=current_positions,
            account_equity=Decimal(str(account_equity)),
            orderbook=orderbook_snapshot,  # Pass orderbook for liquidity analysis
        )

        # Skip if not a value bet or recommended action is SKIP
        if not evaluation.is_value_bet or evaluation.recommended_action == "SKIP":
            self.last_rejection_reason = "not_value_bet" if not evaluation.is_value_bet else "action_skip"
            logger.info(
                "signal_skipped_by_integrated_evaluation",
                market_id=market.id,
                outcome_id=signal.outcome_id,
                is_value_bet=evaluation.is_value_bet,
                recommended_action=evaluation.recommended_action,
                confidence_score=evaluation.confidence_score,
                edge_percentage=evaluation.edge_calculation.edge_percentage,
                expected_value=evaluation.edge_calculation.expected_value,
                kelly_fraction=evaluation.kelly_fraction,
                reason=self.last_rejection_reason,
            )
            return None

        # Use recommended position size from evaluation
        if evaluation.recommended_position_size is None or evaluation.recommended_position_size == 0:
            self.last_rejection_reason = "zero_position_size"
            logger.warning(
                "no_recommended_position_size",
                market_id=market.id,
                outcome_id=signal.outcome_id,
                kelly_fraction=evaluation.kelly_fraction,
                confidence_score=evaluation.confidence_score,
                edge_percentage=evaluation.edge_calculation.edge_percentage,
            )
            return None

        # Convert from dollars to shares (recommended_position_size is in dollars, quantity is in shares)
        # position_size_dollars = equity * kelly_fraction (from evaluator)
        # position_size_shares = dollars / entry_price
        position_size_dollars = evaluation.recommended_position_size

        # Cap to safety limit (max_order_size_pct of portfolio) proactively
        # rather than getting rejected at execution time
        from polytrader.safety import get_safety_controls
        max_order_dollars = Decimal(str(account_equity)) * Decimal(
            str(get_safety_controls().config.max_order_size_pct)
        )
        if position_size_dollars > max_order_dollars:
            logger.info(
                "position_size_capped_to_safety_limit",
                market_id=market.id,
                original_dollars=str(position_size_dollars),
                capped_dollars=str(max_order_dollars),
                max_order_size_pct=get_safety_controls().config.max_order_size_pct,
            )
            position_size_dollars = max_order_dollars

        position_size = position_size_dollars / Decimal(str(entry_price)) if entry_price > 0 else Decimal("0")

        logger.debug(
            "position_size_conversion",
            market_id=market.id,
            position_size_dollars=str(position_size_dollars),
            entry_price=entry_price,
            position_size_shares=str(position_size),
        )

        # Line shopping: find best execution price
        best_execution = None
        if self.use_line_shopping:
            try:
                temp_order = Order(
                    market_id=signal.market_id,
                    outcome_id=signal.outcome_id,
                    side=OrderSide.BUY if signal.direction.value > 0 else OrderSide.SELL,
                    order_type=OrderType.LIMIT,
                    quantity=position_size,
                    price=Decimal(str(entry_price)),
                )
                best_execution = self.line_shopper.find_best_execution(
                    order=temp_order,
                    target_market=market,
                )
                
                if best_execution and best_execution.price_improvement_bps > 1.0:
                    entry_price = float(best_execution.best_price)
                    logger.info(
                        "line_shopping_improvement_integrated",
                        original_market=signal.market_id,
                        best_market=best_execution.market_id,
                        price_improvement_bps=best_execution.price_improvement_bps,
                        is_arbitrage=best_execution.is_arbitrage,
                    )
            except Exception as e:
                logger.debug("line_shopping_failed_integrated", error=str(e))

        # Build order metadata (e.g. max_hold_hours -> recommend_exit_time for execution)
        order_metadata = _order_metadata_from_strategy_result(strategy_result)

        # Extract strategy_id from signal (primary contributing strategy)
        strategy_id = None
        if signal.contributing_strategies:
            if signal.strategy_weights:
                strategy_id = max(signal.strategy_weights.items(), key=lambda x: x[1])[0]
            else:
                strategy_id = signal.contributing_strategies[0]
        elif strategy_result and hasattr(strategy_result, 'strategy_name'):
            strategy_id = strategy_result.strategy_name
        elif strategy_result and hasattr(strategy_result, 'source'):
            strategy_id = strategy_result.source

        # Also store in metadata as fallback for risk control creation
        if strategy_id:
            order_metadata["strategy_name"] = strategy_id

        # Create order (use best execution market if found)
        order = Order(
            id=str(uuid.uuid4()),
            market_id=best_execution.market_id if best_execution else signal.market_id,
            outcome_id=best_execution.outcome_id if best_execution else signal.outcome_id,
            side=OrderSide.BUY if signal.direction.value > 0 else OrderSide.SELL,
            order_type=OrderType.LIMIT,
            quantity=position_size,
            price=Decimal(str(entry_price)),
            strategy_id=strategy_id,
            metadata=order_metadata,
        )

        # Validate with risk manager (use best execution market if found)
        validation_market = market
        if best_execution and best_execution.market_id != market.id:
            # Load the best execution market for validation
            from polytrader.data.storage import MarketRepository, get_database
            db = get_database()
            with db.session() as session:
                market_repo = MarketRepository(session)
                db_market = market_repo.get(best_execution.market_id)
                if db_market:
                    from polytrader.core.models_polymarket import MarketStatus, MarketType
                    validation_market = type(market)(
                        id=db_market.id,
                        slug=db_market.slug,
                        question=db_market.question,
                        description=db_market.description,
                        category=db_market.category,
                        status=MarketStatus(db_market.status) if db_market.status else MarketStatus.OPEN,
                        market_type=MarketType(db_market.market_type) if db_market.market_type else None,
                        start_date=db_market.start_date,
                        end_date=db_market.end_date,
                        resolution_date=db_market.resolution_date,
                        resolved_outcome_id=db_market.resolved_outcome_id,
                        volume_total=db_market.volume_total,
                        volume_24h=db_market.volume_24h,
                        liquidity=db_market.liquidity,
                    )
        
        try:
            _, adjusted_quantity = self.risk_manager.validate_order(
                order, validation_market, reference_time=reference_time,
            )
            # Apply adjusted quantity if drawdown protection reduced it
            if adjusted_quantity is not None:
                order.quantity = adjusted_quantity
            self.last_rejection_reason = None  # Success
            logger.info(
                "order_created_with_integrated_evaluation",
                market_id=signal.market_id,
                outcome_id=signal.outcome_id,
                quantity=str(order.quantity),
                price=str(order.price),
                edge_percentage=evaluation.edge_calculation.edge_percentage,
                confidence_score=evaluation.confidence_score,
                estimated_prob=evaluation.edge_calculation.strategy_probability,
                market_price=float(evaluation.edge_calculation.market_price),
                kelly_fraction=evaluation.kelly_fraction,
            )
            return order
        except Exception as e:
            self.last_rejection_reason = f"risk:{type(e).__name__}"
            logger.warning(
                "order_rejected_by_risk",
                market_id=signal.market_id,
                outcome_id=signal.outcome_id,
                error=str(e),
                error_type=type(e).__name__,
            )
            return None

    def _process_signal_original(
        self,
        signal: AggregatedSignal,
        account_equity: float,
        current_positions: dict[str, Position],
        market,
        entry_price: float,
        strategy_result: Optional[StrategyResult] = None,
        reference_time: Optional[datetime] = None,
    ) -> Optional[Order]:
        """Convert signal to order with bet sizing and risk validation.
        
        Args:
            signal: Aggregated signal.
            strategy_result: Optional strategy result (for confidence).
            account_equity: Current account equity.
            current_positions: Current positions by market_id.
            market: Market being traded.
            entry_price: Expected entry price.
        
        Returns:
            Order if valid, None if rejected by risk manager.
        """
        from decimal import Decimal

        logger.debug(
            "processing_signal",
            market_id=signal.market_id,
            outcome_id=signal.outcome_id,
            direction=str(signal.direction),
            confidence=signal.confidence,
        )

        # Calculate position size
        position_size = self._calculate_position_size(
            signal,
            strategy_result,
            account_equity,
            current_positions,
            market,
            entry_price,
        )

        if position_size is None:
            self.last_rejection_reason = "position_sizing_failed"
            logger.debug("position_size_calculation_failed", market_id=signal.market_id)
            return None

        # Cap to safety limit (max_order_size_pct of portfolio) proactively
        from polytrader.safety import get_safety_controls
        max_order_pct = get_safety_controls().config.max_order_size_pct
        max_order_dollars = account_equity * max_order_pct
        position_dollars = position_size * entry_price if entry_price > 0 else 0
        if position_dollars > max_order_dollars > 0:
            capped_size = max_order_dollars / entry_price
            logger.info(
                "position_size_capped_to_safety_limit",
                market_id=signal.market_id,
                original_size=position_size,
                capped_size=capped_size,
                original_dollars=position_dollars,
                max_order_dollars=max_order_dollars,
            )
            position_size = capped_size

        # Line shopping: find best execution price
        best_execution = None
        if self.use_line_shopping:
            try:
                best_execution = self.line_shopper.find_best_execution(
                    order=Order(  # Temporary order for comparison
                        market_id=signal.market_id,
                        outcome_id=signal.outcome_id,
                        side=OrderSide.BUY if signal.direction.value > 0 else OrderSide.SELL,
                        order_type=OrderType.LIMIT,
                        quantity=Decimal(str(position_size)),
                        price=Decimal(str(entry_price)),
                    ),
                    target_market=market,
                )
                
                if best_execution and best_execution.price_improvement_bps > 1.0:
                    # Use best execution price
                    entry_price = float(best_execution.best_price)
                    logger.info(
                        "line_shopping_improvement",
                        original_market=signal.market_id,
                        best_market=best_execution.market_id,
                        price_improvement_bps=best_execution.price_improvement_bps,
                        is_arbitrage=best_execution.is_arbitrage,
                    )
            except Exception as e:
                logger.debug("line_shopping_failed", error=str(e), falling_back_to_original=True)

        # Extract strategy_id from signal (primary contributing strategy)
        strategy_id = None
        if signal.contributing_strategies:
            # Use strategy with highest weight, or first if no weights
            if signal.strategy_weights:
                strategy_id = max(signal.strategy_weights.items(), key=lambda x: x[1])[0]
            else:
                strategy_id = signal.contributing_strategies[0]
        elif strategy_result and hasattr(strategy_result, 'strategy_name'):
            strategy_id = strategy_result.strategy_name
        elif strategy_result and hasattr(strategy_result, 'source'):
            strategy_id = strategy_result.source

        # Create order (use best execution market if found)
        order = Order(
            id=str(uuid.uuid4()),
            market_id=best_execution.market_id if best_execution else signal.market_id,
            outcome_id=best_execution.outcome_id if best_execution else signal.outcome_id,
            side=OrderSide.BUY if signal.direction.value > 0 else OrderSide.SELL,
            order_type=OrderType.LIMIT,
            quantity=Decimal(str(position_size)),
            price=Decimal(str(entry_price)),
            strategy_id=strategy_id,
        )

        # Validate with risk manager
        try:
            # Use best execution market if found
            validation_market = market
            if best_execution and best_execution.market_id != market.id:
                # Load the best execution market for validation
                from polytrader.data.storage import MarketRepository, get_database
                db = get_database()
                with db.session() as session:
                    market_repo = MarketRepository(session)
                    db_market = market_repo.get(best_execution.market_id)
                    if db_market:
                        from polytrader.core.models_polymarket import MarketStatus, MarketType
                        validation_market = type(market)(
                            id=db_market.id,
                            slug=db_market.slug,
                            question=db_market.question,
                            description=db_market.description,
                            category=db_market.category,
                            status=MarketStatus(db_market.status) if db_market.status else MarketStatus.OPEN,
                            market_type=MarketType(db_market.market_type) if db_market.market_type else None,
                            start_date=db_market.start_date,
                            end_date=db_market.end_date,
                            resolution_date=db_market.resolution_date,
                            resolved_outcome_id=db_market.resolved_outcome_id,
                            volume_total=db_market.volume_total,
                            volume_24h=db_market.volume_24h,
                            liquidity=db_market.liquidity,
                        )
            
            _, adjusted_quantity = self.risk_manager.validate_order(
                order, validation_market, reference_time=reference_time,
            )
            # Apply adjusted quantity if drawdown protection reduced it
            if adjusted_quantity is not None:
                order.quantity = adjusted_quantity
            self.last_rejection_reason = None  # Success
            logger.info(
                "order_created",
                market_id=signal.market_id,
                outcome_id=signal.outcome_id,
                quantity=str(order.quantity),
                price=str(order.price),
            )
            return order
        except Exception as e:
            self.last_rejection_reason = f"risk:{type(e).__name__}"
            logger.warning(
                "order_rejected_by_risk",
                market_id=signal.market_id,
                error=str(e),
            )
            return None

    async def process_signals_batch(
        self,
        signals: list[AggregatedSignal],
        strategy_results: list[StrategyResult],
        account_equity: float,
        current_positions: dict[str, Position],
        markets: dict[str, any],
    ) -> list[Order]:
        """Process multiple signals with portfolio optimization.
        
        If bet sizing engine supports portfolio optimization, processes all
        signals together for holistic sizing. Otherwise, processes individually.
        
        Args:
            signals: List of aggregated signals.
            strategy_results: List of strategy results (matched to signals).
            account_equity: Current account equity.
            current_positions: Current positions by market_id.
            markets: Dictionary of market_id -> Market.
        
        Returns:
            List of created orders.
        """
        from decimal import Decimal

        # Try portfolio optimization if bet sizing engine supports it
        if self.bet_sizing_engine and hasattr(
            self.bet_sizing_engine, "calculate_portfolio_allocation"
        ):
            try:
                return await self._process_signals_portfolio(
                    signals,
                    strategy_results,
                    account_equity,
                    current_positions,
                    markets,
                )
            except Exception as e:
                logger.warning(
                    "portfolio_optimization_failed",
                    error=str(e),
                    falling_back_to_individual=True,
                )
                # Fall through to individual processing

        # Individual processing (original logic)
        orders = []

        for signal in signals:
            # Find matching strategy result
            strategy_result = None
            for result in strategy_results:
                if result.strategy_name in signal.contributing_strategies:
                    strategy_result = result
                    break

            market = markets.get(signal.market_id)
            if not market:
                logger.debug(
                    "market_not_found",
                    market_id=signal.market_id,
                )
                continue

            # Get entry price (simplified - in production would use orderbook)
            entry_price = 0.5  # Placeholder

            order = self.process_signal(
                signal,
                strategy_result,
                account_equity,
                current_positions,
                market,
                entry_price,
            )

            if order:
                orders.append(order)

        logger.info(
            "signals_processed",
            input_signals=len(signals),
            output_orders=len(orders),
            method="individual",
        )

        return orders

    async def _process_signals_portfolio(
        self,
        signals: list[AggregatedSignal],
        strategy_results: list[StrategyResult],
        account_equity: float,
        current_positions: dict[str, Position],
        markets: dict[str, any],
    ) -> list[Order]:
        """Process signals with portfolio optimization.
        
        Args:
            signals: List of aggregated signals.
            strategy_results: List of strategy results.
            account_equity: Account equity.
            current_positions: Current positions.
            markets: Dictionary of markets.
        
        Returns:
            List of created orders.
        """
        from decimal import Decimal

        from polytrader.core.models import Signal as CoreSignal
        from polytrader.risk.polymarket.bet_sizing_interface import BetSizingRequest

        # Build bet sizing requests
        requests = []
        signal_to_request = {}

        for signal in signals:
            # Find matching strategy result
            strategy_result = None
            for result in strategy_results:
                if result.strategy_name in signal.contributing_strategies:
                    strategy_result = result
                    break

            market = markets.get(signal.market_id)
            if not market:
                continue

            # Get entry price (simplified - in production would use orderbook)
            entry_price = Decimal("0.5")  # Placeholder

            # Convert to core signal
            core_signal = CoreSignal(
                market_id=signal.market_id,
                outcome_id=signal.outcome_id,
                direction=signal.direction,
                strength=signal.strength,
                source="aggregated",
            )

            request = BetSizingRequest(
                signal=core_signal,
                strategy_confidence=signal.confidence,
                account_equity=Decimal(str(account_equity)),
                market=market,
                current_positions=current_positions,
                entry_price=entry_price,
            )

            requests.append(request)
            signal_to_request[id(signal)] = request

        # Calculate portfolio allocation
        portfolio_results = self.bet_sizing_engine.calculate_portfolio_allocation(
            requests
        )

        # Create orders from results
        orders = []
        for signal in signals:
            request = signal_to_request.get(id(signal))
            if not request:
                continue

            bet_id = f"{signal.market_id}_{signal.outcome_id}"
            result = portfolio_results.get(bet_id)

            if not result or result.recommended_size is None or result.recommended_size <= 0:
                continue

            market = markets.get(signal.market_id)
            if not market:
                continue

            # Extract strategy_id from signal (same pattern as integrated evaluation path)
            strategy_id = None
            if signal.contributing_strategies:
                if signal.strategy_weights:
                    strategy_id = max(signal.strategy_weights.items(), key=lambda x: x[1])[0]
                else:
                    strategy_id = signal.contributing_strategies[0]

            # Create order
            order = Order(
                id=str(uuid.uuid4()),
                market_id=signal.market_id,
                outcome_id=signal.outcome_id,
                side=OrderSide.BUY if signal.direction.value > 0 else OrderSide.SELL,
                order_type=OrderType.LIMIT,
                quantity=result.recommended_size,
                price=request.entry_price,
                strategy_id=strategy_id,
                metadata={"strategy_name": strategy_id} if strategy_id else {},
            )

            # Validate with risk manager
            try:
                _, adjusted_quantity = self.risk_manager.validate_order(order, market)
                # Apply adjusted quantity if drawdown protection reduced it
                if adjusted_quantity is not None:
                    order.quantity = adjusted_quantity
                orders.append(order)
                logger.debug(
                    "order_created_from_portfolio",
                    market_id=signal.market_id,
                    outcome_id=signal.outcome_id,
                    quantity=str(order.quantity),
                )
            except Exception as e:
                logger.warning(
                    "order_rejected_by_risk",
                    market_id=signal.market_id,
                    error=str(e),
                )

        logger.info(
            "signals_processed",
            input_signals=len(signals),
            output_orders=len(orders),
            method="portfolio",
        )

        return orders

    def _calculate_position_size(
        self,
        signal: AggregatedSignal,
        strategy_result: Optional[StrategyResult],
        account_equity: float,
        current_positions: dict[str, Position],
        market,
        entry_price: float,
    ) -> Optional[float]:
        """Calculate position size using bet sizing engine or risk manager.
        
        Args:
            signal: Aggregated signal.
            strategy_result: Optional strategy result.
            account_equity: Account equity.
            current_positions: Current positions.
            market: Market.
            entry_price: Entry price.
        
        Returns:
            Position size or None if calculation failed.
        """
        from decimal import Decimal

        # Use bet sizing engine if available
        if self.bet_sizing_engine:
            try:
                from polytrader.core.models import Signal as CoreSignal
                from polytrader.risk.polymarket.bet_sizing_interface import (
                    BetSizingRequest,
                )

                # Convert AggregatedSignal to Signal
                core_signal = CoreSignal(
                    market_id=signal.market_id,
                    outcome_id=signal.outcome_id,
                    direction=signal.direction,
                    strength=signal.strength,
                    source="aggregated",
                )

                # Sizing metadata from strategy (e.g. MarketEfficiencyStrategy edge_pct, regime_size_multiplier)
                edge_pct_val = None
                regime_mult_val = None
                max_hold_val = None
                if strategy_result:
                    meta = getattr(strategy_result, "metadata", None) or {}
                    for k, v in (("edge_pct", "edge_pct_val"), ("regime_size_multiplier", "regime_mult_val"), ("max_hold_hours", "max_hold_val")):
                        x = meta.get(k)
                        if x is not None:
                            try:
                                if k == "edge_pct":
                                    edge_pct_val = float(x)
                                elif k == "regime_size_multiplier":
                                    regime_mult_val = float(x)
                                else:
                                    max_hold_val = float(x)
                            except (TypeError, ValueError):
                                pass

                request = BetSizingRequest(
                    signal=core_signal,
                    strategy_confidence=signal.confidence,
                    account_equity=Decimal(str(account_equity)),
                    market=market,
                    current_positions=current_positions,
                    entry_price=Decimal(str(entry_price)),
                    edge_pct=edge_pct_val,
                    regime_size_multiplier=regime_mult_val,
                    max_hold_hours=max_hold_val,
                )

                result = self.bet_sizing_engine.calculate_position_size(request)
                return float(result.recommended_size)
            except NotImplementedError:
                # Bet sizing engine not implemented yet, fall through to risk manager
                logger.debug("bet_sizing_engine_not_implemented", using_risk_manager=True)
            except Exception as e:
                logger.error(
                    "bet_sizing_calculation_failed",
                    error=str(e),
                    falling_back_to_risk_manager=True,
                )

        # Fall back to risk manager
        try:
            confidence = signal.confidence
            if strategy_result:
                confidence = strategy_result.confidence

            position_size = self.risk_manager.calculate_position_size(
                signal_strength=confidence,
                account_equity=Decimal(str(account_equity)),
                market=market,
                outcome_id=signal.outcome_id,
                entry_price=Decimal(str(entry_price)),
            )

            if position_size is None:
                logger.warning("risk_manager_returned_none_position_size", market_id=market.id if hasattr(market, 'id') else 'unknown')
                return None

            return float(position_size)
        except Exception as e:
            logger.error(
                "position_size_calculation_failed",
                error=str(e),
            )
            return None
