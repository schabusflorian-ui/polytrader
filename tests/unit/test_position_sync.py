"""
Unit tests for PositionSyncService.
"""

from __future__ import annotations

from decimal import Decimal
from datetime import datetime
from unittest.mock import MagicMock, patch

import pytest

from polytrader.core.models import Position
from polytrader.data.polymarket import DataClient
from polytrader.data.storage import Database
from polytrader.data.storage.models import PositionModel
from polytrader.data.storage.repositories import PositionRepository
from polytrader.execution.polymarket.position_sync import PositionSyncService


@pytest.fixture
def mock_database():
    """Create a mock database."""
    db = MagicMock(spec=Database)
    db.session.return_value.__enter__ = MagicMock(return_value=MagicMock())
    db.session.return_value.__exit__ = MagicMock(return_value=False)
    return db


@pytest.fixture
def mock_data_client():
    """Create a mock Data client."""
    return MagicMock(spec=DataClient)


@pytest.fixture
def sample_local_position():
    """Create a sample local position."""
    return PositionModel(
        id="pos_1",
        market_id="market_1",
        outcome_id="outcome_1",
        quantity=Decimal("10.0"),
        outcome_token_quantity=Decimal("10.0"),
        entry_price=Decimal("0.50"),
        current_price=Decimal("0.55"),
        created_at=datetime.utcnow(),
        updated_at=datetime.utcnow(),
    )


@pytest.fixture
def sample_broker_position():
    """Create a sample broker position."""
    return {
        "market_id": "market_1",
        "outcome_id": "outcome_1",
        "quantity": "10.0",
        "outcome_token_quantity": "10.0",
        "price": "0.55",
        "current_price": "0.55",
        "entry_price": "0.50",
    }


class TestPositionSyncService:
    """Tests for PositionSyncService."""

    def test_init_with_dependencies(self, mock_database, mock_data_client):
        """Test initialization with dependencies."""
        service = PositionSyncService(
            database=mock_database, data_client=mock_data_client
        )
        assert service.database == mock_database
        assert service.data_client == mock_data_client

    def test_init_without_dependencies(self):
        """Test initialization without dependencies (creates new)."""
        with patch(
            "polytrader.execution.polymarket.position_sync.get_database"
        ) as mock_get_db, patch(
            "polytrader.execution.polymarket.position_sync.DataClient"
        ) as mock_data:
            mock_db = MagicMock()
            mock_get_db.return_value = mock_db

            service = PositionSyncService()
            assert service.database == mock_db
            mock_data.assert_called_once()

    def test_sync_positions_from_broker_create_new(
        self, mock_database, mock_data_client, sample_broker_position
    ):
        """Test creating new positions from broker."""
        mock_session = MagicMock()
        mock_database.session.return_value.__enter__.return_value = mock_session
        mock_database.session.return_value.__exit__.return_value = False

        position_repo = MagicMock(spec=PositionRepository)
        position_repo.get_all_active_positions.return_value = []  # No local positions

        mock_data_client.get_positions.return_value = [sample_broker_position]

        with patch(
            "polytrader.execution.polymarket.position_sync.PositionRepository",
            return_value=position_repo,
        ):
            service = PositionSyncService(
                database=mock_database, data_client=mock_data_client
            )
            stats = service.sync_positions_from_broker()

            assert stats["created"] == 1
            assert stats["synced"] == 1
            assert stats["updated"] == 0
            position_repo.create_or_update.assert_called_once()
            mock_session.commit.assert_called_once()

    def test_sync_positions_from_broker_update_existing(
        self,
        mock_database,
        mock_data_client,
        sample_local_position,
        sample_broker_position,
    ):
        """Test updating existing positions from broker."""
        # Broker has different quantity
        sample_broker_position["quantity"] = "15.0"
        sample_broker_position["outcome_token_quantity"] = "15.0"

        mock_session = MagicMock()
        mock_database.session.return_value.__enter__.return_value = mock_session
        mock_database.session.return_value.__exit__.return_value = False

        position_repo = MagicMock(spec=PositionRepository)
        position_repo.get_all_active_positions.return_value = [sample_local_position]

        mock_data_client.get_positions.return_value = [sample_broker_position]

        with patch(
            "polytrader.execution.polymarket.position_sync.PositionRepository",
            return_value=position_repo,
        ):
            service = PositionSyncService(
                database=mock_database, data_client=mock_data_client
            )
            stats = service.sync_positions_from_broker()

            assert stats["updated"] == 1
            assert stats["synced"] == 1
            assert stats["created"] == 0
            assert sample_local_position.quantity == Decimal("15.0")
            assert sample_local_position.outcome_token_quantity == Decimal("15.0")

    def test_sync_positions_from_broker_no_changes(
        self,
        mock_database,
        mock_data_client,
        sample_local_position,
        sample_broker_position,
    ):
        """Test sync when positions match broker."""
        mock_session = MagicMock()
        mock_database.session.return_value.__enter__.return_value = mock_session
        mock_database.session.return_value.__exit__.return_value = False

        position_repo = MagicMock(spec=PositionRepository)
        position_repo.get_all_active_positions.return_value = [sample_local_position]

        mock_data_client.get_positions.return_value = [sample_broker_position]

        with patch(
            "polytrader.execution.polymarket.position_sync.PositionRepository",
            return_value=position_repo,
        ):
            service = PositionSyncService(
                database=mock_database, data_client=mock_data_client
            )
            stats = service.sync_positions_from_broker()

            assert stats["updated"] == 0
            assert stats["synced"] == 1
            assert stats["created"] == 0

    def test_sync_positions_from_broker_invalid_position(
        self, mock_database, mock_data_client
    ):
        """Test handling invalid broker positions."""
        invalid_position = {
            "market_id": None,  # Missing required field
            "outcome_id": "outcome_1",
        }

        mock_session = MagicMock()
        mock_database.session.return_value.__enter__.return_value = mock_session
        mock_database.session.return_value.__exit__.return_value = False

        position_repo = MagicMock(spec=PositionRepository)
        position_repo.get_all_active_positions.return_value = []

        mock_data_client.get_positions.return_value = [invalid_position]

        with patch(
            "polytrader.execution.polymarket.position_sync.PositionRepository",
            return_value=position_repo,
        ):
            service = PositionSyncService(
                database=mock_database, data_client=mock_data_client
            )
            stats = service.sync_positions_from_broker()

            assert stats["synced"] == 0  # Invalid position skipped
            position_repo.create_or_update.assert_not_called()

    def test_sync_positions_from_broker_multiple_positions(
        self,
        mock_database,
        mock_data_client,
        sample_local_position,
        sample_broker_position,
    ):
        """Test syncing multiple positions."""
        # Create second broker position
        broker_position2 = {
            "market_id": "market_2",
            "outcome_id": "outcome_2",
            "quantity": "5.0",
            "outcome_token_quantity": "5.0",
            "price": "0.60",
            "current_price": "0.60",
            "entry_price": "0.55",
        }

        mock_session = MagicMock()
        mock_database.session.return_value.__enter__.return_value = mock_session
        mock_database.session.return_value.__exit__.return_value = False

        position_repo = MagicMock(spec=PositionRepository)
        position_repo.get_all_active_positions.return_value = [sample_local_position]

        mock_data_client.get_positions.return_value = [
            sample_broker_position,
            broker_position2,
        ]

        with patch(
            "polytrader.execution.polymarket.position_sync.PositionRepository",
            return_value=position_repo,
        ):
            service = PositionSyncService(
                database=mock_database, data_client=mock_data_client
            )
            stats = service.sync_positions_from_broker()

            assert stats["synced"] == 2
            assert stats["created"] == 1  # One new position
            assert stats["updated"] == 0  # One existing (no changes)

    def test_sync_positions_from_broker_api_error(
        self, mock_database, mock_data_client
    ):
        """Test handling API errors during sync."""
        mock_data_client.get_positions.side_effect = Exception("API error")

        service = PositionSyncService(
            database=mock_database, data_client=mock_data_client
        )

        with pytest.raises(Exception, match="API error"):
            service.sync_positions_from_broker()

    def test_sync_positions_from_broker_price_update(
        self,
        mock_database,
        mock_data_client,
        sample_local_position,
        sample_broker_position,
    ):
        """Test updating position price from broker."""
        # Broker has different price
        sample_broker_position["current_price"] = "0.60"
        sample_broker_position["price"] = "0.60"

        mock_session = MagicMock()
        mock_database.session.return_value.__enter__.return_value = mock_session
        mock_database.session.return_value.__exit__.return_value = False

        position_repo = MagicMock(spec=PositionRepository)
        position_repo.get_all_active_positions.return_value = [sample_local_position]

        mock_data_client.get_positions.return_value = [sample_broker_position]

        with patch(
            "polytrader.execution.polymarket.position_sync.PositionRepository",
            return_value=position_repo,
        ):
            service = PositionSyncService(
                database=mock_database, data_client=mock_data_client
            )
            stats = service.sync_positions_from_broker()

            assert stats["updated"] == 1
            assert sample_local_position.current_price == Decimal("0.60")

    def test_sync_positions_from_broker_alternative_field_names(
        self, mock_database, mock_data_client
    ):
        """Test handling broker positions with alternative field names."""
        # Broker might use "market" instead of "market_id", etc.
        broker_position = {
            "market": "market_1",  # Alternative name
            "outcome": "outcome_1",  # Alternative name
            "asset": "outcome_1",  # Another alternative
            "quantity": "10.0",
            "outcome_token_quantity": "10.0",
            "price": "0.55",
            "current_price": "0.55",
            "entry_price": "0.50",
        }

        mock_session = MagicMock()
        mock_database.session.return_value.__enter__.return_value = mock_session
        mock_database.session.return_value.__exit__.return_value = False

        position_repo = MagicMock(spec=PositionRepository)
        position_repo.get_all_active_positions.return_value = []

        mock_data_client.get_positions.return_value = [broker_position]

        with patch(
            "polytrader.execution.polymarket.position_sync.PositionRepository",
            return_value=position_repo,
        ):
            service = PositionSyncService(
                database=mock_database, data_client=mock_data_client
            )
            stats = service.sync_positions_from_broker()

            assert stats["created"] == 1
            position_repo.create_or_update.assert_called_once()

    def test_sync_positions_from_broker_with_user(
        self, mock_database, mock_data_client, sample_broker_position
    ):
        """Test syncing positions for specific user."""
        mock_session = MagicMock()
        mock_database.session.return_value.__enter__.return_value = mock_session
        mock_database.session.return_value.__exit__.return_value = False

        position_repo = MagicMock(spec=PositionRepository)
        position_repo.get_all_active_positions.return_value = []

        mock_data_client.get_positions.return_value = [sample_broker_position]

        with patch(
            "polytrader.execution.polymarket.position_sync.PositionRepository",
            return_value=position_repo,
        ):
            service = PositionSyncService(
                database=mock_database, data_client=mock_data_client
            )
            stats = service.sync_positions_from_broker(user="user_123")

            assert stats["synced"] == 1
            mock_data_client.get_positions.assert_called_once_with("user_123")
