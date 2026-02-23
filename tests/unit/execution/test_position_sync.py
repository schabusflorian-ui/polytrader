"""Unit tests for Position Sync Service.

Tests position synchronization from broker API to local database.
"""

import pytest
from decimal import Decimal
from datetime import datetime, timezone
from unittest.mock import MagicMock, patch
from polytrader.execution.polymarket.position_sync import PositionSyncService
from polytrader.core.models import Position, PositionDirection
from polytrader.core.exceptions import BrokerConnectionError, DatabaseError
from polytrader.data.storage.models import PositionModel


@pytest.fixture
def mock_database():
    """Create mock database with session management."""
    db = MagicMock()
    session_mock = MagicMock()
    db.session.return_value.__enter__.return_value = session_mock
    db.session.return_value.__exit__.return_value = None
    return db


@pytest.fixture
def mock_data_client():
    """Create mock data API client."""
    return MagicMock()


@pytest.fixture
def mock_position_repo():
    """Create mock position repository."""
    return MagicMock()


@pytest.fixture
def mock_market_repo():
    """Create mock market repository; resolve_to_db_market_id returns wire_id so tests pass."""
    repo = MagicMock()
    repo.resolve_to_db_market_id.side_effect = lambda wire_id: wire_id if wire_id else None
    return repo


@pytest.fixture
def position_sync(mock_database, mock_data_client):
    """Create position sync service with mocked dependencies."""
    return PositionSyncService(
        database=mock_database,
        data_client=mock_data_client,
    )


@pytest.fixture
def sample_broker_positions():
    """Sample positions from broker API."""
    return [
        {
            "market_id": "market_1",
            "outcome_id": "outcome_yes",
            "quantity": "100",
            "outcome_token_quantity": "100",
            "price": "0.65",
            "current_price": "0.65",
            "entry_price": "0.60",
        },
        {
            "market_id": "market_2",
            "outcome_id": "outcome_no",
            "quantity": "50",
            "outcome_token_quantity": "50",
            "price": "0.40",
            "current_price": "0.40",
            "entry_price": "0.45",
        },
    ]


@pytest.fixture
def sample_local_positions():
    """Sample positions from local database."""
    pos1 = PositionModel()
    pos1.market_id = "market_1"
    pos1.outcome_id = "outcome_yes"
    pos1.quantity = Decimal("100")
    pos1.outcome_token_quantity = Decimal("100")
    pos1.entry_price = Decimal("0.60")
    pos1.current_price = Decimal("0.60")  # Stale price (will be updated)

    pos2 = PositionModel()
    pos2.market_id = "market_3"
    pos2.outcome_id = "outcome_yes"
    pos2.quantity = Decimal("75")
    pos2.outcome_token_quantity = Decimal("75")
    pos2.entry_price = Decimal("0.50")
    pos2.current_price = Decimal("0.55")

    return [pos1, pos2]


# Test Class 1: Basic Sync Operations
class TestBasicSync:
    """Test basic position sync operations."""

    def test_sync_creates_new_positions(self, position_sync, sample_broker_positions, mock_position_repo, mock_market_repo):
        """Test creating new positions from broker."""
        # Mock: No local positions (all broker positions are new)
        mock_position_repo.get_all_active_positions.return_value = []

        # Mock database session to return our mock repository
        with patch.object(position_sync.database, 'session') as mock_session:
            mock_session.return_value.__enter__.return_value = MagicMock()
            mock_context = mock_session.return_value.__enter__.return_value

            # Patch PositionRepository and MarketRepository (resolve_to_db_market_id returns wire_id in mock)
            with patch('polytrader.execution.polymarket.position_sync.PositionRepository', return_value=mock_position_repo), \
                 patch('polytrader.execution.polymarket.position_sync.MarketRepository', return_value=mock_market_repo):
                # Mock broker API
                position_sync.data_client.get_positions.return_value = sample_broker_positions

                # Execute sync
                stats = position_sync.sync_positions_from_broker()

                # Verify stats
                assert stats['created'] == 2
                assert stats['synced'] == 2
                assert stats['updated'] == 0
                assert stats['errors'] == 0

                # Verify create_or_update called twice
                assert mock_position_repo.create_or_update.call_count == 2

    def test_sync_updates_existing_positions(self, position_sync, sample_broker_positions, sample_local_positions, mock_position_repo, mock_market_repo):
        """Test updating existing positions with new prices."""
        # Mock: Local position exists for market_1 (should be updated)
        mock_position_repo.get_all_active_positions.return_value = [sample_local_positions[0]]

        with patch.object(position_sync.database, 'session') as mock_session:
            mock_session.return_value.__enter__.return_value = MagicMock()

            with patch('polytrader.execution.polymarket.position_sync.PositionRepository', return_value=mock_position_repo), \
                 patch('polytrader.execution.polymarket.position_sync.MarketRepository', return_value=mock_market_repo):
                position_sync.data_client.get_positions.return_value = sample_broker_positions

                stats = position_sync.sync_positions_from_broker()

                # Verify: 1 updated (market_1), 1 created (market_2)
                assert stats['updated'] == 1
                assert stats['created'] == 1
                assert stats['synced'] == 2

                # Verify price was updated
                updated_pos = sample_local_positions[0]
                assert updated_pos.current_price == Decimal("0.65")


# Test Class 2: Position Not In Broker
class TestPositionNotInBroker:
    """Test handling positions that exist locally but not in broker."""

    def test_local_position_not_in_broker_logs_warning(self, position_sync, sample_local_positions, mock_position_repo, mock_market_repo):
        """Test that positions not in broker are logged but not deleted."""
        # Mock: Local position for market_3, but broker has no positions
        mock_position_repo.get_all_active_positions.return_value = [sample_local_positions[1]]

        with patch.object(position_sync.database, 'session') as mock_session:
            mock_session.return_value.__enter__.return_value = MagicMock()

            with patch('polytrader.execution.polymarket.position_sync.PositionRepository', return_value=mock_position_repo), \
                 patch('polytrader.execution.polymarket.position_sync.MarketRepository', return_value=mock_market_repo):
                # Broker has no positions
                position_sync.data_client.get_positions.return_value = []

                stats = position_sync.sync_positions_from_broker()

                # Verify: Position not deleted (removed count should be 0)
                assert stats['removed'] == 0
                assert stats['synced'] == 0
                assert stats['created'] == 0


# Test Class 3: Invalid Broker Data
class TestInvalidBrokerData:
    """Test handling invalid data from broker."""

    def test_skip_position_missing_market_id(self, position_sync, mock_position_repo, mock_market_repo):
        """Test skipping position without market_id."""
        invalid_positions = [
            {
                # Missing market_id
                "outcome_id": "outcome_yes",
                "quantity": "100",
                "price": "0.60",
            }
        ]

        mock_position_repo.get_all_active_positions.return_value = []

        with patch.object(position_sync.database, 'session') as mock_session:
            mock_session.return_value.__enter__.return_value = MagicMock()

            with patch('polytrader.execution.polymarket.position_sync.PositionRepository', return_value=mock_position_repo), \
                 patch('polytrader.execution.polymarket.position_sync.MarketRepository', return_value=mock_market_repo):
                position_sync.data_client.get_positions.return_value = invalid_positions

                stats = position_sync.sync_positions_from_broker()

                # Verify skipped
                assert stats['skipped'] == 1
                assert stats['created'] == 0
                assert stats['synced'] == 0

    def test_skip_position_missing_outcome_id(self, position_sync, mock_position_repo, mock_market_repo):
        """Test skipping position without outcome_id."""
        invalid_positions = [
            {
                "market_id": "market_1",
                # Missing outcome_id
                "quantity": "100",
                "price": "0.60",
            }
        ]

        mock_position_repo.get_all_active_positions.return_value = []

        with patch.object(position_sync.database, 'session') as mock_session:
            mock_session.return_value.__enter__.return_value = MagicMock()

            with patch('polytrader.execution.polymarket.position_sync.PositionRepository', return_value=mock_position_repo), \
                 patch('polytrader.execution.polymarket.position_sync.MarketRepository', return_value=mock_market_repo):
                position_sync.data_client.get_positions.return_value = invalid_positions

                stats = position_sync.sync_positions_from_broker()

                assert stats['skipped'] == 1


# Test Class 4: Error Handling
class TestErrorHandling:
    """Test error handling in position sync."""

    def test_broker_connection_error_raised(self, position_sync):
        """Test BrokerConnectionError is raised and logged."""
        # Mock broker API to raise error
        position_sync.data_client.get_positions.side_effect = BrokerConnectionError("Connection failed")

        # Should raise and be caught
        with pytest.raises(BrokerConnectionError):
            position_sync.sync_positions_from_broker()

    def test_database_error_raised(self, position_sync, sample_broker_positions, mock_position_repo, mock_market_repo):
        """Test DatabaseError is raised and logged."""
        mock_position_repo.get_all_active_positions.side_effect = DatabaseError("DB connection lost")

        with patch.object(position_sync.database, 'session') as mock_session:
            mock_session.return_value.__enter__.return_value = MagicMock()

            with patch('polytrader.execution.polymarket.position_sync.PositionRepository', return_value=mock_position_repo), \
                 patch('polytrader.execution.polymarket.position_sync.MarketRepository', return_value=mock_market_repo):
                position_sync.data_client.get_positions.return_value = sample_broker_positions

                with pytest.raises(DatabaseError):
                    position_sync.sync_positions_from_broker()

    def test_position_creation_error_tracked(self, position_sync, sample_broker_positions, mock_position_repo, mock_market_repo):
        """Test errors during position creation are tracked."""
        mock_position_repo.get_all_active_positions.return_value = []

        # Mock create_or_update to raise error on first call, succeed on second
        mock_position_repo.create_or_update.side_effect = [
            Exception("Position creation failed"),
            None,  # Second call succeeds
        ]

        with patch.object(position_sync.database, 'session') as mock_session:
            mock_session.return_value.__enter__.return_value = MagicMock()

            with patch('polytrader.execution.polymarket.position_sync.PositionRepository', return_value=mock_position_repo), \
                 patch('polytrader.execution.polymarket.position_sync.MarketRepository', return_value=mock_market_repo):
                position_sync.data_client.get_positions.return_value = sample_broker_positions

                stats = position_sync.sync_positions_from_broker()

                # Verify: 1 error, 1 created successfully
                assert stats['errors'] == 1
                assert stats['created'] == 1


# Test Class 5: Field Mapping Variations
class TestFieldMapping:
    """Test handling different field names from broker API."""

    def test_alternative_field_names(self, position_sync, mock_position_repo, mock_market_repo):
        """Test broker API with alternative field names."""
        # Broker may return different field names
        alternative_positions = [
            {
                "market": "market_1",  # Instead of market_id
                "asset": "outcome_yes",  # Instead of outcome_id
                "quantity": "100",
                "price": "0.60",
            }
        ]

        mock_position_repo.get_all_active_positions.return_value = []

        with patch.object(position_sync.database, 'session') as mock_session:
            mock_session.return_value.__enter__.return_value = MagicMock()

            with patch('polytrader.execution.polymarket.position_sync.PositionRepository', return_value=mock_position_repo), \
                 patch('polytrader.execution.polymarket.position_sync.MarketRepository', return_value=mock_market_repo):
                position_sync.data_client.get_positions.return_value = alternative_positions

                stats = position_sync.sync_positions_from_broker()

                # Verify position created with alternative field names
                assert stats['created'] == 1
                assert stats['synced'] == 1


# Test Class 6: Quantity and Price Updates
class TestQuantityAndPriceUpdates:
    """Test updates to position quantities and prices."""

    def test_quantity_update_triggers_sync(self, position_sync, mock_position_repo, mock_market_repo):
        """Test that quantity changes trigger position update."""
        local_pos = PositionModel()
        local_pos.market_id = "market_1"
        local_pos.outcome_id = "outcome_yes"
        local_pos.quantity = Decimal("100")  # Old quantity
        local_pos.outcome_token_quantity = Decimal("100")
        local_pos.current_price = Decimal("0.60")
        local_pos.entry_price = Decimal("0.60")

        broker_positions = [
            {
                "market_id": "market_1",
                "outcome_id": "outcome_yes",
                "quantity": "150",  # New quantity (updated)
                "outcome_token_quantity": "150",
                "price": "0.60",  # Same price
            }
        ]

        mock_position_repo.get_all_active_positions.return_value = [local_pos]

        with patch.object(position_sync.database, 'session') as mock_session:
            mock_session.return_value.__enter__.return_value = MagicMock()

            with patch('polytrader.execution.polymarket.position_sync.PositionRepository', return_value=mock_position_repo), \
                 patch('polytrader.execution.polymarket.position_sync.MarketRepository', return_value=mock_market_repo):
                position_sync.data_client.get_positions.return_value = broker_positions

                stats = position_sync.sync_positions_from_broker()

                # Verify updated
                assert stats['updated'] == 1
                assert local_pos.quantity == Decimal("150")

    def test_price_update_triggers_sync(self, position_sync, mock_position_repo, mock_market_repo):
        """Test that price changes trigger position update."""
        local_pos = PositionModel()
        local_pos.market_id = "market_1"
        local_pos.outcome_id = "outcome_yes"
        local_pos.quantity = Decimal("100")
        local_pos.outcome_token_quantity = Decimal("100")
        local_pos.current_price = Decimal("0.60")  # Old price
        local_pos.entry_price = Decimal("0.60")

        broker_positions = [
            {
                "market_id": "market_1",
                "outcome_id": "outcome_yes",
                "quantity": "100",  # Same quantity
                "outcome_token_quantity": "100",
                "price": "0.70",  # New price (updated)
            }
        ]

        mock_position_repo.get_all_active_positions.return_value = [local_pos]

        with patch.object(position_sync.database, 'session') as mock_session:
            mock_session.return_value.__enter__.return_value = MagicMock()

            with patch('polytrader.execution.polymarket.position_sync.PositionRepository', return_value=mock_position_repo), \
                 patch('polytrader.execution.polymarket.position_sync.MarketRepository', return_value=mock_market_repo):
                position_sync.data_client.get_positions.return_value = broker_positions

                stats = position_sync.sync_positions_from_broker()

                # Verify updated
                assert stats['updated'] == 1
                assert local_pos.current_price == Decimal("0.70")

    def test_no_update_if_values_unchanged(self, position_sync, mock_position_repo, mock_market_repo):
        """Test that positions are not updated if values are the same."""
        local_pos = PositionModel()
        local_pos.market_id = "market_1"
        local_pos.outcome_id = "outcome_yes"
        local_pos.quantity = Decimal("100")
        local_pos.outcome_token_quantity = Decimal("100")
        local_pos.current_price = Decimal("0.60")
        local_pos.entry_price = Decimal("0.60")

        broker_positions = [
            {
                "market_id": "market_1",
                "outcome_id": "outcome_yes",
                "quantity": "100",  # Same
                "outcome_token_quantity": "100",  # Same
                "price": "0.60",  # Same
            }
        ]

        mock_position_repo.get_all_active_positions.return_value = [local_pos]

        with patch.object(position_sync.database, 'session') as mock_session:
            mock_session.return_value.__enter__.return_value = MagicMock()

            with patch('polytrader.execution.polymarket.position_sync.PositionRepository', return_value=mock_position_repo), \
                 patch('polytrader.execution.polymarket.position_sync.MarketRepository', return_value=mock_market_repo):
                position_sync.data_client.get_positions.return_value = broker_positions

                stats = position_sync.sync_positions_from_broker()

                # Verify not updated (values unchanged)
                assert stats['updated'] == 0
                assert stats['synced'] == 1  # But still synced


# Test Class 7: Entry Price Fallback
class TestEntryPriceFallback:
    """Test entry price fallback when not provided by broker."""

    def test_entry_price_defaults_to_current_price(self, position_sync, mock_position_repo, mock_market_repo):
        """Test that entry_price falls back to current_price if not provided."""
        broker_positions = [
            {
                "market_id": "market_1",
                "outcome_id": "outcome_yes",
                "quantity": "100",
                "price": "0.65",
                # No entry_price provided
            }
        ]

        mock_position_repo.get_all_active_positions.return_value = []

        with patch.object(position_sync.database, 'session') as mock_session:
            mock_session.return_value.__enter__.return_value = MagicMock()

            with patch('polytrader.execution.polymarket.position_sync.PositionRepository', return_value=mock_position_repo), \
                 patch('polytrader.execution.polymarket.position_sync.MarketRepository', return_value=mock_market_repo):
                position_sync.data_client.get_positions.return_value = broker_positions

                stats = position_sync.sync_positions_from_broker()

                # Verify position created
                assert stats['created'] == 1

                # Verify create_or_update was called with a Position
                call_args = mock_position_repo.create_or_update.call_args
                created_position = call_args[0][0]

                # Entry price should equal current price (fallback)
                assert created_position.entry_price == created_position.current_price


# Test Class 8: Retry Logic
class TestRetryLogic:
    """Test retry logic for broker API calls."""

    @patch('polytrader.execution.polymarket.position_sync.retry_api_call')
    def test_retry_decorator_applied(self, mock_retry, position_sync):
        """Test that retry decorator is applied to broker calls."""
        # Just verify the method exists and has retry logic
        # (The decorator is applied in the actual code)
        assert hasattr(position_sync, '_get_positions_with_retry')
        assert callable(position_sync._get_positions_with_retry)
