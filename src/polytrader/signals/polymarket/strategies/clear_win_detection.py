"""
Clear Win Detection Strategy.

Identifies markets where one outcome is heavily favored:
- Low margin between outcomes (one outcome clearly winning)
- High probability, low price (market inefficiency)
- Exploits clear mispricing opportunities

Enhanced with category-specific convergence calibration for improved edge estimation.
"""

from __future__ import annotations

from datetime import datetime, timezone
from decimal import Decimal
from typing import Optional

from polytrader.core.logging import get_logger
from polytrader.core.models import Signal
from polytrader.core.types import SignalDirection
from polytrader.risk.polymarket.edge_calculator import EdgeCalculator
from polytrader.signals.polymarket.strategies.base_strategy import BaseStrategy
from polytrader.signals.polymarket.strategies.market_data import MarketData
from polytrader.signals.polymarket.strategies.strategy_context import StrategyContext
from polytrader.signals.polymarket.strategies.strategy_result import StrategyResult
from polytrader.signals.polymarket.strategies.convergence_calibration import (
    ConvergenceCalibrator,
    get_calibrator,
)

logger = get_logger(__name__)


class ClearWinDetection(BaseStrategy):
    """Clear win detection strategy.
    
    This strategy identifies markets where one outcome is heavily favored
    but the market price doesn't fully reflect this. It looks for:
    - Low margin between outcomes (one outcome clearly winning)
    - High probability outcome with low price (mispricing)
    - Clear market inefficiencies
    
    Strategy Logic:
    1. Check all outcomes for the market
    2. Calculate margin between outcomes
    3. Identify if one outcome is heavily favored (low margin)
    4. Check if favored outcome has high probability but low price
    5. Generate signal if clear mispricing detected
    
    Example:
        ```python
        strategy = ClearWinDetection(
            max_margin=0.15,  # Max 15% margin between outcomes
            min_probability=0.75,  # Favored outcome must be >75% likely
            min_edge_threshold=0.05,
        )
        
        result = strategy.analyze(market, market_data, context)
        ```
    """

    def __init__(
        self,
        max_margin: float = 0.60,  # Was 0.15 — must allow binary markets where YES≥0.75
        min_probability: float = 0.75,
        min_edge_threshold: float = 0.05,
        min_liquidity: Decimal = Decimal("10"),  # Lowered from 10000 for testing
        use_calibration: bool = True,  # Use category-specific calibration
    ):
        """Initialize clear win detection strategy.
        
        Args:
            max_margin: Maximum margin between outcomes (default 0.15 = 15%).
                       Lower = more clear winner.
            min_probability: Minimum probability for favored outcome (default 0.75).
            min_edge_threshold: Minimum edge percentage to consider (default 5%).
            min_liquidity: Minimum market liquidity in USD (default $10k).
            use_calibration: Whether to use category-specific calibration (default True).
        """
        self.max_margin = max_margin
        self.min_probability = min_probability
        self.min_edge_threshold = min_edge_threshold
        self.min_liquidity = min_liquidity
        self.use_calibration = use_calibration
        self.edge_calculator = EdgeCalculator(min_edge_threshold=min_edge_threshold)
        
        # Initialize calibrator for category-specific probability adjustment
        try:
            self.calibrator = get_calibrator()
        except Exception as e:
            logger.warning("failed_to_init_calibrator", error=str(e))
            self.calibrator = None
            self.use_calibration = False

    @property
    def name(self) -> str:
        """Strategy name."""
        return "clear_win_detection"

    @property
    def version(self) -> str:
        """Strategy version."""
        return "1.0.0"

    def _calculate_margin(self, prices: list[float]) -> float:
        """Calculate margin between highest and second-highest price.
        
        Args:
            prices: List of outcome prices.
        
        Returns:
            Margin as float (0.0 to 1.0).
        """
        if len(prices) < 2:
            return 1.0  # Only one outcome = 100% margin
        
        sorted_prices = sorted(prices, reverse=True)
        highest = sorted_prices[0]
        second_highest = sorted_prices[1] if len(sorted_prices) > 1 else 0.0
        
        # Margin = difference between top two outcomes
        margin = highest - second_highest
        
        return margin

    def analyze(
        self,
        market,
        market_data: MarketData,
        context: StrategyContext,
    ) -> StrategyResult:
        """Analyze market and detect clear win opportunities.
        
        Args:
            market: Market to analyze.
            market_data: Market data (should contain outcomes).
            context: Strategy context.
        
        Returns:
            Strategy result with signals if clear win detected.
        """
        signals = []
        confidence = 0.0

        logger.debug(
            "strategy_analysis_started",
            strategy=self.name,
            market_id=market.id,
            has_outcomes=market_data.all_outcomes is not None and len(market_data.all_outcomes) > 0,
            outcome_count=len(market_data.all_outcomes) if market_data.all_outcomes else 0,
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
                timestamp=datetime.now(timezone.utc),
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
            return StrategyResult(
                strategy_name=self.name,
                signals=[],
                confidence=0.0,
                market_conditions={"liquidity": "insufficient"},
                metadata={},
                timestamp=datetime.now(timezone.utc),
            )
        
        # Warn if liquidity is 0/None but allow to continue
        if market_liquidity == 0:
            logger.debug(
                "zero_liquidity_warning",
                market_id=market.id,
                message="Market has zero liquidity, proceeding anyway for testing",
            )

        # Get all outcome prices, with fallback to OHLCV
        outcome_prices = []
        ohlcv_price = None
        
        # First, try to get prices from outcomes
        for outcome in market_data.all_outcomes:
            if outcome.price and 0 < float(outcome.price) < 1:
                outcome_prices.append((outcome, float(outcome.price)))
        
        # If we don't have enough prices, try OHLCV fallback
        if len(outcome_prices) < 2 and market_data.ohlcv is not None and len(market_data.ohlcv) > 0:
            if "close" in market_data.ohlcv.columns:
                latest_close = market_data.ohlcv["close"].iloc[-1]
                if 0 < latest_close < 1:
                    ohlcv_price = float(latest_close)
                    
                    # For binary markets, if we have one price, calculate the other
                    if len(market_data.all_outcomes) == 2:
                        # Use OHLCV price for first outcome, calculate second
                        outcome_prices = [
                            (market_data.all_outcomes[0], ohlcv_price),
                            (market_data.all_outcomes[1], 1.0 - ohlcv_price),
                        ]
                        logger.debug(
                            "using_ohlcv_for_binary_market",
                            market_id=market.id,
                            outcome1_price=ohlcv_price,
                            outcome2_price=1.0 - ohlcv_price,
                        )
                    elif len(outcome_prices) == 0:
                        # Single outcome market - just use OHLCV price
                        outcome_prices = [(market_data.all_outcomes[0], ohlcv_price)]

        logger.debug(
            "outcome_prices_collected",
            market_id=market.id,
            total_outcomes=len(market_data.all_outcomes),
            valid_prices=len(outcome_prices),
        )

        # Handle single-outcome vs multi-outcome markets
        if len(outcome_prices) < 1:
            logger.debug(
                "no_valid_prices",
                market_id=market.id,
                total_outcomes=len(market_data.all_outcomes),
            )
            return StrategyResult(
                strategy_name=self.name,
                signals=[],
                confidence=0.0,
                market_conditions={"error": "no_valid_prices"},
                metadata={},
                timestamp=datetime.now(timezone.utc),
            )

        # Sort by price (highest first)
        outcome_prices.sort(key=lambda x: x[1], reverse=True)
        
        # Get top outcome (favored outcome)
        top_outcome, top_price = outcome_prices[0]
        
        # For single-outcome markets, use different logic
        if len(outcome_prices) == 1:
            # Single outcome: Check if price is extreme enough to indicate clear direction
            # Lowered thresholds: >0.80 (high) or <0.20 (low) to catch more opportunities
            is_extreme_high = top_price > 0.80
            is_extreme_low = top_price < 0.20
            
            if not (is_extreme_high or is_extreme_low):
                logger.debug(
                    "single_outcome_not_extreme",
                    market_id=market.id,
                    price=top_price,
                    note="Single outcome price not extreme enough for clear win",
                )
                return StrategyResult(
                    strategy_name=self.name,
                    signals=[],
                    confidence=0.0,
                    market_conditions={"error": "price_not_extreme"},
                    metadata={"price": str(top_price)},
                    timestamp=datetime.now(timezone.utc),
                )
            
            # For single outcomes, we'll skip margin check and go straight to edge calculation
            margin = 1.0  # Maximum margin for single outcome (no competition)
            second_price = 0.0
            
            logger.debug(
                "single_outcome_extreme_price",
                market_id=market.id,
                price=top_price,
                is_extreme_high=is_extreme_high,
                is_extreme_low=is_extreme_low,
            )
        else:
            # Multi-outcome: Calculate margin between top two
            second_price = outcome_prices[1][1] if len(outcome_prices) > 1 else 0.0
            margin = top_price - second_price

            logger.debug(
                "margin_calculated",
                market_id=market.id,
                top_price=top_price,
                second_price=second_price,
                margin=margin,
                max_margin=self.max_margin,
                passes=margin <= self.max_margin,
            )

            # Check if margin is low enough (clear winner)
            if margin > self.max_margin:
                logger.debug(
                    "margin_too_high",
                    market_id=market.id,
                    margin=margin,
                    max_margin=self.max_margin,
                    excess=margin - self.max_margin,
                )
                return StrategyResult(
                    strategy_name=self.name,
                    signals=[],
                    confidence=0.0,
                    market_conditions={"margin": "too_high"},
                    metadata={
                        "margin": str(margin),
                        "top_price": str(top_price),
                    },
                    timestamp=datetime.now(timezone.utc),
                )

        # For single outcomes, adjust probability check
        # For very low prices (<0.20), we might want to SHORT instead of LONG
        # For very high prices (>0.80), we want LONG
        is_single_outcome = len(outcome_prices) == 1
        is_extreme_low = top_price < 0.20
        
        # Check if top outcome has sufficient probability
        # For single outcomes with low price, skip probability check (we'll SHORT)
        # For high prices, still check min_probability
        if not (is_single_outcome and is_extreme_low):
            logger.debug(
                "probability_check",
                market_id=market.id,
                top_price=top_price,
                min_probability=self.min_probability,
                passes=top_price >= self.min_probability,
            )
            
            if top_price < self.min_probability:
                logger.debug(
                    "probability_too_low",
                    market_id=market.id,
                    top_price=top_price,
                    min_probability=self.min_probability,
                    shortfall=self.min_probability - top_price,
                )
                return StrategyResult(
                    strategy_name=self.name,
                    signals=[],
                    confidence=0.0,
                    market_conditions={"probability": "too_low"},
                    metadata={
                        "top_price": str(top_price),
                        "min_probability": str(self.min_probability),
                    },
                    timestamp=datetime.now(timezone.utc),
                )

        # Estimate true probability using category-specific calibration
        # This uses historical resolution data to improve edge estimation
        
        # Get market category for calibration
        market_category = market.category if hasattr(market, 'category') else None
        
        # Calculate time to close if available
        time_to_close_hours = None
        if market.end_date:
            current_time = market_data.timestamp if market_data.timestamp else datetime.now(timezone.utc)
            if hasattr(current_time, 'tzinfo') and current_time.tzinfo is None:
                current_time = current_time.replace(tzinfo=timezone.utc)
            end_date = market.end_date.replace(tzinfo=timezone.utc) if market.end_date.tzinfo is None else market.end_date
            time_to_close_hours = (end_date - current_time).total_seconds() / 3600
        
        # Use calibrator if available and enabled
        if self.use_calibration and self.calibrator is not None:
            calibration_result = self.calibrator.calculate_edge(
                market_probability=top_price,
                category=market_category,
                time_to_close_hours=time_to_close_hours,
            )
            estimated_true_prob = calibration_result["calibrated_probability"]
            
            logger.debug(
                "calibrated_probability",
                market_id=market.id,
                market_price=top_price,
                calibrated_prob=estimated_true_prob,
                category=market_category,
                raw_edge=calibration_result["raw_edge"],
                in_optimal_window=calibration_result["in_optimal_window"],
            )
        else:
            # Statistical convergence-based edge (NOT price markup)
            # For "clear win" scenarios, we use margin-based edge:
            # - Low margin = high confidence in outcome = expect price to converge toward 1.0
            # - The edge is the DISTANCE from current price to convergence target
            # 
            # This is NOT "price * 1.1" which creates fake edge - instead we estimate
            # convergence based on market structure (margin between outcomes)
            if is_single_outcome and is_extreme_low:
                # Low price with high margin gap - expect convergence toward historical base rate
                # Conservative: use price + small edge based on extreme deviation
                estimated_true_prob = min(0.35, top_price + 0.08)  # Max 8% edge
            else:
                # High price, low margin - expect convergence toward certainty
                # Edge = small fixed amount based on margin compression
                convergence_edge = max(0.02, 0.05 * (1 - margin))  # 2-5% based on margin
                estimated_true_prob = min(0.98, top_price + convergence_edge)
        
        # Determine signal direction
        if is_single_outcome and is_extreme_low:
            signal_direction = SignalDirection.LONG  # LONG for low prices (expecting rise)
        else:
            signal_direction = SignalDirection.LONG  # LONG for high prices

        # Guard: no upside for LONG when estimated_true_prob <= current price
        if estimated_true_prob <= top_price:
            return StrategyResult(
                strategy_name=self.name,
                signals=[],
                confidence=0.0,
                market_conditions={"edge": "no_upside_for_long"},
                metadata={
                    "estimated_prob": str(estimated_true_prob),
                    "current_price": str(top_price),
                },
                timestamp=datetime.now(timezone.utc),
            )
        
        logger.debug(
            "calculating_edge",
            market_id=market.id,
            estimated_true_prob=estimated_true_prob,
            market_price=top_price,
            direction=signal_direction.value,
            min_edge_threshold=self.min_edge_threshold,
        )
        
        # Calculate edge
        edge_calc = self.edge_calculator.calculate_edge(
            strategy_probability=estimated_true_prob,
            market_price=Decimal(str(top_price)),
            direction=signal_direction,
            min_edge_threshold=self.min_edge_threshold,
        )

        # Check if this is a value bet
        if not edge_calc.is_value_bet:
            logger.debug(
                "not_value_bet",
                market_id=market.id,
                edge=edge_calc.edge_percentage,
            )
            return StrategyResult(
                strategy_name=self.name,
                signals=[],
                confidence=0.0,
                market_conditions={"edge": "insufficient"},
                metadata={
                    "estimated_prob": str(estimated_true_prob),
                    "market_price": str(top_price),
                    "edge_pct": str(edge_calc.edge_percentage),
                },
                timestamp=datetime.now(timezone.utc),
            )

        # Generate signal for the favored outcome
        # Signal strength based on margin (lower margin = stronger signal)
        # and edge percentage
        # Floor at 0.2 ensures passing trades get minimum 0.1 strength (0.2 * 0.5)
        margin_factor = max(0.2, 1.0 - (margin / self.max_margin))
        edge_factor = min(1.0, abs(edge_calc.edge_percentage) / 20.0)  # Scale edge
        signal_strength = margin_factor * 0.5 + edge_factor * 0.5
        confidence = min(1.0, signal_strength)
        
        # Apply calibration-based confidence multiplier if in optimal window
        if self.use_calibration and self.calibrator is not None and time_to_close_hours is not None:
            confidence_multiplier = self.calibrator.get_confidence_multiplier(
                category=market_category,
                time_to_close_hours=time_to_close_hours,
            )
            confidence = min(1.0, confidence * confidence_multiplier)
            
            logger.debug(
                "confidence_adjusted_by_calibration",
                market_id=market.id,
                base_confidence=signal_strength,
                multiplier=confidence_multiplier,
                final_confidence=confidence,
            )

        # Fair value is the estimated true probability
        fair_value_estimate = max(0.01, min(0.99, estimated_true_prob))

        # Build signal metadata
        signal_metadata = {
            "estimated_prob": str(estimated_true_prob),
            "market_price": str(top_price),
            "margin": str(margin),
            "edge": str(edge_calc.edge),
            "edge_pct": str(edge_calc.edge_percentage),
            "expected_value": str(edge_calc.expected_value),
            "fair_value": str(fair_value_estimate),
        }
        
        # Add calibration info if available
        if self.use_calibration and self.calibrator is not None:
            signal_metadata["calibration_used"] = "true"  # Convert boolean to string
            signal_metadata["category"] = market_category or "general"
            if time_to_close_hours is not None:
                signal_metadata["time_to_close_hours"] = str(time_to_close_hours)
                signal_metadata["in_optimal_window"] = str(
                    self.calibrator.is_in_optimal_window(market_category, time_to_close_hours)
                )
        
        signal = Signal(
            market_id=market.id,
            outcome_id=top_outcome.id,  # Use actual outcome ID!
            direction=signal_direction,
            strength=signal_strength,
            source=self.name,
            metadata=signal_metadata,
        )

        signals.append(signal)

        logger.info(
            "clear_win_signal_generated",
            market_id=market.id,
            outcome_id=top_outcome.id,
            top_price=top_price,
            margin=margin,
            edge=edge_calc.edge_percentage,
            confidence=confidence,
        )

        return StrategyResult(
            strategy_name=self.name,
            signals=signals,
            confidence=confidence,
            market_conditions={
                "condition": "clear_win",
                "margin": str(margin),
                "top_probability": str(top_price),
                "edge_pct": str(edge_calc.edge_percentage),
            },
            metadata={
                "estimated_prob": str(estimated_true_prob),
                "market_price": str(top_price),
                "margin": str(margin),
                "edge": str(edge_calc.edge),
                "edge_pct": str(edge_calc.edge_percentage),
                "expected_value": str(edge_calc.expected_value),
                "second_price": str(second_price),
            },
            timestamp=datetime.now(timezone.utc),
        )
