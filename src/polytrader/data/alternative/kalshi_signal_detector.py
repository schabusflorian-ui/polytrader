"""
Kalshi Signal Detector - Uses Kalshi prices as signals for Polymarket trades.

Detects when Kalshi prices suggest Polymarket is mispriced and generates
signal-based trading opportunities (avoiding Kalshi's 7% fees).
"""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
from enum import Enum
from typing import Optional
from datetime import datetime, timezone

from polytrader.core.logging import get_logger

logger = get_logger(__name__)


class StrategyType(Enum):
    """Type of execution strategy for the opportunity."""
    
    SIGNAL_ONLY = "signal_only"  # Trade only on Polymarket
    HYBRID = "hybrid"  # Partial hedge on Kalshi
    TRUE_ARBITRAGE = "true_arbitrage"  # Full hedge on both sides
    SKIP = "skip"  # Not profitable


@dataclass
class SignalOpportunity:
    """
    Signal-based trading opportunity from Kalshi price differential.
    
    Unlike true arbitrage, this represents a directional bet on Polymarket
    based on Kalshi price as a signal, avoiding Kalshi's 7% fees.
    """
    
    # Market identification
    market_match_id: str
    polymarket_market_id: str
    platform: str  # "kalshi"
    platform_ticker: str
    
    # Prices
    polymarket_price: Decimal
    kalshi_price: Decimal
    price_differential: Decimal
    
    # Signal assessment
    strategy_type: StrategyType
    signal_strength: float  # 0-1, confidence in signal
    convergence_probability: float  # Historical probability of convergence
    
    # Financial metrics
    optimal_size_usd: Decimal
    expected_profit_pct: float  # If convergence happens
    expected_value: float  # Probability-weighted expected return
    downside_risk_pct: float  # Max loss if wrong
    
    # Execution details
    polymarket_allocation_pct: float  # % of position on Polymarket
    kalshi_allocation_pct: float  # % of position on Kalshi (hedge)
    
    # Costs
    estimated_cost_usd: Decimal
    estimated_cost_pct: float
    
    # Metadata
    detected_at: datetime
    market_volume_24h: Decimal
    liquidity_score: float
    
    # Risk assessment
    risk_level: str  # "low", "medium", "high"
    requires_manual_review: bool = False
    notes: Optional[str] = None


class OpportunityClassifier:
    """
    Classifies price differentials and determines optimal execution strategy.
    
    Based on differential size, liquidity, and risk tolerance, determines whether
    to use signal-only, hybrid, or true arbitrage strategy.
    """
    
    def __init__(
        self,
        signal_only_threshold: float = 0.25,  # 25%+ differential
        hybrid_min: float = 0.15,  # 15% minimum for hybrid
        hybrid_max: float = 0.25,  # 25% maximum for hybrid
        arbitrage_min: float = 0.12,  # 12% minimum for arbitrage
        risk_tolerance: str = "moderate",  # "conservative", "moderate", "aggressive"
    ):
        self.signal_only_threshold = signal_only_threshold
        self.hybrid_min = hybrid_min
        self.hybrid_max = hybrid_max
        self.arbitrage_min = arbitrage_min
        self.risk_tolerance = risk_tolerance
        
        logger.info(
            "opportunity_classifier_initialized",
            signal_threshold=signal_only_threshold,
            hybrid_range=f"{hybrid_min}-{hybrid_max}",
            arbitrage_min=arbitrage_min,
            risk_tolerance=risk_tolerance,
        )
    
    def classify_opportunity(
        self,
        differential: float,
        polymarket_price: float,
        kalshi_price: float,
        liquidity_score: float,
        volume_24h: float,
    ) -> tuple[StrategyType, str]:
        """
        Classify opportunity and determine optimal strategy.
        
        Returns:
            (strategy_type, reasoning)
        """
        abs_diff = abs(differential)
        
        # Check minimum profitability
        if abs_diff < self.arbitrage_min:
            return (
                StrategyType.SKIP,
                f"Differential {abs_diff:.1%} < minimum {self.arbitrage_min:.1%}"
            )
        
        # Very large differential → Signal only
        if abs_diff >= self.signal_only_threshold:
            # But check liquidity
            if liquidity_score < 0.3:
                return (
                    StrategyType.HYBRID,
                    f"Large differential {abs_diff:.1%} but low liquidity {liquidity_score:.2f}"
                )
            
            return (
                StrategyType.SIGNAL_ONLY,
                f"Large differential {abs_diff:.1%}, high conviction signal"
            )
        
        # Medium differential → Hybrid or arbitrage based on risk tolerance
        if self.hybrid_min <= abs_diff < self.hybrid_max:
            if self.risk_tolerance == "aggressive":
                return (
                    StrategyType.SIGNAL_ONLY,
                    f"Moderate differential {abs_diff:.1%}, aggressive risk tolerance"
                )
            elif self.risk_tolerance == "conservative":
                return (
                    StrategyType.TRUE_ARBITRAGE,
                    f"Moderate differential {abs_diff:.1%}, conservative risk tolerance"
                )
            else:
                return (
                    StrategyType.HYBRID,
                    f"Moderate differential {abs_diff:.1%}, balanced approach"
                )
        
        # Small differential → True arbitrage only
        if self.arbitrage_min <= abs_diff < self.hybrid_min:
            return (
                StrategyType.TRUE_ARBITRAGE,
                f"Small differential {abs_diff:.1%}, need guaranteed profit"
            )
        
        return (StrategyType.SKIP, "Unknown classification")


class KalshiSignalDetector:
    """
    Detects trading signals from Kalshi price differentials.
    
    Uses Kalshi prices as a "smart money" signal to identify
    mispricings on Polymarket without trading on Kalshi.
    """
    
    def __init__(
        self,
        min_differential: float = 0.12,  # 12% minimum
        min_liquidity: float = 0.3,
        min_volume_24h: float = 1000.0,
        convergence_rate: float = 0.65,  # Historical convergence rate
        classifier: Optional[OpportunityClassifier] = None,
    ):
        self.min_differential = min_differential
        self.min_liquidity = min_liquidity
        self.min_volume_24h = min_volume_24h
        self.convergence_rate = convergence_rate
        self.classifier = classifier or OpportunityClassifier()
        
        logger.info(
            "kalshi_signal_detector_initialized",
            min_differential=min_differential,
            min_liquidity=min_liquidity,
            convergence_rate=convergence_rate,
        )
    
    def calculate_signal_strength(
        self,
        differential: float,
        liquidity_score: float,
        volume_24h: float,
        spread: float,
    ) -> float:
        """
        Calculate signal strength (0-1) based on multiple factors.
        
        Higher values indicate stronger signals (more confidence).
        """
        # Base strength from differential size
        diff_strength = min(abs(differential) / 0.30, 1.0)  # Cap at 30%
        
        # Liquidity factor (0.5-1.0)
        liquidity_factor = 0.5 + (liquidity_score * 0.5)
        
        # Volume factor (0.5-1.0)
        volume_factor = 0.5 + min(volume_24h / 50000, 0.5)
        
        # Spread factor (tighter = better)
        spread_factor = max(0.5, 1.0 - (spread / 0.10))  # Penalize >10% spreads
        
        # Combined strength
        strength = (
            diff_strength * 0.5 +
            liquidity_factor * 0.2 +
            volume_factor * 0.2 +
            spread_factor * 0.1
        )
        
        return min(max(strength, 0.0), 1.0)
    
    def estimate_convergence_probability(
        self,
        differential: float,
        signal_strength: float,
        polymarket_price: float,
    ) -> float:
        """
        Estimate probability that Polymarket price converges toward Kalshi.
        
        Based on historical data and signal characteristics.
        """
        # Base rate from historical data
        base_rate = self.convergence_rate
        
        # Adjust for differential size (larger = more likely to converge)
        diff_factor = min(abs(differential) / 0.25, 1.2)
        
        # Adjust for signal strength
        strength_factor = 0.8 + (signal_strength * 0.4)
        
        # Adjust for price level (extreme prices less likely to move much)
        if polymarket_price < 0.15 or polymarket_price > 0.85:
            price_factor = 0.85  # Harder to move from extremes
        else:
            price_factor = 1.0
        
        # Combined probability
        probability = base_rate * diff_factor * strength_factor * price_factor
        
        return min(max(probability, 0.1), 0.95)  # Clamp to 10-95%
    
    def calculate_expected_value(
        self,
        expected_profit_pct: float,
        convergence_probability: float,
        downside_risk_pct: float,
    ) -> float:
        """
        Calculate probability-weighted expected value.
        
        EV = (P_converge × Profit) + (P_no_converge × Loss)
        """
        # Probability of convergence
        p_converge = convergence_probability
        p_no_converge = 1 - convergence_probability
        
        # Expected value
        ev = (p_converge * expected_profit_pct) + (p_no_converge * (-downside_risk_pct))
        
        return ev
    
    def calculate_position_allocation(
        self,
        strategy_type: StrategyType,
        risk_level: str,
    ) -> tuple[float, float]:
        """
        Calculate optimal allocation between Polymarket and Kalshi.
        
        Returns:
            (polymarket_allocation_pct, kalshi_allocation_pct)
        """
        if strategy_type == StrategyType.SIGNAL_ONLY:
            return (1.0, 0.0)  # 100% Polymarket, 0% Kalshi
        
        elif strategy_type == StrategyType.TRUE_ARBITRAGE:
            return (1.0, 1.0)  # 100% both sides
        
        elif strategy_type == StrategyType.HYBRID:
            # Adjust based on risk level
            if risk_level == "low":
                return (0.7, 0.3)  # More conservative
            elif risk_level == "high":
                return (0.9, 0.1)  # More aggressive
            else:
                return (0.8, 0.2)  # Balanced
        
        return (0.0, 0.0)
    
    def calculate_costs(
        self,
        strategy_type: StrategyType,
        trade_size: Decimal,
        polymarket_allocation: float,
        kalshi_allocation: float,
    ) -> tuple[Decimal, float]:
        """
        Calculate estimated costs for the strategy.
        
        Returns:
            (cost_usd, cost_pct)
        """
        total_cost = Decimal("0")
        
        # Polymarket costs (always incurred)
        polymarket_amount = trade_size * Decimal(str(polymarket_allocation))
        polymarket_slippage = polymarket_amount * Decimal("0.01")  # 1% slippage
        polymarket_gas = Decimal("1.0")  # Gas cost
        total_cost += polymarket_slippage + polymarket_gas
        
        # Kalshi costs (if hedging)
        if kalshi_allocation > 0:
            kalshi_amount = trade_size * Decimal(str(kalshi_allocation))
            kalshi_trading_fee = kalshi_amount * Decimal("0.05")  # 5% fee
            kalshi_settlement_fee = kalshi_amount * Decimal("0.02")  # 2% fee
            kalshi_slippage = kalshi_amount * Decimal("0.015")  # 1.5% slippage
            total_cost += kalshi_trading_fee + kalshi_settlement_fee + kalshi_slippage
        
        cost_pct = float(total_cost / trade_size) if trade_size > 0 else 0.0
        
        return (total_cost, cost_pct)
    
    def assess_risk_level(
        self,
        strategy_type: StrategyType,
        differential: float,
        convergence_probability: float,
        expected_value: float,
    ) -> str:
        """
        Assess overall risk level of the opportunity.
        
        Returns:
            "low", "medium", or "high"
        """
        if strategy_type == StrategyType.TRUE_ARBITRAGE:
            return "low"  # Guaranteed profit
        
        # For signal-based strategies
        if expected_value > 0.10 and convergence_probability > 0.75:
            return "low"  # High EV, high probability
        elif expected_value > 0.05 and convergence_probability > 0.60:
            return "medium"  # Moderate EV and probability
        else:
            return "high"  # Low EV or low probability
    
    async def detect_signal_opportunity(
        self,
        market_match_id: str,
        polymarket_market_id: str,
        platform: str,
        platform_ticker: str,
        polymarket_price: Decimal,
        kalshi_price: Decimal,
        polymarket_spread: Decimal,
        kalshi_spread: Decimal,
        volume_24h: Decimal,
        liquidity_score: float,
        optimal_size: Decimal = Decimal("5000"),
    ) -> Optional[SignalOpportunity]:
        """
        Detect and classify a signal-based trading opportunity.
        
        Args:
            market_match_id: Cross-platform match ID
            polymarket_market_id: Polymarket market ID
            platform: Platform name (usually "kalshi")
            platform_ticker: Platform ticker
            polymarket_price: Current Polymarket price
            kalshi_price: Current Kalshi price (signal)
            polymarket_spread: Polymarket bid-ask spread
            kalshi_spread: Kalshi bid-ask spread
            volume_24h: 24-hour volume
            liquidity_score: Liquidity score (0-1)
            optimal_size: Optimal position size in USD
        
        Returns:
            SignalOpportunity if profitable, None otherwise
        """
        # Calculate differential
        differential = float(kalshi_price - polymarket_price)
        abs_diff = abs(differential)
        
        # Check minimum differential
        if abs_diff < self.min_differential:
            logger.debug(
                "signal_opportunity_rejected_differential_too_small",
                market=polymarket_market_id,
                differential=abs_diff,
                min_required=self.min_differential,
            )
            return None
        
        # Check liquidity
        if liquidity_score < self.min_liquidity:
            logger.debug(
                "signal_opportunity_rejected_low_liquidity",
                market=polymarket_market_id,
                liquidity_score=liquidity_score,
                min_required=self.min_liquidity,
            )
            return None
        
        # Check volume
        if float(volume_24h) < self.min_volume_24h:
            logger.debug(
                "signal_opportunity_rejected_low_volume",
                market=polymarket_market_id,
                volume_24h=float(volume_24h),
                min_required=self.min_volume_24h,
            )
            return None
        
        # Classify strategy
        strategy_type, reasoning = self.classifier.classify_opportunity(
            differential=differential,
            polymarket_price=float(polymarket_price),
            kalshi_price=float(kalshi_price),
            liquidity_score=liquidity_score,
            volume_24h=float(volume_24h),
        )
        
        if strategy_type == StrategyType.SKIP:
            logger.debug(
                "signal_opportunity_rejected_classification",
                market=polymarket_market_id,
                reason=reasoning,
            )
            return None
        
        # Calculate signal strength
        avg_spread = (float(polymarket_spread) + float(kalshi_spread)) / 2
        signal_strength = self.calculate_signal_strength(
            differential=differential,
            liquidity_score=liquidity_score,
            volume_24h=float(volume_24h),
            spread=avg_spread,
        )
        
        # Estimate convergence probability
        convergence_probability = self.estimate_convergence_probability(
            differential=differential,
            signal_strength=signal_strength,
            polymarket_price=float(polymarket_price),
        )
        
        # Calculate position allocation
        risk_level = self.assess_risk_level(
            strategy_type=strategy_type,
            differential=differential,
            convergence_probability=convergence_probability,
            expected_value=0.0,  # Calculate below
        )
        
        polymarket_allocation, kalshi_allocation = self.calculate_position_allocation(
            strategy_type=strategy_type,
            risk_level=risk_level,
        )
        
        # Calculate costs
        estimated_cost_usd, estimated_cost_pct = self.calculate_costs(
            strategy_type=strategy_type,
            trade_size=optimal_size,
            polymarket_allocation=polymarket_allocation,
            kalshi_allocation=kalshi_allocation,
        )
        
        # Calculate expected profit (if convergence happens)
        expected_profit_pct = abs_diff - estimated_cost_pct
        
        # Calculate downside risk (max loss if wrong)
        # For signal-only: lose entry price + costs
        # For hybrid: lose net after hedge
        if strategy_type == StrategyType.SIGNAL_ONLY:
            downside_risk_pct = float(polymarket_price) + estimated_cost_pct
        elif strategy_type == StrategyType.HYBRID:
            # Partial hedge limits downside
            downside_risk_pct = (
                float(polymarket_price) * polymarket_allocation -
                (1 - float(kalshi_price)) * kalshi_allocation +
                estimated_cost_pct
            )
        else:  # TRUE_ARBITRAGE
            downside_risk_pct = 0.0  # No downside risk
        
        # Calculate expected value
        expected_value = self.calculate_expected_value(
            expected_profit_pct=expected_profit_pct,
            convergence_probability=convergence_probability,
            downside_risk_pct=downside_risk_pct,
        )
        
        # Re-assess risk level with EV
        risk_level = self.assess_risk_level(
            strategy_type=strategy_type,
            differential=differential,
            convergence_probability=convergence_probability,
            expected_value=expected_value,
        )
        
        # Create opportunity
        opportunity = SignalOpportunity(
            market_match_id=market_match_id,
            polymarket_market_id=polymarket_market_id,
            platform=platform,
            platform_ticker=platform_ticker,
            polymarket_price=polymarket_price,
            kalshi_price=kalshi_price,
            price_differential=Decimal(str(differential)),
            strategy_type=strategy_type,
            signal_strength=signal_strength,
            convergence_probability=convergence_probability,
            optimal_size_usd=optimal_size,
            expected_profit_pct=expected_profit_pct,
            expected_value=expected_value,
            downside_risk_pct=downside_risk_pct,
            polymarket_allocation_pct=polymarket_allocation,
            kalshi_allocation_pct=kalshi_allocation,
            estimated_cost_usd=estimated_cost_usd,
            estimated_cost_pct=estimated_cost_pct,
            detected_at=datetime.now(timezone.utc),
            market_volume_24h=volume_24h,
            liquidity_score=liquidity_score,
            risk_level=risk_level,
            requires_manual_review=(risk_level == "high" or abs_diff > 0.30),
            notes=reasoning,
        )
        
        logger.info(
            "signal_opportunity_detected",
            market=polymarket_market_id,
            strategy=strategy_type.value,
            differential=abs_diff,
            expected_value=expected_value,
            risk_level=risk_level,
        )
        
        return opportunity
