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

import pandas as pd

from polytrader.core.logging import get_logger
from polytrader.core.models import Signal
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
        margin_of_safety: float = 0.2,
        min_edge_threshold: float = 0.05,
        min_confidence: float = 0.7,
        min_liquidity: Decimal = Decimal("10000"),
        lookback_period: int = 20,
        use_category_priors: bool = True,
    ):
        """Initialize value-based market selection strategy.
        
        Args:
            margin_of_safety: Minimum discount required (e.g., 0.2 = 20% discount).
            min_edge_threshold: Minimum edge percentage to consider (default 5%).
            min_confidence: Minimum confidence in probability estimate (default 0.7).
            min_liquidity: Minimum market liquidity in USD (default $10k).
            lookback_period: Period for historical analysis (default 20 bars).
            use_category_priors: Whether to use category priors for Bayesian estimation (default True).
        """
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
        if market_data.ohlcv is not None and len(market_data.ohlcv) > 0:
            if "close" in market_data.ohlcv.columns:
                prices = market_data.ohlcv["close"].dropna()
                
                if len(prices) >= self.lookback_period:
                    # Use mean of recent prices as baseline
                    recent_prices = prices.tail(self.lookback_period)
                    mean_price = float(recent_prices.mean())
                    
                    # Weight: more data = higher confidence
                    data_confidence = min(1.0, len(prices) / 100.0)
                    
                    # Blend with current estimate
                    estimated_prob = 0.7 * estimated_prob + 0.3 * mean_price
                    confidence += data_confidence * 0.25  # 25% weight to historical mean
        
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
        market = market_data.market
        
        # Higher volume/liquidity markets tend to be more efficient
        # Lower volume markets might have more mispricing opportunities
        if market.liquidity and market.liquidity >= self.min_liquidity:
            # Sufficient liquidity - market is likely more efficient
            # Slight adjustment: if price is very low/high, might be mispriced
            if current_price < 0.3:
                # Very low price - might be undervalued
                estimated_prob = max(estimated_prob, current_price * 1.2)
                confidence += 0.1
            elif current_price > 0.7:
                # Very high price - might be overvalued
                estimated_prob = min(estimated_prob, current_price * 0.9)
                confidence += 0.1
        else:
            # Low liquidity - higher chance of mispricing
            confidence += 0.1
        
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
        
        # Get current price from outcome
        current_price = float(primary_outcome.price)
        
        if current_price <= 0 or current_price >= 1:
            return StrategyResult(
                strategy_name=self.name,
                signals=[],
                confidence=0.0,
                market_conditions={"error": "invalid_price"},
                metadata={"price": str(current_price)},
                timestamp=datetime.utcnow(),
            )

        # Check liquidity
        if market.liquidity and market.liquidity < self.min_liquidity:
            logger.debug(
                "insufficient_liquidity",
                market_id=market.id,
                liquidity=float(market.liquidity),
                min_liquidity=float(self.min_liquidity),
            )
            return StrategyResult(
                strategy_name=self.name,
                signals=[],
                confidence=0.0,
                market_conditions={"liquidity": "insufficient"},
                metadata={"liquidity": str(market.liquidity)},
                timestamp=datetime.utcnow(),
            )

        # Estimate true probability
        estimated_prob, prob_confidence = self._estimate_true_probability(
            market_data,
            current_price,
        )

        # Check if we have sufficient confidence in our estimate
        if prob_confidence < self.min_confidence:
            logger.debug(
                "low_confidence",
                market_id=market.id,
                confidence=prob_confidence,
                min_confidence=self.min_confidence,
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
        edge_calc = self.edge_calculator.calculate_edge(
            strategy_probability=estimated_prob,
            market_price=Decimal(str(current_price)),
            direction=SignalDirection.LONG,
            min_edge_threshold=self.min_edge_threshold,
        )

        # Check if this is a value bet
        if not edge_calc.is_value_bet:
            logger.debug(
                "not_value_bet",
                market_id=market.id,
                edge=edge_calc.edge,
                edge_pct=edge_calc.edge_percentage,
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
        
        if current_price >= safety_threshold:
            logger.debug(
                "margin_of_safety_not_met",
                market_id=market.id,
                price=current_price,
                threshold=safety_threshold,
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
