"""
Enhanced Arbitrage Signal Generator.

Generates trading signals for all cross-platform strategies:
- Signal-only (trade Polymarket based on Kalshi signal)
- Hybrid (partial hedge)
- True arbitrage (full hedge)
"""

from __future__ import annotations

from typing import Dict, List, Any, Optional
from datetime import datetime, timezone

from polytrader.core.logging import get_logger
from polytrader.data.alternative.kalshi_signal_detector import SignalOpportunity, StrategyType

logger = get_logger(__name__)


class EnhancedArbitrageSignalGenerator:
    """
    Generates unified trading signals from signal-based opportunities.
    
    Supports all three execution strategies with appropriate risk scoring
    and position sizing for each.
    """
    
    def __init__(
        self,
        min_expected_value: float = 0.05,  # 5% minimum EV
        min_signal_strength: float = 0.5,  # 0.5 minimum strength
        max_position_size: float = 10000.0,  # $10k max per signal
    ):
        self.min_expected_value = min_expected_value
        self.min_signal_strength = min_signal_strength
        self.max_position_size = max_position_size
        
        logger.info(
            "enhanced_arbitrage_signal_generator_initialized",
            min_expected_value=min_expected_value,
            min_signal_strength=min_signal_strength,
            max_position_size=max_position_size,
        )
    
    def _calculate_confidence(
        self,
        opportunity: SignalOpportunity
    ) -> float:
        """
        Calculate signal confidence score (0-1).
        
        Based on strategy type, signal strength, convergence probability,
        and expected value.
        """
        # Base confidence from signal strength
        base_confidence = opportunity.signal_strength
        
        # Adjust for strategy type
        if opportunity.strategy_type == StrategyType.TRUE_ARBITRAGE:
            strategy_factor = 1.0  # Highest confidence (guaranteed)
        elif opportunity.strategy_type == StrategyType.HYBRID:
            strategy_factor = 0.85  # High confidence (partially hedged)
        else:  # SIGNAL_ONLY
            strategy_factor = 0.70  # Lower confidence (directional risk)
        
        # Adjust for convergence probability
        convergence_factor = 0.7 + (opportunity.convergence_probability * 0.3)
        
        # Adjust for expected value
        ev_factor = min(opportunity.expected_value / 0.15, 1.0)  # Cap at 15% EV
        
        # Combined confidence
        confidence = (
            base_confidence * 0.4 +
            strategy_factor * 0.3 +
            convergence_factor * 0.2 +
            ev_factor * 0.1
        )
        
        return min(max(confidence, 0.0), 1.0)
    
    def _calculate_signal_strength_score(
        self,
        opportunity: SignalOpportunity
    ) -> float:
        """
        Calculate signal strength score for unified format (0-10).
        """
        # Base from price differential
        diff_score = min(abs(float(opportunity.price_differential)) / 0.30, 1.0) * 5
        
        # Signal strength contribution
        strength_score = opportunity.signal_strength * 3
        
        # Expected value contribution
        ev_score = min(opportunity.expected_value / 0.15, 1.0) * 2
        
        total = diff_score + strength_score + ev_score
        
        return min(max(total, 0.0), 10.0)
    
    def _calculate_risk_score(
        self,
        opportunity: SignalOpportunity
    ) -> float:
        """
        Calculate risk score (0-10, lower is better).
        """
        # Base risk from strategy type
        if opportunity.strategy_type == StrategyType.TRUE_ARBITRAGE:
            base_risk = 1.0  # Very low risk
        elif opportunity.strategy_type == StrategyType.HYBRID:
            base_risk = 3.0  # Low-medium risk
        else:  # SIGNAL_ONLY
            base_risk = 5.0  # Medium risk
        
        # Adjust for downside risk
        downside_factor = opportunity.downside_risk_pct / 0.50  # Normalize to 50%
        
        # Adjust for convergence uncertainty
        uncertainty = 1 - opportunity.convergence_probability
        uncertainty_factor = uncertainty * 3
        
        # Adjust for liquidity
        liquidity_factor = (1 - opportunity.liquidity_score) * 2
        
        total_risk = (
            base_risk +
            downside_factor * 2 +
            uncertainty_factor * 2 +
            liquidity_factor
        )
        
        return min(max(total_risk, 0.0), 10.0)
    
    def _determine_signal_quality(
        self,
        confidence: float,
        expected_value: float,
        risk_score: float
    ) -> str:
        """
        Determine overall signal quality rating.
        """
        # High quality: High confidence, good EV, low risk
        if confidence > 0.8 and expected_value > 0.10 and risk_score < 3.0:
            return "excellent"
        
        # Good quality: Good confidence, decent EV, moderate risk
        if confidence > 0.65 and expected_value > 0.05 and risk_score < 5.0:
            return "good"
        
        # Fair quality: Acceptable confidence and EV
        if confidence > 0.50 and expected_value > 0.02:
            return "fair"
        
        return "poor"
    
    def _calculate_position_size(
        self,
        opportunity: SignalOpportunity,
        confidence: float,
        risk_score: float
    ) -> float:
        """
        Calculate recommended position size based on risk and confidence.
        
        Uses Kelly Criterion adjusted for risk tolerance.
        """
        # Kelly fraction: f = (p*b - q) / b
        # p = convergence probability
        # b = profit/loss ratio
        # q = 1 - p
        
        p = opportunity.convergence_probability
        q = 1 - p
        
        # Profit/loss ratio
        if opportunity.downside_risk_pct > 0:
            b = opportunity.expected_profit_pct / opportunity.downside_risk_pct
        else:
            b = opportunity.expected_profit_pct / 0.01  # Avoid division by zero
        
        # Kelly fraction
        if b > 0:
            kelly_fraction = (p * b - q) / b
        else:
            kelly_fraction = 0.0
        
        # Apply fractional Kelly (25% of full Kelly for safety)
        fractional_kelly = max(kelly_fraction * 0.25, 0.0)
        
        # Adjust for confidence
        confidence_adj = fractional_kelly * confidence
        
        # Adjust for risk score (lower risk = larger size)
        risk_adj = confidence_adj * (1 - (risk_score / 20))  # Risk penalty
        
        # Calculate size (as % of max position)
        size_pct = min(risk_adj, 1.0)
        position_size = size_pct * self.max_position_size
        
        # Minimum position size
        min_size = 500.0
        if position_size < min_size:
            position_size = min_size if opportunity.expected_value > 0.05 else 0.0
        
        # Cap at optimal size from opportunity
        position_size = min(position_size, float(opportunity.optimal_size_usd))
        
        return position_size
    
    def _generate_execution_details(
        self,
        opportunity: SignalOpportunity,
        position_size: float
    ) -> Dict[str, Any]:
        """
        Generate execution details for the strategy.
        """
        details = {
            "strategy_type": opportunity.strategy_type.value,
            "position_size_total": position_size,
        }
        
        # Polymarket leg (always executed)
        polymarket_size = position_size * opportunity.polymarket_allocation_pct
        details["polymarket_leg"] = {
            "platform": "polymarket",
            "market_id": opportunity.polymarket_market_id,
            "side": "buy" if opportunity.price_differential > 0 else "sell",
            "target_price": float(opportunity.polymarket_price),
            "size_usd": polymarket_size,
            "allocation_pct": opportunity.polymarket_allocation_pct,
        }
        
        # Kalshi leg (if hedging)
        if opportunity.kalshi_allocation_pct > 0:
            kalshi_size = position_size * opportunity.kalshi_allocation_pct
            details["kalshi_leg"] = {
                "platform": "kalshi",
                "ticker": opportunity.platform_ticker,
                "side": "sell" if opportunity.price_differential > 0 else "buy",
                "target_price": float(opportunity.kalshi_price),
                "size_usd": kalshi_size,
                "allocation_pct": opportunity.kalshi_allocation_pct,
            }
        else:
            details["kalshi_leg"] = None
        
        return details
    
    async def generate_signal(
        self,
        opportunity: SignalOpportunity
    ) -> Optional[Dict[str, Any]]:
        """
        Generate a single trading signal from an opportunity.
        
        Returns:
            Signal dict in unified format, or None if below thresholds
        """
        # Check minimum thresholds
        if opportunity.expected_value < self.min_expected_value:
            logger.debug(
                "signal_rejected_low_ev",
                market=opportunity.polymarket_market_id,
                expected_value=opportunity.expected_value,
                min_required=self.min_expected_value,
            )
            return None
        
        if opportunity.signal_strength < self.min_signal_strength:
            logger.debug(
                "signal_rejected_low_strength",
                market=opportunity.polymarket_market_id,
                signal_strength=opportunity.signal_strength,
                min_required=self.min_signal_strength,
            )
            return None
        
        # Calculate metrics
        confidence = self._calculate_confidence(opportunity)
        strength_score = self._calculate_signal_strength_score(opportunity)
        risk_score = self._calculate_risk_score(opportunity)
        signal_quality = self._determine_signal_quality(
            confidence, opportunity.expected_value, risk_score
        )
        position_size = self._calculate_position_size(
            opportunity, confidence, risk_score
        )
        
        # Generate execution details
        execution_details = self._generate_execution_details(opportunity, position_size)
        
        # Create unified signal
        signal = {
            "signal_id": f"arb_signal_{opportunity.market_match_id}_{int(datetime.now(timezone.utc).timestamp())}",
            "signal_type": "cross_platform_arbitrage",
            "strategy_subtype": opportunity.strategy_type.value,
            "market_id": opportunity.polymarket_market_id,
            "platform_market_id": opportunity.platform_ticker,
            "platform": opportunity.platform,
            
            # Direction (from Polymarket perspective)
            "direction": "buy" if opportunity.price_differential > 0 else "sell",
            
            # Signal metrics
            "strength": strength_score,
            "confidence": confidence,
            "signal_quality": signal_quality,
            "risk_score": risk_score,
            
            # Financial metrics
            "expected_edge": opportunity.expected_value,
            "expected_profit_pct": opportunity.expected_profit_pct,
            "downside_risk_pct": opportunity.downside_risk_pct,
            "convergence_probability": opportunity.convergence_probability,
            
            # Price information
            "polymarket_price": float(opportunity.polymarket_price),
            "kalshi_price": float(opportunity.kalshi_price),
            "price_differential": float(opportunity.price_differential),
            
            # Position sizing
            "recommended_position_size": position_size,
            "max_position_size": float(opportunity.optimal_size_usd),
            
            # Costs
            "estimated_cost_usd": float(opportunity.estimated_cost_usd),
            "estimated_cost_pct": opportunity.estimated_cost_pct,
            
            # Execution
            "execution_details": execution_details,
            "requires_manual_review": opportunity.requires_manual_review,
            
            # Reasoning
            "primary_reason": f"{opportunity.strategy_type.value}: {abs(float(opportunity.price_differential)):.1%} differential",
            "supporting_reasons": [
                f"Signal strength: {opportunity.signal_strength:.2f}",
                f"Convergence probability: {opportunity.convergence_probability:.1%}",
                f"Expected value: {opportunity.expected_value:.1%}",
                f"Risk level: {opportunity.risk_level}",
                opportunity.notes or "No additional notes",
            ],
            
            # Metadata
            "timestamp": opportunity.detected_at.isoformat(),
            "liquidity_score": opportunity.liquidity_score,
            "volume_24h": float(opportunity.market_volume_24h),
        }
        
        logger.info(
            "signal_generated",
            signal_id=signal["signal_id"],
            market=opportunity.polymarket_market_id,
            strategy=opportunity.strategy_type.value,
            strength=strength_score,
            confidence=confidence,
            quality=signal_quality,
            position_size=position_size,
        )
        
        return signal
    
    async def generate_signals(
        self,
        opportunities: List[SignalOpportunity]
    ) -> List[Dict[str, Any]]:
        """
        Generate signals from multiple opportunities.
        
        Returns:
            List of signal dictionaries
        """
        signals = []
        
        for opportunity in opportunities:
            signal = await self.generate_signal(opportunity)
            if signal:
                signals.append(signal)
        
        logger.info(
            "signals_generated_batch",
            total_opportunities=len(opportunities),
            signals_generated=len(signals),
        )
        
        return signals
    
    def get_signal_summary(
        self,
        signals: List[Dict[str, Any]]
    ) -> Dict[str, Any]:
        """
        Generate summary statistics for a list of signals.
        """
        if not signals:
            return {
                "total_signals": 0,
                "by_strategy": {},
                "by_quality": {},
            }
        
        # Count by strategy type
        strategy_counts = {}
        for signal in signals:
            strategy = signal.get("strategy_subtype", "unknown")
            strategy_counts[strategy] = strategy_counts.get(strategy, 0) + 1
        
        # Count by quality
        quality_counts = {}
        for signal in signals:
            quality = signal.get("signal_quality", "unknown")
            quality_counts[quality] = quality_counts.get(quality, 0) + 1
        
        # Calculate averages
        avg_confidence = sum(s["confidence"] for s in signals) / len(signals)
        avg_ev = sum(s["expected_edge"] for s in signals) / len(signals)
        avg_risk = sum(s["risk_score"] for s in signals) / len(signals)
        avg_size = sum(s["recommended_position_size"] for s in signals) / len(signals)
        
        # Total capital required
        total_capital = sum(s["recommended_position_size"] for s in signals)
        
        return {
            "total_signals": len(signals),
            "by_strategy": strategy_counts,
            "by_quality": quality_counts,
            "avg_confidence": avg_confidence,
            "avg_expected_value": avg_ev,
            "avg_risk_score": avg_risk,
            "avg_position_size": avg_size,
            "total_capital_required": total_capital,
            "high_quality_count": quality_counts.get("excellent", 0) + quality_counts.get("good", 0),
        }
