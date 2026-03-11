"""
Mean Reversion Value Strategy for Agent 01.

Identifies markets where price has moved too far from fair value
due to noise (not new information) and is likely to revert.
"""

from __future__ import annotations

from datetime import datetime, timezone
from decimal import Decimal
from typing import Optional

import pandas as pd
import numpy as np

from polytrader.core.logging import get_logger
from polytrader.core.models import Signal
from polytrader.core.types import SignalDirection
from polytrader.risk.polymarket.edge_calculator import EdgeCalculator
from polytrader.risk.polymarket.enhanced_edge_calculator import EnhancedEdgeCalculator
from polytrader.risk.polymarket.edge_estimation_models import EdgeContext
from polytrader.signals.polymarket.strategies.base_strategy import BaseStrategy
from polytrader.signals.polymarket.strategies.market_data import MarketData
from polytrader.signals.polymarket.strategies.strategy_context import StrategyContext
from polytrader.signals.polymarket.strategies.strategy_result import StrategyResult
from polytrader.signals.polymarket.strategies.orderbook_integration_mixin import OrderbookIntegrationMixin
from polytrader.ml.features import FeatureExtractor
from polytrader.ml.category_priors import CategoryPriorCalculator

logger = get_logger(__name__)


class MeanReversionValueStrategy(BaseStrategy, OrderbookIntegrationMixin):
    """Mean reversion value strategy - fade overreactions.
    
    Strategy Logic:
    1. Calculate fair value from historical average and category prior
    2. Detect when price deviates significantly (>2 std devs)
    3. Check if deviation driven by noise (low volume, no news)
    4. Estimate reversion target (80% back to mean)
    5. Enter counter-trend position if positive EV
    
    Example:
        Market: "Will Team A win?"
        - Fair value: 60% (historical + prior)
        - Sudden spike: 60% → 78% (18% deviation)
        - Volume: Normal (no exceptional activity)
        - News: None detected
        - Expected reversion: 78% → 68% (10% move)
        - Signal: SHORT at 78% (expecting reversion to 68%)
    """
    
    def __init__(
        self,
        min_deviation_zscore: float = 2.0,
        max_volume_spike: float = 2.5,
        mean_reversion_pct: float = 0.8,
        min_edge_threshold: float = 3.0,  # EdgeCalculator uses percent form (3.0 = 3%)
        min_confidence: float = 0.65,
        min_liquidity: Decimal = Decimal("1000"),
        lookback_period: int = 10,  # Increased from 5 for more stable estimates
    ):
        """Initialize mean reversion value strategy.
        
        Args:
            min_deviation_zscore: Minimum z-score for deviation (default 2.0).
            max_volume_spike: Maximum volume spike (noise, not info).
            mean_reversion_pct: Expected reversion % (0.8 = 80% back to mean).
            min_edge_threshold: Minimum edge to generate signal.
            min_confidence: Minimum confidence in estimate.
            min_liquidity: Minimum market liquidity.
            lookback_period: Bars to calculate mean/std.
        """
        self.min_deviation_zscore = min_deviation_zscore
        self.max_volume_spike = max_volume_spike
        self.mean_reversion_pct = mean_reversion_pct
        self.min_edge_threshold = min_edge_threshold
        self.min_confidence = min_confidence
        self.min_liquidity = min_liquidity
        self.lookback_period = lookback_period
        
        self.edge_calculator = EdgeCalculator(min_edge_threshold=min_edge_threshold)
        self.feature_extractor = FeatureExtractor(lookback_period=lookback_period)
        
        # Initialize orderbook analyzer
        self.init_orderbook_analyzer()
        
        # Try to use enhanced edge calculator
        try:
            self.enhanced_edge_calculator = EnhancedEdgeCalculator(
                min_edge_threshold=min_edge_threshold,
            )
            self._use_enhanced_edge = True
        except Exception as e:
            logger.warning("failed_to_init_enhanced_edge_calculator", error=str(e))
            self.enhanced_edge_calculator = None
            self._use_enhanced_edge = False
        
        # Try to initialize prior calculator
        try:
            self.prior_calculator = CategoryPriorCalculator()
        except Exception as e:
            logger.warning("failed_to_initialize_prior_calculator", error=str(e))
            self.prior_calculator = None
    
    @property
    def name(self) -> str:
        return "mean_reversion_value_strategy"
    
    @property
    def version(self) -> str:
        return "1.0.0"
    
    def analyze(
        self,
        market,
        market_data: MarketData,
        context: StrategyContext,
    ) -> StrategyResult:
        """Analyze market for mean reversion opportunities.
        
        Args:
            market: Market instance.
            market_data: Market data.
            context: Strategy context.
        
        Returns:
            StrategyResult with signals or reasons for no signal.
        """
        logger.debug(
            "strategy_analysis_started",
            strategy=self.name,
            market_id=market.id,
            has_ohlcv=market_data.ohlcv is not None,
            ohlcv_bars=len(market_data.ohlcv) if market_data.ohlcv is not None else 0,
            lookback_period=self.lookback_period,
        )
        
        # Check liquidity — reject if missing/zero or below threshold
        # Zero liquidity on open markets means the market is likely resolved
        market_liquidity = float(market.liquidity) if market.liquidity else 0.0
        if not market.liquidity or float(market.liquidity) < float(self.min_liquidity):
            logger.debug(
                "insufficient_liquidity",
                market_id=market.id,
                liquidity=market_liquidity,
                min_liquidity=float(self.min_liquidity),
            )
            return StrategyResult.no_signal(
                "insufficient_liquidity",
                metadata={"liquidity": market_liquidity},
            )
        
        # Need OHLCV data for mean/std calculation
        ohlcv_bars = len(market_data.ohlcv) if market_data.ohlcv is not None else 0
        logger.debug(
            "ohlcv_check",
            market_id=market.id,
            ohlcv_bars=ohlcv_bars,
            required=self.lookback_period,
            passes=ohlcv_bars >= self.lookback_period,
        )
        
        if market_data.ohlcv is None or len(market_data.ohlcv) < self.lookback_period:
            logger.debug(
                "insufficient_ohlcv_data",
                market_id=market.id,
                bars=ohlcv_bars,
                required=self.lookback_period,
                shortfall=self.lookback_period - ohlcv_bars,
            )
            return StrategyResult.no_signal(
                "insufficient_data",
                metadata={"bars": ohlcv_bars},
            )

        # Check OHLCV recency — stale bars from pre-resolution produce wrong mean/std
        # In backtest mode (context.current_time is set), skip this check:
        # the simulation clock is in the past, so bar age relative to it
        # is meaningless. The engine already prevents look-ahead bias.
        if context.current_time is None:
            latest_bar_ts = market_data.ohlcv.index.max()
            if hasattr(latest_bar_ts, "to_pydatetime"):
                latest_dt = latest_bar_ts.to_pydatetime()
                now = datetime.now(timezone.utc)
                # Normalize both to naive UTC for comparison
                if latest_dt.tzinfo is not None:
                    latest_dt = latest_dt.replace(tzinfo=None)
                if hasattr(now, 'tzinfo') and now.tzinfo is not None:
                    now = now.replace(tzinfo=None)
                bar_age_hours = (now - latest_dt).total_seconds() / 3600
                if bar_age_hours > 24:
                    logger.debug(
                        "stale_ohlcv_data",
                        market_id=market.id,
                        bar_age_hours=round(bar_age_hours, 1),
                    )
                    return StrategyResult.no_signal(
                        "stale_ohlcv_data",
                        metadata={"bar_age_hours": round(bar_age_hours, 1)},
                    )

        signals = []
        
        # Analyze each outcome - use all_outcomes if available
        outcomes_to_analyze = market_data.all_outcomes if market_data.all_outcomes else (market_data.outcomes if hasattr(market_data, 'outcomes') else [])
        
        logger.debug(
            "analyzing_outcomes",
            market_id=market.id,
            outcome_count=len(outcomes_to_analyze),
        )
        
        # Analyze each outcome
        for outcome in outcomes_to_analyze:
            # Get price with fallback to OHLCV
            current_price = None
            if outcome.price and 0 < float(outcome.price) < 1:
                current_price = float(outcome.price)
            elif market_data.ohlcv is not None and len(market_data.ohlcv) > 0:
                if "close" in market_data.ohlcv.columns:
                    latest_close = market_data.ohlcv["close"].iloc[-1]
                    if 0 < latest_close < 1:
                        current_price = float(latest_close)
            
            if current_price is None or current_price <= 0 or current_price >= 1:
                continue

            # Price range guard — extreme prices are high-conviction zones
            # where mean reversion is dangerous (longshot trap / near-certain outcome)
            if current_price < 0.20 or current_price > 0.85:
                continue

            # Extract features
            try:
                features = self.feature_extractor.extract(
                    market=market,
                    outcome=outcome,
                    market_data=market_data,
                    current_price=current_price,
                    reference_time=context.current_time,
                )
            except Exception as e:
                logger.warning(
                    "feature_extraction_failed",
                    error=str(e),
                    market_id=market.id,
                    outcome_id=outcome.id,
                )
                continue
            
            # 1. Calculate fair value
            fair_value = self._calculate_fair_value(
                market_data=market_data,
                features=features,
            )
            
            # 2. Check if price has deviated significantly
            logger.debug(
                "deviation_check",
                market_id=market.id,
                outcome_id=outcome.id,
                price_zscore=features.price_zscore,
                min_deviation_zscore=self.min_deviation_zscore,
                has_zscore=features.price_zscore is not None,
            )
            
            if features.price_zscore is None:
                logger.debug(
                    "missing_zscore",
                    market_id=market.id,
                    outcome_id=outcome.id,
                )
                continue
            
            deviation_abs = abs(features.price_zscore)
            logger.debug(
                "deviation_magnitude_check",
                market_id=market.id,
                outcome_id=outcome.id,
                deviation_abs=deviation_abs,
                min_deviation_zscore=self.min_deviation_zscore,
                passes=deviation_abs >= self.min_deviation_zscore,
            )
            
            if deviation_abs < self.min_deviation_zscore:
                logger.debug(
                    "deviation_too_small",
                    market_id=market.id,
                    outcome_id=outcome.id,
                    deviation_abs=deviation_abs,
                    min_deviation_zscore=self.min_deviation_zscore,
                    shortfall=self.min_deviation_zscore - deviation_abs,
                )
                continue  # Not enough deviation
            
            # 3. Check if deviation is noise (not information)
            is_noise = self._is_noise_driven(
                features, backtest_mode=context.current_time is not None,
            )
            
            logger.debug(
                "noise_check",
                market_id=market.id,
                outcome_id=outcome.id,
                is_noise=is_noise,
                passes=is_noise,
            )
            
            if not is_noise:
                logger.debug(
                    "information_driven_move",
                    market_id=market.id,
                    outcome_id=outcome.id,
                )
                continue  # Likely information-driven move
            
            # 4. Estimate reversion target (zscore-scaled: larger deviations = less expected reversion)
            reversion_target = self._estimate_reversion_target(
                current_price=current_price,
                fair_value=fair_value,
                zscore=features.price_zscore,
            )
            
            # 5. Calculate edge (betting on reversion)
            signal_direction = (
                SignalDirection.SHORT if current_price > fair_value
                else SignalDirection.LONG
            )
            
            edge_calc = self.edge_calculator.calculate_edge(
                strategy_probability=reversion_target,
                market_price=Decimal(str(current_price)),
                direction=signal_direction,
            )
            
            if not edge_calc.is_value_bet:
                continue

            # 6. Calculate confidence
            confidence = self._calculate_confidence(features, fair_value, current_price)
            
            # Adjust confidence based on orderbook
            confidence = self.adjust_confidence_by_orderbook(
                confidence,
                market.id,
                outcome.id,
                signal_direction.value,
            )
            
            if confidence < self.min_confidence:
                continue
            
            # Check orderbook execution quality
            if self.should_skip_by_orderbook(market.id, outcome.id):
                continue
            
            # Generate signal
            signal = Signal(
                market_id=market.id,
                outcome_id=outcome.id,
                direction=signal_direction,
                strength=min(1.0, abs(edge_calc.edge) * 5),
                source=self.name,
                metadata={
                    "fair_value": str(fair_value),
                    "current_price": str(current_price),
                    "reversion_target": str(reversion_target),
                    "deviation_zscore": str(features.price_zscore) if features.price_zscore is not None else "None",
                    "edge": str(edge_calc.edge),
                    "edge_pct": str(edge_calc.edge_percentage),
                    "expected_value": str(edge_calc.expected_value),
                    "confidence": str(confidence),
                    "volume_spike": str(features.volume_spike) if features.volume_spike is not None else "None",
                    "estimated_prob": str(fair_value),  # Strategy's estimate of true outcome probability
                },
            )
            
            signals.append(signal)
            
            logger.info(
                "mean_reversion_signal",
                market_id=market.id,
                outcome_id=outcome.id,
                direction=signal_direction.value,
                current=current_price,
                fair=fair_value,
                target=reversion_target,
                zscore=features.price_zscore,
                edge=edge_calc.edge,
                confidence=confidence,
            )
        
        if signals:
            return StrategyResult.with_signals(signals, strategy_name=self.name)
        
        return StrategyResult.no_signal("no_reversion_opportunities", strategy_name=self.name)
    
    def _calculate_fair_value(
        self,
        market_data: MarketData,
        features,
    ) -> float:
        """Calculate fair value from historical data and prior.
        
        Args:
            market_data: Market data.
            features: Extracted features.
        
        Returns:
            Estimated fair value (0-1).
        """
        fair_values = []
        weights = []
        
        # 1. Historical mean (40% weight)
        if features.price_distance_from_mean is not None:
            historical_mean = features.current_price - features.price_distance_from_mean
            fair_values.append(historical_mean)
            weights.append(0.4)
        
        # 2. Category prior (30% weight)
        if self.prior_calculator and market_data.market.category:
            try:
                prior = self.prior_calculator.get_prior(market_data.market.category)
                fair_values.append(prior.prior_probability)
                weights.append(0.3 * prior.confidence)  # Weight by prior confidence
            except (ValueError, TypeError, KeyError, AttributeError):
                pass
        
        # 3. Longer-term mean (30% weight)
        # FIX 1: Lower threshold from lookback_period (20) to 5 bars to use available data
        if market_data.ohlcv is not None and "close" in market_data.ohlcv.columns:
            prices = market_data.ohlcv["close"].dropna()
            if len(prices) >= 5:  # Lowered from self.lookback_period to 5
                # Use available prices (up to lookback_period)
                recent_prices = prices.tail(min(self.lookback_period, len(prices)))
                long_term_mean = float(recent_prices.mean())
                fair_values.append(long_term_mean)
                # Weight based on actual data available
                data_weight = min(0.3, len(prices) / 100.0)  # Max 30% weight
                weights.append(data_weight)
                logger.debug(
                    "fair_value_long_term_mean",
                    bars_available=len(prices),
                    long_term_mean=long_term_mean,
                    weight=data_weight,
                )
        
        # Weighted average
        if fair_values:
            total_weight = sum(weights)
            fair_value = sum(v * w for v, w in zip(fair_values, weights)) / total_weight
        else:
            fair_value = features.current_price  # Fallback

        # Cap displacement: fair_value can't be more than 30% away from current price.
        # Mean reversion signals should live close to current price, not claim
        # massive mispricings (e.g. price=0.35 → max fair_value=0.455).
        max_displacement = max(features.current_price, 0.01) * 0.30
        if fair_value > features.current_price + max_displacement:
            fair_value = features.current_price + max_displacement
        elif fair_value < features.current_price - max_displacement:
            fair_value = features.current_price - max_displacement

        return max(0.01, min(0.99, fair_value))
    
    def _is_noise_driven(self, features, *, backtest_mode: bool = False) -> bool:
        """Check if price move is noise (not information).

        In live mode: requires positive evidence of noise (conservative).
        In backtest mode: requires positive evidence of information to block
        (let more signals through for OOS validation to judge).

        Args:
            features: Extracted features.
            backtest_mode: If True, use permissive default (assume noise).

        Returns:
            True if likely noise-driven.
        """
        # BLOCK: High volume = information, not noise
        if features.volume_spike is not None:
            if features.volume_spike > self.max_volume_spike:
                return False

        # BLOCK: Consistent trend = information, not noise
        if features.momentum_consistency is not None:
            if features.momentum_consistency > 0.65:
                return False

        # PASS: Low volume + no strong trend = likely noise
        if features.volume_spike is not None and features.volume_spike < 1.5:
            return True

        # Default: in backtest, assume noise (let OOS validation filter);
        # in live, assume information (don't trade without evidence).
        return backtest_mode
    
    def _estimate_reversion_target(
        self,
        current_price: float,
        fair_value: float,
        zscore: float | None = None,
    ) -> float:
        """Estimate where price will revert to.

        Scales reversion expectation by deviation magnitude: a z=2 move
        is more likely noise (80% reversion reasonable), but a z=4 move
        is more likely information (only ~50% reversion expected).

        Args:
            current_price: Current market price.
            fair_value: Estimated fair value.
            zscore: Price z-score (deviation magnitude).

        Returns:
            Expected reversion target (0-1).
        """
        # Scale reversion % by zscore magnitude
        # z=2: 80%, z=3: 62%, z=4: 50%, z=6: 36%
        if zscore is not None and abs(zscore) > 2.0:
            effective_pct = self.mean_reversion_pct / (1.0 + (abs(zscore) - 2.0) * 0.3)
        else:
            effective_pct = self.mean_reversion_pct

        deviation = current_price - fair_value
        expected_move = deviation * effective_pct
        target = current_price - expected_move

        return max(0.01, min(0.99, target))
    
    def _calculate_confidence(
        self,
        features,
        fair_value: float,
        current_price: float,
    ) -> float:
        """Calculate confidence in mean reversion.
        
        Args:
            features: Extracted features.
            fair_value: Fair value estimate.
            current_price: Current price.
        
        Returns:
            Confidence score (0-1).
        """
        confidence = 0.5  # Base confidence
        
        # Boost for large deviation (stronger reversion expected)
        if features.price_zscore is not None:
            zscore_bonus = min(0.2, (abs(features.price_zscore) - 2.0) * 0.05)
            confidence += zscore_bonus
        
        # Boost for low volume (confirms noise)
        if features.volume_spike is not None and features.volume_spike < 1.5:
            confidence += 0.1
        
        # Boost for high volatility (overreaction)
        if features.price_volatility is not None and features.price_volatility > 0.10:
            confidence += 0.1
        
        # Boost for sufficient time to revert
        if features.time_to_close_hours is not None and features.time_to_close_hours > 24:
            confidence += 0.1
        
        # Penalty for close to expiry (less time to revert)
        elif features.time_to_close_hours is not None and features.time_to_close_hours < 6:
            confidence *= 0.7
        
        # Boost for high liquidity (easier to execute)
        if features.liquidity_tier == "high":
            confidence += 0.05
        
        return min(1.0, confidence)
