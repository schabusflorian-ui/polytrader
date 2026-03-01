"""
Momentum Value Strategy for Agent 01.

Identifies markets where price is trending strongly toward resolution
but hasn't fully converged yet (still value remaining).
"""

from __future__ import annotations

from datetime import datetime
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


class MomentumValueStrategy(BaseStrategy, OrderbookIntegrationMixin):
    """Momentum value strategy - ride the trend with positive expected value.
    
    Strategy Logic:
    1. Detect strong momentum in price movement
    2. Verify momentum is supported by volume (not just noise)
    3. Estimate where price is heading based on momentum
    4. Enter if current price < estimated target (still value left)
    5. Exit signal when momentum weakens or target reached
    
    Example:
        Market: "Will Bitcoin hit $100k?"
        - Price moved: 40% → 55% → 68% (strong upward momentum)
        - Volume increasing (confirmation)
        - Momentum predicts: 75% eventual price
        - Current: 68%
        - Edge: 7% (75% - 68%)
        - Signal: LONG (momentum still has room to run)
    """
    
    def __init__(
        self,
        min_momentum_strength: float = 0.015,  # Lowered from 0.02 for more signals
        min_momentum_consistency: float = 0.6,  # Lowered from 0.7 for more signals
        min_volume_confirmation: float = 1.2,  # Lowered from 1.5 for more signals
        min_edge_threshold: float = 0.03,  # Lowered from 0.05 for paper trading
        min_confidence: float = 0.60,  # Lowered from 0.65 for paper trading
        min_liquidity: Decimal = Decimal("500"),  # Lowered from 1000 for more coverage
        lookback_period: int = 10,  # Increased from 5 for more stable estimates
    ):
        """Initialize momentum value strategy.
        
        Args:
            min_momentum_strength: Minimum average price change per bar.
            min_momentum_consistency: Minimum % of moves in same direction.
            min_volume_confirmation: Minimum volume spike vs average.
            min_edge_threshold: Minimum edge to generate signal.
            min_confidence: Minimum confidence in estimate.
            min_liquidity: Minimum market liquidity.
            lookback_period: Bars to analyze for momentum.
        """
        self.min_momentum_strength = min_momentum_strength
        self.min_momentum_consistency = min_momentum_consistency
        self.min_volume_confirmation = min_volume_confirmation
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
        return "momentum_value_strategy"
    
    @property
    def version(self) -> str:
        return "1.0.0"
    
    def analyze(
        self,
        market,
        market_data: MarketData,
        context: StrategyContext,
    ) -> StrategyResult:
        """Analyze market for momentum value opportunities.
        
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
            has_outcomes=market_data.all_outcomes is not None and len(market_data.all_outcomes) > 0,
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
        
        # Need OHLCV data for momentum analysis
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
        
        # Analyze each outcome - use all_outcomes if available, otherwise outcomes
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
            
            # Check momentum conditions
            logger.debug(
                "momentum_conditions_check",
                market_id=market.id,
                outcome_id=outcome.id,
                momentum_strength=features.momentum_strength,
                momentum_consistency=features.momentum_consistency,
                has_momentum_data=features.momentum_strength is not None and features.momentum_consistency is not None,
            )
            
            if features.momentum_strength is None or features.momentum_consistency is None:
                logger.debug(
                    "missing_momentum_data",
                    market_id=market.id,
                    outcome_id=outcome.id,
                )
                continue
            
            # 1. Check momentum strength
            momentum_strength_abs = abs(features.momentum_strength)
            logger.debug(
                "momentum_strength_check",
                market_id=market.id,
                outcome_id=outcome.id,
                momentum_strength=momentum_strength_abs,
                min_momentum_strength=self.min_momentum_strength,
                passes=momentum_strength_abs >= self.min_momentum_strength,
            )
            
            if momentum_strength_abs < self.min_momentum_strength:
                logger.debug(
                    "momentum_strength_too_low",
                    market_id=market.id,
                    outcome_id=outcome.id,
                    momentum_strength=momentum_strength_abs,
                    min_momentum_strength=self.min_momentum_strength,
                    shortfall=self.min_momentum_strength - momentum_strength_abs,
                )
                continue
            
            # 2. Check momentum consistency
            logger.debug(
                "momentum_consistency_check",
                market_id=market.id,
                outcome_id=outcome.id,
                momentum_consistency=features.momentum_consistency,
                min_momentum_consistency=self.min_momentum_consistency,
                passes=features.momentum_consistency >= self.min_momentum_consistency,
            )
            
            if features.momentum_consistency < self.min_momentum_consistency:
                logger.debug(
                    "momentum_consistency_too_low",
                    market_id=market.id,
                    outcome_id=outcome.id,
                    momentum_consistency=features.momentum_consistency,
                    min_momentum_consistency=self.min_momentum_consistency,
                    shortfall=self.min_momentum_consistency - features.momentum_consistency,
                )
                continue
            
            # 3. Check volume confirmation (if available)
            if features.volume_spike is not None:
                logger.debug(
                    "volume_confirmation_check",
                    market_id=market.id,
                    outcome_id=outcome.id,
                    volume_spike=features.volume_spike,
                    min_volume_confirmation=self.min_volume_confirmation,
                    passes=features.volume_spike >= self.min_volume_confirmation,
                )
                
                if features.volume_spike < self.min_volume_confirmation:
                    logger.debug(
                        "volume_confirmation_failed",
                        market_id=market.id,
                        outcome_id=outcome.id,
                        volume_spike=features.volume_spike,
                        min_volume_confirmation=self.min_volume_confirmation,
                        shortfall=self.min_volume_confirmation - features.volume_spike,
                    )
                    continue
            
            # 4. Estimate target price based on momentum
            target_price = self._estimate_momentum_target(
                current_price=current_price,
                features=features,
                market_data=market_data,
            )

            # 4b. Determine direction from momentum
            signal_direction = SignalDirection.LONG if features.momentum_strength > 0 else SignalDirection.SHORT

            # 4c. Consistency: target must agree with momentum direction
            # Bias adjustments in _estimate_momentum_target can push target
            # to the wrong side of current_price, creating negative gross_edge
            if signal_direction == SignalDirection.LONG and target_price <= current_price:
                logger.debug(
                    "target_below_price_for_long",
                    market_id=market.id,
                    outcome_id=outcome.id,
                    target_price=target_price,
                    current_price=current_price,
                )
                continue
            if signal_direction == SignalDirection.SHORT and target_price >= current_price:
                logger.debug(
                    "target_above_price_for_short",
                    market_id=market.id,
                    outcome_id=outcome.id,
                    target_price=target_price,
                    current_price=current_price,
                )
                continue

            # 5. Calculate edge
            logger.debug(
                "calculating_edge",
                market_id=market.id,
                outcome_id=outcome.id,
                target_price=target_price,
                current_price=current_price,
                min_edge_threshold=self.min_edge_threshold,
            )

            edge_calc = self.edge_calculator.calculate_edge(
                strategy_probability=target_price,
                market_price=Decimal(str(current_price)),
                direction=signal_direction,
            )
            
            logger.debug(
                "edge_calculated",
                market_id=market.id,
                outcome_id=outcome.id,
                edge=edge_calc.edge,
                edge_pct=edge_calc.edge_percentage,
                is_value_bet=edge_calc.is_value_bet,
            )
            
            if not edge_calc.is_value_bet:
                logger.debug(
                    "not_value_bet",
                    market_id=market.id,
                    outcome_id=outcome.id,
                    edge=edge_calc.edge_percentage,
                    min_edge_threshold=self.min_edge_threshold,
                )
                continue
            
            # 6. Calculate confidence
            confidence = self._calculate_confidence(features)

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
            
            # Fair value is the momentum target price
            fair_value_estimate = max(0.01, min(0.99, target_price))

            signal = Signal(
                market_id=market.id,
                outcome_id=outcome.id,
                direction=signal_direction,
                strength=min(1.0, abs(edge_calc.edge) * 5),  # Scale edge to strength
                source=self.name,
                metadata={
                    "momentum_strength": str(features.momentum_strength) if features.momentum_strength is not None else "None",
                    "momentum_consistency": str(features.momentum_consistency) if features.momentum_consistency is not None else "None",
                    "target_price": str(target_price),
                    "current_price": str(current_price),
                    "edge": str(edge_calc.edge),
                    "edge_pct": str(edge_calc.edge_percentage),
                    "expected_value": str(edge_calc.expected_value),
                    "confidence": str(confidence),
                    "volume_spike": str(features.volume_spike) if features.volume_spike is not None else "None",
                    "fair_value": str(fair_value_estimate),
                },
            )
            
            signals.append(signal)
            
            logger.info(
                "momentum_value_signal",
                market_id=market.id,
                outcome_id=outcome.id,
                direction=signal_direction.value,
                target=target_price,
                current=current_price,
                edge=edge_calc.edge,
                confidence=confidence,
            )
        
        if signals:
            return StrategyResult.with_signals(signals, strategy_name=self.name)
        
        return StrategyResult.no_signal("no_momentum_opportunities", strategy_name=self.name)
    
    def _estimate_momentum_target(
        self,
        current_price: float,
        features,
        market_data: MarketData,
    ) -> float:
        """Estimate where momentum will take the price.
        
        Args:
            current_price: Current market price.
            features: Extracted features.
            market_data: Market data.
        
        Returns:
            Estimated target price (0-1).
        """
        # Start with current price
        target = current_price
        
        # Project momentum forward
        # Assume momentum continues for 50% of remaining time/distance
        if features.momentum_strength > 0:
            # Upward momentum
            distance_to_top = 1.0 - current_price
            projection = features.momentum_strength * 10  # Scale up
            target += min(distance_to_top * 0.5, projection)
        else:
            # Downward momentum
            distance_to_bottom = current_price
            projection = abs(features.momentum_strength) * 10
            target -= min(distance_to_bottom * 0.5, projection)
        
        # Apply category prior if available
        if self.prior_calculator and market_data.market.category:
            try:
                target = self.prior_calculator.adjust_probability(
                    strategy_prob=target,
                    category=market_data.market.category,
                    alpha=0.8,  # 80% weight to momentum estimate
                )
            except (ValueError, TypeError, KeyError, AttributeError):
                pass
        
        # FIX 2: Apply market fundamentals adjustments
        # Very low prices tend to regress upward, very high prices downward
        # This helps momentum estimates be more realistic
        if current_price < 0.2:
            # Very low price - add upward bias to momentum target
            target = max(target, current_price * 1.10)  # At least 10% upward
            logger.debug(
                "momentum_low_price_adjustment",
                current_price=current_price,
                momentum_target=target,
                adjustment="upward_bias",
            )
        elif current_price > 0.8:
            # Very high price - add downward bias to momentum target
            target = min(target, current_price * 0.95)  # At least 5% downward
            logger.debug(
                "momentum_high_price_adjustment",
                current_price=current_price,
                momentum_target=target,
                adjustment="downward_bias",
            )
        elif 0.4 < current_price < 0.6:
            # Near 50/50 - add small mean reversion component
            mean_reversion = (0.5 - current_price) * 0.03  # 3% pull toward 0.5
            target = target + mean_reversion
            logger.debug(
                "momentum_mean_reversion_adjustment",
                current_price=current_price,
                momentum_target=target,
                adjustment=mean_reversion,
            )
        
        # Clamp to valid range
        return max(0.01, min(0.99, target))
    
    def _calculate_confidence(self, features) -> float:
        """Calculate confidence in momentum signal.
        
        Args:
            features: Extracted features.
        
        Returns:
            Confidence score (0-1).
        """
        confidence = 0.5  # Base confidence
        
        # Boost for strong momentum
        if features.momentum_strength is not None:
            confidence += min(0.2, abs(features.momentum_strength) * 5)
        
        # Boost for consistent momentum
        if features.momentum_consistency is not None:
            confidence += (features.momentum_consistency - 0.5) * 0.4
        
        # Boost for volume confirmation
        if features.volume_spike is not None and features.volume_spike > 2.0:
            confidence += 0.1
        
        # Boost for low volatility (more predictable)
        if features.price_volatility is not None and features.price_volatility < 0.05:
            confidence += 0.1
        
        # Penalty for close to expiry (less time for momentum to play out)
        if features.time_to_close_hours is not None and features.time_to_close_hours < 12:
            confidence *= 0.9
        
        return min(1.0, confidence)
