"""
Value-Based Market Selection Strategy.

Implements value investing principles for prediction markets:
- Identifies markets where price < estimated true probability
- Uses margin of safety threshold
- Estimates true probability from historical patterns and market fundamentals
- Only generates signals when clear edge exists
"""

from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from typing import Optional

from polytrader.core.threshold_config import get_threshold_config

import pandas as pd

from polytrader.core.logging import get_logger
from polytrader.core.models import Signal
from polytrader.core.threshold_config import get_threshold_config
from polytrader.core.types import SignalDirection
from polytrader.risk.polymarket.edge_calculator import EdgeCalculator, EdgeCalculation
from polytrader.risk.polymarket.enhanced_edge_calculator import EnhancedEdgeCalculator
from polytrader.risk.polymarket.edge_estimation_models import EdgeContext
from polytrader.signals.polymarket.strategies.base_strategy import BaseStrategy
from polytrader.signals.polymarket.strategies.market_data import MarketData
from polytrader.signals.polymarket.strategies.strategy_context import StrategyContext
from polytrader.signals.polymarket.strategies.strategy_result import StrategyResult
from polytrader.signals.polymarket.strategies.orderbook_integration_mixin import OrderbookIntegrationMixin
from polytrader.ml.category_priors import CategoryPriorCalculator
from polytrader.ml.features import FeatureExtractor

logger = get_logger(__name__)


class ValueBasedMarketSelection(BaseStrategy, OrderbookIntegrationMixin):
    """Value-based market selection strategy.
    
    This strategy identifies mispriced markets by comparing market price
    to estimated true probability. It uses a margin of safety approach
    similar to value investing.
    
    Strategy Logic:
    1. Estimate true probability from historical data and market fundamentals
    2. Compare to current market price
    3. Generate LONG signal if price < (true_prob * margin_of_safety_factor)
    4. Only signal if edge exceeds minimum threshold
    
    Example:
        ```python
        strategy = ValueBasedMarketSelection(
            margin_of_safety=0.2,
            min_edge_threshold=0.05,
            min_confidence=0.7,
        )
        
        result = strategy.analyze(market, market_data, context)
        ```
    """

    def __init__(
        self,
        margin_of_safety: Optional[float] = None,
        min_edge_threshold: Optional[float] = None,
        min_confidence: Optional[float] = None,
        min_liquidity: Optional[Decimal] = None,
        lookback_period: int = 20,
        use_category_priors: bool = True,
        use_config_thresholds: bool = True,
    ):
        """Initialize value-based market selection strategy.
        
        Args:
            margin_of_safety: Minimum discount required (e.g., 0.2 = 20% discount). If None, uses config.
            min_edge_threshold: Minimum edge percentage to consider. If None, uses config.
            min_confidence: Minimum confidence in probability estimate. If None, uses config.
            min_liquidity: Minimum market liquidity in USD. If None, uses config.
            lookback_period: Period for historical analysis (default 20 bars).
            use_category_priors: Whether to use category priors for Bayesian estimation (default True).
            use_config_thresholds: Use thresholds from config file (default: True).
        """
        # Load thresholds from config if not provided
        if use_config_thresholds:
            threshold_config = get_threshold_config()
            strategy_name = "value_based_market_selection"
            
            if min_edge_threshold is None:
                min_edge_threshold = threshold_config.get_strategy(strategy_name, "min_edge_threshold")
            if min_confidence is None:
                min_confidence = threshold_config.get_strategy(strategy_name, "min_confidence")
            if min_liquidity is None:
                min_liquidity = threshold_config.get_strategy(strategy_name, "min_liquidity")
                if isinstance(min_liquidity, (int, float)):
                    min_liquidity = Decimal(str(min_liquidity))
            if margin_of_safety is None:
                margin_of_safety = threshold_config.get_strategy(strategy_name, "margin_of_safety", 0.2)
        else:
            # Use defaults if config not used
            if min_edge_threshold is None:
                min_edge_threshold = 0.05
            if min_confidence is None:
                min_confidence = 0.7
            if min_liquidity is None:
                min_liquidity = Decimal("10000")
            if margin_of_safety is None:
                margin_of_safety = 0.2
        
        self.margin_of_safety = margin_of_safety
        self.min_edge_threshold = min_edge_threshold
        self.min_confidence = min_confidence
        self.min_liquidity = min_liquidity
        self.lookback_period = lookback_period
        self.use_category_priors = use_category_priors
        self.edge_calculator = EdgeCalculator(min_edge_threshold=min_edge_threshold)
        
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
        
        # Initialize category prior calculator if enabled
        if self.use_category_priors:
            try:
                self.prior_calculator = CategoryPriorCalculator()
            except Exception as e:
                logger.warning(
                    "failed_to_initialize_prior_calculator",
                    error=str(e),
                    fallback="disabled",
                )
                self.use_category_priors = False
                self.prior_calculator = None
        else:
            self.prior_calculator = None
        
        # Initialize feature extractor
        self.feature_extractor = FeatureExtractor(lookback_period=lookback_period)
        
        # Initialize orderbook analyzer
        self.init_orderbook_analyzer()

    @property
    def name(self) -> str:
        """Strategy name."""
        return "value_based_market_selection"

    @property
    def version(self) -> str:
        """Strategy version."""
        return "1.0.0"

    def _estimate_true_probability(
        self,
        market_data: MarketData,
        current_price: float,
    ) -> tuple[float, float]:
        """Estimate true probability from available data.
        
        Uses multiple heuristics:
        1. Category prior (if available) - Bayesian base rate
        2. Historical price mean (if sufficient data)
        3. Price momentum (trending toward resolution)
        4. Market fundamentals (category, volume patterns)
        
        Args:
            market_data: Market data container.
            current_price: Current market price.
        
        Returns:
            Tuple of (estimated_probability, confidence).
            Confidence is 0.0 to 1.0 indicating how confident we are in the estimate.
        """
        confidence = 0.0
        estimated_prob = current_price  # Default to market price
        
        # Baseline confidence: Even without data, we have some confidence in market price
        # Market price itself is information (efficient market hypothesis)
        baseline_confidence = 0.15  # 15% baseline confidence in market price
        confidence += baseline_confidence
        
        # NEW: Get category prior if available
        category_prior = None
        if self.use_category_priors and self.prior_calculator and market_data.market.category:
            try:
                category_prior = self.prior_calculator.get_prior(market_data.market.category)
                # Start with category prior as baseline
                estimated_prob = category_prior.prior_probability
                confidence += category_prior.confidence * 0.3  # 30% weight to prior
                
                logger.debug(
                    "using_category_prior",
                    category=market_data.market.category,
                    prior=category_prior.prior_probability,
                    prior_confidence=category_prior.confidence,
                    sample_size=category_prior.sample_size,
                )
            except Exception as e:
                logger.debug(
                    "failed_to_get_category_prior",
                    category=market_data.market.category,
                    error=str(e),
                )
        
        # Extract features for enhanced estimation
        try:
            features = self.feature_extractor.extract(
                market=market_data.market,
                market_data=market_data,
                current_price=current_price,
            )
        except Exception as e:
            logger.warning(
                "feature_extraction_failed",
                error=str(e),
                market_id=market_data.market.id,
            )
            features = None
        
        # Enhanced Heuristic 1: Historical price mean (25% weight)
        # FIX 1: Lower threshold from 20 to 5 bars to use available data
        if market_data.ohlcv is not None and len(market_data.ohlcv) > 0:
            if "close" in market_data.ohlcv.columns:
                prices = market_data.ohlcv["close"].dropna()
                
                # FIX: Lower threshold from self.lookback_period (20) to 5 bars
                if len(prices) >= 5:
                    # Use mean of available prices (up to lookback_period)
                    recent_prices = prices.tail(min(self.lookback_period, len(prices)))
                    mean_price = float(recent_prices.mean())
                    
                    # Weight based on actual data available (not fixed 30%)
                    data_weight = min(0.3, len(prices) / 100.0)  # Max 30% weight
                    estimated_prob = (1.0 - data_weight) * estimated_prob + data_weight * mean_price
                    confidence += min(0.25, len(prices) / 100.0)  # Up to 25% confidence
                    
                    logger.debug(
                        "historical_mean_applied",
                        bars_available=len(prices),
                        mean_price=mean_price,
                        weight=data_weight,
                        adjusted_prob=estimated_prob,
                    )
        
        # Enhanced Heuristic 2: Momentum-based adjustment (20% weight)
        if features and features.momentum_strength is not None:
            # Strong positive momentum -> increase probability
            # Strong negative momentum -> decrease probability
            momentum_adjustment = features.momentum_strength * 0.5
            
            # Apply momentum consistency as a confidence multiplier
            if features.momentum_consistency is not None and features.momentum_consistency > 0.7:
                momentum_adjustment *= features.momentum_consistency
            
            estimated_prob += momentum_adjustment
            confidence += 0.2  # 20% weight to momentum
            
            logger.debug(
                "applied_momentum_adjustment",
                momentum_strength=features.momentum_strength,
                momentum_consistency=features.momentum_consistency,
                adjustment=momentum_adjustment,
            )
        
        # Enhanced Heuristic 3: Volume trend (15% weight)
        if features and features.volume_trend is not None:
            # Increasing volume with rising price -> bullish signal
            # Increasing volume with falling price -> bearish signal
            if market_data.ohlcv is not None and "close" in market_data.ohlcv.columns:
                prices = market_data.ohlcv["close"].dropna()
                if len(prices) >= 2:
                    price_direction = 1 if prices.iloc[-1] > prices.iloc[-2] else -1
                    volume_signal = features.volume_trend * price_direction * 0.05
                    estimated_prob += volume_signal
                    confidence += 0.15  # 15% weight to volume
        
        # Heuristic 4: Market fundamentals
        # FIX 2: Always apply market fundamentals (remove liquidity check)
        market = market_data.market
        
        # Apply price-level adjustments based on mean reversion principles
        # Very low prices tend to regress upward, very high prices downward
        if current_price < 0.2:
            # Very low price - likely undervalued (regression to mean)
            estimated_prob = max(estimated_prob, current_price * 1.15)  # 15% upward
            confidence += 0.05
            logger.debug(
                "low_price_adjustment",
                price=current_price,
                adjusted=estimated_prob,
            )
        elif current_price > 0.8:
            # Very high price - likely overvalued
            estimated_prob = min(estimated_prob, current_price * 0.92)  # 8% downward
            confidence += 0.05
            logger.debug(
                "high_price_adjustment",
                price=current_price,
                adjusted=estimated_prob,
            )
        elif 0.4 < current_price < 0.6:
            # Near 50/50 - add small mean reversion adjustment
            mean_reversion = (0.5 - current_price) * 0.05  # Pull toward 0.5
            estimated_prob = estimated_prob + mean_reversion
            confidence += 0.03
            logger.debug(
                "mean_reversion_adjustment",
                price=current_price,
                adjustment=mean_reversion,
                adjusted=estimated_prob,
            )
        
        # Apply Bayesian shrinkage if we have both estimate and prior
        if category_prior and self.use_category_priors:
            # Blend strategy estimate with category prior
            # Alpha determined by prior confidence (higher confidence = more prior weight)
            estimated_prob = self.prior_calculator.adjust_probability(
                strategy_prob=estimated_prob,
                category=market_data.market.category,
            )
            
            logger.debug(
                "applied_bayesian_shrinkage",
                original=estimated_prob,
                adjusted=estimated_prob,
                category=market_data.market.category,
            )
        
        # Data-driven confidence adjustments based on available features
        if features:
            # Bonus confidence for high data quality
            if features.price_volatility is not None and features.price_volatility < 0.05:
                # Low volatility = more predictable = higher confidence
                confidence *= 1.1
            
            # Penalty for high volatility (uncertain outcome)
            if features.price_volatility is not None and features.price_volatility > 0.15:
                confidence *= 0.9
            
            # Bonus for consistent momentum
            if features.momentum_consistency is not None and features.momentum_consistency > 0.8:
                confidence *= 1.05
            
            # Penalty for close to expiry without clear winner (high uncertainty)
            if features.time_to_close_hours is not None and features.time_to_close_hours < 6:
                if 0.3 < current_price < 0.7:  # Still uncertain
                    confidence *= 0.8
            
            # Bonus for high liquidity (more efficient pricing)
            if features.liquidity_tier == "high":
                confidence *= 1.1
            
            # Penalty for low liquidity (less reliable pricing)
            elif features.liquidity_tier == "low":
                confidence *= 0.9
            
            # Bonus for large margin to second place (clear favorite)
            if features.margin_to_second is not None and features.margin_to_second > 0.3:
                confidence *= 1.1
        
        # FIX 3: Add fallback when ALL adjustments fail
        # If estimated_prob still equals market price, apply conservative mean reversion
        if abs(estimated_prob - current_price) < 0.001:
            # No adjustments worked - apply conservative mean reversion
            # Assumption: Prices tend to regress toward 0.5 (no information)
            mean_reversion_strength = 0.02  # 2% pull toward 0.5
            estimated_prob = current_price + (0.5 - current_price) * mean_reversion_strength
            confidence = max(0.1, confidence)  # Ensure at least 10% confidence (fallback)
            logger.debug(
                "using_fallback_adjustment",
                market_id=market.id if market else None,
                original_price=current_price,
                adjusted_prob=estimated_prob,
                reason="All primary adjustments failed, using mean reversion fallback",
                data_available={
                    "has_category_prior": category_prior is not None,
                    "has_ohlcv": market_data.ohlcv is not None and len(market_data.ohlcv) > 0 if market_data.ohlcv is not None else False,
                    "has_features": features is not None,
                    "ohlcv_bars": len(market_data.ohlcv) if market_data.ohlcv is not None else 0,
                }
            )
        
        # Normalize probability to [0, 1]
        estimated_prob = max(0.01, min(0.99, estimated_prob))
        
        # Normalize confidence to [0, 1]
        confidence = max(0.0, min(1.0, confidence))
        
        logger.debug(
            "probability_estimation_complete",
            estimated_prob=estimated_prob,
            confidence=confidence,
            category=market_data.market.category if market_data.market else None,
            features_used=features is not None,
        )
        
        return estimated_prob, confidence

    def analyze(
        self,
        market,
        market_data: MarketData,
        context: StrategyContext,
    ) -> StrategyResult:
        """Analyze market and generate value-based signals.
        
        Args:
            market: Market to analyze.
            market_data: Market data (should contain OHLCV and outcomes).
            context: Strategy context.
        
        Returns:
            Strategy result with signals if value opportunity detected.
        """
        signals = []
        confidence = 0.0

        logger.debug(
            "strategy_analysis_started",
            strategy=self.name,
            market_id=market.id,
            has_outcomes=market_data.all_outcomes is not None and len(market_data.all_outcomes) > 0,
            has_ohlcv=market_data.ohlcv is not None and len(market_data.ohlcv) > 0 if market_data.ohlcv is not None else False,
            ohlcv_bars=len(market_data.ohlcv) if market_data.ohlcv is not None else 0,
        )

        # Check if we have outcomes
        if not market_data.all_outcomes or len(market_data.all_outcomes) == 0:
            logger.debug(
                "no_outcomes",
                market_id=market.id,
                strategy=self.name,
            )
            return StrategyResult(
                strategy_name=self.name,
                signals=[],
                confidence=0.0,
                market_conditions={"error": "no_outcomes"},
                metadata={},
                timestamp=datetime.utcnow(),
            )

        # Get primary outcome (first outcome)
        primary_outcome = market_data.all_outcomes[0]
        
        # Get current price from outcome, with fallback to OHLCV
        current_price = None
        if primary_outcome.price and 0 < float(primary_outcome.price) < 1:
            current_price = float(primary_outcome.price)
        elif market_data.ohlcv is not None and len(market_data.ohlcv) > 0:
            # Fallback: use latest OHLCV close price
            if "close" in market_data.ohlcv.columns:
                latest_close = market_data.ohlcv["close"].iloc[-1]
                if 0 < latest_close < 1:
                    current_price = float(latest_close)
                    logger.debug(
                        "using_ohlcv_price_fallback",
                        market_id=market.id,
                        outcome_id=primary_outcome.id,
                        ohlcv_price=current_price,
                    )
        
        logger.debug(
            "price_check",
            market_id=market.id,
            outcome_id=primary_outcome.id,
            outcome_price=float(primary_outcome.price) if primary_outcome.price else None,
            current_price=current_price,
            price_valid=current_price is not None and 0 < current_price < 1,
        )
        
        if current_price is None or current_price <= 0 or current_price >= 1:
            logger.debug(
                "invalid_price",
                market_id=market.id,
                outcome_price=float(primary_outcome.price) if primary_outcome.price else None,
                has_ohlcv=market_data.ohlcv is not None and len(market_data.ohlcv) > 0,
            )
            return StrategyResult(
                strategy_name=self.name,
                signals=[],
                confidence=0.0,
                market_conditions={"error": "invalid_price"},
                metadata={"price": str(primary_outcome.price) if primary_outcome.price else "None"},
                timestamp=datetime.utcnow(),
            )

        # Check liquidity (allow if None/0 for testing, but log warning)
        market_liquidity = float(market.liquidity) if market.liquidity else 0.0
        logger.debug(
            "liquidity_check",
            market_id=market.id,
            market_liquidity=market_liquidity,
            min_liquidity=float(self.min_liquidity),
            passes=market_liquidity >= float(self.min_liquidity),
        )
        
        # Only reject if liquidity is explicitly set and below threshold
        # Allow None/0 liquidity for testing (may be data collection issue)
        if market.liquidity is not None and market.liquidity < self.min_liquidity:
            logger.debug(
                "insufficient_liquidity",
                market_id=market.id,
                liquidity=market_liquidity,
                min_liquidity=float(self.min_liquidity),
                shortfall=float(self.min_liquidity) - market_liquidity,
            )
            return StrategyResult(
                strategy_name=self.name,
                signals=[],
                confidence=0.0,
                market_conditions={"liquidity": "insufficient"},
                metadata={"liquidity": str(market.liquidity)},
                timestamp=datetime.utcnow(),
            )
        
        # Warn if liquidity is 0/None but allow to continue
        if market_liquidity == 0:
            logger.debug(
                "zero_liquidity_warning",
                market_id=market.id,
                message="Market has zero liquidity, proceeding anyway for testing",
            )

        # Estimate true probability
        logger.debug(
            "estimating_true_probability",
            market_id=market.id,
            current_price=current_price,
            use_category_priors=self.use_category_priors,
            has_ohlcv=market_data.ohlcv is not None and len(market_data.ohlcv) > 0 if market_data.ohlcv is not None else False,
        )
        
        estimated_prob, prob_confidence = self._estimate_true_probability(
            market_data,
            current_price,
        )

        logger.debug(
            "probability_estimated",
            market_id=market.id,
            estimated_prob=estimated_prob,
            prob_confidence=prob_confidence,
            min_confidence=self.min_confidence,
            confidence_passes=prob_confidence >= self.min_confidence,
        )

        # Check if we have sufficient confidence in our estimate
        if prob_confidence < self.min_confidence:
            logger.debug(
                "low_confidence",
                market_id=market.id,
                confidence=prob_confidence,
                min_confidence=self.min_confidence,
                shortfall=self.min_confidence - prob_confidence,
            )
            return StrategyResult(
                strategy_name=self.name,
                signals=[],
                confidence=0.0,
                market_conditions={"confidence": "low"},
                metadata={
                    "estimated_prob": str(estimated_prob),
                    "confidence": str(prob_confidence),
                },
                timestamp=datetime.utcnow(),
            )

        # Calculate edge
        logger.debug(
            "calculating_edge",
            market_id=market.id,
            estimated_prob=estimated_prob,
            market_price=current_price,
            min_edge_threshold=self.min_edge_threshold,
        )
        
        edge_calc = self.edge_calculator.calculate_edge(
            strategy_probability=estimated_prob,
            market_price=Decimal(str(current_price)),
            direction=SignalDirection.LONG,
            min_edge_threshold=self.min_edge_threshold,
        )

        logger.debug(
            "edge_calculated",
            market_id=market.id,
            edge=edge_calc.edge,
            edge_pct=edge_calc.edge_percentage,
            is_value_bet=edge_calc.is_value_bet,
            min_edge_threshold=self.min_edge_threshold,
        )

        # Check if this is a value bet
        if not edge_calc.is_value_bet:
            logger.debug(
                "not_value_bet",
                market_id=market.id,
                edge=edge_calc.edge,
                edge_pct=edge_calc.edge_percentage,
                min_edge_threshold=self.min_edge_threshold,
                shortfall=self.min_edge_threshold - abs(edge_calc.edge_percentage) if edge_calc.edge_percentage else self.min_edge_threshold,
            )
            return StrategyResult(
                strategy_name=self.name,
                signals=[],
                confidence=0.0,
                market_conditions={"edge": "insufficient"},
                metadata={
                    "estimated_prob": str(estimated_prob),
                    "market_price": str(current_price),
                    "edge": str(edge_calc.edge),
                    "edge_pct": str(edge_calc.edge_percentage),
                },
                timestamp=datetime.utcnow(),
            )

        # Apply margin of safety: price must be < (true_prob * (1 - margin_of_safety))
        # e.g., if margin_of_safety=0.2, price must be < 0.8 * true_prob
        safety_threshold = estimated_prob * (1.0 - self.margin_of_safety)
        
        logger.debug(
            "margin_of_safety_check",
            market_id=market.id,
            price=current_price,
            estimated_prob=estimated_prob,
            margin_of_safety=self.margin_of_safety,
            safety_threshold=safety_threshold,
            passes=current_price < safety_threshold,
        )
        
        if current_price >= safety_threshold:
            logger.debug(
                "margin_of_safety_not_met",
                market_id=market.id,
                price=current_price,
                threshold=safety_threshold,
                shortfall=current_price - safety_threshold,
            )
            return StrategyResult(
                strategy_name=self.name,
                signals=[],
                confidence=0.0,
                market_conditions={"margin_of_safety": "not_met"},
                metadata={
                    "price": str(current_price),
                    "threshold": str(safety_threshold),
                },
                timestamp=datetime.utcnow(),
            )

        # Generate LONG signal (buying undervalued outcome)
        signal_strength = min(1.0, abs(edge_calc.edge_percentage) / 20.0)  # Scale to [0, 1]
        confidence = min(1.0, prob_confidence * signal_strength)

        signal = Signal(
            market_id=market.id,
            outcome_id=primary_outcome.id,  # Use actual outcome ID!
            direction=SignalDirection.LONG,
            strength=signal_strength,
            source=self.name,
            metadata={
                "estimated_prob": str(estimated_prob),
                "market_price": str(current_price),
                "edge": str(edge_calc.edge),
                "edge_pct": str(edge_calc.edge_percentage),
                "expected_value": str(edge_calc.expected_value),
                "margin_of_safety": str(self.margin_of_safety),
            },
        )

        signals.append(signal)

        logger.info(
            "value_signal_generated",
            market_id=market.id,
            outcome_id=primary_outcome.id,
            estimated_prob=estimated_prob,
            market_price=current_price,
            edge=edge_calc.edge_percentage,
            confidence=confidence,
        )

        return StrategyResult(
            strategy_name=self.name,
            signals=signals,
            confidence=confidence,
            market_conditions={
                "condition": "undervalued",
                "edge_pct": edge_calc.edge_percentage,
                "margin_of_safety": self.margin_of_safety,
            },
            metadata={
                "estimated_prob": str(estimated_prob),
                "market_price": str(current_price),
                "edge": str(edge_calc.edge),
                "edge_pct": str(edge_calc.edge_percentage),
                "expected_value": str(edge_calc.expected_value),
                "prob_confidence": str(prob_confidence),
                "margin_of_safety": str(self.margin_of_safety),
            },
            timestamp=datetime.utcnow(),
        )
