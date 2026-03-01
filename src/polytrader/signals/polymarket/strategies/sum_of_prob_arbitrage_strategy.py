"""
Sum-of-Probability Arbitrage Strategy.

The simplest and most reliable arbitrage: for binary markets,
P(Yes) + P(No) should equal 1.0. When it doesn't, there's free money.

Mathematical guarantee:
- If P(Yes) + P(No) > 1.0: SHORT both (they're overpriced)
- If P(Yes) + P(No) < 1.0: LONG both (they're underpriced)

Edge = |1.0 - (P(Yes) + P(No))| / 2 (split between two positions)

This is nearly risk-free if executed correctly, since one outcome
MUST win and the other MUST lose.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from decimal import Decimal
from typing import Optional
import uuid

from polytrader.core.logging import get_logger
from polytrader.core.models import RiskControl, Signal
from polytrader.core.types import RiskControlStatus, RiskControlType, SignalDirection
from polytrader.signals.polymarket.strategies.base_strategy import BaseStrategy
from polytrader.signals.polymarket.strategies.market_data import MarketData
from polytrader.signals.polymarket.strategies.strategy_context import StrategyContext
from polytrader.signals.polymarket.strategies.strategy_result import StrategyResult

logger = get_logger(__name__)


class SumOfProbArbitrageStrategy(BaseStrategy):
    """
    Sum-of-Probability Arbitrage Strategy.
    
    Exploits mispricings in binary markets where P(Yes) + P(No) != 1.0.
    
    This is the purest form of arbitrage:
    - Near-zero risk (one outcome MUST win)
    - Mathematical guarantee of profit if deviation is real
    - Edge = half the deviation (split between two legs)
    
    Strategy Logic:
    1. For binary markets, sum P(Yes) + P(No)
    2. If sum > 1.0 + threshold: Market is overpriced, SHORT both
    3. If sum < 1.0 - threshold: Market is underpriced, LONG both
    4. Size proportional to deviation magnitude
    
    Example:
        Market: "Will ETH reach $5000?"
        - YES price: 0.55
        - NO price: 0.48
        - Sum: 1.03 (3% overpriced)
        - Action: SHORT both YES and NO
        - Expected profit: ~1.5% (half of 3% deviation)
        
    Note on execution:
        Both legs must be executed simultaneously to capture the arbitrage.
        If only one leg executes, you have directional exposure.
    """
    
    def __init__(
        self,
        min_deviation: float = 0.06,  # 6% — must exceed two-leg fee breakeven (2.5% fee/leg + slippage)
        max_deviation: float = 0.20,  # 20% max (beyond this, suspicious)
        min_liquidity: Decimal = Decimal("100"),  # Align with BacktestConfig threshold
        min_liquidity_per_side: Decimal = Decimal("50"),  # Each side needs liquidity
        spread_threshold: float = 0.02,  # 2% — realistic spread cost for two-leg execution
        min_volume_24h: Decimal = Decimal("10"),  # $10 minimum 24h volume
    ):
        """
        Initialize sum-of-probability arbitrage strategy.
        
        Args:
            min_deviation: Minimum sum deviation from 1.0 to trigger (default 6%).
                          Must exceed two-leg fee breakeven: 2×2.5% fee + slippage ≈ 5-6%.
            max_deviation: Maximum deviation to consider (default 20%).
                          Beyond this, likely bad data or illiquid market.
            min_liquidity: Minimum total market liquidity (default $100).
            min_liquidity_per_side: Minimum liquidity per outcome (default $50).
            spread_threshold: Spread to subtract from apparent edge (default 2%).
                            Accounts for realistic two-leg execution spread costs.
            min_volume_24h: Minimum 24h volume to ensure activity (default $10).
        """
        self.min_deviation = min_deviation
        self.max_deviation = max_deviation
        self.min_liquidity = min_liquidity
        self.min_liquidity_per_side = min_liquidity_per_side
        self.spread_threshold = spread_threshold
        self.min_volume_24h = min_volume_24h
    
    @property
    def name(self) -> str:
        """Strategy name."""
        return "sum_of_prob_arbitrage"
    
    @property
    def version(self) -> str:
        """Strategy version."""
        return "1.0.0"
    
    def analyze(
        self,
        market,
        market_data: MarketData,
        context: StrategyContext,
    ) -> StrategyResult:
        """
        Analyze market for sum-of-probability arbitrage opportunities.
        
        Args:
            market: Market to analyze.
            market_data: Market data with outcomes.
            context: Strategy context.
        
        Returns:
            StrategyResult with signals if arbitrage detected.
        """
        logger.debug(
            "sum_of_prob_analysis_started",
            market_id=market.id,
            outcome_count=len(market_data.all_outcomes) if market_data.all_outcomes else 0,
        )
        
        # Must have exactly 2 outcomes for binary arbitrage
        if not market_data.all_outcomes or len(market_data.all_outcomes) != 2:
            logger.debug(
                "not_binary_market",
                market_id=market.id,
                outcome_count=len(market_data.all_outcomes) if market_data.all_outcomes else 0,
            )
            return StrategyResult.no_signal(
                "not_binary_market",
                strategy_name=self.name,
                metadata={"outcome_count": len(market_data.all_outcomes) if market_data.all_outcomes else 0},
            )
        
        # Get prices for both outcomes
        outcome_yes = None
        outcome_no = None
        price_yes = None
        price_no = None
        
        for outcome in market_data.all_outcomes:
            # Determine if this is YES or NO outcome
            outcome_name = (outcome.name or "").lower()
            
            if outcome.price and 0 < float(outcome.price) < 1:
                if "yes" in outcome_name or outcome_name == "yes":
                    outcome_yes = outcome
                    price_yes = float(outcome.price)
                elif "no" in outcome_name or outcome_name == "no":
                    outcome_no = outcome
                    price_no = float(outcome.price)
                else:
                    # Fallback: first outcome is YES, second is NO
                    if outcome_yes is None:
                        outcome_yes = outcome
                        price_yes = float(outcome.price)
                    elif outcome_no is None:
                        outcome_no = outcome
                        price_no = float(outcome.price)
        
        # Validate we have both prices
        if price_yes is None or price_no is None:
            logger.debug(
                "missing_prices",
                market_id=market.id,
                price_yes=price_yes,
                price_no=price_no,
            )
            return StrategyResult.no_signal(
                "missing_prices",
                strategy_name=self.name,
                metadata={"price_yes": price_yes, "price_no": price_no},
            )
        
        # Calculate sum of probabilities
        prob_sum = price_yes + price_no
        deviation = prob_sum - 1.0
        abs_deviation = abs(deviation)
        
        logger.debug(
            "probability_sum_calculated",
            market_id=market.id,
            price_yes=price_yes,
            price_no=price_no,
            prob_sum=prob_sum,
            deviation=deviation,
            abs_deviation=abs_deviation,
        )
        
        # Check if deviation meets threshold
        if abs_deviation < self.min_deviation:
            logger.debug(
                "deviation_too_small",
                market_id=market.id,
                abs_deviation=abs_deviation,
                min_deviation=self.min_deviation,
            )
            return StrategyResult.no_signal(
                "deviation_too_small",
                strategy_name=self.name,
                metadata={
                    "prob_sum": prob_sum,
                    "deviation": deviation,
                    "threshold": self.min_deviation,
                },
            )
        
        # Check for suspicious large deviations
        if abs_deviation > self.max_deviation:
            logger.warning(
                "suspicious_large_deviation",
                market_id=market.id,
                abs_deviation=abs_deviation,
                max_deviation=self.max_deviation,
                note="May indicate bad data or illiquid market",
            )
            return StrategyResult.no_signal(
                "suspicious_deviation",
                strategy_name=self.name,
                metadata={
                    "prob_sum": prob_sum,
                    "deviation": deviation,
                    "max_deviation": self.max_deviation,
                },
            )
        
        # Check liquidity
        market_liquidity = float(market.liquidity) if market.liquidity else 0.0
        if market.liquidity is not None and market.liquidity > 0 and market.liquidity < self.min_liquidity:
            logger.debug(
                "insufficient_liquidity",
                market_id=market.id,
                liquidity=market_liquidity,
                min_liquidity=float(self.min_liquidity),
            )
            return StrategyResult.no_signal(
                "insufficient_liquidity",
                strategy_name=self.name,
                metadata={"liquidity": market_liquidity},
            )
        
        # Check 24h volume
        volume_24h = float(market.volume_24h) if market.volume_24h else 0.0
        if market.volume_24h is not None and market.volume_24h > 0 and market.volume_24h < self.min_volume_24h:
            logger.debug(
                "insufficient_volume",
                market_id=market.id,
                volume_24h=volume_24h,
                min_volume_24h=float(self.min_volume_24h),
            )
            return StrategyResult.no_signal(
                "insufficient_volume",
                strategy_name=self.name,
                metadata={"volume_24h": volume_24h},
            )
        
        # Calculate edge after accounting for spread
        raw_edge = abs_deviation / 2.0  # Split between two legs
        net_edge = max(0.0, raw_edge - self.spread_threshold)
        
        if net_edge <= 0:
            logger.debug(
                "edge_eaten_by_spread",
                market_id=market.id,
                raw_edge=raw_edge,
                spread_threshold=self.spread_threshold,
            )
            return StrategyResult.no_signal(
                "edge_eaten_by_spread",
                strategy_name=self.name,
                metadata={
                    "raw_edge": raw_edge,
                    "spread_threshold": self.spread_threshold,
                },
            )
        
        # Generate signals
        signals = []
        
        # Determine direction based on whether market is overpriced or underpriced
        if deviation > 0:
            # Sum > 1.0: Market is OVERPRICED, SHORT both
            direction_yes = SignalDirection.SHORT
            direction_no = SignalDirection.SHORT
            arbitrage_type = "overpriced"
        else:
            # Sum < 1.0: Market is UNDERPRICED, LONG both
            direction_yes = SignalDirection.LONG
            direction_no = SignalDirection.LONG
            arbitrage_type = "underpriced"
        
        # Signal strength proportional to edge (higher edge = stronger signal)
        # Capped at 1.0 for very large deviations
        strength = min(1.0, net_edge * 10.0)  # 10% edge = full strength
        
        # Calculate fair values: normalized probabilities
        fair_value_yes = max(0.01, min(0.99, price_yes / prob_sum)) if prob_sum > 0 else price_yes
        fair_value_no = max(0.01, min(0.99, price_no / prob_sum)) if prob_sum > 0 else price_no

        # Generate YES leg signal
        signals.append(Signal(
            market_id=market.id,
            outcome_id=outcome_yes.id,
            direction=direction_yes,
            strength=strength,
            source=self.name,
            metadata={
                "arbitrage_type": "sum_of_prob",
                "leg": "yes",
                "price": str(price_yes),
                "prob_sum": str(prob_sum),
                "deviation": str(deviation),
                "raw_edge": str(raw_edge),
                "net_edge": str(net_edge),
                "paired_with": outcome_no.id,
                "execution_note": "MUST execute both legs simultaneously",
                "fair_value": str(fair_value_yes),
                "estimated_prob": str(fair_value_yes),
            },
        ))

        # Generate NO leg signal
        signals.append(Signal(
            market_id=market.id,
            outcome_id=outcome_no.id,
            direction=direction_no,
            strength=strength,
            source=self.name,
            metadata={
                "arbitrage_type": "sum_of_prob",
                "leg": "no",
                "price": str(price_no),
                "prob_sum": str(prob_sum),
                "deviation": str(deviation),
                "raw_edge": str(raw_edge),
                "net_edge": str(net_edge),
                "paired_with": outcome_yes.id,
                "execution_note": "MUST execute both legs simultaneously",
                "fair_value": str(fair_value_no),
                "estimated_prob": str(fair_value_no),
            },
        ))
        
        # High confidence for arbitrage (mathematical guarantee)
        confidence = min(0.95, 0.7 + (net_edge * 2.5))  # Higher edge = higher confidence
        
        logger.info(
            "sum_of_prob_arbitrage_detected",
            market_id=market.id,
            arbitrage_type=arbitrage_type,
            prob_sum=prob_sum,
            deviation=deviation,
            net_edge=net_edge,
            direction_yes=direction_yes.value,
            direction_no=direction_no.value,
            confidence=confidence,
        )
        
        return StrategyResult(
            strategy_name=self.name,
            signals=signals,
            confidence=confidence,
            market_conditions={
                "arbitrage_detected": True,
                "arbitrage_type": arbitrage_type,
                "prob_sum": prob_sum,
                "deviation": deviation,
            },
            metadata={
                "price_yes": price_yes,
                "price_no": price_no,
                "prob_sum": prob_sum,
                "deviation": deviation,
                "raw_edge": raw_edge,
                "net_edge": net_edge,
                "arbitrage_type": arbitrage_type,
            },
            timestamp=market_data.timestamp or datetime.now(timezone.utc),
        )
    
    def get_risk_controls_for_signal(
        self,
        signal: Signal,
        position_id: str,
        entry_price: Decimal,
    ) -> list[RiskControl]:
        """
        Risk controls for arbitrage positions.
        
        Arbitrage positions have different risk characteristics:
        - Lower stop-loss (we expect to hold to resolution)
        - Tighter take-profit (capture the edge, don't get greedy)
        - Longer time horizon (hold until market resolves)
        """
        controls = []
        
        # Arbitrage edge is typically 1-5%, so targets are modest
        # Stop loss at -8% (wider than edge to avoid noise exits)
        controls.append(RiskControl(
            control_id=str(uuid.uuid4()),
            position_id=position_id,
            market_id=signal.market_id,
            outcome_id=signal.outcome_id,
            control_type=RiskControlType.STOP_LOSS,
            trigger_pnl_pct=-0.08,  # 8% stop loss
            status=RiskControlStatus.ACTIVE,
            created_at=datetime.now(timezone.utc),
            metadata={
                "strategy": self.name,
                "risk_profile": "arbitrage_conservative",
                "note": "Wide stop for arbitrage - expect to hold to resolution",
            },
        ))
        
        # Take profit at +10% (capture edge plus any favorable movement)
        controls.append(RiskControl(
            control_id=str(uuid.uuid4()),
            position_id=position_id,
            market_id=signal.market_id,
            outcome_id=signal.outcome_id,
            control_type=RiskControlType.TAKE_PROFIT,
            trigger_pnl_pct=0.10,  # 10% take profit
            status=RiskControlStatus.ACTIVE,
            created_at=datetime.now(timezone.utc),
            metadata={
                "strategy": self.name,
                "risk_profile": "arbitrage_conservative",
            },
        ))
        
        # Time-based exit: Exit after 7 days if not resolved
        # (Arbitrage should resolve with market)
        controls.append(RiskControl(
            control_id=str(uuid.uuid4()),
            position_id=position_id,
            market_id=signal.market_id,
            outcome_id=signal.outcome_id,
            control_type=RiskControlType.TIME_BASED_EXIT,
            time_based_exit_at=datetime.now(timezone.utc) + timedelta(days=7),
            status=RiskControlStatus.ACTIVE,
            created_at=datetime.now(timezone.utc),
            metadata={
                "strategy": self.name,
                "risk_profile": "arbitrage_time_limit",
                "note": "Exit if market hasn't resolved in 7 days",
            },
        ))
        
        return controls


class SumOfProbArbitrageScanner:
    """
    Scanner that monitors all markets for sum-of-probability arbitrage.
    
    Use this for continuous monitoring rather than per-market analysis.
    
    Example:
        ```python
        scanner = SumOfProbArbitrageScanner(min_deviation=0.015)
        
        # Scan all markets
        opportunities = scanner.scan_all_markets(markets, market_data_dict)
        
        for opp in opportunities:
            print(f"Arbitrage in {opp['market_id']}: {opp['net_edge']:.2%} edge")
        ```
    """
    
    def __init__(
        self,
        min_deviation: float = 0.01,
        max_deviation: float = 0.20,
        min_liquidity: Decimal = Decimal("1000"),
        spread_threshold: float = 0.02,
    ):
        """Initialize scanner with threshold parameters."""
        self.strategy = SumOfProbArbitrageStrategy(
            min_deviation=min_deviation,
            max_deviation=max_deviation,
            min_liquidity=min_liquidity,
            spread_threshold=spread_threshold,
        )
    
    def scan_all_markets(
        self,
        markets: list,
        market_data_dict: dict[str, MarketData],
        context: Optional[StrategyContext] = None,
    ) -> list[dict]:
        """
        Scan all markets for arbitrage opportunities.
        
        Args:
            markets: List of markets to scan.
            market_data_dict: Dictionary mapping market_id to MarketData.
            context: Optional strategy context.
        
        Returns:
            List of arbitrage opportunities, sorted by edge (highest first).
        """
        opportunities = []
        
        # Create dummy context if not provided
        if context is None:
            context = StrategyContext(
                available_capital=Decimal("10000"),
                current_positions={},
                max_positions=10,
                risk_limits={},
            )
        
        for market in markets:
            if market.id not in market_data_dict:
                continue
            
            market_data = market_data_dict[market.id]
            
            try:
                result = self.strategy.analyze(market, market_data, context)
                
                if result.signals and len(result.signals) > 0:
                    opportunities.append({
                        "market_id": market.id,
                        "question": market.question if hasattr(market, "question") else "",
                        "prob_sum": result.metadata.get("prob_sum"),
                        "deviation": result.metadata.get("deviation"),
                        "net_edge": result.metadata.get("net_edge"),
                        "arbitrage_type": result.metadata.get("arbitrage_type"),
                        "confidence": result.confidence,
                        "signals": result.signals,
                        "result": result,
                    })
            except Exception as e:
                logger.warning(
                    "scan_market_failed",
                    market_id=market.id,
                    error=str(e),
                )
                continue
        
        # Sort by edge (highest first)
        opportunities.sort(key=lambda x: x.get("net_edge", 0), reverse=True)
        
        logger.info(
            "sum_of_prob_scan_complete",
            markets_scanned=len(markets),
            opportunities_found=len(opportunities),
        )
        
        return opportunities
    
    def get_opportunity_summary(self, opportunities: list[dict]) -> str:
        """
        Generate human-readable summary of arbitrage opportunities.
        
        Args:
            opportunities: List of opportunities from scan_all_markets.
        
        Returns:
            Formatted summary string.
        """
        if not opportunities:
            return "No arbitrage opportunities found."
        
        lines = [
            f"Found {len(opportunities)} arbitrage opportunities:",
            "",
        ]
        
        for i, opp in enumerate(opportunities[:10], 1):  # Top 10
            question = opp.get("question", "")[:50]
            if len(opp.get("question", "")) > 50:
                question += "..."
            
            lines.append(
                f"{i}. [{opp['arbitrage_type'].upper()}] "
                f"Edge: {opp['net_edge']:.2%} | "
                f"Sum: {opp['prob_sum']:.3f} | "
                f"Market: {question}"
            )
        
        if len(opportunities) > 10:
            lines.append(f"\n... and {len(opportunities) - 10} more")
        
        return "\n".join(lines)
