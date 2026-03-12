"""
Unit tests for factor staleness timing alignment.

Verifies that max_factor_age_minutes flows correctly from config → StrategyContext
→ signal engine, ensuring factors aren't prematurely nullified between Tier 2 runs.
"""

import pytest
from decimal import Decimal
from unittest.mock import patch, MagicMock

from polytrader.signals.polymarket.strategies.strategy_context import StrategyContext, RiskLimits


def _make_context(**overrides) -> StrategyContext:
    """Create a minimal StrategyContext with required fields."""
    defaults = dict(
        account_equity=Decimal("1000"),
        current_positions={},
        risk_limits=RiskLimits(
            max_position_size=Decimal("100"),
            max_category_exposure=Decimal("500"),
            risk_per_trade=Decimal("0.02"),
            max_drawdown=Decimal("0.20"),
        ),
    )
    defaults.update(overrides)
    return StrategyContext(**defaults)


class TestStrategyContextFactorAge:
    """Test StrategyContext.max_factor_age_minutes default and propagation."""

    def test_default_max_factor_age_is_90_minutes(self):
        """Default max_factor_age_minutes should be 90 min (Tier 2 interval + 30 min buffer)."""
        ctx = _make_context()
        assert ctx.max_factor_age_minutes == 90.0

    def test_strategy_context_accepts_custom_max_factor_age(self):
        """StrategyContext should accept custom max_factor_age_minutes."""
        ctx = _make_context(max_factor_age_minutes=120.0)
        assert ctx.max_factor_age_minutes == 120.0


class TestFactorTimingConsistency:
    """Verify timing constants are internally consistent."""

    def test_config_max_factor_age_is_90_minutes(self):
        """Config max_factor_age_minutes should be 90 min."""
        from polytrader.core.config import Settings

        settings = Settings()
        assert settings.max_factor_age_minutes == 90.0

    def test_factor_age_exceeds_tier2_interval(self):
        """max_factor_age_minutes must be >= Tier 2 interval to avoid gap."""
        from polytrader.core.config import Settings

        settings = Settings()
        # Tier 2 interval is 60 min; max_factor_age must exceed it
        assert settings.max_factor_age_minutes >= 60.0

    def test_default_matches_config(self):
        """StrategyContext default should match config default."""
        from polytrader.core.config import Settings

        settings = Settings()
        ctx = _make_context()
        assert ctx.max_factor_age_minutes == settings.max_factor_age_minutes
