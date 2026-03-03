"""
Time Decay Value Strategy for Agent 01.

As markets approach close, uncertainty reduces and true probability becomes clearer.
Finds markets where price hasn't adjusted to the new certainty level.

Enhanced with category-specific time windows:
- Sports: Enter 1-6 hours before event (fast convergence)
- Crypto: Enter 0.5-4 hours before (volatile, tight window)
- Politics: Enter 6-48 hours before (slow convergence)
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from decimal import Decimal
from typing import Optional

import pandas as pd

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
from polytrader.signals.polymarket.strategies.convergence_calibration import (
    ConvergenceCalibrator,
    get_calibrator,
    MarketCategory,
)
from polytrader.ml.features import FeatureExtractor
from polytrader.ml.category_priors import CategoryPriorCalculator

logger = get_logger(__name__)


class TimeDecayValueStrategy(BaseStrategy, OrderbookIntegrationMixin):
    """Time decay value strategy - exploit uncertainty reduction near expiry.
    
    Strategy Logic:
    1. Target markets within 24h of close
    2. Calculate price stability (recent volatility)
    3. Assess information availability (momentum consistency)
    4. Estimate convergence price based on recent trend
    5. Enter if price hasn't converged yet (lagging adjustment)
    
    Example:
        Market: "Will Team A win?"
        - Closes in: 6 hours
        - Recent trend: Strongly toward 65%
        - Current price: 52%
        - Price stability: High (low volatility)
        - Information: Complete (momentum consistent)
        - Expected convergence: 65%
        - Signal: LONG at 52% (price will converge to 65% in final hours)
    """
    
    def __init__(
        self,
        max_time_to_close_hours: float = 24.0,
        min_time_to_close_hours: float = 1.0,
        min_stability_score: float = 0.7,
        min_trend_strength: float = 0.02,
        min_edge_threshold: float = 0.05,
        min_confidence: float = 0.65,
        min_liquidity: Decimal = Decimal("1000"),
        lookback_period: int = 15,  # Reduced from 20 to allow more markets
        use_category_windows: bool = True,  # Use category-specific time windows
        adaptive_lookback: bool = True,  # Adjust lookback based on volatility
    ):
        """Initialize time decay value strategy.
        
        Args:
            max_time_to_close_hours: Maximum time to close (default 24h, overridden by category).
            min_time_to_close_hours: Minimum time to close (default 1h, overridden by category).
            min_stability_score: Minimum price stability (0-1).
            min_trend_strength: Minimum trend strength for convergence.
            min_edge_threshold: Minimum edge to generate signal.
            min_confidence: Minimum confidence in estimate.
            min_liquidity: Minimum market liquidity.
            lookback_period: Bars to analyze for convergence.
            use_category_windows: Whether to use category-specific time windows.
            adaptive_lookback: Whether to adjust lookback based on volatility.
        """
        self.max_time_to_close_hours = max_time_to_close_hours
        self.min_time_to_close_hours = min_time_to_close_hours
        self.min_stability_score = min_stability_score
        self.min_trend_strength = min_trend_strength
        self.min_edge_threshold = min_edge_threshold
        self.min_confidence = min_confidence
        self.min_liquidity = min_liquidity
        self.lookback_period = lookback_period
        self.use_category_windows = use_category_windows
        self.adaptive_lookback = adaptive_lookback
        
        self.edge_calculator = EdgeCalculator(min_edge_threshold=min_edge_threshold)
        self.feature_extractor = FeatureExtractor(lookback_period=lookback_period)
        
        # Initialize orderbook analyzer
        self.init_orderbook_analyzer()
        
        # Initialize convergence calibrator for category-specific windows
        try:
            self.calibrator = get_calibrator()
        except Exception as e:
            logger.warning("failed_to_init_calibrator", error=str(e))
            self.calibrator = None
            self.use_category_windows = False
        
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
    
    def _get_time_window_for_category(self, category: Optional[str]) -> tuple[float, float]:
        """
        Get category-specific time window for entry.
        
        Args:
            category: Market category.
        
        Returns:
            Tuple of (min_hours, max_hours) for optimal entry.
        """
        if not self.use_category_windows or self.calibrator is None:
            return (self.min_time_to_close_hours, self.max_time_to_close_hours)
        
        profile = self.calibrator.get_profile(category)
        return profile.optimal_entry_window
    
    def _get_adaptive_lookback(self, volatility: Optional[float]) -> int:
        """
        Get volatility-adjusted lookback period.
        
        Higher volatility -> shorter lookback (more recent data matters more)
        Lower volatility -> longer lookback (more stable, use more history)
        
        Args:
            volatility: Price volatility measure.
        
        Returns:
            Adjusted lookback period.
        """
        if not self.adaptive_lookback or volatility is None:
            return self.lookback_period
        
        if volatility > 0.10:
            # High volatility: short lookback
            return max(5, self.lookback_period // 3)
        elif volatility > 0.05:
            # Medium volatility: slightly shorter lookback
            return max(8, int(self.lookback_period * 0.7))
        else:
            # Low volatility: longer lookback for more data
            return min(30, int(self.lookback_period * 1.5))
    
    @property
    def name(self) -> str:
        return "time_decay_value_strategy"
    
    @property
    def version(self) -> str:
        return "1.0.0"
    
    def analyze(
        self,
        market,
        market_data: MarketData,
        context: StrategyContext,
    ) -> StrategyResult:
        """Analyze market for time decay opportunities.
        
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
            has_end_date=market.end_date is not None,
            has_ohlcv=market_data.ohlcv is not None,
            ohlcv_bars=len(market_data.ohlcv) if market_data.ohlcv is not None else 0,
        )
        
        # Check liquidity (allow if None/0 for testing)
        market_liquidity = float(market.liquidity) if market.liquidity else 0.0
        logger.debug(
            "liquidity_check",
            market_id=market.id,
            market_liquidity=market_liquidity,
            min_liquidity=float(self.min_liquidity),
            passes=market_liquidity >= float(self.min_liquidity),
        )
        
        # Only reject if liquidity is explicitly set, non-zero, and below threshold
        # Allow None/0 liquidity for testing
        if market.liquidity is not None and market.liquidity > 0 and market.liquidity < self.min_liquidity:
            logger.debug(
                "insufficient_liquidity",
                market_id=market.id,
                liquidity=market_liquidity,
                min_liquidity=float(self.min_liquidity),
                shortfall=float(self.min_liquidity) - market_liquidity,
            )
            return StrategyResult.no_signal(
                "insufficient_liquidity",
                metadata={"liquidity": float(market.liquidity)},
            )
        
        # Warn if liquidity is 0/None but allow to continue
        if market_liquidity == 0:
            logger.debug(
                "zero_liquidity_warning",
                market_id=market.id,
                message="Market has zero liquidity, proceeding anyway for testing",
            )
        
        # Check time to close - use end_date if available, otherwise estimate from data
        # IMPORTANT: Use market_data.timestamp (simulation time) instead of datetime.now(timezone.utc)
        # This is critical for backtesting to work correctly with historical data
        time_to_close = None
        current_time = (market_data.timestamp.replace(tzinfo=timezone.utc) if market_data.timestamp.tzinfo is None else market_data.timestamp) if market_data.timestamp else datetime.now(timezone.utc)

        if market.end_date:
            # Use actual end_date relative to simulation time
            end_date = market.end_date.replace(tzinfo=timezone.utc) if market.end_date.tzinfo is None else market.end_date
            time_to_close = (end_date - current_time).total_seconds() / 3600
        elif market_data.ohlcv is not None and len(market_data.ohlcv) > 0:
            # Estimate from OHLCV data: assume market closes when data stops updating
            # Use time since last bar + some buffer
            if "timestamp" in market_data.ohlcv.columns:
                last_timestamp = market_data.ohlcv["timestamp"].iloc[-1]
                if isinstance(last_timestamp, pd.Timestamp):
                    last_ts = last_timestamp.to_pydatetime()
                    last_ts = last_ts.replace(tzinfo=timezone.utc) if last_ts.tzinfo is None else last_ts
                    time_since_last_bar = (current_time - last_ts).total_seconds() / 3600
                    # Heuristic: if data is recent (< 6h old), assume market closes in 12-24h
                    # If data is stale (> 24h old), assume market is closing soon or closed
                    if time_since_last_bar < 6:
                        time_to_close = 18.0  # Assume 18 hours remaining
                    elif time_since_last_bar < 24:
                        time_to_close = max(1.0, 24.0 - time_since_last_bar)  # Decreasing estimate
                    else:
                        time_to_close = 1.0  # Very stale, assume closing soon
                    logger.debug(
                        "estimated_time_to_close_from_ohlcv",
                        market_id=market.id,
                        time_since_last_bar=time_since_last_bar,
                        estimated_time_to_close=time_to_close,
                    )
        elif market.created_at:
            # Fallback: use created_at + default duration (7 days for most markets)
            created_at = market.created_at.replace(tzinfo=timezone.utc) if market.created_at.tzinfo is None else market.created_at
            time_since_created = (current_time - created_at).total_seconds() / 3600
            default_duration = 168.0  # 7 days in hours
            time_to_close = max(1.0, default_duration - time_since_created)
            logger.debug(
                "estimated_time_to_close_from_created",
                market_id=market.id,
                time_since_created=time_since_created,
                estimated_time_to_close=time_to_close,
            )
        
        if time_to_close is None:
            logger.debug(
                "no_end_date_and_cannot_estimate",
                market_id=market.id,
            )
            return StrategyResult.no_signal("no_end_date", strategy_name=self.name)
        
        # Get category-specific time window
        market_category = market.category if hasattr(market, 'category') else None
        min_time, max_time = self._get_time_window_for_category(market_category)
        
        # Check if we're using category-specific windows
        using_category_window = (
            self.use_category_windows and 
            self.calibrator is not None and
            market_category is not None
        )
        
        logger.debug(
            "time_to_close_check",
            market_id=market.id,
            time_to_close_hours=time_to_close,
            min_time_to_close=min_time,
            max_time_to_close=max_time,
            category=market_category,
            using_category_window=using_category_window,
            in_range=min_time <= time_to_close <= max_time,
        )
        
        if time_to_close > max_time:
            logger.debug(
                "too_far_from_close",
                market_id=market.id,
                time_to_close=time_to_close,
                max_time_to_close=max_time,
                category=market_category,
                excess=time_to_close - max_time,
            )
            return StrategyResult.no_signal(
                "too_far_from_close",
                metadata={
                    "hours_to_close": time_to_close,
                    "max_hours": max_time,
                    "category": market_category,
                },
                strategy_name=self.name,
            )
        
        if time_to_close < min_time:
            logger.debug(
                "too_close_to_close",
                market_id=market.id,
                time_to_close=time_to_close,
                min_time_to_close=min_time,
                category=market_category,
                shortfall=min_time - time_to_close,
            )
            return StrategyResult.no_signal(
                "too_close_to_close",
                metadata={
                    "hours_to_close": time_to_close,
                    "min_hours": min_time,
                    "category": market_category,
                },
                strategy_name=self.name,
            )
        
        # Need OHLCV data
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
                strategy_name=self.name,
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
            
            # 1. Check price stability
            stability_score = self._calculate_stability_score(features)
            
            logger.debug(
                "stability_check",
                market_id=market.id,
                outcome_id=outcome.id,
                stability_score=stability_score,
                min_stability_score=self.min_stability_score,
                passes=stability_score >= self.min_stability_score,
            )
            
            if stability_score < self.min_stability_score:
                logger.debug(
                    "stability_too_low",
                    market_id=market.id,
                    outcome_id=outcome.id,
                    stability_score=stability_score,
                    min_stability_score=self.min_stability_score,
                    shortfall=self.min_stability_score - stability_score,
                )
                continue  # Too volatile, not converging
            
            # 2. Detect convergence trend
            if features.momentum_strength is None:
                continue
            
            if abs(features.momentum_strength) < self.min_trend_strength:
                continue  # No clear trend
            
            # 3. Estimate convergence target
            convergence_target = self._estimate_convergence_target(
                current_price=current_price,
                features=features,
                time_to_close=time_to_close,
                market_data=market_data,
            )
            
            # 4. Calculate edge
            signal_direction = (
                SignalDirection.LONG if convergence_target > current_price
                else SignalDirection.SHORT
            )
            
            edge_calc = self.edge_calculator.calculate_edge(
                strategy_probability=convergence_target,
                market_price=Decimal(str(current_price)),
                direction=signal_direction,
            )
            
            if not edge_calc.is_value_bet:
                continue
            
            # 5. Calculate confidence
            confidence = self._calculate_confidence(
                features=features,
                time_to_close=time_to_close,
                stability_score=stability_score,
            )
            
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
                    "fair_value": str(convergence_target),
                    "convergence_target": str(convergence_target),
                    "current_price": str(current_price),
                    "time_to_close_hours": str(time_to_close),
                    "stability_score": str(stability_score),
                    "trend_strength": str(features.momentum_strength) if features.momentum_strength is not None else "None",
                    "edge": str(edge_calc.edge),
                    "edge_pct": str(edge_calc.edge_percentage),
                    "expected_value": str(edge_calc.expected_value),
                    "confidence": str(confidence),
                },
            )
            
            signals.append(signal)
            
            logger.info(
                "time_decay_signal",
                market_id=market.id,
                outcome_id=outcome.id,
                direction=signal_direction.value,
                current=current_price,
                target=convergence_target,
                hours_to_close=time_to_close,
                stability=stability_score,
                edge=edge_calc.edge,
                confidence=confidence,
            )
        
        if signals:
            return StrategyResult.with_signals(signals, strategy_name=self.name)
        
        return StrategyResult.no_signal("no_time_decay_opportunities", strategy_name=self.name)
    
    def _calculate_stability_score(self, features) -> float:
        """Calculate price stability score.
        
        Higher score = more stable = more certain outcome.
        
        Args:
            features: Extracted features.
        
        Returns:
            Stability score (0-1).
        """
        stability = 0.5  # Base
        
        # Low volatility = high stability
        if features.price_volatility is not None:
            if features.price_volatility < 0.03:
                stability += 0.3
            elif features.price_volatility < 0.05:
                stability += 0.2
            elif features.price_volatility < 0.08:
                stability += 0.1
        
        # Consistent momentum = high stability
        if features.momentum_consistency is not None:
            consistency_bonus = (features.momentum_consistency - 0.5) * 0.4
            stability += consistency_bonus
        
        # Low volume spike = stable
        if features.volume_spike is not None and features.volume_spike < 1.5:
            stability += 0.1
        
        return min(1.0, max(0.0, stability))
    
    def _estimate_convergence_target(
        self,
        current_price: float,
        features,
        time_to_close: float,
        market_data: MarketData,
    ) -> float:
        """Estimate where price will converge to by close.
        
        Args:
            current_price: Current market price.
            features: Extracted features.
            time_to_close: Hours until market closes.
            market_data: Market data.
        
        Returns:
            Expected convergence price (0-1).
        """
        # Method 1: Extrapolate recent trend
        if features.momentum_strength is not None:
            # Project momentum forward
            hours_projection = min(time_to_close, 12)  # Cap at 12 hours
            trend_projection = features.momentum_strength * hours_projection * 2
            
            if features.momentum_strength > 0:
                # Upward trend
                target = current_price + trend_projection
            else:
                # Downward trend
                target = current_price + trend_projection  # Already negative
        else:
            target = current_price
        
        # Method 2: Blend with category prior
        if self.prior_calculator and market_data.market.category:
            try:
                # More weight to trend as we get closer to expiry
                time_weight = 1.0 - (time_to_close / self.max_time_to_close_hours)
                alpha = 0.7 + (time_weight * 0.2)  # 0.7 to 0.9
                
                target = self.prior_calculator.adjust_probability(
                    strategy_prob=target,
                    category=market_data.market.category,
                    alpha=alpha,
                )
            except (ValueError, TypeError, KeyError, AttributeError):
                pass

        # FIX 2: Apply market fundamentals adjustments
        # Very low prices tend to regress upward, very high prices downward
        # This helps convergence estimates be more realistic near expiry
        if current_price < 0.2:
            # Very low price - add upward bias to convergence target
            target = max(target, current_price * 1.08)  # At least 8% upward
            logger.debug(
                "convergence_low_price_adjustment",
                current_price=current_price,
                convergence_target=target,
                adjustment="upward_bias",
            )
        elif current_price > 0.8:
            # Very high price - add downward bias to convergence target
            target = min(target, current_price * 0.96)  # At least 4% downward
            logger.debug(
                "convergence_high_price_adjustment",
                current_price=current_price,
                convergence_target=target,
                adjustment="downward_bias",
            )
        elif 0.4 < current_price < 0.6:
            # Near 50/50 - add small mean reversion component
            mean_reversion = (0.5 - current_price) * 0.02  # 2% pull toward 0.5
            target = target + mean_reversion
            logger.debug(
                "convergence_mean_reversion_adjustment",
                current_price=current_price,
                convergence_target=target,
                adjustment=mean_reversion,
            )
        
        # Clamp to valid range
        return max(0.01, min(0.99, target))
    
    def _calculate_confidence(
        self,
        features,
        time_to_close: float,
        stability_score: float,
    ) -> float:
        """Calculate confidence in convergence prediction.
        
        Args:
            features: Extracted features.
            time_to_close: Hours until close.
            stability_score: Price stability score.
        
        Returns:
            Confidence score (0-1).
        """
        confidence = 0.5  # Base
        
        # Boost for high stability (clear outcome)
        confidence += stability_score * 0.2
        
        # Boost for consistent trend
        if features.momentum_consistency is not None and features.momentum_consistency > 0.8:
            confidence += 0.1
        
        # Boost for strong trend
        if features.momentum_strength is not None:
            trend_bonus = min(0.15, abs(features.momentum_strength) * 3)
            confidence += trend_bonus
        
        # Time-based adjustment
        if time_to_close < 6:
            # Very close to expiry - higher confidence in convergence
            confidence += 0.15
        elif time_to_close > 18:
            # Still far away - lower confidence
            confidence *= 0.9
        
        # Boost for high liquidity (easier execution)
        if features.liquidity_tier == "high":
            confidence += 0.05
        
        # Boost for extreme prices converging to certainty
        if features.current_price > 0.85 or features.current_price < 0.15:
            confidence += 0.1
        
        return min(1.0, confidence)
