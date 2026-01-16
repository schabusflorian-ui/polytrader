"""
Signal-to-order pipeline.

Converts signals to executable orders with bet sizing and risk validation.
"""

from __future__ import annotations

from typing import Optional

from typing import TYPE_CHECKING

from polytrader.core.logging import get_logger
from polytrader.core.models import Order, Position
from polytrader.core.types import OrderSide, OrderType

if TYPE_CHECKING:
    from polytrader.execution.polymarket import PolymarketExecutionService
    from polytrader.risk.polymarket import PolymarketRiskManager
    from polytrader.risk.polymarket.bet_sizing_interface import BetSizingEngine

from polytrader.signals.polymarket.signal_aggregator import AggregatedSignal
from polytrader.signals.polymarket.strategies.strategy_result import StrategyResult

logger = get_logger(__name__)


class SignalToOrderPipeline:
    """Convert signals to executable orders.
    
    This pipeline:
    1. Takes signals from strategies
    2. Calculates position size using bet sizing engine (Kelly criterion)
    3. Validates against risk limits
    4. Creates orders
    5. Optionally executes orders
    
    Flow:
        Signal + Strategy Confidence → Bet Sizing Engine → Position Size
        Position Size → Risk Manager → Validated Size
        Validated Size → Order Creation → Execution Service
    """

    def __init__(
        self,
        bet_sizing_engine: Optional["BetSizingEngine"],
        risk_manager: "PolymarketRiskManager",
        execution_service: Optional["PolymarketExecutionService"] = None,
    ):
        """Initialize pipeline.
        
        Args:
            bet_sizing_engine: Optional bet sizing engine (Kelly criterion).
                If None, uses risk manager's position sizing.
            risk_manager: Risk manager for validation.
            execution_service: Optional execution service. If None, only creates orders.
        """
        self.bet_sizing_engine = bet_sizing_engine
        self.risk_manager = risk_manager
        self.execution_service = execution_service

    def process_signal(
        self,
        signal: AggregatedSignal,
        account_equity: float,
        current_positions: dict[str, Position],
        market,
        entry_price: float,
        strategy_result: Optional[StrategyResult] = None,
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
            logger.debug("position_size_calculation_failed", market_id=signal.market_id)
            return None

        # Create order
        order = Order(
            market_id=signal.market_id,
            outcome_id=signal.outcome_id,
            side=OrderSide.BUY if signal.direction.value > 0 else OrderSide.SELL,
            order_type=OrderType.LIMIT,
            quantity=Decimal(str(position_size)),
            price=Decimal(str(entry_price)),
        )

        # Validate with risk manager
        try:
            self.risk_manager.validate_order(order, market)
            logger.info(
                "order_created",
                market_id=signal.market_id,
                outcome_id=signal.outcome_id,
                quantity=str(order.quantity),
                price=str(order.price),
            )
            return order
        except Exception as e:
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
        """Process multiple signals in parallel.
        
        Args:
            signals: List of aggregated signals.
            strategy_results: List of strategy results (matched to signals).
            account_equity: Current account equity.
            current_positions: Current positions by market_id.
            markets: Dictionary of market_id -> Market.
        
        Returns:
            List of created orders.
        """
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
                logger.warning(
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

                request = BetSizingRequest(
                    signal=core_signal,
                    strategy_confidence=signal.confidence,
                    account_equity=Decimal(str(account_equity)),
                    market=market,
                    current_positions=current_positions,
                    entry_price=Decimal(str(entry_price)),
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

            return float(position_size)
        except Exception as e:
            logger.error(
                "position_size_calculation_failed",
                error=str(e),
            )
            return None
