"""
Spread Capture Strategy - Pure market making through spread capture.

Exploits bid-ask spreads by providing liquidity on both sides of the book.
"""

from __future__ import annotations

import uuid
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from typing import Optional

from polytrader.core.logging import get_logger
from polytrader.core.models import RiskControl, Signal
from polytrader.core.models_polymarket import Market, MarketType
from polytrader.core.types import RiskControlStatus, RiskControlType, SignalDirection, Timeframe
from polytrader.revenue.maker_rebates import MakerRebateTracker
from polytrader.signals.polymarket.strategies.base_strategy import BaseStrategy
from polytrader.signals.polymarket.strategies.market_data import MarketData
from polytrader.signals.polymarket.strategies.strategy_context import StrategyContext
from polytrader.signals.polymarket.strategies.strategy_result import StrategyResult

logger = get_logger(__name__)


class SpreadCaptureStrategy(BaseStrategy):
    """
    Pure market making through spread capture.
    
    Entry:
    - Spread > 1% (profitable opportunity)
    - High liquidity markets only (>$50k)
    - Place limit orders on both sides
    
    Exit:
    - Order filled (inventory acquired)
    - Spread narrows below threshold
    - Time limit (4 hours)
    
    Risk Controls:
    - Max inventory: $10,000
    - Stop-loss: -5% (inventory risk)
    - Take-profit: +2% (spread captured)
    - Time exit: 4 hours
    """

    # Thresholds
    MIN_SPREAD_PCT = 0.01  # 1% minimum spread
    MIN_LIQUIDITY = Decimal("50000")  # $50k minimum liquidity
    MAX_INVENTORY = Decimal("10000")  # $10k max inventory per market
    MAX_SPREAD_PCT = 0.10  # 10% maximum spread (too wide = illiquid)

    def __init__(
        self,
        min_spread_pct: float = 0.01,
        use_rebate_optimization: bool = True,
        min_liquidity: Optional[Decimal] = None,
        max_inventory: Optional[Decimal] = None,
        max_spread_pct: float = 0.10,
        min_bid_depth: Optional[Decimal] = None,
        min_ask_depth: Optional[Decimal] = None,
    ):
        """Initialize strategy.

        Args:
            min_spread_pct: Minimum spread percentage for entry (default 1%).
            use_rebate_optimization: Enable maker rebate optimization (default: True).
            min_liquidity: Minimum total orderbook liquidity (default: 50000).
            max_inventory: Max inventory per market (default: 10000).
            max_spread_pct: Max spread % - skip if wider (default: 10%).
            min_bid_depth: Minimum bid-side depth to enter (default: 5000); skip if below.
            min_ask_depth: Minimum ask-side depth to enter (default: 5000); skip if below.
        """
        self.min_spread_pct = min_spread_pct
        self.min_liquidity = min_liquidity if min_liquidity is not None else self.MIN_LIQUIDITY
        self.max_inventory = max_inventory if max_inventory is not None else self.MAX_INVENTORY
        self.max_spread_pct = max_spread_pct
        self.min_bid_depth = min_bid_depth if min_bid_depth is not None else Decimal("5000")
        self.min_ask_depth = min_ask_depth if min_ask_depth is not None else Decimal("5000")

        # Maker rebate optimization (Phase 1 enhancement)
        self.use_rebate_optimization = use_rebate_optimization
        self.rebate_tracker = MakerRebateTracker(aggressiveness_factor=Decimal("0.8")) if use_rebate_optimization else None

    @property
    def name(self) -> str:
        """Strategy name."""
        return "spread_capture_strategy"

    @property
    def version(self) -> str:
        """Strategy version."""
        return "1.0.0"

    @property
    def description(self) -> str:
        """Strategy description."""
        return "Pure market making through spread capture - provides liquidity and captures bid-ask spread"

    @property
    def min_timeframe(self) -> Timeframe:
        """Requires ≤1-minute bars for spread capture signals."""
        return Timeframe.MINUTE_1

    def analyze(
        self,
        market: Market,
        market_data: MarketData,
        context: StrategyContext,
    ) -> StrategyResult:
        """Analyze market and generate signals based on spread opportunities.

        Args:
            market: Market to analyze.
            market_data: Market data bundle.
            context: Strategy context.

        Returns:
            Strategy result with signals and metadata.
        """
        signals = []
        metadata = {}

        try:
            # Check if orderbook data available
            if market_data.orderbook is None:
                logger.debug("no_orderbook_data", market_id=market.id)
                return StrategyResult(
                    strategy_name=self.name,
                    signals=[],
                    confidence=0.0,
                    market_conditions={"error": "no_orderbook_data"},
                    metadata={},
                    timestamp=datetime.now(timezone.utc),
                )

            orderbook = market_data.orderbook

            # Calculate spread
            if not orderbook.best_bid_price or not orderbook.best_ask_price:
                logger.debug("no_best_prices", market_id=market.id)
                return StrategyResult(
                    strategy_name=self.name,
                    signals=[],
                    confidence=0.0,
                    market_conditions={"error": "no_best_prices"},
                    metadata={},
                    timestamp=datetime.now(timezone.utc),
                )

            # Calculate spread percentage
            mid_price = (orderbook.best_bid_price + orderbook.best_ask_price) / 2
            spread = orderbook.best_ask_price - orderbook.best_bid_price
            spread_pct = float(spread / mid_price)

            metadata["spread_pct"] = spread_pct
            metadata["mid_price"] = str(mid_price)
            metadata["best_bid"] = str(orderbook.best_bid_price)
            metadata["best_ask"] = str(orderbook.best_ask_price)

            # Two-sided depth: require minimum depth on both sides (audit remediation)
            if orderbook.bids and orderbook.asks and (orderbook.bid_depth is None or orderbook.ask_depth is None):
                orderbook.calculate_depth_metrics()
            bid_depth = orderbook.bid_depth or Decimal("0")
            ask_depth = orderbook.ask_depth or Decimal("0")
            if bid_depth < self.min_bid_depth or ask_depth < self.min_ask_depth:
                logger.debug(
                    "spread_capture_one_sided_depth",
                    market_id=market.id,
                    bid_depth=str(bid_depth),
                    ask_depth=str(ask_depth),
                    min_bid=str(self.min_bid_depth),
                    min_ask=str(self.min_ask_depth),
                )
                return StrategyResult(
                    strategy_name=self.name,
                    signals=[],
                    confidence=0.0,
                    market_conditions={"one_sided_depth": True, "bid_depth": str(bid_depth), "ask_depth": str(ask_depth)},
                    metadata=metadata,
                    timestamp=datetime.now(timezone.utc),
                )

            # Check spread threshold (with rebate adjustment if enabled)
            min_spread_required = self.min_spread_pct
            if self.rebate_tracker:
                # Adjust minimum spread based on rebates
                rebate_rate = self.rebate_tracker.get_rebate_rate(market)
                min_spread_required = self.rebate_tracker.adjust_spread_for_rebates(
                    self.min_spread_pct,
                    float(rebate_rate),
                )
                logger.debug(
                    "spread_capture_rebate_adjustment",
                    market_id=market.id[:12] + "...",
                    base_min=self.min_spread_pct,
                    adjusted_min=min_spread_required,
                    rebate_rate=float(rebate_rate),
                )
            
            if spread_pct < min_spread_required:
                logger.debug(
                    "spread_too_narrow",
                    market_id=market.id,
                    spread_pct=spread_pct,
                    min_spread=min_spread_required,
                )
                return StrategyResult(
                    strategy_name=self.name,
                    signals=[],
                    confidence=0.0,
                    market_conditions={"spread_too_narrow": True, "spread_pct": spread_pct},
                    metadata=metadata,
                    timestamp=datetime.now(timezone.utc),
                )

            # Check if spread is too wide (illiquid market)
            if spread_pct > self.max_spread_pct:
                logger.debug(
                    "spread_too_wide",
                    market_id=market.id,
                    spread_pct=spread_pct,
                )
                return StrategyResult(
                    strategy_name=self.name,
                    signals=[],
                    confidence=0.0,
                    market_conditions={"spread_too_wide": True, "spread_pct": spread_pct},
                    metadata=metadata,
                    timestamp=datetime.now(timezone.utc),
                )

            # Check current inventory
            current_inventory = context.get_total_exposure(market.id)
            if current_inventory >= self.max_inventory:
                logger.debug(
                    "max_inventory_reached",
                    market_id=market.id,
                    inventory=str(current_inventory),
                )
                return StrategyResult(
                    strategy_name=self.name,
                    signals=[],
                    confidence=0.0,
                    market_conditions={"max_inventory": True},
                    metadata=metadata,
                    timestamp=datetime.now(timezone.utc),
                )

            # Calculate confidence based on spread size
            # Higher spread = higher confidence (more profit potential)
            confidence = min(1.0, spread_pct / 0.05)  # 5% spread = 100% confidence

            # Generate signal for primary outcome
            outcome = market_data.all_outcomes[0] if market_data.all_outcomes else None
            if not outcome:
                logger.warning("no_outcome", market_id=market.id)
                return StrategyResult(
                    strategy_name=self.name,
                    signals=[],
                    confidence=0.0,
                    market_conditions={"error": "no_outcome"},
                    metadata=metadata,
                    timestamp=datetime.now(timezone.utc),
                )

            # Calculate expected rebate if enabled
            rebate_value = None
            effective_spread = spread_pct
            if self.rebate_tracker:
                estimated_size = Decimal("1000")
                rebate_value = self.rebate_tracker.calculate_rebate_value(estimated_size, market)
                effective_spread = self.rebate_tracker.get_effective_spread_with_rebates(spread_pct, market)

            # Place on the thinner side of the book (less competition, better fill)
            # LONG (bid) when ask side is deeper; SHORT (ask) when bid side is deeper
            direction = SignalDirection.LONG if ask_depth >= bid_depth else SignalDirection.SHORT

            signal = Signal(
                symbol=None,
                market_id=market.id,
                outcome_id=outcome.id,
                direction=direction,
                strength=confidence,
                timestamp=datetime.now(timezone.utc),
                source=self.name,
                metadata={
                    "fair_value": str(mid_price),
                    "spread_pct": spread_pct,
                    "mid_price": str(mid_price),
                    "target_profit_pct": 0.02,  # 2% target
                    "max_inventory": str(self.max_inventory),
                    "rebate_optimized": self.use_rebate_optimization,
                    "expected_rebate": str(rebate_value) if rebate_value else None,
                    "effective_spread_pct": effective_spread if self.rebate_tracker else spread_pct,
                },
            )

            signals.append(signal)

            logger.info(
                "spread_capture_signal",
                market_id=market.id,
                outcome_id=outcome.id,
                spread_pct=spread_pct,
                confidence=confidence,
            )

        except Exception as e:
            logger.error("spread_capture_strategy_failed", market_id=market.id, error=str(e), exc_info=True)

        # Calculate overall confidence
        confidence = max([s.strength for s in signals]) if signals else 0.0

        return StrategyResult(
            strategy_name=self.name,
            signals=signals,
            confidence=confidence,
            market_conditions={
                "spread_opportunity": len(signals) > 0,
                "spread_pct": metadata.get("spread_pct", 0.0),
            },
            metadata=metadata,
            timestamp=datetime.now(timezone.utc),
        )

    def get_risk_controls_for_signal(
        self,
        signal: Signal,
        position_id: str,
        entry_price: Decimal,
    ) -> list[RiskControl]:
        """Define risk controls for spread capture strategy.

        Market making requires tight risk controls for inventory management.

        Args:
            signal: Trading signal.
            position_id: Position ID.
            entry_price: Entry price.

        Returns:
            List of risk controls.
        """
        return [
            RiskControl(
                control_id=str(uuid.uuid4()),
                position_id=position_id,
                market_id=signal.market_id,
                outcome_id=signal.outcome_id,
                control_type=RiskControlType.STOP_LOSS,
                trigger_pnl_pct=-0.05,  # -5% stop (inventory risk)
                status=RiskControlStatus.ACTIVE,
                created_at=datetime.now(timezone.utc),
            ),
            RiskControl(
                control_id=str(uuid.uuid4()),
                position_id=position_id,
                market_id=signal.market_id,
                outcome_id=signal.outcome_id,
                control_type=RiskControlType.TAKE_PROFIT,
                trigger_pnl_pct=0.02,  # +2% target (spread capture)
                status=RiskControlStatus.ACTIVE,
                created_at=datetime.now(timezone.utc),
            ),
            RiskControl(
                control_id=str(uuid.uuid4()),
                position_id=position_id,
                market_id=signal.market_id,
                outcome_id=signal.outcome_id,
                control_type=RiskControlType.TIME_BASED_EXIT,
                time_based_exit_at=datetime.now(timezone.utc) + timedelta(hours=4),  # 4 hour turnover
                status=RiskControlStatus.ACTIVE,
                created_at=datetime.now(timezone.utc),
            ),
        ]
