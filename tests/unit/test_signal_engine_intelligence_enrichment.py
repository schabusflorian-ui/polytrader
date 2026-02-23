"""
Unit tests for intelligence enrichment counters (M-042).

Ensures success/failure counts are incremented and exposed for diagnostics.
"""

from decimal import Decimal
from unittest.mock import MagicMock, patch

import pytest

from polytrader.core.models_polymarket import Market, MarketStatus, MarketType
from polytrader.signals.polymarket.signal_engine import (
    get_intelligence_enrichment_stats,
    reset_intelligence_enrichment_stats,
    SignalEngine,
)
from polytrader.signals.polymarket.strategies.market_data import MarketData
from polytrader.signals.polymarket.strategies.strategy_context import RiskLimits, StrategyContext


def _minimal_market() -> Market:
    return Market(
        id="test_market_m42",
        question="Test?",
        status=MarketStatus.OPEN,
        market_type=MarketType.BINARY,
    )


def _minimal_context() -> StrategyContext:
    return StrategyContext(
        account_equity=Decimal("10000"),
        current_positions={},
        risk_limits=RiskLimits(
            max_position_size=Decimal("1000"),
            max_category_exposure=Decimal("5000"),
            risk_per_trade=Decimal("0.02"),
            max_drawdown=Decimal("0.2"),
        ),
        available_capital=Decimal("10000"),
        market_conditions=None,
        portfolio_state=None,
        factor_scores=None,
        market_intelligence=None,
        market_context=None,
        ic_metrics=None,
        exploitability_metrics=None,
    )


def _minimal_market_data() -> MarketData:
    return MarketData(market=_minimal_market())


@pytest.fixture(autouse=True)
def reset_stats():
    """Reset enrichment counters before each test."""
    reset_intelligence_enrichment_stats()
    yield
    reset_intelligence_enrichment_stats()


def test_intelligence_enrichment_failure_increments_counter():
    """When get_market_intelligence raises, failure count is incremented (M-042)."""
    mock_db = MagicMock()
    with patch("polytrader.signals.polymarket.signal_engine.get_database", return_value=mock_db):
        engine = SignalEngine(database=mock_db)

    # Factor override so we skip factor DB and reach intelligence block
    factor_override = MagicMock()

    with patch("polytrader.data.intelligence.get_intelligence_api") as mock_get_api:
        mock_api = MagicMock()
        mock_api.get_market_intelligence.side_effect = RuntimeError("intelligence service down")
        mock_get_api.return_value = mock_api

        market = _minimal_market()
        market_data = _minimal_market_data()
        context = _minimal_context()

        engine._enrich_context(market, market_data, context, factor_override=factor_override)

    stats = get_intelligence_enrichment_stats()
    assert stats["failure_count"] >= 1


def test_intelligence_enrichment_success_increments_counter():
    """When get_market_intelligence returns data, success count is incremented (M-042)."""
    mock_db = MagicMock()
    with patch("polytrader.signals.polymarket.signal_engine.get_database", return_value=mock_db):
        engine = SignalEngine(database=mock_db)

    factor_override = MagicMock()

    mock_intel = MagicMock()
    mock_intel.quality_score = 0.8

    with patch("polytrader.data.intelligence.get_intelligence_api") as mock_get_api:
        mock_api = MagicMock()
        mock_api.get_market_intelligence.return_value = mock_intel
        mock_get_api.return_value = mock_api

        market = _minimal_market()
        market_data = _minimal_market_data()
        context = _minimal_context()

        engine._enrich_context(market, market_data, context, factor_override=factor_override)

    stats = get_intelligence_enrichment_stats()
    assert stats["success_count"] >= 1


def test_get_intelligence_enrichment_stats_returns_dict():
    """get_intelligence_enrichment_stats returns dict with success_count and failure_count."""
    stats = get_intelligence_enrichment_stats()
    assert "success_count" in stats
    assert "failure_count" in stats
    assert isinstance(stats["success_count"], int)
    assert isinstance(stats["failure_count"], int)
