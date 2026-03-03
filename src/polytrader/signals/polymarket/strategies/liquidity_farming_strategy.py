"""
Liquidity Farming Strategy - Provide liquidity across multiple markets.

Systematically provides liquidity to earn spreads while managing inventory risk
through diversification.
"""

from __future__ import annotations

import uuid
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from typing import Optional

from polytrader.core.logging import get_logger
from polytrader.core.models import RiskControl, Signal
from polytrader.core.models_polymarket import Market, MarketType
from polytrader.core.types import RiskControlStatus, RiskControlType, SignalDirection
from polytrader.revenue.liquidity_rewards import LiquidityRewardTracker
from polytrader.signals.polymarket.orderbook_analyzer import OrderbookAnalyzer
from polytrader.signals.polymarket.strategies.base_strategy import BaseStrategy
from polytrader.signals.polymarket.strategies.market_data import MarketData
from polytrader.signals.polymarket.strategies.strategy_context import StrategyContext
from polytrader.signals.polymarket.strategies.strategy_result import StrategyResult

logger = get_logger(__name__)


class LiquidityFarmingStrategy(BaseStrategy):
    """
    Provide liquidity and earn spread over time.
    
    Entry:
    - Identify markets with thin liquidity but good volume
    - Place resting limit orders
    - Aim for high fill rate with small spread capture
    
    Exit:
    - Inventory turnover achieved
    - Market becomes too efficient (spread < 0.5%)
    - Time exit (daily rebalance)
    
    Risk Controls:
    - Inventory limits per market
    - Diversification (max 10 markets)
    - Stop-loss: -3%
    - Take-profit: +1.5%
    """

    # Thresholds
    MIN_SPREAD_PCT = 0.005  # 0.5% minimum spread
    MAX_SPREAD_PCT = 0.05  # 5% maximum spread
    MIN_LIQUIDITY = Decimal("25000")  # $25k minimum (lower than spread capture)
    MIN_VOLUME_24H = Decimal("10000")  # $10k minimum 24h volume
    TARGET_MARKETS = 10  # Target number of markets
    MAX_INVENTORY_PER_MARKET = Decimal("2000")  # $2k max per market

    def __init__(
        self,
        target_markets: int = 10,
        min_volume_24h: Optional[Decimal] = None,
        use_reward_optimization: bool = True,
        min_spread_pct: float = 0.005,
        max_spread_pct: float = 1.0,  # 100% spread ratio to allow low-price markets
        min_liquidity: Optional[Decimal] = None,
        max_inventory_per_market: Optional[Decimal] = None,
        orderbook_analyzer: Optional[OrderbookAnalyzer] = None,
        max_toxicity_for_entry: float = 0.5,
    ):
        """Initialize strategy.

        Args:
            target_markets: Target number of markets to provide liquidity to.
            min_volume_24h: Minimum 24h volume (optional override).
            use_reward_optimization: Enable liquidity reward optimization (default: True).
            min_spread_pct: Minimum spread for entry (default: 0.5%).
            max_spread_pct: Maximum spread ratio - skip if wider (default: 100%).
            min_liquidity: Minimum orderbook liquidity (default: 25000).
            max_inventory_per_market: Max inventory per market (default: 2000).
            orderbook_analyzer: Optional analyzer for flow toxicity; if set, skip when toxicity > max_toxicity.
            max_toxicity_for_entry: Skip market when flow toxicity > this (default: 0.5); used if orderbook_analyzer set.
        """
        self.target_markets = target_markets
        self.min_volume_24h = min_volume_24h or self.MIN_VOLUME_24H
        self.min_spread_pct = min_spread_pct
        self.max_spread_pct = max_spread_pct
        self.min_liquidity = min_liquidity if min_liquidity is not None else self.MIN_LIQUIDITY
        self.max_inventory_per_market = (
            max_inventory_per_market if max_inventory_per_market is not None else self.MAX_INVENTORY_PER_MARKET
        )
        self.orderbook_analyzer = orderbook_analyzer
        self.max_toxicity_for_entry = max_toxicity_for_entry

        # Liquidity reward optimization (Phase 1 enhancement)
        self.use_reward_optimization = use_reward_optimization
        self.reward_tracker = LiquidityRewardTracker() if use_reward_optimization else None

    @property
    def name(self) -> str:
        """Strategy name."""
        return "liquidity_farming_strategy"

    @property
    def version(self) -> str:
        """Strategy version."""
        return "1.0.0"

    @property
    def description(self) -> str:
        """Strategy description."""
        return "Liquidity farming - provide liquidity across multiple markets to earn spreads"

    # Note: Strategy preferences removed - not required by base class

    def analyze(
        self,
        market: Market,
        market_data: MarketData,
        context: StrategyContext,
    ) -> StrategyResult:
        """Analyze market for liquidity farming opportunities.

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
            metadata["total_depth"] = str(orderbook.total_depth) if orderbook.total_depth else "0"

            # Check spread is in acceptable range (not too narrow, not too wide)
            if spread_pct < self.min_spread_pct:
                logger.debug(
                    "spread_too_narrow_liquidity_farming",
                    market_id=market.id,
                    spread_pct=spread_pct,
                )
                return StrategyResult(
                    strategy_name=self.name,
                    signals=[],
                    confidence=0.0,
                    market_conditions={"spread_too_narrow": True, "spread_pct": spread_pct},
                    metadata=metadata,
                    timestamp=datetime.now(timezone.utc),
                )

            if spread_pct > self.max_spread_pct:
                logger.debug(
                    "spread_too_wide_liquidity_farming",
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

            # Flow toxicity filter (audit remediation): skip toxic venues when analyzer available
            outcome = market_data.all_outcomes[0] if market_data.all_outcomes else None
            if outcome and self.orderbook_analyzer is not None:
                toxicity = self.orderbook_analyzer.calculate_flow_toxicity(market.id, outcome.id)
                if toxicity is not None and toxicity.toxicity_score > self.max_toxicity_for_entry:
                    logger.debug(
                        "liquidity_farming_toxic_skip",
                        market_id=market.id,
                        toxicity_score=toxicity.toxicity_score,
                        max_allowed=self.max_toxicity_for_entry,
                    )
                    return StrategyResult(
                        strategy_name=self.name,
                        signals=[],
                        confidence=0.0,
                        market_conditions={"flow_toxic": True, "toxicity_score": toxicity.toxicity_score},
                        metadata=metadata,
                        timestamp=datetime.now(timezone.utc),
                    )

            # Check current inventory for this market
            position = context.get_position(market.id)
            current_inventory = Decimal("0")
            if position and hasattr(position, 'quantity') and position.quantity:
                current_inventory = abs(Decimal(str(position.quantity)))
            if current_inventory >= self.MAX_INVENTORY_PER_MARKET:
                logger.debug(
                    "max_inventory_per_market_reached",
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

            # Check total number of markets we're providing liquidity to
            active_markets = len(context.current_positions)
            if active_markets >= self.target_markets:
                # Only enter if this market is better than existing ones
                # For now, skip if at capacity
                logger.debug(
                    "target_markets_reached",
                    market_id=market.id,
                    active_markets=active_markets,
                )
                return StrategyResult(
                    strategy_name=self.name,
                    signals=[],
                    confidence=0.0,
                    market_conditions={"at_capacity": True},
                    metadata=metadata,
                    timestamp=datetime.now(timezone.utc),
                )

            # Calculate confidence based on spread and depth
            # Medium spread + good depth = good opportunity
            spread_score = min(1.0, spread_pct / 0.02)  # 2% spread = 100%
            depth_score = 0.7  # Default (would need volume data to calculate properly)

            base_confidence = (spread_score * 0.6 + depth_score * 0.4)
            
            # Boost confidence if market has active reward program (Phase 1 enhancement)
            reward_bonus = 0.0
            expected_reward_roi = 0.0
            if self.reward_tracker and self.reward_tracker.has_active_program(market.id):
                # Calculate expected reward ROI
                expected_reward_roi = self.reward_tracker.get_reward_roi(
                    market.id,
                    capital_deployed=self.max_inventory_per_market,
                    duration_hours=24,
                )
                # Boost confidence by up to 20% for high-reward markets
                reward_bonus = min(0.2, expected_reward_roi * 2)
                logger.info(
                    "liquidity_farming_reward_boost",
                    market_id=market.id[:12] + "...",
                    expected_roi=f"{expected_reward_roi:.2%}",
                    confidence_boost=reward_bonus,
                )

            confidence = min(1.0, base_confidence + reward_bonus)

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

            # Place on the thinner side of the book (less competition, better fill)
            bid_depth = orderbook.bid_depth or Decimal("0")
            ask_depth = orderbook.ask_depth or Decimal("0")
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
                    "spread_pct": spread_pct,
                    "mid_price": str(mid_price),
                    "strategy_type": "liquidity_farming",
                    "target_profit_pct": 0.015,  # 1.5% target
                    "reward_optimized": self.use_reward_optimization,
                    "has_reward_program": self.reward_tracker.has_active_program(market.id) if self.reward_tracker else False,
                    "expected_reward_roi": f"{expected_reward_roi:.2%}" if self.reward_tracker else None,
                    "reward_bonus": reward_bonus if self.reward_tracker else 0.0,
                    "fair_value": str(self.estimate_fair_value(float(mid_price), direction, confidence)),
                },
            )

            signals.append(signal)

            logger.info(
                "liquidity_farming_signal",
                market_id=market.id,
                outcome_id=outcome.id,
                spread_pct=spread_pct,
                confidence=confidence,
            )

        except Exception as e:
            logger.error("liquidity_farming_strategy_failed", market_id=market.id, error=str(e), exc_info=True)

        # Calculate overall confidence
        confidence = max([s.strength for s in signals]) if signals else 0.0

        return StrategyResult(
            strategy_name=self.name,
            signals=signals,
            confidence=confidence,
            market_conditions={
                "liquidity_opportunity": len(signals) > 0,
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
        """Define risk controls for liquidity farming strategy.

        Slightly less aggressive than spread capture due to longer hold times.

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
                trigger_pnl_pct=-0.03,  # -3% stop (more patient than spread capture)
                status=RiskControlStatus.ACTIVE,
                created_at=datetime.now(timezone.utc),
            ),
            RiskControl(
                control_id=str(uuid.uuid4()),
                position_id=position_id,
                market_id=signal.market_id,
                outcome_id=signal.outcome_id,
                control_type=RiskControlType.TAKE_PROFIT,
                trigger_pnl_pct=0.015,  # +1.5% target (smaller spread capture)
                status=RiskControlStatus.ACTIVE,
                created_at=datetime.now(timezone.utc),
            ),
            RiskControl(
                control_id=str(uuid.uuid4()),
                position_id=position_id,
                market_id=signal.market_id,
                outcome_id=signal.outcome_id,
                control_type=RiskControlType.TIME_BASED_EXIT,
                time_based_exit_at=datetime.now(timezone.utc) + timedelta(hours=24),  # Daily rebalance
                status=RiskControlStatus.ACTIVE,
                created_at=datetime.now(timezone.utc),
            ),
        ]
