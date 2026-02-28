"""
Legacy signal generator adapter.

Wraps existing PolymarketSignalGenerator as BaseStrategy for backward compatibility.
"""

from __future__ import annotations

from datetime import datetime, timezone
from decimal import Decimal
from typing import Optional

import pandas as pd

from polytrader.core.logging import get_logger
from polytrader.core.models import Signal as CoreSignal
from polytrader.core.models_polymarket import Market
from polytrader.data.storage import Database, OHLCVBarRepository, OutcomeRepository, get_database
from polytrader.signals.polymarket.signal_generator import PolymarketSignalGenerator
from polytrader.signals.polymarket.strategies.base_strategy import BaseStrategy
from polytrader.signals.polymarket.strategies.market_data import MarketData
from polytrader.signals.polymarket.strategies.strategy_context import StrategyContext
from polytrader.signals.polymarket.strategies.strategy_result import StrategyResult

logger = get_logger(__name__)


class LegacySignalGeneratorAdapter(BaseStrategy):
    """Adapter to wrap existing PolymarketSignalGenerator as BaseStrategy.
    
    This allows existing strategies in PolymarketSignalGenerator to work
    with the new strategy framework without rewriting them.
    
    Example:
        ```python
        # Create legacy generator
        legacy_generator = PolymarketSignalGenerator()
        
        # Wrap as BaseStrategy
        adapter = LegacySignalGeneratorAdapter(legacy_generator)
        
        # Use in new framework
        result = adapter.analyze(market, market_data, context)
        ```
    """

    def __init__(
        self,
        generator: PolymarketSignalGenerator,
        strategy_name: str = "legacy_signal_generator",
    ):
        """Initialize adapter.
        
        Args:
            generator: Existing PolymarketSignalGenerator instance.
            strategy_name: Name for this strategy.
        """
        self.generator = generator
        self._strategy_name = strategy_name

    @property
    def name(self) -> str:
        """Strategy name."""
        return self._strategy_name

    @property
    def version(self) -> str:
        """Strategy version."""
        return "1.0.0"

    def analyze(
        self,
        market: Market,
        market_data: MarketData,
        context: StrategyContext,
    ) -> StrategyResult:
        """Analyze market using legacy signal generator.
        
        Args:
            market: Market to analyze.
            market_data: Market data.
            context: Strategy context.
        
        Returns:
            Strategy result with signals from legacy generator.
        """
        signals = []
        max_confidence = 0.0

        # Get outcomes for market
        with self.generator.database.session() as session:
            outcome_repo = OutcomeRepository(session)
            outcomes = outcome_repo.get_by_market(market.id)

            for outcome in outcomes:
                # Try trend signal
                trend_signal = self.generator.generate_trend_signal(
                    market.id,
                    outcome.id,
                    lookback_periods=20,
                    min_strength=0.6,
                )

                if trend_signal and trend_signal.is_actionable():
                    # Convert to new Signal format
                    core_signal = CoreSignal(
                        market_id=market.id,
                        outcome_id=outcome.id,
                        direction=trend_signal.direction,
                        strength=trend_signal.strength,
                        source="legacy_trend",
                        metadata=trend_signal.metadata,
                    )
                    signals.append(core_signal)
                    max_confidence = max(max_confidence, trend_signal.strength)

                # Try momentum signal
                momentum_signal = self.generator.generate_momentum_signal(
                    market.id,
                    outcome.id,
                    lookback_periods=10,
                    min_momentum=0.02,
                )

                if momentum_signal and momentum_signal.is_actionable():
                    core_signal = CoreSignal(
                        market_id=market.id,
                        outcome_id=outcome.id,
                        direction=momentum_signal.direction,
                        strength=momentum_signal.strength,
                        source="legacy_momentum",
                        metadata=momentum_signal.metadata,
                    )
                    signals.append(core_signal)
                    max_confidence = max(max_confidence, momentum_signal.strength)

            # Try arbitrage signal
            arb_signal = self.generator.generate_arbitrage_signal(
                market,
                min_spread=Decimal("0.05"),
            )

            if arb_signal and arb_signal.is_actionable() and arb_signal.outcome_id:
                core_signal = CoreSignal(
                    market_id=market.id,
                    outcome_id=arb_signal.outcome_id,
                    direction=arb_signal.direction,
                    strength=arb_signal.strength,
                    source="legacy_arbitrage",
                    metadata=arb_signal.metadata,
                )
                signals.append(core_signal)
                max_confidence = max(max_confidence, arb_signal.strength)

            # Try time decay signal
            for outcome in outcomes:
                time_decay_signal = self.generator.generate_time_decay_signal(
                    market,
                    outcome.id,
                    time_decay_threshold_hours=24.0,
                )

                if time_decay_signal and time_decay_signal.is_actionable():
                    core_signal = CoreSignal(
                        market_id=market.id,
                        outcome_id=outcome.id,
                        direction=time_decay_signal.direction,
                        strength=time_decay_signal.strength,
                        source="legacy_time_decay",
                        metadata=time_decay_signal.metadata,
                    )
                    signals.append(core_signal)
                    max_confidence = max(max_confidence, time_decay_signal.strength)

        # Determine market conditions from market data
        market_conditions = {}
        if market_data.ohlcv is not None and len(market_data.ohlcv) > 0:
            market_conditions["has_ohlcv"] = True
            market_conditions["ohlcv_rows"] = len(market_data.ohlcv)
        else:
            market_conditions["has_ohlcv"] = False

        if market_data.orderbook:
            market_conditions["has_orderbook"] = True
        else:
            market_conditions["has_orderbook"] = False

        # Use max confidence from signals, or 0.0 if no signals
        confidence = max_confidence if signals else 0.0

        return StrategyResult(
            strategy_name=self.name,
            signals=signals,
            confidence=confidence,
            market_conditions=market_conditions,
            metadata={
                "legacy_generator": True,
                "signal_count": len(signals),
            },
            timestamp=datetime.now(timezone.utc),
        )
