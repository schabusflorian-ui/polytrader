"""
E2E / integration tests for ML OrderbookFeatures (M-044).

Exercises OrderbookFeatures.extract / get_execution_quality_score / should_avoid_execution
with analyzer.get_snapshot(market_id, outcome_id). No DB required (mock analyzer).
"""

from __future__ import annotations

from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

from polytrader.ml.orderbook_features import OrderbookFeatures


def _make_snapshot_for_ml(market_id: str, outcome_id: str):
    """Build a snapshot-like object with bids/asks as list of .price/.size for OrderbookFeatures.extract."""
    bids = [
        SimpleNamespace(price=Decimal("0.58"), size=Decimal("100")),
        SimpleNamespace(price=Decimal("0.60"), size=Decimal("200")),
    ]
    asks = [
        SimpleNamespace(price=Decimal("0.61"), size=Decimal("150")),
        SimpleNamespace(price=Decimal("0.62"), size=Decimal("100")),
    ]
    return SimpleNamespace(bids=bids, asks=asks)


class TestOrderbookFeaturesE2E:
    """E2E: OrderbookFeatures with OrderbookAnalyzer get_snapshot(market_id, outcome_id)."""

    def test_orderbook_features_extract_via_analyzer_get_snapshot(self):
        """OrderbookFeatures.extract(market_id, outcome_id, price) calls analyzer.get_snapshot(market_id, outcome_id) and returns features."""
        market_id = "market-e2e-123"
        outcome_id = "outcome-e2e-456"
        current_price = 0.59

        snapshot = _make_snapshot_for_ml(market_id, outcome_id)
        mock_analyzer = MagicMock()
        mock_analyzer.get_snapshot = MagicMock(return_value=snapshot)

        features = OrderbookFeatures()
        features.analyzer = mock_analyzer

        result = features.extract(market_id, outcome_id, current_price)

        mock_analyzer.get_snapshot.assert_called_once_with(market_id, outcome_id)
        assert "spread" in result
        assert "spread_pct" in result
        assert "imbalance" in result
        assert "buy_pressure" in result
        assert "sell_pressure" in result
        assert "depth_quality" in result
        assert "has_whale_orders" in result
        assert "execution_risk" in result
        assert result["spread"] is not None
        assert result["buy_pressure"] + result["sell_pressure"] == pytest.approx(1.0)

    def test_orderbook_features_get_execution_quality_score_e2e(self):
        """OrderbookFeatures.get_execution_quality_score(market_id, outcome_id, price) uses get_snapshot(market_id, outcome_id)."""
        market_id = "market-e2e-789"
        outcome_id = "outcome-e2e-012"
        snapshot = _make_snapshot_for_ml(market_id, outcome_id)
        mock_analyzer = MagicMock()
        mock_analyzer.get_snapshot = MagicMock(return_value=snapshot)

        features = OrderbookFeatures()
        features.analyzer = mock_analyzer

        score = features.get_execution_quality_score(market_id, outcome_id, 0.5)

        mock_analyzer.get_snapshot.assert_called_once_with(market_id, outcome_id)
        assert 0.0 <= score <= 1.0

    def test_orderbook_features_should_avoid_execution_e2e(self):
        """OrderbookFeatures.should_avoid_execution(market_id, outcome_id, ...) uses get_snapshot(market_id, outcome_id)."""
        market_id = "market-e2e-avoid"
        outcome_id = "outcome-e2e-avoid"
        snapshot = _make_snapshot_for_ml(market_id, outcome_id)
        mock_analyzer = MagicMock()
        mock_analyzer.get_snapshot = MagicMock(return_value=snapshot)

        features = OrderbookFeatures()
        features.analyzer = mock_analyzer

        should_avoid, reason = features.should_avoid_execution(
            market_id, outcome_id, 0.5, max_spread_pct=5.0, max_execution_risk=0.8
        )

        mock_analyzer.get_snapshot.assert_called_once_with(market_id, outcome_id)
        assert isinstance(should_avoid, bool)
        assert isinstance(reason, str)
