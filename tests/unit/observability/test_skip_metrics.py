"""
Unit tests for skip metrics observability.

Verifies that skip tracking metrics work correctly.
"""

import pytest
from unittest.mock import patch, MagicMock

from polytrader.observability.skip_metrics import (
    record_skip,
    record_processed,
    record_execution_validator_rejection,
    record_correlation_monitor_skip,
    record_market_filter_rejection,
    get_skip_summary,
)


class TestSkipMetrics:
    """Test skip metrics tracking."""

    def test_record_skip_increments_counter(self):
        """Recording skip increments the skip counter."""
        with patch("polytrader.observability.skip_metrics._skip_counter") as mock_counter:
            record_skip(
                component="test_component",
                reason="test_reason",
                category="test_category",
                count=5,
            )

            mock_counter.inc.assert_called_once_with(
                value=5,
                labels={
                    "component": "test_component",
                    "reason": "test_reason",
                    "category": "test_category",
                }
            )

    def test_record_processed_updates_processed_counter(self):
        """Recording processed items updates processed counter."""
        with patch("polytrader.observability.skip_metrics._processed_counter") as mock_counter:
            record_processed(component="test_component", count=10)

            mock_counter.inc.assert_called_once_with(
                value=10,
                labels={"component": "test_component"}
            )

    def test_record_processed_calculates_skip_rate(self):
        """Recording processed with skipped calculates skip rate."""
        with patch("polytrader.observability.skip_metrics._processed_counter") as mock_processed, \
             patch("polytrader.observability.skip_metrics._skip_counter") as mock_skipped, \
             patch("polytrader.observability.skip_metrics._skip_rate_gauge") as mock_gauge:

            # Mock totals: 10 processed, 3 skipped
            mock_processed.get.return_value = 10
            mock_skipped.get.return_value = 3

            record_processed(component="test_component", count=10, skipped=3)

            # Skip rate should be 3/10 = 0.3
            mock_gauge.set.assert_called_once()
            call_args = mock_gauge.set.call_args
            assert abs(call_args[0][0] - 0.3) < 0.01  # 30% skip rate
            assert call_args[1]["labels"] == {"component": "test_component"}

    def test_execution_validator_rejection_helper(self):
        """ExecutionValidator rejection helper records skip with correct params."""
        with patch("polytrader.observability.skip_metrics.record_skip") as mock_record:
            record_execution_validator_rejection(
                reason="spread_too_wide",
                market_id="test_market"
            )

            mock_record.assert_called_once_with(
                component="execution_validator",
                reason="spread_too_wide",
                category="validation",
            )

    def test_correlation_monitor_skip_helper(self):
        """CorrelationMonitor skip helper records skip with count."""
        with patch("polytrader.observability.skip_metrics.record_skip") as mock_record:
            record_correlation_monitor_skip(
                reason="condition_id_markets",
                count=5
            )

            mock_record.assert_called_once_with(
                component="correlation_monitor",
                reason="condition_id_markets",
                category="risk",
                count=5,
            )

    def test_market_filter_rejection_helper(self):
        """MarketFilter rejection helper records skip."""
        with patch("polytrader.observability.skip_metrics.record_skip") as mock_record:
            record_market_filter_rejection(
                reason="low_liquidity",
                market_id="test_market"
            )

            mock_record.assert_called_once_with(
                component="market_filter",
                reason="low_liquidity",
                category="filtering",
            )

    def test_get_skip_summary_aggregates_metrics(self):
        """get_skip_summary aggregates all skip metrics by component."""
        with patch("polytrader.observability.skip_metrics._skip_counter") as mock_counter, \
             patch("polytrader.observability.skip_metrics._skip_rate_gauge") as mock_gauge:

            # Mock skip counter data
            mock_counter.get_all.return_value = {
                (("component", "execution_validator"), ("reason", "spread_too_wide"), ("category", "validation")): 10,
                (("component", "execution_validator"), ("reason", "price_too_high"), ("category", "validation")): 5,
                (("component", "market_filter"), ("reason", "low_liquidity"), ("category", "filtering")): 3,
            }

            # Mock skip rate data
            mock_gauge.get_all.return_value = {
                (("component", "execution_validator"),): 0.3,
                (("component", "market_filter"),): 0.15,
            }

            summary = get_skip_summary()

            # Verify execution_validator aggregation
            assert "execution_validator" in summary
            assert summary["execution_validator"]["total_skipped"] == 15
            assert summary["execution_validator"]["reasons"]["spread_too_wide"] == 10
            assert summary["execution_validator"]["reasons"]["price_too_high"] == 5
            assert summary["execution_validator"]["skip_rate"] == 0.3

            # Verify market_filter aggregation
            assert "market_filter" in summary
            assert summary["market_filter"]["total_skipped"] == 3
            assert summary["market_filter"]["reasons"]["low_liquidity"] == 3
            assert summary["market_filter"]["skip_rate"] == 0.15

    def test_default_count_is_one(self):
        """Default count for record_skip is 1."""
        with patch("polytrader.observability.skip_metrics._skip_counter") as mock_counter:
            record_skip(
                component="test",
                reason="test",
                category="test"
            )

            # Verify default count=1
            assert mock_counter.inc.call_args[1]["value"] == 1
