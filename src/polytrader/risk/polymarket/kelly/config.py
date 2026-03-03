"""
Configuration for Kelly bet sizing engine.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass
class KellyConfig:
    """Configuration parameters for Kelly bet sizing engine.
    
    All parameters are tunable to adjust risk appetite and behavior.
    """

    base_fraction: float = 0.50
    """Base fractional Kelly (0.50 for paper trading).

    Full Kelly can lead to large drawdowns. Using fractional Kelly
    reduces volatility while maintaining most of the growth benefits.
    Raised from 0.35 to 0.50 for paper trading to increase position sizes.
    """

    max_bet_fraction: float = 0.15
    """Maximum fraction of bankroll per bet (15%).

    Caps any single bet to prevent over-concentration.
    High enough for significant edge, conservative enough for risk management.
    """

    max_total_exposure: float = 0.50
    """Maximum total exposure across all active bets (50% for paper trading).

    Limits total capital at risk across the entire portfolio.
    Raised from 0.30 to 0.50 for paper trading to test portfolio effects.
    """
    
    min_edge_threshold: float = 0.01
    """Minimum edge required to place a bet (1%).
    
    Prevents betting on very small edges where transaction costs
    and uncertainty may eliminate the advantage.
    """
    
    rebalance_interval_seconds: int = 300
    """Time-based rebalancing interval (5 minutes).
    
    How often to recalculate bet sizes even without new signals.
    """
    
    bankroll_change_threshold: float = 0.05
    """Bankroll change threshold to trigger rebalance (5%).
    
    If bankroll changes by more than this, recalculate allocations.
    """
    
    correlation_decay_rate: float = 0.95
    """Correlation decay rate per hour.
    
    How quickly correlations decay over time. 0.95 means correlations
    decay by 5% per hour.
    """
    
    calibration_alpha: float = 0.7
    """Weight for strategy probability in calibration.
    
    p_calibrated = alpha * p_strategy + (1 - alpha) * p_historical
    
    Higher alpha trusts strategy more, lower alpha trusts history more.
    """
    
    uncertainty_shrinkage_factor: float = 0.0
    """Factor to adjust uncertainty-based shrinkage.

    Higher values = more conservative when uncertainty is high.
    Set to 0.0 for paper trading to DISABLE uncertainty adjustment.
    """

    drawdown_adjustment_enabled: bool = False
    """Whether to adjust bet sizes based on current drawdown.

    DISABLED for paper trading - we want to see full position sizes.
    Re-enable for live trading.
    """

    # === PAPER TRADING SIMPLIFICATION FLAGS ===
    # These flags disable complex adjustment layers for paper trading
    # to get closer to professional-style simple Kelly sizing.

    enable_bayesian_shrinkage: bool = False
    """Enable Bayesian edge shrinkage based on sample size.

    DISABLED for paper trading - strategies need to prove themselves
    without artificial handicapping. Re-enable for live trading.
    """

    enable_tail_risk_adjustment: bool = False
    """Enable tail risk (fat tail / CVaR / ruin) Kelly adjustments.

    DISABLED for paper trading - too aggressive reduction.
    Re-enable for live trading after validating strategies.
    """

    enable_spread_penalty: bool = True
    """Enable spread cost penalty on Kelly fraction.

    ENABLED - spread costs are real and should be accounted for.
    """
    
    max_drawdown_threshold: float = 0.20
    """Maximum drawdown threshold (20%).
    
    If drawdown exceeds this, significantly reduce position sizes.
    """
    
    min_calibration_samples: int = 10
    """Minimum samples needed for reliable calibration.
    
    Strategies with fewer samples use more conservative estimates.
    """
    
    correlation_cache_ttl_seconds: int = 3600
    """Time-to-live for correlation cache (1 hour).
    
    How long to cache correlation estimates before recalculating.
    """
    
    portfolio_optimization_max_bets: int = 50
    """Maximum number of bets to include in portfolio optimization.
    
    For performance, limit to top N bets by edge when portfolio is large.
    """
    
    transaction_cost_rate: float = 0.005
    """Transaction cost rate (0.5% for paper trading).

    Trading fees that reduce the effective edge. Kelly formula should be
    adjusted: f* = (p * b - q - c) / b where c is transaction cost.

    Lowered from 2% to 0.5% for paper trading. Polymarket fees are:
    - Maker: 0% on most markets
    - Taker: 0-0.5% depending on market
    - For live trading, re-evaluate based on actual execution costs.
    """
    
    def validate(self) -> None:
        """Validate configuration parameters.
        
        Raises:
            ValueError: If any parameter is invalid.
        """
        if not 0 < self.base_fraction <= 1.0:
            raise ValueError(f"base_fraction must be in (0, 1], got {self.base_fraction}")
        
        if not 0 < self.max_bet_fraction <= 1.0:
            raise ValueError(
                f"max_bet_fraction must be in (0, 1], got {self.max_bet_fraction}"
            )
        
        if not 0 < self.max_total_exposure <= 1.0:
            raise ValueError(
                f"max_total_exposure must be in (0, 1], got {self.max_total_exposure}"
            )
        
        if self.max_bet_fraction > self.max_total_exposure:
            raise ValueError(
                f"max_bet_fraction ({self.max_bet_fraction}) must be <= "
                f"max_total_exposure ({self.max_total_exposure})"
            )
        
        if not 0 <= self.min_edge_threshold < 1.0:
            raise ValueError(
                f"min_edge_threshold must be in [0, 1), got {self.min_edge_threshold}"
            )
        
        if not 0 < self.calibration_alpha <= 1.0:
            raise ValueError(
                f"calibration_alpha must be in (0, 1], got {self.calibration_alpha}"
            )
        
        if not 0 < self.correlation_decay_rate <= 1.0:
            raise ValueError(
                f"correlation_decay_rate must be in (0, 1], got {self.correlation_decay_rate}"
            )
        
        if not 0 <= self.transaction_cost_rate < 1.0:
            raise ValueError(
                f"transaction_cost_rate must be in [0, 1), got {self.transaction_cost_rate}"
            )
    
    # Edge estimation settings (Agent 10)
    use_enhanced_edge: bool = True
    """Enable enhanced edge estimation with uncertainty quantification."""
    
    min_edge_confidence: float = 0.5
    """Minimum confidence score to trade on edge estimate."""
    
    use_conservative_edge: bool = True
    """Use conservative edge estimate (lower bound) for Kelly sizing."""    
    # Correlation settings (Agent 11)
    correlation_lookback_hours: int = 720
    """Lookback window for price-based correlation (30 days)."""

    correlation_min_observations: int = 24
    """Minimum aligned price observations needed for reliable correlation."""
    
    correlation_update_interval_seconds: int = 3600
    """How often to recompute correlations in background (1 hour)."""
    
    use_price_based_correlation: bool = True
    """Use actual price data for correlations (vs category-only)."""
    
    # Portfolio variance limits (Agent 11)
    max_portfolio_variance: float = 0.0625
    """Maximum acceptable portfolio variance ((0.25)^2)."""
    
    max_correlated_positions: int = 3
    """Maximum number of highly correlated positions allowed."""
    
    high_correlation_threshold: float = 0.7
    """Threshold for considering positions highly correlated."""

    use_efficiency_aware_sizing: bool = False
    """Scale Kelly (or max fraction) by Agent 07 priority when present. Toggle for experiments."""

    # Universa tail-risk strategy caps (B1/B2): limit capital and count for tail_risk_optionality*
    max_tail_capital_pct: float = 0.10
    """Max fraction of equity in tail-risk optionality strategies (default 10%). 0 = no cap."""
    max_tail_positions: int = 20
    """Max number of open positions from tail-risk optionality strategies (default 20). 0 = no cap."""
    max_tail_position_pct: float = 0.02
    """Max fraction of equity per single tail position (default 2%). 0 = no per-position cap."""

    enable_systemic_risk_checks: bool = False
    """Enable systemic risk analysis (NetworkX PageRank + centrality).

    DISABLED by default — portfolio variance constraint (Layer 4) provides
    equivalent protection. Systemic risk adds O(n³) compute per order for
    a multiplier that rarely fires. Re-enable for large portfolios (>20 positions).
    """