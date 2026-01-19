"""
Unit tests for KellyMetrics and MetricsCollector.
"""

from datetime import datetime
from decimal import Decimal

import pytest

from polytrader.risk.polymarket.kelly.kelly_metrics import KellyMetrics, MetricsCollector


class TestKellyMetrics:
    """Test KellyMetrics dataclass."""

    def test_create_metrics(self):
        """Test creating metrics."""
        metrics = KellyMetrics(
            kelly_fraction=0.1,
            kelly_fraction_used=0.08,
            position_size=Decimal("100"),
            edge_before_fees=0.05,
            edge_after_fees=0.03,
            calibrated_probability=0.65,
            probability_uncertainty=0.1,
            slippage=Decimal("0.01"),
            market_impact=Decimal("0.005"),
            effective_price=Decimal("0.61"),
            total_kelly_fraction=0.15,
            num_active_bets=3,
            expected_return=5.0,
            bet_id="bet1",
            strategy_name="test_strategy",
            market_id="market1",
        )

        assert metrics.kelly_fraction == 0.1
        assert metrics.kelly_fraction_used == 0.08
        assert metrics.position_size == Decimal("100")
        assert metrics.edge_before_fees == 0.05
        assert metrics.edge_after_fees == 0.03

    def test_metrics_with_tail_risk(self):
        """Test metrics with tail risk data."""
        metrics = KellyMetrics(
            kelly_fraction=0.1,
            kelly_fraction_used=0.08,
            position_size=Decimal("100"),
            edge_before_fees=0.05,
            edge_after_fees=0.03,
            calibrated_probability=0.65,
            probability_uncertainty=0.1,
            slippage=Decimal("0.01"),
            market_impact=Decimal("0.005"),
            effective_price=Decimal("0.61"),
            total_kelly_fraction=0.15,
            num_active_bets=3,
            expected_return=5.0,
            bet_id="bet1",
            strategy_name="test_strategy",
            market_id="market1",
            var_95=0.05,
            cvar_95=0.08,
            tail_index=2.5,
            risk_of_ruin=0.01,
        )

        assert metrics.var_95 == 0.05
        assert metrics.cvar_95 == 0.08
        assert metrics.tail_index == 2.5
        assert metrics.risk_of_ruin == 0.01


class TestMetricsCollector:
    """Test MetricsCollector."""

    @pytest.fixture
    def collector(self):
        """Create collector."""
        return MetricsCollector()

    @pytest.fixture
    def sample_metrics(self):
        """Create sample metrics."""
        return KellyMetrics(
            kelly_fraction=0.1,
            kelly_fraction_used=0.08,
            position_size=Decimal("100"),
            edge_before_fees=0.05,
            edge_after_fees=0.03,
            calibrated_probability=0.65,
            probability_uncertainty=0.1,
            slippage=Decimal("0.01"),
            market_impact=Decimal("0.005"),
            effective_price=Decimal("0.61"),
            total_kelly_fraction=0.15,
            num_active_bets=3,
            expected_return=5.0,
            bet_id="bet1",
            strategy_name="test_strategy",
            market_id="market1",
        )

    def test_record_metrics(self, collector, sample_metrics):
        """Test recording metrics."""
        collector.record_metrics(sample_metrics)

        assert len(collector.get_all_metrics()) == 1
        assert collector.get_all_metrics()[0] == sample_metrics

    def test_get_all_metrics(self, collector, sample_metrics):
        """Test getting all metrics."""
        collector.record_metrics(sample_metrics)
        collector.record_metrics(sample_metrics)

        all_metrics = collector.get_all_metrics()
        assert len(all_metrics) == 2

    def test_export_prometheus(self, collector, sample_metrics):
        """Test Prometheus export."""
        collector.record_metrics(sample_metrics)

        prometheus = collector.export_metrics(format="prometheus")

        assert "kelly_fraction" in prometheus
        # Position size is not exported in Prometheus format, only numeric metrics
        assert "bet1" in prometheus or "bet_id" in prometheus.lower()

    def test_export_json(self, collector, sample_metrics):
        """Test JSON export."""
        collector.record_metrics(sample_metrics)

        json_str = collector.export_metrics(format="json")

        assert json_str.startswith("[")
        assert "kelly_fraction" in json_str
        assert "position_size" in json_str

    def test_export_unsupported_format(self, collector, sample_metrics):
        """Test unsupported export format."""
        collector.record_metrics(sample_metrics)

        result = collector.export_metrics(format="unsupported")

        assert result == ""

    def test_clear_metrics(self, collector, sample_metrics):
        """Test clearing metrics."""
        collector.record_metrics(sample_metrics)
        assert len(collector.get_all_metrics()) == 1

        collector.clear_metrics()
        assert len(collector.get_all_metrics()) == 0

    def test_get_metrics_summary(self, collector, sample_metrics):
        """Test getting metrics summary."""
        collector.record_metrics(sample_metrics)

        summary = collector.get_metrics_summary()

        assert "total_events" in summary
        assert summary["total_events"] == 1
        assert "avg_kelly_fraction" in summary or "kelly_fraction" in str(summary)
