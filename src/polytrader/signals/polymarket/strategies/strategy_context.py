"""
Strategy context model.

Provides context information to strategies about account state, positions, and risk limits.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from typing import Optional, TYPE_CHECKING

from polytrader.core.models import Position
from polytrader.signals.polymarket.market_conditions import MarketConditions

if TYPE_CHECKING:
    from polytrader.analytics.factors.factor_calculator import MarketFactors
    from polytrader.analytics.factors.open_interest_factor import OpenInterestFactors
    from polytrader.analytics.ic_calculator import ICAnalysis
    from polytrader.portfolio.strategy_context import PortfolioState
    from polytrader.analytics.biases.exploitability_service import MarketExploitabilityMetrics
    from polytrader.analytics.context.models import MarketContext
    from polytrader.backtest.capacity_analyzer import CapacityAnalyzer
    from polytrader.data.intelligence.models import MarketIntelligence


@dataclass
class RiskLimits:
    """Risk limits for strategy context."""

    max_position_size: Decimal
    """Maximum position size allowed."""
    
    max_category_exposure: Decimal
    """Maximum exposure per market category."""
    
    risk_per_trade: Decimal
    """Risk per trade as percentage of equity."""
    
    max_drawdown: Decimal
    """Maximum drawdown threshold."""


@dataclass
class StrategyContext:
    """Context provided to strategies during analysis.
    
    This context gives strategies information about:
    - Account state (equity, available capital)
    - Current positions
    - Risk limits
    - Market conditions (from meta-strategy)
    
    Strategies can use this context to:
    - Avoid over-leveraging
    - Consider existing positions
    - Adjust confidence based on available capital
    - Respect risk limits
    """

    account_equity: Decimal
    """Current account equity."""
    
    current_positions: dict[str, Position]
    """Current positions by market_id.
    
    Strategies can check if they already have positions in a market
    and adjust their signals accordingly.
    """
    
    risk_limits: RiskLimits
    """Risk management limits."""
    
    market_conditions: Optional[MarketConditions] = None
    """Market conditions analyzed by meta-strategy.
    
    None if meta-strategy hasn't analyzed yet.
    """
    
    available_capital: Decimal = Decimal("0")
    """Available capital for new positions.
    
    Calculated as: account_equity - margin_used
    """
    
    portfolio_state: Optional["PortfolioState"] = None
    """Portfolio state for HRP-aware strategies.
    
    Provides visibility into category exposures, portfolio variance,
    and rebalancing status. Strategies can use this to self-regulate
    and avoid generating signals in crowded categories.
    
    Available when HRP portfolio optimization is enabled.
    """
    
    # Factor analysis enrichment (optional)
    factor_scores: Optional["MarketFactors"] = None
    """Factor scores for the current market (smart money, whale activity, quality, etc.).
    
    Available when factor analysis is enabled in TradePlanner.
    Provides access to 17+ factors including:
    - Smart money factor (whale/profitable trader presence)
    - Whale activity factor (large trader interest)
    - Quality factor (resolution quality)
    - Flow imbalance (buy/sell pressure)
    - Orderbook pressure (bid/ask depth imbalance)
    - Correlation factor (correlation to related markets)
    """
    
    correlation_to_portfolio: Optional[float] = None
    """Correlation between this market and existing portfolio.
    
    Available when correlation analysis is enabled.
    Range: -1.0 to 1.0
    """
    
    ic_metrics: Optional["ICAnalysis"] = None
    """IC metrics for the strategy being used (if available).
    
    Provides information about the strategy's predictive power:
    - IC (Information Coefficient)
    - Statistical significance
    - Win rate
    - Sharpe ratio
    """

    # Agent 08 time decay / convergence (optional)
    convergence_rate: Optional[float] = None
    """Expected price convergence rate (price change per hour). Set when entry timing is used."""
    optimal_entry_window: Optional[tuple[datetime, datetime]] = None
    """(earliest, latest) recommended entry window. Set when entry timing is used."""
    expected_hold_time: Optional[timedelta] = None
    """Expected hold time for positions in this market. Set when entry timing is used."""

    # Exploitability metrics (Cluster 4 - poker/sports betting concepts)
    # DEPRECATED: Use market_context.exploitability instead
    exploitability_metrics: Optional["MarketExploitabilityMetrics"] = None
    """Exploitability metrics for the current market.
    
    DEPRECATED: Use market_context.exploitability instead for unified access.
    
    Available when ExploitabilityService is enabled in TradePlanner.
    Provides:
    - exploitability_score: Overall score (0-100)
    - dominant_bias: "flb", "recency", "herding", etc.
    - cascade_active: Whether information cascade is detected
    - cascade_stage: "EARLY", "MIDDLE", "LATE", "EXHAUSTED"
    - cascade_recommended_action: "FOLLOW", "WAIT", "FADE"
    - squeeze_risk: Risk of getting squeezed (0-1)
    - recommended_strategies: List of recommended strategies
    """

    # Open Interest factors from subgraph (for crowding/conviction signals)
    open_interest: Optional["OpenInterestFactors"] = None
    """Open interest factors from Polymarket subgraph.
    
    Available when subgraph integration is enabled. Provides:
    - current_oi_usd: Current open interest in USD
    - oi_change_rate_1h, oi_change_rate_24h: OI momentum
    - oi_concentration: Market's share of global OI
    - crowding_score: How crowded the trade appears (0-1)
    - is_crowded: True if crowding_score > 0.7
    
    Usage:
        if context.open_interest and context.open_interest.is_crowded:
            # Reduce position size in crowded markets
            size_multiplier = 0.5
        
        if context.open_interest and context.open_interest.oi_change_rate_24h > 0.1:
            # Momentum in OI - conviction increasing
            pass
    """
    
    # Whale benchmark data (for relative performance)
    whale_avg_pnl_in_market: Optional[Decimal] = None
    """Average whale P&L in this specific market (from subgraph).
    
    Can be used to assess if whales are winning/losing in this market.
    Positive = whales profitable, negative = whales losing.
    """
    
    whale_count_in_market: Optional[int] = None
    """Number of whales active in this market (from subgraph).
    
    Higher whale count may indicate:
    - More conviction in market direction
    - More competition for alpha
    - Better liquidity
    """

    # Simulation time (critical for backtesting)
    current_time: Optional[datetime] = None
    """Current simulation time (backtest) or wall-clock time (live).

    Strategies MUST use this instead of datetime.now(timezone.utc) for time-based
    filters (e.g., time-to-close calculations). Falls back to datetime.now(timezone.utc)
    when None (live trading).
    """

    # Unified Market Context (NEW - combines factors, metrics, exploitability)
    market_context: Optional["MarketContext"] = None
    """Unified market context combining all contextual information.
    
    This is the recommended way to access market information. It provides:
    
    1. Factor Scores (market_context.factors):
       - liquidity_factor, volume_factor, momentum_factor
       - smart_money_factor, whale_activity_factor
       - steam_move_factor, reverse_line_factor
       - composite_score
    
    2. Calculated Metrics (market_context.metrics):
       - edge, value_ratio, kelly_fraction
       - sharpe_ratio, mispricing_score
       - calibration_accuracy, days_to_resolution
    
    3. Exploitability (market_context.exploitability):
       - exploitability_score (0-100)
       - bias_score, dominant_bias
       - cascade (active, direction, stage, confidence)
       - squeeze_risk, crowding_risk
    
    4. Composite Scores:
       - trade_quality_score (0-100)
       - risk_adjusted_opportunity
    
    Usage:
        # Check if market is exploitable
        if context.market_context and context.market_context.is_exploitable(60):
            # High exploitability market
            pass
        
        # Check for cascade
        if context.market_context and context.market_context.has_cascade():
            action = context.market_context.get_recommended_action()
        
        # Use edge
        if context.market_context and context.market_context.has_edge(0.03):
            kelly = context.market_context.metrics.kelly_fraction
    """

    # Capacity analyzer for market impact modeling (Phase 2)
    capacity_analyzer: Optional["CapacityAnalyzer"] = None
    """Capacity analyzer for market impact limits (Phase 2 integration).

    When available, strategies can use this to constrain position sizes
    based on market liquidity and impact. This prevents taking positions
    that would move the market too much.

    Usage:
        if context.capacity_analyzer:
            capacity = context.capacity_analyzer.get_market_capacity(market_id)
            if capacity and capacity.max_position_usd < desired_size:
                # Reduce position size to avoid market impact
                pass
    """

    # Market Intelligence from Intelligence Service
    market_intelligence: Optional["MarketIntelligence"] = None
    """Market intelligence from the Intelligence Service.

    Provides comprehensive market analysis including:
    - quality_score: Overall market tradability (0-1)
    - liquidity_score: Market liquidity quality (0-1)
    - efficiency_score: Market efficiency (0-1)
    - volatility: Price volatility measure
    - spread: Current bid-ask spread
    - price_trend: BULLISH, BEARISH, or NEUTRAL
    - structural_features: Market structure characteristics

    Persisted to PostgreSQL for durability and backtesting.
    Falls back to database if not in cache.

    Usage:
        if context.market_intelligence:
            if context.market_intelligence.quality_score > 0.7:
                # High quality market - safe to trade
                pass
            if context.market_intelligence.price_trend == PriceTrend.BULLISH:
                # Bullish trend detected
                pass
    """

    # Maximum factor age before considered stale (minutes)
    max_factor_age_minutes: float = 90.0
    """Maximum age of factor scores before they are considered stale.

    Configurable per-context. Default: 90 minutes (Tier 2 interval + 30 min buffer
    for execution time). If factor_scores.computed_at is older than this,
    factors_are_fresh() returns False.
    """

    def get_position(self, market_id: str) -> Optional[Position]:
        """Get position for a specific market.

        Args:
            market_id: Market ID to check.

        Returns:
            Position if exists, None otherwise.
        """
        return self.current_positions.get(market_id)

    def has_position(self, market_id: str) -> bool:
        """Check if there's an existing position in a market.

        Args:
            market_id: Market ID to check.

        Returns:
            True if position exists.
        """
        return market_id in self.current_positions

    def factors_are_fresh(self) -> bool:
        """Check if factor scores are fresh enough for trading decisions.

        Returns False if:
        - No factor scores available
        - Factor scores have no computed_at timestamp
        - Factor scores are older than max_factor_age_minutes

        Returns:
            True if factors are fresh and safe to use for trading.
        """
        if self.factor_scores is None:
            return False

        computed_at = getattr(self.factor_scores, "computed_at", None)
        if computed_at is None:
            # No timestamp -- cannot verify freshness, treat as stale
            return False

        now = self.current_time or datetime.now(timezone.utc)

        # Ensure both are timezone-aware for comparison
        if computed_at.tzinfo is None:
            computed_at = computed_at.replace(tzinfo=timezone.utc)
        if now.tzinfo is None:
            now = now.replace(tzinfo=timezone.utc)

        age = now - computed_at
        return age.total_seconds() <= self.max_factor_age_minutes * 60

    def get_factor_age_minutes(self) -> Optional[float]:
        """Get the age of factor scores in minutes.

        Returns:
            Age in minutes, or None if no computed_at timestamp.
        """
        if self.factor_scores is None:
            return None

        computed_at = getattr(self.factor_scores, "computed_at", None)
        if computed_at is None:
            return None

        now = self.current_time or datetime.now(timezone.utc)

        if computed_at.tzinfo is None:
            computed_at = computed_at.replace(tzinfo=timezone.utc)
        if now.tzinfo is None:
            now = now.replace(tzinfo=timezone.utc)

        return (now - computed_at).total_seconds() / 60.0
