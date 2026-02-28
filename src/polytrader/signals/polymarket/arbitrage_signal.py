"""
Arbitrage Signal Generator.

Converts cross-platform arbitrage opportunities into unified trading signals.
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import TYPE_CHECKING, Optional

from polytrader.core.logging import get_logger
from polytrader.data.alternative.arbitrage_detector import ArbitrageOpportunity

if TYPE_CHECKING:
    from polytrader.signals.polymarket.signal_registry import SignalRegistry

logger = get_logger(__name__)


class ArbitrageSignalGenerator:
    """
    Generate trading signals from arbitrage opportunities.
    
    Converts detected arbitrage opportunities into UnifiedSignal format
    for integration with the trading system.
    """
    
    def __init__(
        self,
        min_net_profit: float = 0.03,  # 3% minimum
        min_confidence: float = 0.6,
        min_liquidity: float = 0.5,
    ):
        """
        Initialize signal generator.
        
        Args:
            min_net_profit: Minimum net profit to generate signal
            min_confidence: Minimum confidence threshold
            min_liquidity: Minimum liquidity score
        """
        self.min_profit = min_net_profit
        self.min_confidence = min_confidence
        self.min_liquidity = min_liquidity
        
        logger.info("arbitrage_signal_generator_initialized",
                   min_profit=min_net_profit,
                   min_confidence=min_confidence)
    
    async def generate_signals(
        self,
        opportunities: list[ArbitrageOpportunity],
    ) -> list[dict]:
        """
        Convert arbitrage opportunities to unified signals.
        
        Args:
            opportunities: List of arbitrage opportunities
        
        Returns:
            List of unified signal dictionaries
        """
        signals = []
        
        for opp in opportunities:
            try:
                # Filter by thresholds
                if opp.net_profit_pct < self.min_profit:
                    logger.debug("opportunity_below_profit_threshold",
                               opportunity_id=opp.opportunity_id,
                               net_profit=opp.net_profit_pct)
                    continue
                
                if opp.confidence < self.min_confidence:
                    logger.debug("opportunity_below_confidence_threshold",
                               opportunity_id=opp.opportunity_id,
                               confidence=opp.confidence)
                    continue
                
                if opp.liquidity_score < self.min_liquidity:
                    logger.debug("opportunity_below_liquidity_threshold",
                               opportunity_id=opp.opportunity_id,
                               liquidity=opp.liquidity_score)
                    continue
                
                # Create unified signal for Polymarket side
                signal = self._create_signal_from_opportunity(opp)
                
                if signal:
                    signals.append(signal)
                    
            except Exception as e:
                logger.error("signal_generation_failed",
                           opportunity_id=opp.opportunity_id,
                           error=str(e),
                           exc_info=True)
                continue
        
        logger.info("signals_generated",
                   opportunities=len(opportunities),
                   signals=len(signals))
        
        return signals
    
    def _create_signal_from_opportunity(
        self,
        opp: ArbitrageOpportunity
    ) -> Optional[dict]:
        """
        Create unified signal from opportunity.
        
        Args:
            opp: Arbitrage opportunity
        
        Returns:
            Signal dictionary or None
        """
        # Determine direction for Polymarket side
        if opp.arbitrage_direction == "buy_poly_sell_platform":
            direction = "BUY"
            polymarket_action = "buy"
        else:
            direction = "SELL"
            polymarket_action = "sell"
        
        # Calculate signal strength (normalized 0-1)
        # Arbitrage signals are strong - profit is guaranteed if executed
        strength = min(1.0, opp.net_profit_pct / 0.10)  # 10% profit = max strength
        
        # Calculate risk score (inverse of confidence and execution risk)
        risk_score = self._calculate_risk_score(opp)
        
        # Build signal dictionary
        signal = {
            "signal_id": f"arbitrage_{opp.opportunity_id}",
            "strategy_name": "cross_platform_arbitrage",
            "market_id": opp.polymarket_market_id,
            "outcome_id": "",  # Would need to be filled in with actual outcome
            "timestamp": datetime.now(timezone.utc).isoformat(),
            
            # Core signal fields
            "direction": direction,
            "strength": strength,
            "confidence": opp.confidence,
            
            # Contributing signals (for transparency)
            "contributing_signals": {
                "arbitrage_price_diff": float(opp.price_differential),
                "profitability": opp.net_profit_pct,
                "liquidity": opp.liquidity_score,
                "platform": opp.platform,
                "platform_price": float(opp.platform_price),
                "polymarket_price": float(opp.polymarket_price),
            },
            
            # Edge and risk
            "expected_edge": opp.net_profit_pct,
            "risk_score": risk_score,
            "time_horizon": "short_term",  # Arbitrage is time-sensitive
            
            # Reasoning
            "primary_reason": f"Cross-platform arbitrage: {opp.net_profit_pct:.1%} profit after costs",
            "supporting_reasons": [
                f"Price differential: {float(opp.price_differential):.2%}",
                f"{opp.platform.title()} price: {float(opp.platform_price):.2f}",
                f"Estimated costs: ${float(opp.total_costs):.2f}",
                f"ROI annualized: {opp.roi_annualized:.1%}",
            ],
            
            # Quality and metadata
            "signal_quality": "high" if opp.confidence > 0.8 else "medium",
            "recommended_position_size": float(opp.optimal_size_usd),
            "expires_at": opp.expires_at.isoformat(),
            
            # Arbitrage-specific metadata
            "metadata": {
                "opportunity_id": opp.opportunity_id,
                "arbitrage_direction": opp.arbitrage_direction,
                "platform": opp.platform,
                "platform_market_id": opp.platform_market_id,
                "platform_ticker": opp.platform_ticker,
                "gross_profit_pct": opp.gross_profit_pct,
                "net_profit_pct": opp.net_profit_pct,
                "execution_risk": opp.execution_risk,
                "resolution_risk": opp.resolution_risk,
                "capital_lock_days": opp.capital_lock_days,
                "min_size": float(opp.min_profitable_size_usd),
                "max_size": float(opp.max_recommended_size_usd),
                "cost_breakdown": {
                    "polymarket_fee": float(opp.polymarket_fee),
                    "platform_fee": float(opp.platform_fee),
                    "slippage_poly": float(opp.estimated_slippage_poly),
                    "slippage_platform": float(opp.estimated_slippage_platform),
                    "gas_cost": float(opp.gas_cost_estimate),
                    "total": float(opp.total_costs),
                },
            },
        }
        
        return signal
    
    def _calculate_risk_score(self, opp: ArbitrageOpportunity) -> float:
        """
        Calculate risk score for signal (0-1, higher = riskier).
        
        Args:
            opp: Arbitrage opportunity
        
        Returns:
            Risk score
        """
        # Start with low risk for arbitrage
        base_risk = 0.2
        
        # Adjust for execution risk
        if opp.execution_risk == "high":
            execution_penalty = 0.4
        elif opp.execution_risk == "medium":
            execution_penalty = 0.2
        else:
            execution_penalty = 0.0
        
        # Adjust for resolution risk
        if opp.resolution_risk == "high":
            resolution_penalty = 0.3
        elif opp.resolution_risk == "medium":
            resolution_penalty = 0.15
        else:
            resolution_penalty = 0.0
        
        # Adjust for liquidity
        liquidity_penalty = (1.0 - opp.liquidity_score) * 0.2
        
        # Calculate total risk
        risk_score = base_risk + execution_penalty + resolution_penalty + liquidity_penalty
        
        return min(1.0, max(0.0, risk_score))
    
    async def generate_signal_from_opportunity(
        self,
        opportunity: ArbitrageOpportunity
    ) -> Optional[dict]:
        """
        Generate a single signal from an opportunity.
        
        Args:
            opportunity: Arbitrage opportunity
        
        Returns:
            Signal dictionary or None if not meeting thresholds
        """
        # Check thresholds
        if opportunity.net_profit_pct < self.min_profit:
            return None
        if opportunity.confidence < self.min_confidence:
            return None
        if opportunity.liquidity_score < self.min_liquidity:
            return None
        
        return self._create_signal_from_opportunity(opportunity)
    
    def get_signal_summary(self, signals: list[dict]) -> dict:
        """
        Get summary statistics for generated signals.
        
        Args:
            signals: List of signal dictionaries
        
        Returns:
            Summary dictionary
        """
        if not signals:
            return {
                "total_signals": 0,
                "avg_net_profit": 0.0,
                "avg_confidence": 0.0,
                "avg_risk_score": 0.0,
                "platforms": [],
            }
        
        return {
            "total_signals": len(signals),
            "avg_net_profit": sum(s["expected_edge"] for s in signals) / len(signals),
            "avg_confidence": sum(s["confidence"] for s in signals) / len(signals),
            "avg_risk_score": sum(s["risk_score"] for s in signals) / len(signals),
            "avg_position_size": sum(s["recommended_position_size"] for s in signals) / len(signals),
            "platforms": list(set(s["metadata"]["platform"] for s in signals)),
            "high_quality_count": sum(1 for s in signals if s["signal_quality"] == "high"),
        }
