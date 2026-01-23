"""
Time Decay Value Strategy for Agent 01.

As markets approach close, uncertainty reduces and true probability becomes clearer.
Finds markets where price hasn't adjusted to the new certainty level.
"""

from __future__ import annotations

from datetime import datetime, timedelta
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
    ):
        """Initialize time decay value strategy.
        
        Args:
            max_time_to_close_hours: Maximum time to close (default 24h).
            min_time_to_close_hours: Minimum time to close (avoid last-minute).
            min_stability_score: Minimum price stability (0-1).
            min_trend_strength: Minimum trend strength for convergence.
            min_edge_threshold: Minimum edge to generate signal.
            min_confidence: Minimum confidence in estimate.
            min_liquidity: Minimum market liquidity.
            lookback_period: Bars to analyze for convergence.
        """
        self.max_time_to_close_hours = max_time_to_close_hours
        self.min_time_to_close_hours = min_time_to_close_hours
        self.min_stability_score = min_stability_score
        self.min_trend_strength = min_trend_strength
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
        
        # Check time to close
        if not market.end_date:
            logger.debug(
                "no_end_date",
                market_id=market.id,
            )
            return StrategyResult.no_signal("no_end_date")
        
        time_to_close = (market.end_date.replace(tzinfo=None) - datetime.utcnow()).total_seconds() / 3600
        
        logger.debug(
            "time_to_close_check",
            market_id=market.id,
            time_to_close_hours=time_to_close,
            min_time_to_close=self.min_time_to_close_hours,
            max_time_to_close=self.max_time_to_close_hours,
            in_range=self.min_time_to_close_hours <= time_to_close <= self.max_time_to_close_hours,
        )
        
        if time_to_close > self.max_time_to_close_hours:
            logger.debug(
                "too_far_from_close",
                market_id=market.id,
                time_to_close=time_to_close,
                max_time_to_close=self.max_time_to_close_hours,
                excess=time_to_close - self.max_time_to_close_hours,
            )
            return StrategyResult.no_signal(
                "too_far_from_close",
                metadata={"hours_to_close": time_to_close},
            )
        
        if time_to_close < self.min_time_to_close_hours:
            logger.debug(
                "too_close_to_close",
                market_id=market.id,
                time_to_close=time_to_close,
                min_time_to_close=self.min_time_to_close_hours,
                shortfall=self.min_time_to_close_hours - time_to_close,
            )
            return StrategyResult.no_signal(
                "too_close_to_close",
                metadata={"hours_to_close": time_to_close},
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
                    "convergence_target": convergence_target,
                    "current_price": current_price,
                    "time_to_close_hours": time_to_close,
                    "stability_score": stability_score,
                    "trend_strength": features.momentum_strength,
                    "edge": edge_calc.edge,
                    "edge_pct": edge_calc.edge_percentage,
                    "expected_value": edge_calc.expected_value,
                    "confidence": confidence,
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
            return StrategyResult.with_signals(signals)
        
        return StrategyResult.no_signal("no_time_decay_opportunities")
    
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
            except Exception:
                pass
        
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
