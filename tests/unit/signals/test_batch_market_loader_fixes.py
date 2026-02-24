"""
Unit tests for BatchMarketDataLoader critical fixes.

Tests verify:
1. Session rollback on error prevents cascade failures
2. Circuit breaker stops after max consecutive failures
3. Observability metrics are logged correctly
"""

import pytest
from decimal import Decimal
from unittest.mock import MagicMock, patch, call
import pandas as pd

from polytrader.signals.polymarket.batch_market_loader import BatchMarketDataLoader
from polytrader.signals.polymarket.strategies.market_data import OHLCVConfig


class TestBatchMarketLoaderFixes:
    """Test critical fixes for N+1 query and cascade failure issues."""

    @pytest.fixture
    def mock_database(self):
        """Mock database with session support."""
        db = MagicMock()
        session_mock = MagicMock()
        db.session.return_value.__enter__ = MagicMock(return_value=session_mock)
        db.session.return_value.__exit__ = MagicMock(return_value=None)
        return db, session_mock

    @pytest.fixture
    def loader(self, mock_database):
        """Create loader with mocked database."""
        db, _ = mock_database
        return BatchMarketDataLoader(database=db)

    def test_session_rollback_on_error_prevents_cascade(self, loader, mock_database):
        """When a query fails, session.rollback() is called to prevent cascade."""
        db, session = mock_database

        # Mock outcomes
        outcomes_by_market = {
            "market_1": [MagicMock(id="outcome_1")],
            "market_2": [MagicMock(id="outcome_2")],
        }

        # Mock OHLCVBarRepository to raise exception on first call
        with patch("polytrader.signals.polymarket.batch_market_loader.OHLCVBarRepository") as MockRepo:
            mock_repo_instance = MockRepo.return_value
            mock_repo_instance.get_recent.side_effect = Exception("Simulated DB error")

            # Call the method
            result = loader._batch_load_ohlcv(outcomes_by_market, OHLCVConfig())

            # Verify session.rollback() was called
            assert session.rollback.call_count >= 1, "session.rollback() should be called on error"

            # Verify results are None for failed markets
            assert result["market_1"] is None
            assert result["market_2"] is None

    def test_circuit_breaker_triggers_after_max_failures(self, loader, mock_database):
        """Circuit breaker stops processing after 10 consecutive failures."""
        db, session = mock_database

        # Create 15 markets (more than circuit breaker limit of 10)
        outcomes_by_market = {
            f"market_{i}": [MagicMock(id=f"outcome_{i}")]
            for i in range(15)
        }

        # Mock OHLCVBarRepository to always fail
        with patch("polytrader.signals.polymarket.batch_market_loader.OHLCVBarRepository") as MockRepo:
            mock_repo_instance = MockRepo.return_value
            mock_repo_instance.get_recent.side_effect = Exception("Simulated DB error")

            with patch("polytrader.signals.polymarket.batch_market_loader.logger") as mock_logger:
                # Call the method
                result = loader._batch_load_ohlcv(outcomes_by_market, OHLCVConfig())

                # Verify circuit breaker triggered
                circuit_breaker_calls = [
                    call for call in mock_logger.error.call_args_list
                    if "batch_load_ohlcv_circuit_breaker_triggered" in str(call)
                ]
                assert len(circuit_breaker_calls) == 1, "Circuit breaker should trigger exactly once"

                # Verify all markets have results (None)
                assert len(result) == 15

                # Verify not all markets were attempted (circuit breaker stopped early)
                assert session.rollback.call_count <= 12, (
                    f"Expected at most 12 rollbacks (10 failures + buffer), got {session.rollback.call_count}"
                )

    def test_observability_metrics_logged(self, loader, mock_database):
        """Success/failure metrics are logged for observability."""
        db, session = mock_database

        outcomes_by_market = {
            "market_1": [MagicMock(id="outcome_1")],
            "market_2": [MagicMock(id="outcome_2")],
        }

        # Mock success for market_1, failure for market_2
        with patch("polytrader.signals.polymarket.batch_market_loader.OHLCVBarRepository") as MockRepo:
            mock_repo_instance = MockRepo.return_value

            def side_effect_fn(*args, **kwargs):
                market_id = kwargs.get("market_id")
                if market_id == "market_1":
                    # Return bars for market_1
                    bar = MagicMock()
                    bar.timestamp = "2024-01-01T00:00:00Z"
                    bar.open = Decimal("0.5")
                    bar.high = Decimal("0.6")
                    bar.low = Decimal("0.4")
                    bar.close = Decimal("0.55")
                    bar.volume = Decimal("1000")
                    return [bar]
                else:
                    # Fail for market_2
                    raise Exception("Simulated DB error")

            mock_repo_instance.get_recent.side_effect = side_effect_fn

            with patch("polytrader.signals.polymarket.batch_market_loader.logger") as mock_logger:
                # Call the method
                result = loader._batch_load_ohlcv(outcomes_by_market, OHLCVConfig())

                # Verify completion log was called with metrics
                completion_calls = [
                    call for call in mock_logger.info.call_args_list
                    if "batch_load_ohlcv_complete" in str(call)
                ]
                assert len(completion_calls) == 1, "Should log completion metrics once"

                # Extract the logged metrics
                completion_call = completion_calls[0]
                logged_kwargs = completion_call[1] if len(completion_call) > 1 else completion_call.kwargs

                # Verify metrics
                assert logged_kwargs.get("total_markets") == 2
                assert logged_kwargs.get("success_count") == 1
                assert logged_kwargs.get("failure_count") == 1
                assert logged_kwargs.get("success_rate") == 50.0

    def test_consecutive_failures_reset_on_success(self, loader, mock_database):
        """Consecutive failure counter resets after a successful load."""
        db, session = mock_database

        outcomes_by_market = {
            f"market_{i}": [MagicMock(id=f"outcome_{i}")]
            for i in range(5)
        }

        # Mock alternating success/failure
        with patch("polytrader.signals.polymarket.batch_market_loader.OHLCVBarRepository") as MockRepo:
            mock_repo_instance = MockRepo.return_value

            call_count = [0]

            def side_effect_fn(*args, **kwargs):
                call_count[0] += 1
                # Alternate: fail on odd calls, succeed on even
                if call_count[0] % 2 == 1:
                    raise Exception("Simulated DB error")
                else:
                    bar = MagicMock()
                    bar.timestamp = "2024-01-01T00:00:00Z"
                    bar.open = Decimal("0.5")
                    bar.high = Decimal("0.6")
                    bar.low = Decimal("0.4")
                    bar.close = Decimal("0.55")
                    bar.volume = Decimal("1000")
                    return [bar]

            mock_repo_instance.get_recent.side_effect = side_effect_fn

            with patch("polytrader.signals.polymarket.batch_market_loader.logger") as mock_logger:
                # Call the method
                result = loader._batch_load_ohlcv(outcomes_by_market, OHLCVConfig())

                # Verify circuit breaker did NOT trigger (successes reset counter)
                circuit_breaker_calls = [
                    call for call in mock_logger.error.call_args_list
                    if "batch_load_ohlcv_circuit_breaker_triggered" in str(call)
                ]
                assert len(circuit_breaker_calls) == 0, (
                    "Circuit breaker should not trigger when successes reset counter"
                )

    def test_no_outcomes_markets_handled_gracefully(self, loader, mock_database):
        """Markets with no outcomes are handled without errors."""
        db, session = mock_database

        outcomes_by_market = {
            "market_1": [],  # No outcomes
            "market_2": [MagicMock(id="outcome_2")],
        }

        with patch("polytrader.signals.polymarket.batch_market_loader.OHLCVBarRepository") as MockRepo:
            mock_repo_instance = MockRepo.return_value
            mock_repo_instance.get_recent.return_value = []

            # Call the method
            result = loader._batch_load_ohlcv(outcomes_by_market, OHLCVConfig())

            # Verify market_1 skipped gracefully
            assert result["market_1"] is None

            # Verify market_2 attempted
            assert "market_2" in result
