"""
Signal generation for Polymarket prediction markets.

Generates trading signals based on:
- Price trends and momentum
- Probability shifts
- Arbitrage opportunities
- Time decay analysis
"""

from __future__ import annotations

from datetime import datetime, timedelta
from decimal import Decimal
from typing import Optional

import pandas as pd

from polytrader.core.logging import get_logger, log_signal_rejection
from polytrader.core.models import Signal
from polytrader.core.models_polymarket import Market, Outcome
from polytrader.core.types import SignalDirection
from polytrader.data.storage import Database, OHLCVBarRepository, OutcomeRepository, get_database

logger = get_logger(__name__)


class PolymarketSignalGenerator:
    """Signal generator for Polymarket prediction markets."""

    def __init__(self, database: Optional[Database] = None) -> None:
        """Initialize signal generator.

        Args:
            database: Database instance (uses global if None).
        """
        self.database = database or get_database()

        # Latency tracking
        from polytrader.core.latency_tracker import get_latency_tracker, get_e2e_latency_tracker
        self.latency_tracker = get_latency_tracker()
        self.e2e_tracker = get_e2e_latency_tracker()

    def generate_trend_signal(
        self,
        market_id: str,
        outcome_id: str,
        lookback_periods: int = 20,
        min_strength: float = 0.6,
        trace_id: Optional[str] = None,
    ) -> Optional[Signal]:
        """Generate signal based on price trend/momentum.

        Uses moving average crossover or price momentum to detect trends.

        Args:
            market_id: Market ID.
            outcome_id: Outcome ID.
            lookback_periods: Number of periods to look back.
            min_strength: Minimum signal strength to return signal.
            trace_id: Optional E2E latency trace ID (created if not provided).

        Returns:
            Signal if trend detected, None otherwise.
        """
        # Start E2E trace if not provided (batch mode)
        started_trace = False
        if trace_id is None:
            trace_id = self.e2e_tracker.start_trace(
                "batch_signal",
                metadata={"market_id": market_id, "strategy": "trend"}
            )
            started_trace = True

        self.e2e_tracker.checkpoint(trace_id, "signal_generation_started")

        logger.debug("generating_trend_signal", market_id=market_id, outcome_id=outcome_id, trace_id=trace_id)

        with self.latency_tracker.measure("signal_generation", metadata={"strategy": "trend"}):
            # Get recent price data
            with self.latency_tracker.measure_component("price_data_load"):
                prices = self._get_recent_prices(market_id, outcome_id, lookback_periods * 2)

            self.e2e_tracker.checkpoint(trace_id, "price_data_loaded")

            if len(prices) < lookback_periods:
                log_signal_rejection(
                    logger,
                    reason="insufficient_price_data",
                    market_id=market_id,
                    outcome_id=outcome_id,
                    strategy_name="trend",
                    threshold_name="min_periods",
                    threshold_value=float(lookback_periods),
                    actual_value=float(len(prices)),
                )
                # Finalize trace before returning
                if started_trace:
                    self.e2e_tracker.finalize_trace(trace_id)
                return None

            # Calculate moving averages
            with self.latency_tracker.measure_component("indicator_calculation"):
                df = pd.DataFrame({"price": prices})
                df["ma_short"] = df["price"].rolling(window=5).mean()
                df["ma_long"] = df["price"].rolling(window=lookback_periods).mean()

            self.e2e_tracker.checkpoint(trace_id, "indicators_calculated")

            # Get latest values
            if df["ma_short"].iloc[-1] is None or df["ma_long"].iloc[-1] is None:
                log_signal_rejection(
                    logger,
                    reason="ma_unavailable",
                    market_id=market_id,
                    outcome_id=outcome_id,
                    strategy_name="trend",
                )
                # Finalize trace before returning
                if started_trace:
                    self.e2e_tracker.finalize_trace(trace_id)
                return None

            ma_short = float(df["ma_short"].iloc[-1])
            ma_long = float(df["ma_long"].iloc[-1])
            current_price = float(prices[-1])

            # Determine signal direction
            if ma_short > ma_long:
                # Uptrend
                direction = SignalDirection.LONG
                strength = min(1.0, abs(ma_short - ma_long) / ma_long)
            elif ma_short < ma_long:
                # Downtrend
                direction = SignalDirection.SHORT
                strength = min(1.0, abs(ma_short - ma_long) / ma_long)
            else:
                # No clear trend
                log_signal_rejection(
                    logger,
                    reason="no_clear_trend",
                    market_id=market_id,
                    outcome_id=outcome_id,
                    strategy_name="trend",
                )
                # Finalize trace before returning
                if started_trace:
                    self.e2e_tracker.finalize_trace(trace_id)
                return None

            if strength < min_strength:
                log_signal_rejection(
                    logger,
                    reason="below_min_strength",
                    market_id=market_id,
                    outcome_id=outcome_id,
                    strategy_name="trend",
                    threshold_name="min_strength",
                    threshold_value=min_strength,
                    actual_value=strength,
                )
                # Finalize trace before returning
                if started_trace:
                    self.e2e_tracker.finalize_trace(trace_id)
                return None

            # Create signal
            with self.latency_tracker.measure_component("signal_creation"):
                signal = Signal(
                    market_id=market_id,
                    outcome_id=outcome_id,
                    direction=direction,
                    strength=strength,
                    source="trend_analysis",
                    metadata={
                        "ma_short": str(ma_short),
                        "ma_long": str(ma_long),
                        "current_price": str(current_price),
                        "lookback_periods": str(lookback_periods),
                        "trace_id": trace_id,  # Pass trace_id forward
                    },
                )

            self.e2e_tracker.checkpoint(trace_id, "signal_created")

            # Track signal prediction for expert metrics calibration
            with self.latency_tracker.measure_component("prediction_tracking"):
                self._track_signal_prediction(signal, current_price)

            self.e2e_tracker.checkpoint(trace_id, "signal_finalized")

            # Finalize trace if we started it
            if started_trace:
                self.e2e_tracker.finalize_trace(trace_id)

            return signal

    def generate_momentum_signal(
        self,
        market_id: str,
        outcome_id: str,
        lookback_periods: int = 10,
        min_momentum: float = 0.02,  # 2% price change
        trace_id: Optional[str] = None,
    ) -> Optional[Signal]:
        """Generate signal based on price momentum (rate of change).

        Args:
            market_id: Market ID.
            outcome_id: Outcome ID.
            lookback_periods: Number of periods to look back.
            min_momentum: Minimum momentum threshold.
            trace_id: Optional E2E latency trace ID.

        Returns:
            Signal if momentum detected, None otherwise.
        """
        # Start E2E trace if not provided
        started_trace = False
        if trace_id is None:
            trace_id = self.e2e_tracker.start_trace(
                "batch_signal",
                metadata={"market_id": market_id, "strategy": "momentum"}
            )
            started_trace = True

        self.e2e_tracker.checkpoint(trace_id, "signal_generation_started")

        logger.debug("generating_momentum_signal", market_id=market_id, outcome_id=outcome_id, trace_id=trace_id)

        with self.latency_tracker.measure("signal_generation", metadata={"strategy": "momentum"}):
            with self.latency_tracker.measure_component("price_data_load"):
                prices = self._get_recent_prices(market_id, outcome_id, lookback_periods + 5)

            self.e2e_tracker.checkpoint(trace_id, "price_data_loaded")

            if len(prices) < lookback_periods + 1:
                log_signal_rejection(
                    logger,
                    reason="insufficient_data",
                    market_id=market_id,
                    outcome_id=outcome_id,
                    strategy_name="momentum",
                    threshold_name="min_periods",
                    threshold_value=float(lookback_periods + 1),
                    actual_value=float(len(prices)),
                )
                if started_trace:
                    self.e2e_tracker.finalize_trace(trace_id)
                return None

            # Calculate price change
            with self.latency_tracker.measure_component("indicator_calculation"):
                current_price = float(prices[-1])
                past_price = float(prices[-lookback_periods - 1])
                if past_price == 0:
                    log_signal_rejection(
                        logger,
                        reason="zero_past_price",
                        market_id=market_id,
                        outcome_id=outcome_id,
                        strategy_name="momentum",
                    )
                    if started_trace:
                        self.e2e_tracker.finalize_trace(trace_id)
                    return None
                momentum = (current_price - past_price) / past_price

            self.e2e_tracker.checkpoint(trace_id, "indicators_calculated")

            if abs(momentum) < min_momentum:
                log_signal_rejection(
                    logger,
                    reason="below_min_momentum",
                    market_id=market_id,
                    outcome_id=outcome_id,
                    strategy_name="momentum",
                    threshold_name="min_momentum",
                    threshold_value=min_momentum,
                    actual_value=abs(momentum),
                )
                if started_trace:
                    self.e2e_tracker.finalize_trace(trace_id)
                return None

            # Determine direction
            if momentum > 0:
                direction = SignalDirection.LONG
            else:
                direction = SignalDirection.SHORT

            # Strength based on momentum magnitude
            strength = min(1.0, abs(momentum) / 0.1)  # Normalize to 0-1

            with self.latency_tracker.measure_component("signal_creation"):
                signal = Signal(
                    market_id=market_id,
                    outcome_id=outcome_id,
                    direction=direction,
                    strength=strength,
                    source="momentum_analysis",
                    metadata={
                        "momentum": str(momentum),
                        "price_change": str(current_price - past_price),
                        "lookback_periods": str(lookback_periods),
                        "trace_id": trace_id,
                    },
                )

            self.e2e_tracker.checkpoint(trace_id, "signal_created")
            self.e2e_tracker.checkpoint(trace_id, "signal_finalized")

            if started_trace:
                self.e2e_tracker.finalize_trace(trace_id)

            return signal

    def generate_arbitrage_signal(
        self,
        market: Market,
        min_spread: Decimal = Decimal("0.05"),
    ) -> Optional[Signal]:
        """Generate signal for arbitrage opportunity.

        Detects when outcome prices don't sum to 1.0 (arbitrage opportunity).

        Args:
            market: Market to analyze.
            min_spread: Minimum spread to consider.

        Returns:
            Signal for arbitrage opportunity, None otherwise.
        """
        logger.debug("generating_arbitrage_signal", market_id=market.id)

        with self.database.session() as session:
            outcome_repo = OutcomeRepository(session)
            outcomes = outcome_repo.get_by_market(market.id)

            if len(outcomes) < 2:
                log_signal_rejection(
                    logger,
                    reason="insufficient_outcomes",
                    market_id=market.id,
                    outcome_id="",
                    strategy_name="arbitrage",
                    threshold_name="min_outcomes",
                    threshold_value=2.0,
                    actual_value=float(len(outcomes)),
                )
                return None

            prices = [float(outcome.price) for outcome in outcomes if outcome.price]
            if not prices:
                log_signal_rejection(
                    logger,
                    reason="no_prices",
                    market_id=market.id,
                    outcome_id="",
                    strategy_name="arbitrage",
                )
                return None

            total_probability = sum(prices)

            # In efficient markets, probabilities should sum to ~1.0
            # If sum < 1.0, there's an arbitrage opportunity (buy all outcomes)
            # If sum > 1.0, there's an arbitrage opportunity (sell all outcomes)
            spread = abs(Decimal("1.0") - Decimal(str(total_probability)))

            if spread < min_spread:
                log_signal_rejection(
                    logger,
                    reason="spread_too_small",
                    market_id=market.id,
                    outcome_id="",
                    strategy_name="arbitrage",
                    threshold_name="min_spread",
                    threshold_value=float(min_spread),
                    actual_value=float(spread),
                )
                return None

            # Find outcome with best price (lowest for buying opportunity)
            if total_probability < 1.0:
                # Buy opportunity - find cheapest outcome
                best_outcome = min(outcomes, key=lambda o: float(o.price) if o.price else 1.0)
                direction = SignalDirection.LONG
            else:
                # Sell opportunity - find most expensive outcome
                best_outcome = max(outcomes, key=lambda o: float(o.price) if o.price else 0.0)
                direction = SignalDirection.SHORT

            strength = min(1.0, float(spread) * 10)  # Normalize spread to strength

            return Signal(
                market_id=market.id,
                outcome_id=best_outcome.id,
                direction=direction,
                strength=strength,
                source="arbitrage_detection",
                metadata={
                    "total_probability": str(total_probability),
                    "spread": str(spread),
                    "outcome_name": best_outcome.name,
                },
            )

    def generate_time_decay_signal(
        self,
        market: Market,
        outcome_id: str,
        time_decay_threshold_hours: float = 24.0,
    ) -> Optional[Signal]:
        """Generate signal based on time decay (market approaching resolution).

        Markets approaching resolution may have price movements as information becomes available.

        Args:
            market: Market to analyze.
            outcome_id: Outcome ID.
            time_decay_threshold_hours: Hours before resolution to consider.

        Returns:
            Signal if time decay opportunity detected, None otherwise.
        """
        logger.debug("generating_time_decay_signal", market_id=market.id, outcome_id=outcome_id)

        time_to_close = market.time_until_close()
        if time_to_close is None:
            log_signal_rejection(
                logger,
                reason="no_end_date",
                market_id=market.id,
                outcome_id=outcome_id,
                strategy_name="time_decay",
            )
            return None

        hours_to_close = time_to_close / 3600

        # Only generate signal if market is closing soon
        if hours_to_close > time_decay_threshold_hours:
            log_signal_rejection(
                logger,
                reason="time_threshold_not_met",
                market_id=market.id,
                outcome_id=outcome_id,
                strategy_name="time_decay",
                threshold_name="max_hours",
                threshold_value=time_decay_threshold_hours,
                actual_value=hours_to_close,
            )
            return None

        # Get current outcome price
        with self.database.session() as session:
            outcome_repo = OutcomeRepository(session)
            outcome = outcome_repo.get(outcome_id)

            if not outcome or not outcome.price:
                log_signal_rejection(
                    logger,
                    reason="no_outcome_price",
                    market_id=market.id,
                    outcome_id=outcome_id,
                    strategy_name="time_decay",
                )
                return None

            current_price = float(outcome.price)

            # Time decay strategy: if price is far from 0.5, expect reversion
            # As market closes, prices tend to move toward 0 or 1
            # This is a simplified strategy - can be enhanced with historical data

            if current_price < 0.3:
                # Low probability outcome - might be undervalued if market is closing soon
                direction = SignalDirection.LONG
                strength = min(1.0, (0.3 - current_price) / 0.3)
            elif current_price > 0.7:
                # High probability outcome - might be overvalued
                direction = SignalDirection.SHORT
                strength = min(1.0, (current_price - 0.7) / 0.3)
            else:
                # Near 0.5 - no clear signal
                log_signal_rejection(
                    logger,
                    reason="price_near_midpoint",
                    market_id=market.id,
                    outcome_id=outcome_id,
                    strategy_name="time_decay",
                    actual_value=current_price,
                )
                return None

            # Adjust strength based on time to close (more weight if closing very soon)
            time_factor = 1.0 - (hours_to_close / time_decay_threshold_hours)
            strength = strength * (0.5 + 0.5 * time_factor)

            return Signal(
                market_id=market.id,
                outcome_id=outcome_id,
                direction=direction,
                strength=strength,
                source="time_decay_analysis",
                metadata={
                    "hours_to_close": str(hours_to_close),
                    "current_price": str(current_price),
                    "time_factor": str(time_factor),
                },
            )

    def _get_recent_prices(
        self,
        market_id: str,
        outcome_id: str,
        limit: int = 100,
    ) -> list[float]:
        """Get recent prices for outcome.

        Args:
            market_id: Market ID.
            outcome_id: Outcome ID.
            limit: Maximum number of prices to fetch.

        Returns:
            List of prices (most recent first).
        """
        with self.database.session() as session:
            bar_repo = OHLCVBarRepository(session)
            bars = bar_repo.get_recent(
                market_id=market_id,
                outcome_id=outcome_id,
                limit=limit,
            )

            # Extract close prices
            return [float(bar.close) for bar in bars if bar.close]

    def _track_signal_prediction(self, signal: Signal, current_price: float) -> None:
        """Track signal prediction for expert metrics calibration.
        
        Args:
            signal: Generated signal.
            current_price: Current outcome price.
        """
        try:
            from polytrader.data.metrics.expert_integration_accessor import get_expert_metrics_integration
            
            with self.database.session() as session:
                integration = get_expert_metrics_integration(session)
                
                # Convert signal to probability prediction
                # For LONG: predict price will increase
                # For SHORT: predict price will decrease
                if signal.direction == SignalDirection.LONG:
                    predicted_probability = min(1.0, current_price + (signal.strength * 0.2))
                elif signal.direction == SignalDirection.SHORT:
                    predicted_probability = max(0.0, current_price - (signal.strength * 0.2))
                else:
                    predicted_probability = current_price  # NEUTRAL
                
                # Track prediction
                integration.on_strategy_prediction(
                    strategy_name=signal.source or "signal_generator",
                    market_id=signal.market_id,
                    outcome_id=signal.outcome_id,
                    predicted_probability=predicted_probability,
                    confidence=signal.strength,
                )
                
                session.commit()
                
                logger.debug(
                    "signal_prediction_tracked",
                    market_id=signal.market_id[:16],
                    strategy=signal.source,
                    predicted_prob=predicted_probability
                )
        except Exception as e:
            logger.warning("signal_tracking_failed", error=str(e))
            # Don't fail signal generation if tracking fails

