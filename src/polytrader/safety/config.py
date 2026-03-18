"""
Safety controls configuration.

Defines all safety limits and thresholds for live trading.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Optional


@dataclass
class SafetyConfig:
    """Safety controls configuration.

    All monetary values are in USD.
    All percentages are decimals (0.05 = 5%).
    """

    # ========================================================================
    # Position Limits (percentage-based — scales with portfolio size)
    # ========================================================================

    max_position_size_pct: float = 0.10
    """Maximum position size per market (% of portfolio equity).
    E.g., 0.15 = 15% → on $10k portfolio, max $1,500/market."""

    max_total_exposure_pct: float = 0.50
    """Maximum total portfolio exposure (% of portfolio equity).
    E.g., 0.50 = 50% → on $10k portfolio, max $5,000 total."""

    max_category_exposure_pct: float = 0.30
    """Maximum exposure per category (% of portfolio)."""

    max_single_position_pct: float = 0.10
    """Maximum single position as % of portfolio."""

    min_order_size: float = 1.0
    """Minimum order size (USD). Orders below this are skipped."""

    max_position_size_ceiling: float = 50000.0
    """Absolute ceiling per market (USD). Catastrophe guard regardless of portfolio size."""

    max_add_to_loser_pnl_pct: float = -0.20
    """Maximum unrealized loss (%) before blocking additional buys in the same market.
    E.g., -0.20 = block adding to a position that's down 20% or more.
    Set to None or a very negative value to disable."""

    default_stop_loss_pct: float = 0.25
    """Default stop-loss for positions without strategy-specific risk controls.
    E.g., 0.25 = exit if position drops 25% from entry."""

    # ========================================================================
    # Drawdown Limits (Circuit Breaker)
    # ========================================================================

    max_daily_drawdown_pct: float = 0.05
    """Maximum daily drawdown before circuit breaker trips (5%)."""

    max_weekly_drawdown_pct: float = 0.10
    """Maximum weekly drawdown before circuit breaker trips (10%)."""

    max_drawdown_pct: float = 0.20
    """Maximum drawdown from peak before circuit breaker trips (20%)."""

    circuit_breaker_cooldown_minutes: int = 60
    """Minutes before circuit breaker can be manually reset."""

    # ========================================================================
    # Order Rate Limiting
    # ========================================================================

    max_orders_per_minute: int = 10
    """Maximum orders per minute."""

    max_orders_per_hour: int = 100
    """Maximum orders per hour."""

    max_order_size_pct: float = 0.10
    """Maximum single order size (% of portfolio equity).
    E.g., 0.10 = 10% → on $10k portfolio, max $1,000/order."""

    rate_limit_cooldown_minutes: int = 5
    """Cooldown period after rate limit hit (minutes)."""

    # ========================================================================
    # Compliance - Market Eligibility
    # ========================================================================

    min_liquidity: float = 1000.0
    """Minimum market liquidity required (USD)."""

    min_volume_24h: float = 100.0
    """Minimum 24-hour volume required (USD)."""

    min_probability: float = 0.05
    """Minimum outcome probability (5%)."""

    max_probability: float = 0.95
    """Maximum outcome probability (95%)."""

    min_time_to_close_hours: float = 4.0
    """Minimum hours before market close to enter position."""

    max_spread_pct: float = 2.0
    """Maximum bid/ask spread ratio (spread/midpoint). 2.0 = 200% to allow
    extreme price markets where spread naturally exceeds midpoint."""

    # ========================================================================
    # Kill Switch
    # ========================================================================

    kill_switch_enabled: bool = False
    """Whether kill switch is currently active."""

    require_manual_restart: bool = True
    """Require manual approval to restart after kill switch."""

    # ========================================================================
    # Audit & Logging
    # ========================================================================

    log_all_safety_checks: bool = True
    """Log all safety check results (not just violations)."""

    log_rejected_signals: bool = True
    """Log signals rejected due to safety/compliance."""

    @property
    def min_time_to_close_seconds(self) -> float:
        """Minimum time to close in seconds."""
        return self.min_time_to_close_hours * 3600

    @classmethod
    def production(cls) -> SafetyConfig:
        """Conservative production configuration.

        Returns:
            SafetyConfig with conservative production limits.
        """
        return cls(
            # Conservative position limits (percentage-based)
            max_position_size_pct=0.05,  # 5% per market (very conservative)
            max_total_exposure_pct=0.30,  # 30% total (start small)
            max_category_exposure_pct=0.25,  # 25% max per category
            max_single_position_pct=0.05,  # 5% max per position
            # Strict drawdown limits
            max_daily_drawdown_pct=0.03,  # 3% daily (very strict)
            max_weekly_drawdown_pct=0.08,  # 8% weekly
            max_drawdown_pct=0.15,  # 15% max (strict)
            # Conservative rate limits
            max_orders_per_minute=5,  # 5/min (slow and steady)
            max_orders_per_hour=50,  # 50/hour
            max_order_size_pct=0.05,  # 5% max order
            # Strict compliance
            min_liquidity=2000.0,  # $2k min liquidity (higher)
            min_volume_24h=500.0,  # $500 min volume (higher)
            min_time_to_close_hours=6.0,  # 6 hours (more buffer)
            max_spread_pct=0.03,  # 3% max spread (tighter)
            # Anti-martingale
            max_add_to_loser_pnl_pct=-0.15,  # Block adding to positions down 15%+
            default_stop_loss_pct=0.20,  # 20% default stop-loss
            # Safety defaults
            kill_switch_enabled=False,
            require_manual_restart=True,
            log_all_safety_checks=True,
            log_rejected_signals=True,
        )

    @classmethod
    def testing(cls) -> SafetyConfig:
        """Permissive testing configuration.

        Returns:
            SafetyConfig with relaxed limits for testing.
        """
        return cls(
            # Relaxed position limits (percentage-based)
            max_position_size_pct=0.20,  # 20% per market (testing)
            max_total_exposure_pct=0.60,  # 60% total (testing)
            max_category_exposure_pct=0.40,
            max_single_position_pct=0.15,
            # Relaxed drawdown limits
            max_daily_drawdown_pct=0.10,  # 10% daily (testing)
            max_weekly_drawdown_pct=0.20,  # 20% weekly
            max_drawdown_pct=0.30,  # 30% max
            # Relaxed rate limits
            max_orders_per_minute=20,
            max_orders_per_hour=200,
            max_order_size_pct=0.20,  # 20% max order (testing)
            # Relaxed compliance
            min_liquidity=500.0,
            min_volume_24h=50.0,
            min_time_to_close_hours=1.0,
            max_spread_pct=0.10,  # 10% max spread
            # Anti-martingale
            max_add_to_loser_pnl_pct=-0.30,  # Block adding to positions down 30%+ (relaxed for testing)
            default_stop_loss_pct=0.30,  # 30% default stop-loss (relaxed for testing)
            # Testing defaults
            kill_switch_enabled=False,
            require_manual_restart=False,  # Auto-restart for testing
            log_all_safety_checks=False,  # Less verbose
            log_rejected_signals=True,
        )

    @classmethod
    def paper_trading(cls) -> SafetyConfig:
        """Paper trading configuration - realistic limits for simulated trading.

        Balances between:
        - Allowing sufficient trades to validate the system
        - Maintaining realistic risk constraints
        - Protecting against runaway losses in simulation

        Returns:
            SafetyConfig with paper trading limits.
        """
        return cls(
            # Position limits (percentage-based, scales with portfolio)
            max_position_size_pct=0.15,  # 15% per market (aligned with Kelly max_bet_fraction)
            max_total_exposure_pct=0.60,  # 60% total (raised from 50% to allow whale signals through)
            max_category_exposure_pct=0.35,  # 35% max per category
            max_single_position_pct=0.10,  # 10% max per position
            # Moderate drawdown limits
            max_daily_drawdown_pct=0.10,  # 10% daily
            max_weekly_drawdown_pct=0.12,  # 12% weekly
            max_drawdown_pct=0.20,  # 20% max
            # Reasonable rate limits
            max_orders_per_minute=10,  # 10/min
            max_orders_per_hour=100,  # 100/hour
            max_order_size_pct=0.15,  # 15% max order
            # Standard compliance
            min_liquidity=1000.0,  # $1k min liquidity
            min_volume_24h=100.0,  # $100 min volume (low - Gamma API limitation)
            min_time_to_close_hours=2.0,  # 2 hours buffer
            max_spread_pct=2.0,  # 200% max spread ratio for extreme price markets
            # Anti-martingale
            max_add_to_loser_pnl_pct=-0.20,  # Block adding to positions down 20%+
            default_stop_loss_pct=0.25,  # 25% default stop-loss
            # Paper trading defaults
            kill_switch_enabled=False,
            require_manual_restart=False,  # Auto-restart for paper trading
            log_all_safety_checks=True,  # Verbose logging to analyze behavior
            log_rejected_signals=True,
        )
