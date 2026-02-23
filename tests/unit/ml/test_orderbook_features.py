"""
Unit tests for ML OrderbookFeatures.

Tests that OrderbookFeatures uses OrderbookAnalyzer.get_snapshot(market_id, outcome_id)
and returns expected feature dict keys.
"""

from __future__ import annotations

from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

from polytrader.ml.orderbook_features import OrderbookFeatures


def _make_snapshot_with_bids_asks():
    """Create a minimal snapshot-like object with bids/asks as list of objects with .price and .size."""
    bid1 = SimpleNamespace(price=Decimal("0.58"), size=Decimal("100"))
    bid2 = SimpleNamespace(price=Decimal("0.60"), size=Decimal("200"))
    ask1 = SimpleNamespace(price=Decimal("0.61"), size=Decimal("150"))
    ask2 = SimpleNamespace(price=Decimal("0.62"), size=Decimal("100"))
    return SimpleNamespace(
        bids=[bid1, bid2],
        asks=[ask1, ask2],
    )


class TestOrderbookFeaturesGetSnapshot:
    """Test that OrderbookFeatures passes market_id and outcome_id to analyzer.get_snapshot."""

    def test_extract_calls_get_snapshot_with_market_id_and_outcome_id(self):
        """extract(market_id, outcome_id, current_price) calls analyzer.get_snapshot(market_id, outcome_id)."""
        mock_analyzer = MagicMock()
        snapshot = _make_snapshot_with_bids_asks()
        mock_analyzer.get_snapshot.return_value = snapshot

        features = OrderbookFeatures()
        features.analyzer = mock_analyzer

        features.extract("market-123", "outcome-456", 0.59)

        mock_analyzer.get_snapshot.assert_called_once_with("market-123", "outcome-456")

    def test_extract_returns_features_when_snapshot_present(self):
        """extract returns dict with expected keys and computed values when snapshot has bids/asks."""
        mock_analyzer = MagicMock()
        snapshot = _make_snapshot_with_bids_asks()
        mock_analyzer.get_snapshot.return_value = snapshot

        features = OrderbookFeatures()
        features.analyzer = mock_analyzer

        result = features.extract("market-123", "outcome-456", 0.59)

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

    def test_get_execution_quality_score_passes_market_id(self):
        """get_execution_quality_score(market_id, outcome_id, current_price) passes market_id to extract."""
        mock_analyzer = MagicMock()
        snapshot = _make_snapshot_with_bids_asks()
        mock_analyzer.get_snapshot.return_value = snapshot

        features = OrderbookFeatures()
        features.analyzer = mock_analyzer

        features.get_execution_quality_score("mkt-1", "out-2", 0.5)

        mock_analyzer.get_snapshot.assert_called_once_with("mkt-1", "out-2")

    def test_should_avoid_execution_passes_market_id(self):
        """should_avoid_execution(market_id, outcome_id, ...) passes market_id to extract."""
        mock_analyzer = MagicMock()
        snapshot = _make_snapshot_with_bids_asks()
        mock_analyzer.get_snapshot.return_value = snapshot

        features = OrderbookFeatures()
        features.analyzer = mock_analyzer

        features.should_avoid_execution("mkt-1", "out-2", 0.5)

        mock_analyzer.get_snapshot.assert_called_once_with("mkt-1", "out-2")


class TestOrderbookAnalyzerGetSnapshotDelegate:
    """Test that OrderbookAnalyzer.get_snapshot delegates to _get_latest_snapshot."""

    def test_get_snapshot_returns_same_as_get_latest_snapshot(self):
        """get_snapshot(market_id, outcome_id) returns _get_latest_snapshot(market_id, outcome_id)."""
        from polytrader.signals.polymarket.orderbook_analyzer import OrderbookAnalyzer

        analyzer = OrderbookAnalyzer()
        dummy_snapshot = object()
        analyzer._get_latest_snapshot = MagicMock(return_value=dummy_snapshot)

        result = analyzer.get_snapshot("market-1", "outcome-2")

        analyzer._get_latest_snapshot.assert_called_once_with("market-1", "outcome-2")
        assert result is dummy_snapshot
