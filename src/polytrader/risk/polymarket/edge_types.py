"""
Edge Type Classification System.

Defines the different types of edge that strategies can exploit.
This classification helps with:
1. Understanding what makes each strategy work
2. Proper CLV reporting by edge type
3. Avoiding the mistake of requiring probability estimation when not needed

Key Insight: 95% of strategies DON'T need probability estimation.
They exploit structural, statistical, or behavioral patterns instead.
"""

from __future__ import annotations

from enum import Enum
from typing import Optional


class EdgeType(Enum):
    """Types of edge that trading strategies can exploit.
    
    These are distinct from "probability estimation" - most edges
    come from market inefficiencies, not from knowing true probability.
    """
    
    ARBITRAGE = "arbitrage"
    """Risk-free or near risk-free profit from price discrepancies.
    
    Examples:
    - Statistical arbitrage (outcome prices don't sum to 1)
    - Cross-platform arbitrage (Polymarket vs Kalshi price diff)
    - Triangular arbitrage (logical constraint violations)
    
    No probability estimation needed - just price comparison.
    """
    
    STRUCTURAL = "structural"
    """Edge from market structure, not information.
    
    Examples:
    - Market making (earn bid-ask spread)
    - Spread capture (provide liquidity)
    - Liquidity farming
    
    No probability estimation needed - earn spread/rebates.
    """
    
    STATISTICAL = "statistical"
    """Edge from statistical patterns in prices.
    
    Examples:
    - Mean reversion (price deviates from mean, expect reversion)
    - Momentum (trend continuation)
    - Volatility patterns
    
    No probability estimation needed - bet on statistical regularities.
    Edge = deviation magnitude, not probability difference.
    """
    
    BEHAVIORAL = "behavioral"
    """Edge from exploiting systematic biases.
    
    Examples:
    - Favorite-longshot bias (favorites overpriced)
    - Herding/contrarian (crowd extremes)
    - Recency bias (overreaction to recent news)
    - Overconfidence
    
    No probability estimation needed - bet against biased behavior.
    """
    
    FLOW = "flow"
    """Edge from order flow and microstructure signals.
    
    Examples:
    - Whale following (follow smart money)
    - Informed flow detection
    - Fresh wallet detection (insider signals)
    - Orderbook imbalance
    
    No probability estimation needed - follow informed traders.
    """
    
    TIMING = "timing"
    """Edge from time-based patterns.
    
    Examples:
    - Time decay (resolution proximity)
    - Temporal patterns (time-of-day, day-of-week)
    - Convergence timing (optimal entry/exit)
    
    No probability estimation needed - exploit temporal regularities.
    """
    
    ASYMMETRIC = "asymmetric"
    """Edge from asymmetric payoffs (convexity).
    
    Examples:
    - Tail risk optionality (small bets on unlikely outcomes)
    - Convexity plays (Taleb-style)
    - Income from overpriced favorites
    
    No probability estimation needed - bet on payoff structure.
    Edge = payoff multiple, not probability.
    """
    
    @property
    def requires_probability_estimation(self) -> bool:
        """Whether this edge type requires estimating true probability.
        
        Returns:
            False for all types - this is the key insight.
        """
        # NONE of our edge types require probability estimation!
        # They all exploit other market inefficiencies.
        return False
    
    @property
    def description(self) -> str:
        """Human-readable description of edge type."""
        descriptions = {
            EdgeType.ARBITRAGE: "Risk-free profit from price discrepancies",
            EdgeType.STRUCTURAL: "Earn spread from market making/liquidity",
            EdgeType.STATISTICAL: "Exploit statistical price patterns",
            EdgeType.BEHAVIORAL: "Exploit systematic cognitive biases",
            EdgeType.FLOW: "Follow informed order flow signals",
            EdgeType.TIMING: "Exploit time-based patterns",
            EdgeType.ASYMMETRIC: "Exploit asymmetric payoff structures",
        }
        return descriptions.get(self, "Unknown edge type")
    
    @property
    def clv_interpretation(self) -> str:
        """How to interpret CLV for this edge type."""
        interpretations = {
            EdgeType.ARBITRAGE: "CLV validates that arb spreads were captured before closing",
            EdgeType.STRUCTURAL: "CLV validates spread capture net of costs",
            EdgeType.STATISTICAL: "CLV validates that patterns predicted price direction",
            EdgeType.BEHAVIORAL: "CLV validates that bias exploitation worked",
            EdgeType.FLOW: "CLV validates that flow signals predicted direction",
            EdgeType.TIMING: "CLV validates timing provided better entry",
            EdgeType.ASYMMETRIC: "CLV less relevant - focus on realized payoff multiples",
        }
        return interpretations.get(self, "CLV validates edge exists")


# Strategy to EdgeType mapping
STRATEGY_EDGE_TYPES: dict[str, EdgeType] = {
    # Agent 01: Value Hunter - mostly STATISTICAL
    "value_based_market_selection": EdgeType.STATISTICAL,
    "clear_win_detection": EdgeType.STATISTICAL,
    "mean_reversion_value_strategy": EdgeType.STATISTICAL,
    "momentum_value_strategy": EdgeType.STATISTICAL,
    "time_decay_value_strategy": EdgeType.TIMING,
    
    # Agent 02: Sentiment Trader - BEHAVIORAL + STATISTICAL
    "sentiment_divergence": EdgeType.FLOW,  # Whale vs retail divergence
    "contrarian_reversal": EdgeType.BEHAVIORAL,
    "sentiment_mean_reversion": EdgeType.STATISTICAL,
    "volatility_sentiment": EdgeType.STATISTICAL,
    "sentiment_mean_reversion_enhanced": EdgeType.STATISTICAL,
    "contrarian_enhanced": EdgeType.BEHAVIORAL,
    
    # Agent 03: Arbitrage Specialist - ARBITRAGE
    "statistical_arbitrage": EdgeType.ARBITRAGE,
    "correlation_arbitrage": EdgeType.ARBITRAGE,
    "cross_platform_arbitrage": EdgeType.ARBITRAGE,
    "triangular_arbitrage": EdgeType.ARBITRAGE,
    
    # Agent 04: Information Edge - FLOW
    "information_asymmetry": EdgeType.FLOW,
    "whale_following": EdgeType.FLOW,
    "whale_following_enhanced": EdgeType.FLOW,
    "information_flow": EdgeType.FLOW,
    "predictive_orderflow": EdgeType.FLOW,
    "insider_signal": EdgeType.FLOW,
    
    # Agent 05: Timing Master - TIMING
    "time_decay_strategy": EdgeType.TIMING,
    "temporal_pattern_strategy": EdgeType.TIMING,
    "optimal_timing_strategy": EdgeType.TIMING,
    "agent_05_enhanced": EdgeType.TIMING,
    
    # Agent 06: Market Maker - STRUCTURAL
    "orderflow_strategy": EdgeType.FLOW,
    "spread_capture_strategy": EdgeType.STRUCTURAL,
    "liquidity_farming_strategy": EdgeType.STRUCTURAL,
    "bonding_strategy": EdgeType.STRUCTURAL,
    
    # Agent 07: ML Strategist - STATISTICAL
    "market_efficiency_strategy": EdgeType.STATISTICAL,
    
    # Agent 08: Universa Tail Risk - ASYMMETRIC
    "tail_risk_optionality": EdgeType.ASYMMETRIC,
    "tail_risk_optionality_conservative": EdgeType.ASYMMETRIC,
    "tail_risk_taleb_style": EdgeType.ASYMMETRIC,
    "tail_risk_taleb_conservative": EdgeType.ASYMMETRIC,
    "tail_risk_vol_scaled": EdgeType.ASYMMETRIC,
    "favorite_overpricing": EdgeType.BEHAVIORAL,
    "tail_risk_financed": EdgeType.ASYMMETRIC,
    
    # Agent 09: Systematic Portfolio - STATISTICAL
    "systematic_risk_parity": EdgeType.STATISTICAL,
    "regime_adaptive_systematic": EdgeType.STATISTICAL,
    "thorp_quantitative": EdgeType.STATISTICAL,
    
    # Agent 10: Technical Execution - STATISTICAL
    "technical_pattern_recognition": EdgeType.STATISTICAL,
    "imbalance_reversion": EdgeType.FLOW,
    "informed_flow_following": EdgeType.FLOW,
}


def get_edge_type(strategy_name: str) -> EdgeType:
    """Get the edge type for a strategy.
    
    Args:
        strategy_name: Name of the strategy.
        
    Returns:
        EdgeType for the strategy, or STATISTICAL as default.
    """
    return STRATEGY_EDGE_TYPES.get(strategy_name, EdgeType.STATISTICAL)


def get_strategies_by_edge_type(edge_type: EdgeType) -> list[str]:
    """Get all strategies of a given edge type.
    
    Args:
        edge_type: The edge type to filter by.
        
    Returns:
        List of strategy names with that edge type.
    """
    return [
        name for name, et in STRATEGY_EDGE_TYPES.items()
        if et == edge_type
    ]


def register_strategy_edge_type(strategy_name: str, edge_type: EdgeType) -> None:
    """Register or update edge type for a strategy.
    
    Args:
        strategy_name: Name of the strategy.
        edge_type: The edge type for this strategy.
    """
    STRATEGY_EDGE_TYPES[strategy_name] = edge_type
