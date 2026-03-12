"""
Open Interest Strategy.

REGISTRATION STATUS: UNREGISTERED — Not included in any register_*.py or auto_register.py.
Candidate for registration if subgraph OI data is validated (see Stream A factor IC audit).

Uses Open Interest factors from Polymarket subgraph to:
1. Detect crowded trades and avoid/fade them
2. Use OI momentum as a conviction signal
3. Adjust position sizes based on OI concentration

Key Signals:
- OI Momentum: Rising OI suggests increasing conviction
- Contrarian OI: High crowding in one direction may mean reversal
- OI Divergence: OI direction vs price direction mismatch

This strategy demonstrates subgraph integration and can be combined
with other strategies for position sizing adjustments.
"""

from __future__ import annotations

from datetime import datetime, timezone
from decimal import Decimal
from typing import Optional
import uuid

from polytrader.core.models import Signal
from polytrader.core.models_polymarket import Market
from polytrader.core.types import OrderSide, SignalDirection
from polytrader.signals.polymarket.strategies.base_strategy import BaseStrategy
from polytrader.signals.polymarket.strategies.market_data import MarketData
from polytrader.signals.polymarket.strategies.strategy_context import StrategyContext
from polytrader.signals.polymarket.strategies.strategy_result import StrategyResult
from polytrader.core.logging import get_logger

logger = get_logger(__name__)


class OpenInterestStrategy(BaseStrategy):
    """Strategy that uses Open Interest factors from subgraph.
    
    This strategy generates signals based on:
    1. OI Momentum: Buy when OI is increasing (conviction rising)
    2. Contrarian: Fade crowded trades when OI is extreme
    3. Position sizing: Reduce size in highly crowded markets
    
    Requires subgraph integration to be enabled (USE_OPEN_INTEREST_FACTORS=true).
    """
    
    def __init__(
        self,
        min_oi_usd: float = 50000,  # Minimum OI to consider
        momentum_threshold: float = 0.10,  # 10% OI change for momentum signal
        crowding_threshold: float = 0.70,  # Crowding score to trigger contrarian
        min_confidence: float = 0.55,  # Minimum confidence for signals
        enable_contrarian: bool = True,  # Enable contrarian signals
        enable_momentum: bool = True,  # Enable momentum signals
        position_size_adjustment: bool = True,  # Adjust size based on crowding
    ):
        """Initialize OI strategy.
        
        Args:
            min_oi_usd: Minimum open interest to consider market.
            momentum_threshold: OI change rate threshold for momentum signal.
            crowding_threshold: Crowding score threshold for contrarian signal.
            min_confidence: Minimum confidence to generate signal.
            enable_contrarian: Enable contrarian signals on crowded markets.
            enable_momentum: Enable momentum signals on rising OI.
            position_size_adjustment: Adjust position size based on crowding.
        """
        self.min_oi_usd = min_oi_usd
        self.momentum_threshold = momentum_threshold
        self.crowding_threshold = crowding_threshold
        self.min_confidence = min_confidence
        self.enable_contrarian = enable_contrarian
        self.enable_momentum = enable_momentum
        self.position_size_adjustment = position_size_adjustment
    
    @property
    def name(self) -> str:
        return "open_interest_strategy"
    
    @property
    def version(self) -> str:
        return "1.0.0"
    
    def analyze(
        self,
        market: Market,
        market_data: MarketData,
        context: StrategyContext,
    ) -> StrategyResult:
        """Analyze market using Open Interest factors.
        
        Args:
            market: Market to analyze.
            market_data: Market data (OHLCV, orderbook).
            context: Strategy context with OI factors.
            
        Returns:
            StrategyResult with signals and metadata.
        """
        signals = []
        metadata = {
            "oi_available": False,
            "oi_usd": None,
            "crowding_score": None,
            "oi_change_24h": None,
            "signal_type": None,
        }
        
        # Check if OI data is available
        if not context.open_interest:
            logger.debug(
                "oi_strategy_no_data",
                market_id=market.id,
                reason="open_interest not in context",
            )
            return StrategyResult.no_signal(
                reason="no_oi_data",
                metadata={"reason": "no_oi_data"},
                strategy_name=self.name,
            )
        
        oi = context.open_interest
        metadata["oi_available"] = True
        metadata["oi_usd"] = float(oi.current_oi_usd)
        metadata["crowding_score"] = oi.crowding_score
        metadata["oi_change_24h"] = oi.oi_change_rate_24h
        metadata["trend_direction"] = oi.trend_direction
        
        # Check minimum OI threshold
        if float(oi.current_oi_usd) < self.min_oi_usd:
            logger.debug(
                "oi_strategy_low_oi",
                market_id=market.id,
                oi_usd=float(oi.current_oi_usd),
                threshold=self.min_oi_usd,
            )
            return StrategyResult.no_signal(
                reason="oi_below_threshold",
                metadata={**metadata, "reason": "oi_below_threshold"},
                strategy_name=self.name,
            )
        
        # Get current price and outcome
        if not market.outcomes:
            return StrategyResult.no_signal(
                reason="no_outcomes",
                metadata={**metadata, "reason": "no_outcomes"},
                strategy_name=self.name,
            )
        
        outcome = market.outcomes[0]
        current_price = float(outcome.price or 0.5)
        
        # Strategy 1: OI Momentum Signal
        if self.enable_momentum and abs(oi.oi_change_rate_24h) > self.momentum_threshold:
            momentum_signal = self._generate_momentum_signal(
                market, outcome, oi, current_price
            )
            if momentum_signal:
                signals.append(momentum_signal)
                metadata["signal_type"] = "momentum"
        
        # Strategy 2: Contrarian Signal on Crowded Markets
        if self.enable_contrarian and oi.is_crowded:
            contrarian_signal = self._generate_contrarian_signal(
                market, outcome, oi, current_price
            )
            if contrarian_signal:
                signals.append(contrarian_signal)
                metadata["signal_type"] = "contrarian"
        
        # Calculate overall confidence
        confidence = 0.0
        if signals:
            confidence = max(s.confidence for s in signals)
        
        # Apply position size adjustment for crowding
        position_multiplier = 1.0
        if self.position_size_adjustment and oi.crowding_score > 0.5:
            position_multiplier = max(0.5, 1.0 - oi.crowding_score * 0.5)
            metadata["position_multiplier"] = position_multiplier
        
        logger.debug(
            "oi_strategy_result",
            market_id=market.id,
            signals_count=len(signals),
            confidence=confidence,
            crowding_score=oi.crowding_score,
            oi_change_24h=oi.oi_change_rate_24h,
        )
        
        return StrategyResult(
            strategy_name=self.name,
            signals=signals,
            confidence=confidence,
            market_conditions={
                "oi_available": metadata.get("oi_available", False),
                "crowding_score": metadata.get("crowding_score"),
                "trend_direction": metadata.get("trend_direction"),
            },
            metadata=metadata,
            timestamp=datetime.now(timezone.utc),
        )
    
    def _generate_momentum_signal(
        self,
        market: Market,
        outcome,
        oi,
        current_price: float,
    ) -> Optional[Signal]:
        """Generate signal based on OI momentum.
        
        Rising OI suggests increasing conviction. We follow the direction
        indicated by price.
        """
        # Rising OI + price above 0.5 = bullish conviction
        # Rising OI + price below 0.5 = bearish conviction
        oi_rising = oi.oi_change_rate_24h > self.momentum_threshold
        
        if oi_rising:
            # Follow the conviction direction
            if current_price > 0.6:
                # Market expects YES, OI rising = stronger YES conviction
                side = OrderSide.BUY
                target_price = min(current_price + 0.05, 0.95)
                confidence = min(0.5 + oi.oi_change_rate_24h, 0.8)
            elif current_price < 0.4:
                # Market expects NO, OI rising = stronger NO conviction
                # For binary market, buying the other outcome or selling
                side = OrderSide.SELL
                target_price = max(current_price - 0.05, 0.05)
                confidence = min(0.5 + oi.oi_change_rate_24h, 0.8)
            else:
                # Price near 50/50, OI momentum less meaningful
                return None
            
            if confidence < self.min_confidence:
                return None

            _direction = SignalDirection.LONG if side == OrderSide.BUY else SignalDirection.SHORT
            return Signal(
                market_id=market.id,
                outcome_id=outcome.id,
                direction=_direction,
                strength=confidence,
                source=f"{self.name}_momentum",
                timestamp=datetime.now(timezone.utc),
                metadata={
                    "signal_type": "oi_momentum",
                    "oi_change_24h": oi.oi_change_rate_24h,
                    "current_oi_usd": float(oi.current_oi_usd),
                    "target_price": str(target_price),
                    "fair_value": str(self.estimate_fair_value(current_price, _direction, confidence)),
                },
            )
        
        return None
    
    def _generate_contrarian_signal(
        self,
        market: Market,
        outcome,
        oi,
        current_price: float,
    ) -> Optional[Signal]:
        """Generate contrarian signal on crowded markets.
        
        When market is crowded (high OI concentration, extreme price),
        fade the crowd.
        """
        if not oi.is_crowded:
            return None
        
        # Determine if we should fade
        # High crowding + extreme price = potential for reversal
        if current_price > 0.85:
            # Crowded long, fade by selling
            side = OrderSide.SELL
            target_price = current_price - 0.10  # Expect pullback
            confidence = min(0.5 + (oi.crowding_score - 0.7) * 2, 0.75)
        elif current_price < 0.15:
            # Crowded short, fade by buying
            side = OrderSide.BUY
            target_price = current_price + 0.10
            confidence = min(0.5 + (oi.crowding_score - 0.7) * 2, 0.75)
        else:
            # Price not extreme enough for contrarian
            return None
        
        if confidence < self.min_confidence:
            return None

        _direction = SignalDirection.LONG if side == OrderSide.BUY else SignalDirection.SHORT
        return Signal(
            market_id=market.id,
            outcome_id=outcome.id,
            direction=_direction,
            strength=confidence,
            source=f"{self.name}_contrarian",
            timestamp=datetime.now(timezone.utc),
            metadata={
                "signal_type": "oi_contrarian",
                "crowding_score": oi.crowding_score,
                "current_price": current_price,
                "target_price": str(target_price),
                "fade_direction": "short" if side == OrderSide.SELL else "long",
                "fair_value": str(self.estimate_fair_value(current_price, _direction, confidence)),
            },
        )


def register_open_interest_strategy(registry) -> None:
    """Register OI strategy with the strategy registry.
    
    Args:
        registry: StrategyRegistry instance.
    """
    registry.register(
        strategy_class=OpenInterestStrategy,
        default_config={
            "min_oi_usd": 50000,
            "momentum_threshold": 0.10,
            "crowding_threshold": 0.70,
            "min_confidence": 0.55,
            "enable_contrarian": True,
            "enable_momentum": True,
            "position_size_adjustment": True,
        },
        description="Open Interest strategy using subgraph data for momentum and contrarian signals",
        tags=["subgraph", "open-interest", "momentum", "contrarian"],
        min_liquidity=10000,
        min_volume_24h=5000,
    )
    logger.info("open_interest_strategy_registered")
