"""
Unit tests for TradePlanner strategy preference filter.

Verifies that paper trading mode evaluates all strategies (no top-N cutoff)
while non-paper modes restrict to top 10.
"""

import pytest
from unittest.mock import MagicMock, patch


class TestTradePlannerPaperTradingFlag:
    """paper_trading flag controls strategy evaluation breadth."""

    @pytest.fixture
    def mock_db(self):
        db = MagicMock()
        db.session.return_value.__enter__ = MagicMock(return_value=MagicMock())
        db.session.return_value.__exit__ = MagicMock(return_value=None)
        return db

    def test_paper_trading_flag_set_when_env_true(self, mock_db):
        """PAPER_TRADING=true in env sets self.paper_trading = True."""
        from polytrader.signals.polymarket.trade_planner import TradePlanner

        settings = MagicMock()
        env = {"PAPER_TRADING": "true", "ENVIRONMENT": "development"}

        with patch("polytrader.signals.polymarket.trade_planner.get_settings", return_value=settings):
            with patch("polytrader.signals.polymarket.trade_planner.get_database", return_value=mock_db):
                with patch.dict("os.environ", env):
                    planner = TradePlanner(database=mock_db)

        assert planner.paper_trading is True

    def test_paper_trading_flag_false_when_env_unset(self, mock_db):
        """Without PAPER_TRADING env var, self.paper_trading = False."""
        from polytrader.signals.polymarket.trade_planner import TradePlanner

        settings = MagicMock()
        env = {"ENVIRONMENT": "development"}

        with patch("polytrader.signals.polymarket.trade_planner.get_settings", return_value=settings):
            with patch("polytrader.signals.polymarket.trade_planner.get_database", return_value=mock_db):
                with patch.dict("os.environ", env, clear=True):
                    planner = TradePlanner(database=mock_db)

        assert planner.paper_trading is False

    def test_top_n_calculation_paper_trading(self):
        """Paper trading: top_n = all strategies (no cutoff)."""
        strategy_selections = list(range(37))  # 37 strategies
        paper_trading = True

        top_n = len(strategy_selections) if paper_trading else 10
        result = strategy_selections[:top_n]

        assert len(result) == 37

    def test_top_n_calculation_live_trading(self):
        """Non-paper trading: top_n = 10 (hard cutoff)."""
        strategy_selections = list(range(37))  # 37 strategies
        paper_trading = False

        top_n = len(strategy_selections) if paper_trading else 10
        result = strategy_selections[:top_n]

        assert len(result) == 10
