"""
Unit tests for TradePlanner ExecutionValidator config overrides.

Verifies that optional settings (execution_validator_max_spread_pct, etc.)
from config are passed into ExecutionValidator when set, and defaults
are used when unset.
"""

import pytest
from unittest.mock import MagicMock, patch


class TestTradePlannerExecutionValidatorConfig:
    """ExecutionValidator receives config overrides when provided."""

    @pytest.fixture
    def mock_db(self):
        db = MagicMock()
        db.session.return_value.__enter__ = MagicMock(return_value=MagicMock())
        db.session.return_value.__exit__ = MagicMock(return_value=None)
        return db

    def test_execution_validator_uses_defaults_when_config_unset(self, mock_db):
        """When no execution_validator_* settings are set, use current hardcoded defaults."""
        from polytrader.signals.polymarket.trade_planner import TradePlanner

        settings = MagicMock()
        settings.execution_validator_max_spread_pct = None
        settings.execution_validator_min_execution_price = None
        settings.execution_validator_max_execution_price = None
        settings.execution_validator_min_net_edge_pct = None

        with patch("polytrader.signals.polymarket.trade_planner.get_settings", return_value=settings):
            with patch("polytrader.signals.polymarket.trade_planner.get_database", return_value=mock_db):
                planner = TradePlanner(database=mock_db)

        assert planner.execution_validator.max_spread_pct == 50.0
        assert planner.execution_validator.max_execution_price == 0.97
        assert planner.execution_validator.min_execution_price == 0.03
        assert planner.execution_validator.min_net_edge_pct == 0.5

    def test_execution_validator_uses_config_overrides_when_set(self, mock_db):
        """When execution_validator_* settings are set, validator uses them."""
        from polytrader.signals.polymarket.trade_planner import TradePlanner

        settings = MagicMock()
        settings.execution_validator_max_spread_pct = 20.0
        settings.execution_validator_min_execution_price = 0.02
        settings.execution_validator_max_execution_price = 0.98
        settings.execution_validator_min_net_edge_pct = 1.0

        with patch("polytrader.signals.polymarket.trade_planner.get_settings", return_value=settings):
            with patch("polytrader.signals.polymarket.trade_planner.get_database", return_value=mock_db):
                planner = TradePlanner(database=mock_db)

        assert planner.execution_validator.max_spread_pct == 20.0
        assert planner.execution_validator.max_execution_price == 0.98
        assert planner.execution_validator.min_execution_price == 0.02
        assert planner.execution_validator.min_net_edge_pct == 1.0
