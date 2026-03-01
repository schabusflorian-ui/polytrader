"""Unit tests for OrderbookIngestionService hybrid ingestion approach.

Tests that:
- Gamma API values are used for best_bid/best_ask/spread (correct binary market values)
- WS depth data is preferred over CLOB REST when available
- Graceful fallback to CLOB REST when WS data is absent or unparseable
- complement_orderbook works correctly with WS-sourced depth
- GammaClient antibot_delay and market_cache_ttl are configurable
"""

from decimal import Decimal
from unittest.mock import MagicMock, patch

import pytest

from polytrader.core.models_polymarket import OrderbookSnapshot
from polytrader.data.ingestion.orderbook_ingestion import OrderbookIngestionService
from polytrader.data.polymarket import GammaClient


@pytest.fixture
def mock_clob_snapshot():
    """Create a mock CLOB orderbook snapshot with per-token values.

    CLOB API returns per-token orderbooks. For binary markets:
    - best_bid is correct (YES bids)
    - best_ask is WRONG (should be 1 - NO_bid, not YES asks)
    """
    return OrderbookSnapshot(
        market_id="temp",  # Will be overridden
        outcome_id="temp",  # Will be overridden
        best_bid_price=Decimal("0.002"),  # Correct (YES bids)
        best_ask_price=Decimal("0.999"),  # WRONG! Should be ~0.003
        spread=Decimal("0.997"),  # WRONG spread
        midpoint=Decimal("0.5005"),  # WRONG midpoint
        best_bid_size=Decimal("100"),
        best_ask_size=Decimal("50"),
        bids=[{"price": Decimal("0.002"), "size": Decimal("100")}],
        asks=[{"price": Decimal("0.999"), "size": Decimal("50")}],
        bid_depth=Decimal("100"),
        ask_depth=Decimal("50"),
        total_depth=Decimal("150"),
        imbalance_ratio=2.0,
    )


@pytest.fixture
def mock_gamma_market():
    """Create mock Gamma API response with correct combined values.

    Gamma API correctly combines YES/NO orderbooks:
    - bestAsk for YES = 1 - NO_bestBid
    """
    return {
        "id": "558972",
        "bestBid": "0.002",  # Correct
        "bestAsk": "0.003",  # Correct (1 - NO_bid of 0.997)
        "spread": "0.001",  # Correct
    }


@pytest.fixture
def mock_database():
    """Create mock database with session context manager."""
    database = MagicMock()
    session_ctx = MagicMock()
    session = MagicMock()
    session.__enter__ = MagicMock(return_value=session)
    session.__exit__ = MagicMock(return_value=None)
    database.session.return_value = session_ctx
    session_ctx.__enter__ = MagicMock(return_value=session)
    session_ctx.__exit__ = MagicMock(return_value=None)
    return database


@pytest.fixture
def mock_ws_data():
    """Create mock WebSocket orderbook message.

    Same format as Polymarket WS book event — verified by shadow experiment
    (100/100 price match with CLOB REST).
    """
    return {
        "event_type": "book",
        "asset_id": "token_xyz",
        "market": "0xabc123",
        "timestamp": 1706000000000,
        "bids": [
            {"price": "0.002", "size": "100"},
            {"price": "0.001", "size": "200"},
        ],
        "asks": [
            {"price": "0.999", "size": "50"},
            {"price": "0.998", "size": "75"},
        ],
    }


class TestIngestSnapshotHybrid:
    """Tests for ingest_snapshot() Gamma + CLOB hybrid behavior."""

    def test_gamma_values_override_clob_values(
        self, mock_database, mock_clob_snapshot, mock_gamma_market
    ):
        """When Gamma API returns valid data, its values override CLOB values."""
        clob_client = MagicMock()
        clob_client.get_orderbook.return_value = mock_clob_snapshot

        gamma_client = MagicMock()
        gamma_client.get_market.return_value = mock_gamma_market

        # Mock repositories
        market_repo = MagicMock()
        market_repo.resolve_to_db_market_id.return_value = "558972"

        outcome_repo = MagicMock()
        mock_outcome = MagicMock()
        mock_outcome.id = "outcome-123"
        outcome_repo.get_by_clob_token_id.return_value = mock_outcome

        snapshot_repo = MagicMock()
        captured_snapshot = None

        def capture_create(snapshot):
            nonlocal captured_snapshot
            captured_snapshot = snapshot

        snapshot_repo.create = capture_create

        with patch(
            "polytrader.data.ingestion.orderbook_ingestion.MarketRepository",
            return_value=market_repo,
        ), patch(
            "polytrader.data.ingestion.orderbook_ingestion.OutcomeRepository",
            return_value=outcome_repo,
        ), patch(
            "polytrader.data.ingestion.orderbook_ingestion.OrderbookSnapshotRepository",
            return_value=snapshot_repo,
        ):
            service = OrderbookIngestionService(
                database=mock_database,
                clob_client=clob_client,
                gamma_client=gamma_client,
            )
            result = service.ingest_snapshot("558972", "token_xyz")

        assert result == "ok"
        assert captured_snapshot is not None

        # Gamma values should be used (correct binary market values)
        assert captured_snapshot.best_bid_price == Decimal("0.002")
        assert captured_snapshot.best_ask_price == Decimal("0.003")  # Gamma value, not 0.999
        assert captured_snapshot.spread == Decimal("0.001")  # Gamma value, not 0.997
        assert captured_snapshot.midpoint == Decimal("0.0025")  # (0.002 + 0.003) / 2

        # CLOB depth arrays should be preserved
        assert captured_snapshot.bids == [{"price": Decimal("0.002"), "size": Decimal("100")}]
        assert captured_snapshot.asks == [{"price": Decimal("0.999"), "size": Decimal("50")}]

    def test_fallback_to_clob_when_gamma_fails(
        self, mock_database, mock_clob_snapshot
    ):
        """When Gamma API fails, fall back to CLOB-only values."""
        clob_client = MagicMock()
        clob_client.get_orderbook.return_value = mock_clob_snapshot

        gamma_client = MagicMock()
        gamma_client.get_market.side_effect = Exception("Gamma API error")

        market_repo = MagicMock()
        market_repo.resolve_to_db_market_id.return_value = "558972"

        outcome_repo = MagicMock()
        mock_outcome = MagicMock()
        mock_outcome.id = "outcome-123"
        outcome_repo.get_by_clob_token_id.return_value = mock_outcome

        snapshot_repo = MagicMock()
        captured_snapshot = None

        def capture_create(snapshot):
            nonlocal captured_snapshot
            captured_snapshot = snapshot

        snapshot_repo.create = capture_create

        with patch(
            "polytrader.data.ingestion.orderbook_ingestion.MarketRepository",
            return_value=market_repo,
        ), patch(
            "polytrader.data.ingestion.orderbook_ingestion.OutcomeRepository",
            return_value=outcome_repo,
        ), patch(
            "polytrader.data.ingestion.orderbook_ingestion.OrderbookSnapshotRepository",
            return_value=snapshot_repo,
        ):
            service = OrderbookIngestionService(
                database=mock_database,
                clob_client=clob_client,
                gamma_client=gamma_client,
            )
            result = service.ingest_snapshot("558972", "token_xyz")

        assert result == "ok"
        assert captured_snapshot is not None

        # CLOB values should be used (fallback)
        assert captured_snapshot.best_bid_price == Decimal("0.002")
        assert captured_snapshot.best_ask_price == Decimal("0.999")  # CLOB value (wrong)
        assert captured_snapshot.spread == Decimal("0.997")  # CLOB value (wrong)

    def test_fallback_when_gamma_returns_none_values(
        self, mock_database, mock_clob_snapshot
    ):
        """When Gamma API returns None for bestBid/bestAsk, fall back to CLOB."""
        clob_client = MagicMock()
        clob_client.get_orderbook.return_value = mock_clob_snapshot

        gamma_client = MagicMock()
        gamma_client.get_market.return_value = {
            "id": "558972",
            "bestBid": None,  # Missing data
            "bestAsk": None,
            "spread": None,
        }

        market_repo = MagicMock()
        market_repo.resolve_to_db_market_id.return_value = "558972"

        outcome_repo = MagicMock()
        mock_outcome = MagicMock()
        mock_outcome.id = "outcome-123"
        outcome_repo.get_by_clob_token_id.return_value = mock_outcome

        snapshot_repo = MagicMock()
        captured_snapshot = None

        def capture_create(snapshot):
            nonlocal captured_snapshot
            captured_snapshot = snapshot

        snapshot_repo.create = capture_create

        with patch(
            "polytrader.data.ingestion.orderbook_ingestion.MarketRepository",
            return_value=market_repo,
        ), patch(
            "polytrader.data.ingestion.orderbook_ingestion.OutcomeRepository",
            return_value=outcome_repo,
        ), patch(
            "polytrader.data.ingestion.orderbook_ingestion.OrderbookSnapshotRepository",
            return_value=snapshot_repo,
        ):
            service = OrderbookIngestionService(
                database=mock_database,
                clob_client=clob_client,
                gamma_client=gamma_client,
            )
            result = service.ingest_snapshot("558972", "token_xyz")

        assert result == "ok"
        assert captured_snapshot is not None

        # CLOB values should be used (Gamma returned None)
        assert captured_snapshot.best_bid_price == Decimal("0.002")
        assert captured_snapshot.best_ask_price == Decimal("0.999")


class TestIngestSnapshotsBulkHybrid:
    """Tests for ingest_snapshots_bulk() Gamma + CLOB hybrid behavior."""

    def test_bulk_uses_gamma_values(
        self, mock_database, mock_clob_snapshot, mock_gamma_market
    ):
        """Bulk ingestion should use Gamma values for best_bid/ask/spread."""
        clob_client = MagicMock()
        clob_client.get_orderbook.return_value = mock_clob_snapshot

        gamma_client = MagicMock()
        gamma_client.get_market.return_value = mock_gamma_market

        market_repo = MagicMock()
        market_repo.resolve_to_db_market_id.return_value = "558972"

        outcome_repo = MagicMock()
        mock_outcome = MagicMock()
        mock_outcome.id = "outcome-123"
        outcome_repo.get_by_clob_token_id.return_value = mock_outcome

        snapshot_repo = MagicMock()
        captured_snapshots = None

        def capture_bulk_create(snapshots):
            nonlocal captured_snapshots
            captured_snapshots = snapshots

        snapshot_repo.bulk_create = capture_bulk_create

        with patch(
            "polytrader.data.ingestion.orderbook_ingestion.MarketRepository",
            return_value=market_repo,
        ), patch(
            "polytrader.data.ingestion.orderbook_ingestion.OutcomeRepository",
            return_value=outcome_repo,
        ), patch(
            "polytrader.data.ingestion.orderbook_ingestion.OrderbookSnapshotRepository",
            return_value=snapshot_repo,
        ):
            service = OrderbookIngestionService(
                database=mock_database,
                clob_client=clob_client,
                gamma_client=gamma_client,
            )
            count = service.ingest_snapshots_bulk([("558972", "token_xyz")])

        assert count == 1
        assert captured_snapshots is not None
        assert len(captured_snapshots) == 1

        snapshot = captured_snapshots[0]
        # Gamma values should be used
        assert snapshot.best_bid_price == Decimal("0.002")
        assert snapshot.best_ask_price == Decimal("0.003")  # Gamma value
        assert snapshot.spread == Decimal("0.001")  # Gamma value
        assert snapshot.midpoint == Decimal("0.0025")

    def test_bulk_fallback_when_gamma_fails(
        self, mock_database, mock_clob_snapshot
    ):
        """Bulk ingestion should fall back to CLOB when Gamma fails."""
        clob_client = MagicMock()
        clob_client.get_orderbook.return_value = mock_clob_snapshot

        gamma_client = MagicMock()
        gamma_client.get_market.side_effect = Exception("Gamma API timeout")

        market_repo = MagicMock()
        market_repo.resolve_to_db_market_id.return_value = "558972"

        outcome_repo = MagicMock()
        mock_outcome = MagicMock()
        mock_outcome.id = "outcome-123"
        outcome_repo.get_by_clob_token_id.return_value = mock_outcome

        snapshot_repo = MagicMock()
        captured_snapshots = None

        def capture_bulk_create(snapshots):
            nonlocal captured_snapshots
            captured_snapshots = snapshots

        snapshot_repo.bulk_create = capture_bulk_create

        with patch(
            "polytrader.data.ingestion.orderbook_ingestion.MarketRepository",
            return_value=market_repo,
        ), patch(
            "polytrader.data.ingestion.orderbook_ingestion.OutcomeRepository",
            return_value=outcome_repo,
        ), patch(
            "polytrader.data.ingestion.orderbook_ingestion.OrderbookSnapshotRepository",
            return_value=snapshot_repo,
        ):
            service = OrderbookIngestionService(
                database=mock_database,
                clob_client=clob_client,
                gamma_client=gamma_client,
            )
            count = service.ingest_snapshots_bulk([("558972", "token_xyz")])

        assert count == 1
        assert captured_snapshots is not None
        assert len(captured_snapshots) == 1

        snapshot = captured_snapshots[0]
        # CLOB values should be used (fallback)
        assert snapshot.best_bid_price == Decimal("0.002")
        assert snapshot.best_ask_price == Decimal("0.999")  # CLOB value


class TestServiceLifecycle:
    """Tests for service initialization and cleanup."""

    def test_gamma_client_injected(self, mock_database):
        """GammaClient can be injected or created by default."""
        clob_client = MagicMock()
        gamma_client = MagicMock()
        service = OrderbookIngestionService(
            database=mock_database,
            clob_client=clob_client,
            gamma_client=gamma_client,
        )
        assert service.gamma_client is gamma_client

    def test_close_closes_gamma_client(self, mock_database):
        """close() should close both CLOB and Gamma clients."""
        clob_client = MagicMock()
        gamma_client = MagicMock()

        service = OrderbookIngestionService(
            database=mock_database,
            clob_client=clob_client,
            gamma_client=gamma_client,
        )
        service.close()

        clob_client.close.assert_called_once()
        gamma_client.close.assert_called_once()


class TestWSDataPath:
    """Tests for WebSocket depth data path (Phase 2).

    Verifies that when ws_data is provided with event_type="book",
    depth is parsed from WS (no CLOB REST call). Gamma API still
    provides corrected best_bid/best_ask/spread.
    """

    def test_ws_data_skips_clob_rest(
        self, mock_database, mock_ws_data, mock_gamma_market
    ):
        """When ws_data with event_type='book' is provided, CLOB REST is NOT called."""
        clob_client = MagicMock()
        gamma_client = MagicMock()
        gamma_client.get_market.return_value = mock_gamma_market

        market_repo = MagicMock()
        market_repo.resolve_to_db_market_id.return_value = "558972"

        outcome_repo = MagicMock()
        mock_outcome = MagicMock()
        mock_outcome.id = "outcome-123"
        mock_outcome.name = "Yes"
        outcome_repo.get_by_clob_token_id.return_value = mock_outcome

        snapshot_repo = MagicMock()
        captured_snapshot = None

        def capture_create(snapshot):
            nonlocal captured_snapshot
            captured_snapshot = snapshot

        snapshot_repo.create = capture_create

        with patch(
            "polytrader.data.ingestion.orderbook_ingestion.MarketRepository",
            return_value=market_repo,
        ), patch(
            "polytrader.data.ingestion.orderbook_ingestion.OutcomeRepository",
            return_value=outcome_repo,
        ), patch(
            "polytrader.data.ingestion.orderbook_ingestion.OrderbookSnapshotRepository",
            return_value=snapshot_repo,
        ):
            service = OrderbookIngestionService(
                database=mock_database,
                clob_client=clob_client,
                gamma_client=gamma_client,
            )
            result = service.ingest_snapshot("558972", "token_xyz", ws_data=mock_ws_data)

        assert result == "ok"
        # CLOB REST should NOT have been called
        clob_client.get_orderbook.assert_not_called()
        # WS depth should be in snapshot
        assert captured_snapshot is not None
        assert len(captured_snapshot.bids) == 2
        assert len(captured_snapshot.asks) == 2

    def test_ws_data_non_book_event_falls_back_to_rest(
        self, mock_database, mock_clob_snapshot, mock_gamma_market
    ):
        """When ws_data has event_type != 'book', CLOB REST IS called (fallback)."""
        delta_ws_data = {
            "event_type": "delta",
            "asset_id": "token_xyz",
            "market": "0xabc123",
            "bids": [{"price": "0.5", "size": "10"}],
            "asks": [],
        }

        clob_client = MagicMock()
        clob_client.get_orderbook.return_value = mock_clob_snapshot
        gamma_client = MagicMock()
        gamma_client.get_market.return_value = mock_gamma_market

        market_repo = MagicMock()
        market_repo.resolve_to_db_market_id.return_value = "558972"

        outcome_repo = MagicMock()
        mock_outcome = MagicMock()
        mock_outcome.id = "outcome-123"
        mock_outcome.name = "Yes"
        outcome_repo.get_by_clob_token_id.return_value = mock_outcome

        snapshot_repo = MagicMock()

        with patch(
            "polytrader.data.ingestion.orderbook_ingestion.MarketRepository",
            return_value=market_repo,
        ), patch(
            "polytrader.data.ingestion.orderbook_ingestion.OutcomeRepository",
            return_value=outcome_repo,
        ), patch(
            "polytrader.data.ingestion.orderbook_ingestion.OrderbookSnapshotRepository",
            return_value=snapshot_repo,
        ):
            service = OrderbookIngestionService(
                database=mock_database,
                clob_client=clob_client,
                gamma_client=gamma_client,
            )
            result = service.ingest_snapshot("558972", "token_xyz", ws_data=delta_ws_data)

        assert result == "ok"
        # CLOB REST SHOULD have been called (fallback from non-book event)
        clob_client.get_orderbook.assert_called_once()

    def test_ws_data_parse_failure_falls_back_to_rest(
        self, mock_database, mock_clob_snapshot, mock_gamma_market
    ):
        """When ws_data has malformed bids, CLOB REST IS called (fallback)."""
        malformed_ws_data = {
            "event_type": "book",
            "asset_id": "token_xyz",
            "market": "0xabc123",
            "bids": [{"bad_key": "no_price"}],  # Missing "price" key
            "asks": [],
        }

        clob_client = MagicMock()
        clob_client.get_orderbook.return_value = mock_clob_snapshot
        gamma_client = MagicMock()
        gamma_client.get_market.return_value = mock_gamma_market

        market_repo = MagicMock()
        market_repo.resolve_to_db_market_id.return_value = "558972"

        outcome_repo = MagicMock()
        mock_outcome = MagicMock()
        mock_outcome.id = "outcome-123"
        mock_outcome.name = "Yes"
        outcome_repo.get_by_clob_token_id.return_value = mock_outcome

        snapshot_repo = MagicMock()

        with patch(
            "polytrader.data.ingestion.orderbook_ingestion.MarketRepository",
            return_value=market_repo,
        ), patch(
            "polytrader.data.ingestion.orderbook_ingestion.OutcomeRepository",
            return_value=outcome_repo,
        ), patch(
            "polytrader.data.ingestion.orderbook_ingestion.OrderbookSnapshotRepository",
            return_value=snapshot_repo,
        ):
            service = OrderbookIngestionService(
                database=mock_database,
                clob_client=clob_client,
                gamma_client=gamma_client,
            )
            result = service.ingest_snapshot("558972", "token_xyz", ws_data=malformed_ws_data)

        assert result == "ok"
        # CLOB REST SHOULD have been called (fallback from parse failure)
        clob_client.get_orderbook.assert_called_once()

    def test_ws_data_none_uses_rest(
        self, mock_database, mock_clob_snapshot, mock_gamma_market
    ):
        """When ws_data=None (default), CLOB REST IS called (backward compat)."""
        clob_client = MagicMock()
        clob_client.get_orderbook.return_value = mock_clob_snapshot
        gamma_client = MagicMock()
        gamma_client.get_market.return_value = mock_gamma_market

        market_repo = MagicMock()
        market_repo.resolve_to_db_market_id.return_value = "558972"

        outcome_repo = MagicMock()
        mock_outcome = MagicMock()
        mock_outcome.id = "outcome-123"
        mock_outcome.name = "Yes"
        outcome_repo.get_by_clob_token_id.return_value = mock_outcome

        snapshot_repo = MagicMock()

        with patch(
            "polytrader.data.ingestion.orderbook_ingestion.MarketRepository",
            return_value=market_repo,
        ), patch(
            "polytrader.data.ingestion.orderbook_ingestion.OutcomeRepository",
            return_value=outcome_repo,
        ), patch(
            "polytrader.data.ingestion.orderbook_ingestion.OrderbookSnapshotRepository",
            return_value=snapshot_repo,
        ):
            service = OrderbookIngestionService(
                database=mock_database,
                clob_client=clob_client,
                gamma_client=gamma_client,
            )
            # ws_data not provided (default None)
            result = service.ingest_snapshot("558972", "token_xyz")

        assert result == "ok"
        # CLOB REST SHOULD have been called (no WS data)
        clob_client.get_orderbook.assert_called_once()

    def test_ws_data_with_gamma_override(
        self, mock_database, mock_ws_data, mock_gamma_market
    ):
        """Gamma values override WS per-token prices; WS depth arrays preserved."""
        clob_client = MagicMock()
        gamma_client = MagicMock()
        gamma_client.get_market.return_value = mock_gamma_market

        market_repo = MagicMock()
        market_repo.resolve_to_db_market_id.return_value = "558972"

        outcome_repo = MagicMock()
        mock_outcome = MagicMock()
        mock_outcome.id = "outcome-123"
        mock_outcome.name = "Yes"
        outcome_repo.get_by_clob_token_id.return_value = mock_outcome

        snapshot_repo = MagicMock()
        captured_snapshot = None

        def capture_create(snapshot):
            nonlocal captured_snapshot
            captured_snapshot = snapshot

        snapshot_repo.create = capture_create

        with patch(
            "polytrader.data.ingestion.orderbook_ingestion.MarketRepository",
            return_value=market_repo,
        ), patch(
            "polytrader.data.ingestion.orderbook_ingestion.OutcomeRepository",
            return_value=outcome_repo,
        ), patch(
            "polytrader.data.ingestion.orderbook_ingestion.OrderbookSnapshotRepository",
            return_value=snapshot_repo,
        ):
            service = OrderbookIngestionService(
                database=mock_database,
                clob_client=clob_client,
                gamma_client=gamma_client,
            )
            result = service.ingest_snapshot("558972", "token_xyz", ws_data=mock_ws_data)

        assert result == "ok"
        assert captured_snapshot is not None

        # Gamma values should override WS per-token prices
        assert captured_snapshot.best_bid_price == Decimal("0.002")
        assert captured_snapshot.best_ask_price == Decimal("0.003")  # Gamma, not WS 0.999
        assert captured_snapshot.spread == Decimal("0.001")  # Gamma
        assert captured_snapshot.midpoint == Decimal("0.0025")

        # WS depth arrays should be preserved (for slippage estimation)
        assert len(captured_snapshot.bids) == 2
        assert len(captured_snapshot.asks) == 2
        assert captured_snapshot.bids[0]["price"] == "0.002"
        assert captured_snapshot.bids[1]["price"] == "0.001"

    def test_ws_data_depth_metrics_computed(
        self, mock_database, mock_ws_data, mock_gamma_market
    ):
        """WS-parsed snapshot includes computed depth metrics."""
        clob_client = MagicMock()
        gamma_client = MagicMock()
        gamma_client.get_market.return_value = mock_gamma_market

        market_repo = MagicMock()
        market_repo.resolve_to_db_market_id.return_value = "558972"

        outcome_repo = MagicMock()
        mock_outcome = MagicMock()
        mock_outcome.id = "outcome-123"
        mock_outcome.name = "Yes"
        outcome_repo.get_by_clob_token_id.return_value = mock_outcome

        snapshot_repo = MagicMock()
        captured_snapshot = None

        def capture_create(snapshot):
            nonlocal captured_snapshot
            captured_snapshot = snapshot

        snapshot_repo.create = capture_create

        with patch(
            "polytrader.data.ingestion.orderbook_ingestion.MarketRepository",
            return_value=market_repo,
        ), patch(
            "polytrader.data.ingestion.orderbook_ingestion.OutcomeRepository",
            return_value=outcome_repo,
        ), patch(
            "polytrader.data.ingestion.orderbook_ingestion.OrderbookSnapshotRepository",
            return_value=snapshot_repo,
        ):
            service = OrderbookIngestionService(
                database=mock_database,
                clob_client=clob_client,
                gamma_client=gamma_client,
            )
            result = service.ingest_snapshot("558972", "token_xyz", ws_data=mock_ws_data)

        assert result == "ok"
        assert captured_snapshot is not None

        # Depth metrics from WS data: bids=[100, 200], asks=[50, 75]
        assert captured_snapshot.bid_depth == Decimal("300")
        assert captured_snapshot.ask_depth == Decimal("125")
        assert captured_snapshot.total_depth == Decimal("425")
        assert captured_snapshot.imbalance_ratio == pytest.approx(2.4, rel=1e-3)


class TestGammaClientOptimizations:
    """Tests for GammaClient antibot_delay and market_cache_ttl (Phase 3)."""

    def test_antibot_delay_configurable(self):
        """GammaClient with reduced antibot_delay uses shorter sleep."""
        client = GammaClient(antibot_delay=(0.01, 0.03), http2=False)

        with patch("polytrader.data.polymarket.gamma_client.time.sleep") as mock_sleep, \
             patch.object(client, "rate_limiter") as mock_rl, \
             patch.object(client, "_get_market_from_api", return_value={"id": "123", "bestBid": "0.5"}):
            mock_rl.acquire.return_value = True
            client.get_market("123", use_cache=False)

        # Verify sleep was called with value in the reduced range
        mock_sleep.assert_called_once()
        delay = mock_sleep.call_args[0][0]
        assert 0.01 <= delay <= 0.03

        client.close()

    def test_antibot_delay_default(self):
        """GammaClient with default antibot_delay uses standard sleep range."""
        client = GammaClient(http2=False)

        with patch("polytrader.data.polymarket.gamma_client.time.sleep") as mock_sleep, \
             patch.object(client, "rate_limiter") as mock_rl, \
             patch.object(client, "_get_market_from_api", return_value={"id": "123", "bestBid": "0.5"}):
            mock_rl.acquire.return_value = True
            client.get_market("123", use_cache=False)

        mock_sleep.assert_called_once()
        delay = mock_sleep.call_args[0][0]
        assert 0.1 <= delay <= 0.3

        client.close()

    def test_market_cache_ttl_honored(self):
        """Dedicated market cache uses the configured TTL."""
        client = GammaClient(market_cache_ttl=120, http2=False)

        # Cache should use the configured TTL (check internal TTLCache)
        assert client._market_cache.ttl == 120

        client.close()

    def test_market_cache_stores_and_retrieves(self):
        """get_market() caches in dedicated _market_cache, not global cache."""
        client = GammaClient(market_cache_ttl=120, http2=False)

        market_data = {"id": "42", "bestBid": "0.5", "bestAsk": "0.6"}

        with patch("polytrader.data.polymarket.gamma_client.time.sleep"), \
             patch.object(client, "rate_limiter") as mock_rl, \
             patch.object(client, "_get_market_from_api", return_value=market_data) as mock_api:
            mock_rl.acquire.return_value = True

            # First call — cache miss, hits API
            result1 = client.get_market("42")
            assert mock_api.call_count == 1
            assert result1 == market_data

            # Second call — cache hit, no API call
            result2 = client.get_market("42")
            assert mock_api.call_count == 1  # Still 1 — cached
            assert result2 == market_data

            # Verify it's in the dedicated cache, not global
            assert "42" in client._market_cache

        client.close()

    def test_market_cache_isolation_between_instances(self):
        """Two GammaClient instances don't share _market_cache entries."""
        client1 = GammaClient(market_cache_ttl=120, http2=False)
        client2 = GammaClient(market_cache_ttl=60, http2=False)

        market_data = {"id": "42", "bestBid": "0.5"}

        with patch("polytrader.data.polymarket.gamma_client.time.sleep"), \
             patch.object(client1, "rate_limiter") as mock_rl1, \
             patch.object(client1, "_get_market_from_api", return_value=market_data):
            mock_rl1.acquire.return_value = True
            client1.get_market("42")

        # client1 has it cached
        assert "42" in client1._market_cache
        # client2 does NOT
        assert "42" not in client2._market_cache

        client1.close()
        client2.close()
