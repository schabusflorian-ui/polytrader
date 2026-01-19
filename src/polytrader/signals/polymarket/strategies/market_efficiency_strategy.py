"""
Market Efficiency Strategy for Agent 07.

Focuses on trading in inefficient markets while avoiding bot-dominated markets.
"""

from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from typing import Optional

from polytrader.core.logging import get_logger
from polytrader.core.models import Signal
from polytrader.core.models_polymarket import Market
from polytrader.core.types import OrderSide
from polytrader.signals.polymarket.strategies.base_strategy import (
    BaseStrategy,
    StrategyMetadata,
    StrategyResult,
    TradeOutcome,
)
from polytrader.signals.polymarket.strategies.market_data import MarketData
from polytrader.signals.polymarket.strategies.strategy_context import StrategyContext
from polytrader.signals.polymarket.market_efficiency_scorer import (
    MarketEfficiencyScorer,
    MarketRegime,
)
from polytrader.signals.polymarket.anti_arbitrage_filter import AntiArbitrageFilter

logger = get_logger(__name__)


class MarketEfficiencyStrategy(BaseStrategy):
    """Strategy that targets inefficient markets and avoids bot-dominated ones."""
    
    def __init__(
        self,
        name: str = "market_efficiency_strategy",
        version: str = "1.0.0",
        efficiency_threshold: float = 0.6,
        min_priority: float = 0.4,
    ):
        """Initialize Market Efficiency Strategy.
        
        Args:
            name: Strategy name
            version: Strategy version
            efficiency_threshold: Maximum efficiency score to target
            min_priority: Minimum priority score to trade
        """
        super().__init__(name=name, version=version)
        self.efficiency_threshold = efficiency_threshold
        self.min_priority = min_priority
        self.efficiency_scorer = MarketEfficiencyScorer()
        self.arbitrage_filter = AntiArbitrageFilter()
    
    def get_metadata(self) -> StrategyMetadata:
        """Get strategy metadata."""
        return StrategyMetadata(
            name=self.name,
            version=self.version,
            description="Targets inefficient markets while avoiding bot-dominated markets",
            categories_preferred=None,  # All categories
            categories_excluded=None,
            min_volume_24h=Decimal("1000"),  # Need some volume
            max_volume_24h=Decimal("100000"),  # But not too much (attracts bots)
            min_liquidity=Decimal("5000"),
            max_liquidity=Decimal("50000"),  # Sweet spot
            min_time_to_close_hours=6,  # Avoid very short-term
            max_time_to_close_hours=168,  # Max 1 week
            parameters={
                "efficiency_threshold": self.efficiency_threshold,
                "min_priority": self.min_priority,
            },
        )
    
    def analyze(
        self,
        market: Market,
        market_data: MarketData,
        context: StrategyContext,
    ) -> StrategyResult:
        """Analyze market for efficiency-based trading opportunity.
        
        Args:
            market: Market to analyze
            market_data: Market data including OHLCV, orderbook
            context: Strategy context with account info
        
        Returns:
            StrategyResult with signals or None
        """
        try:
            # Quick filter: Skip arbitrage-dominated markets
            is_dominated, skip_reason = self.arbitrage_filter.should_skip_market(market)
            if is_dominated:
                logger.debug(
                    "market_skipped_arbitrage",
                    market_id=market.id,
                    reason=skip_reason,
                )
                return StrategyResult(
                    strategy_name=self.name,
                    market_id=market.id,
                    timestamp=datetime.utcnow(),
                    signals=[],
                    analysis={"skipped": True, "reason": skip_reason},
                    trade_outcome=TradeOutcome.NO_OPPORTUNITY,
                )
            
            # Calculate efficiency score
            efficiency_score = self.efficiency_scorer.calculate_efficiency_score(
                market=market,
                orderbook=market_data.orderbook,
            )
            
            logger.info(
                "efficiency_analysis",
                market_id=market.id,
                efficiency=efficiency_score.efficiency_score,
                bot_activity=efficiency_score.bot_activity_score,
                regime=efficiency_score.regime,
                priority=efficiency_score.priority,
            )
            
            # Filter: Skip if too efficient or low priority
            if efficiency_score.efficiency_score > self.efficiency_threshold:
                return StrategyResult(
                    strategy_name=self.name,
                    market_id=market.id,
                    timestamp=datetime.utcnow(),
                    signals=[],
                    analysis={
                        "efficiency_score": efficiency_score.efficiency_score,
                        "reason": "Market too efficient",
                        "regime": efficiency_score.regime,
                    },
                    trade_outcome=TradeOutcome.ADVERSE_CONDITIONS,
                )
            
            if efficiency_score.priority < self.min_priority:
                return StrategyResult(
                    strategy_name=self.name,
                    market_id=market.id,
                    timestamp=datetime.utcnow(),
                    signals=[],
                    analysis={
                        "priority": efficiency_score.priority,
                        "reason": "Priority too low",
                        "regime": efficiency_score.regime,
                    },
                    trade_outcome=TradeOutcome.ADVERSE_CONDITIONS,
                )
            
            # Check if we have outcomes
            if not market_data.all_outcomes:
                logger.warning(
                    "no_outcomes",
                    market_id=market.id,
                )
                return StrategyResult(
                    strategy_name=self.name,
                    market_id=market.id,
                    timestamp=datetime.utcnow(),
                    signals=[],
                    analysis={"error": "No outcomes available"},
                    trade_outcome=TradeOutcome.INSUFFICIENT_DATA,
                )
            
            # Generate signal for inefficient market
            # Use simple mean-reversion logic for demonstration
            if not market_data.ohlcv_bars or len(market_data.ohlcv_bars) < 10:
                return StrategyResult(
                    strategy_name=self.name,
                    market_id=market.id,
                    timestamp=datetime.utcnow(),
                    signals=[],
                    analysis={"error": "Insufficient OHLCV data"},
                    trade_outcome=TradeOutcome.INSUFFICIENT_DATA,
                )
            
            # Get current price from latest bar
            latest_bar = market_data.ohlcv_bars[-1]
            current_price = latest_bar.close
            
            # Calculate simple moving average
            prices = [bar.close for bar in market_data.ohlcv_bars[-20:]]
            sma = sum(prices) / len(prices)
            
            # Mean reversion signal
            deviation = float((current_price - sma) / sma)
            
            # Signal if price deviates significantly
            if abs(deviation) > 0.05:  # 5% deviation
                # Buy if below average (expect reversion up)
                # Sell if above average (expect reversion down)
                side = OrderSide.BUY if deviation < 0 else OrderSide.SELL
                
                # Confidence based on efficiency priority
                confidence = min(0.9, efficiency_score.priority * 1.5)
                
                signal = Signal(
                    market_id=market.id,
                    outcome_id=market_data.all_outcomes[0].id,
                    side=side,
                    confidence=confidence,
                    price=current_price,
                    reasoning=f"Inefficient market (score={efficiency_score.efficiency_score:.2f}, priority={efficiency_score.priority:.2f}). Price deviation: {deviation:.2%}",
                    metadata={
                        "efficiency_score": efficiency_score.efficiency_score,
                        "bot_activity": efficiency_score.bot_activity_score,
                        "regime": efficiency_score.regime,
                        "priority": efficiency_score.priority,
                        "deviation": deviation,
                        "sma": float(sma),
                    },
                    timestamp=datetime.utcnow(),
                )
                
                logger.info(
                    "efficiency_signal_generated",
                    market_id=market.id,
                    side=side,
                    confidence=confidence,
                    priority=efficiency_score.priority,
                    deviation=deviation,
                )
                
                return StrategyResult(
                    strategy_name=self.name,
                    market_id=market.id,
                    timestamp=datetime.utcnow(),
                    signals=[signal],
                    analysis={
                        "efficiency_score": efficiency_score.efficiency_score,
                        "regime": efficiency_score.regime,
                        "priority": efficiency_score.priority,
                        "deviation": deviation,
                        "current_price": float(current_price),
                        "sma": float(sma),
                    },
                    trade_outcome=TradeOutcome.SIGNAL_GENERATED,
                )
            
            # No signal - price close to average
            return StrategyResult(
                strategy_name=self.name,
                market_id=market.id,
                timestamp=datetime.utcnow(),
                signals=[],
                analysis={
                    "efficiency_score": efficiency_score.efficiency_score,
                    "regime": efficiency_score.regime,
                    "priority": efficiency_score.priority,
                    "deviation": deviation,
                    "reason": "Price close to average, no mean reversion signal",
                },
                trade_outcome=TradeOutcome.NO_OPPORTUNITY,
            )
            
        except Exception as e:
            logger.error(
                "strategy_error",
                strategy=self.name,
                market_id=market.id,
                error=str(e),
                exc_info=True,
            )
            return StrategyResult(
                strategy_name=self.name,
                market_id=market.id,
                timestamp=datetime.utcnow(),
                signals=[],
                analysis={"error": str(e)},
                trade_outcome=TradeOutcome.ERROR,
            )
