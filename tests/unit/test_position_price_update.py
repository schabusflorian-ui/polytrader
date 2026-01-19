"""
Unit tests for PositionPriceUpdateService.
"""

from __future__ import annotations

from decimal import Decimal
from datetime import datetime
from unittest.mock import MagicMock, patch

import pytest

from polytrader.data.storage import Database
from polytrader.data.storage.models import OutcomeModel, PositionModel
from polytrader.data.storage.repositories import OutcomeRepository, PositionRepository
from polytrader.execution.polymarket.position_price_update import PositionPriceUpdateService


@pytest.fixture
def mock_database():
    """Create a mock database."""
    db = MagicMock(spec=Database)
    db.session.return_value.__enter__ = MagicMock(return_value=MagicMock())
    db.session.return_value.__exit__ = MagicMock(return_value=False)
    return db


@pytest.fixture
def sample_position_model():
    """Create a sample position model."""
    return PositionModel(
        id="pos_1",
        market_id="market_1",
        outcome_id="outcome_1",
        quantity=Decimal("10.0"),
        outcome_token_quantity=Decimal("10.0"),
        entry_price=Decimal("0.50"),
        current_price=Decimal("0.50"),
        created_at=datetime.utcnow(),
        updated_at=datetime.utcnow(),
    )


@pytest.fixture
def sample_outcome_model():
    """Create a sample outcome model."""
    return OutcomeModel(
        id="outcome_1",
        market_id="market_1",
        name="YES",
        clob_token_id="token_1",
        price=Decimal("0.55"),
        created_at=datetime.utcnow(),
        updated_at=datetime.utcnow(),
    )


class TestPositionPriceUpdateService:
    """Tests for PositionPriceUpdateService."""

    def test_init_with_database(self, mock_database):
        """Test initialization with database."""
        service = PositionPriceUpdateService(database=mock_database)
        assert service.database == mock_database

    def test_init_without_database(self):
        """Test initialization without database (uses global)."""
        with patch("polytrader.execution.polymarket.position_price_update.get_database") as mock_get:
            mock_db = MagicMock()
            mock_get.return_value = mock_db
            service = PositionPriceUpdateService()
            assert service.database == mock_db

    def test_update_all_positions_success(
        self, mock_database, sample_position_model, sample_outcome_model
    ):
        """Test updating all positions successfully."""
        # Setup mocks
        mock_session = MagicMock()
        mock_database.session.return_value.__enter__.return_value = mock_session
        mock_database.session.return_value.__exit__.return_value = False

        position_repo = MagicMock(spec=PositionRepository)
        outcome_repo = MagicMock(spec=OutcomeRepository)

        # Mock repositories
        position_repo.get_all_active_positions.return_value = [sample_position_model]
        outcome_repo.get.return_value = sample_outcome_model

        with patch(
            "polytrader.execution.polymarket.position_price_update.PositionRepository",
            return_value=position_repo,
        ), patch(
            "polytrader.execution.polymarket.position_price_update.OutcomeRepository",
            return_value=outcome_repo,
        ):
            service = PositionPriceUpdateService(database=mock_database)
            updated_count = service.update_all_positions()

            assert updated_count == 1
            assert sample_position_model.current_price == sample_outcome_model.price
            position_repo.get_all_active_positions.assert_called_once()
            outcome_repo.get.assert_called_once_with("outcome_1")
            mock_session.commit.assert_called_once()

    def test_update_all_positions_no_price_change(
        self, mock_database, sample_position_model, sample_outcome_model
    ):
        """Test that positions aren't updated if price hasn't changed."""
        # Set position price to match outcome price
        sample_position_model.current_price = Decimal("0.55")
        sample_outcome_model.price = Decimal("0.55")

        mock_session = MagicMock()
        mock_database.session.return_value.__enter__.return_value = mock_session
        mock_database.session.return_value.__exit__.return_value = False

        position_repo = MagicMock(spec=PositionRepository)
        outcome_repo = MagicMock(spec=OutcomeRepository)

        position_repo.get_all_active_positions.return_value = [sample_position_model]
        outcome_repo.get.return_value = sample_outcome_model

        with patch(
            "polytrader.execution.polymarket.position_price_update.PositionRepository",
            return_value=position_repo,
        ), patch(
            "polytrader.execution.polymarket.position_price_update.OutcomeRepository",
            return_value=outcome_repo,
        ):
            service = PositionPriceUpdateService(database=mock_database)
            updated_count = service.update_all_positions()

            assert updated_count == 0  # No update because price didn't change

    def test_update_all_positions_missing_outcome(
        self, mock_database, sample_position_model
    ):
        """Test handling positions with missing outcomes."""
        mock_session = MagicMock()
        mock_database.session.return_value.__enter__.return_value = mock_session
        mock_database.session.return_value.__exit__.return_value = False

        position_repo = MagicMock(spec=PositionRepository)
        outcome_repo = MagicMock(spec=OutcomeRepository)

        position_repo.get_all_active_positions.return_value = [sample_position_model]
        outcome_repo.get.return_value = None  # Outcome not found

        with patch(
            "polytrader.execution.polymarket.position_price_update.PositionRepository",
            return_value=position_repo,
        ), patch(
            "polytrader.execution.polymarket.position_price_update.OutcomeRepository",
            return_value=outcome_repo,
        ):
            service = PositionPriceUpdateService(database=mock_database)
            updated_count = service.update_all_positions()

            assert updated_count == 0  # No update because outcome not found

    def test_update_all_positions_missing_market_id(
        self, mock_database, sample_position_model
    ):
        """Test handling positions without market_id."""
        sample_position_model.market_id = None

        mock_session = MagicMock()
        mock_database.session.return_value.__enter__.return_value = mock_session
        mock_database.session.return_value.__exit__.return_value = False

        position_repo = MagicMock(spec=PositionRepository)
        position_repo.get_all_active_positions.return_value = [sample_position_model]

        with patch(
            "polytrader.execution.polymarket.position_price_update.PositionRepository",
            return_value=position_repo,
        ):
            service = PositionPriceUpdateService(database=mock_database)
            updated_count = service.update_all_positions()

            assert updated_count == 0  # Skipped because no market_id

    def test_update_all_positions_exception_handling(
        self, mock_database, sample_position_model
    ):
        """Test that exceptions are handled gracefully."""
        mock_session = MagicMock()
        mock_database.session.return_value.__enter__.return_value = mock_session
        mock_database.session.return_value.__exit__.return_value = False

        position_repo = MagicMock(spec=PositionRepository)
        outcome_repo = MagicMock(spec=OutcomeRepository)

        position_repo.get_all_active_positions.return_value = [sample_position_model]
        outcome_repo.get.side_effect = Exception("Database error")

        with patch(
            "polytrader.execution.polymarket.position_price_update.PositionRepository",
            return_value=position_repo,
        ), patch(
            "polytrader.execution.polymarket.position_price_update.OutcomeRepository",
            return_value=outcome_repo,
        ):
            service = PositionPriceUpdateService(database=mock_database)
            updated_count = service.update_all_positions()

            assert updated_count == 0  # No updates due to error

    def test_update_position_success(
        self, mock_database, sample_position_model, sample_outcome_model
    ):
        """Test updating a specific position."""
        mock_session = MagicMock()
        mock_database.session.return_value.__enter__.return_value = mock_session
        mock_database.session.return_value.__exit__.return_value = False

        position_repo = MagicMock(spec=PositionRepository)
        outcome_repo = MagicMock(spec=OutcomeRepository)

        position_repo.get.return_value = sample_position_model
        outcome_repo.get.return_value = sample_outcome_model

        with patch(
            "polytrader.execution.polymarket.position_price_update.PositionRepository",
            return_value=position_repo,
        ), patch(
            "polytrader.execution.polymarket.position_price_update.OutcomeRepository",
            return_value=outcome_repo,
        ):
            service = PositionPriceUpdateService(database=mock_database)
            result = service.update_position("market_1", "outcome_1")

            assert result is True
            assert sample_position_model.current_price == sample_outcome_model.price
            position_repo.get.assert_called_once_with(
                market_id="market_1", outcome_id="outcome_1"
            )
            outcome_repo.get.assert_called_once_with("outcome_1")
            mock_session.commit.assert_called_once()

    def test_update_position_not_found(self, mock_database):
        """Test updating a position that doesn't exist."""
        mock_session = MagicMock()
        mock_database.session.return_value.__enter__.return_value = mock_session
        mock_database.session.return_value.__exit__.return_value = False

        position_repo = MagicMock(spec=PositionRepository)
        position_repo.get.return_value = None

        with patch(
            "polytrader.execution.polymarket.position_price_update.PositionRepository",
            return_value=position_repo,
        ):
            service = PositionPriceUpdateService(database=mock_database)
            result = service.update_position("market_1", "outcome_1")

            assert result is False

    def test_update_position_no_price_change(
        self, mock_database, sample_position_model, sample_outcome_model
    ):
        """Test updating a position when price hasn't changed."""
        sample_position_model.current_price = Decimal("0.55")
        sample_outcome_model.price = Decimal("0.55")

        mock_session = MagicMock()
        mock_database.session.return_value.__enter__.return_value = mock_session
        mock_database.session.return_value.__exit__.return_value = False

        position_repo = MagicMock(spec=PositionRepository)
        outcome_repo = MagicMock(spec=OutcomeRepository)

        position_repo.get.return_value = sample_position_model
        outcome_repo.get.return_value = sample_outcome_model

        with patch(
            "polytrader.execution.polymarket.position_price_update.PositionRepository",
            return_value=position_repo,
        ), patch(
            "polytrader.execution.polymarket.position_price_update.OutcomeRepository",
            return_value=outcome_repo,
        ):
            service = PositionPriceUpdateService(database=mock_database)
            result = service.update_position("market_1", "outcome_1")

            assert result is False  # No update because price didn't change

    def test_update_all_positions_multiple_positions(
        self, mock_database, sample_position_model, sample_outcome_model
    ):
        """Test updating multiple positions."""
        # Create second position
        position2 = PositionModel(
            id="pos_2",
            market_id="market_2",
            outcome_id="outcome_2",
            quantity=Decimal("5.0"),
            outcome_token_quantity=Decimal("5.0"),
            entry_price=Decimal("0.60"),
            current_price=Decimal("0.60"),
            created_at=datetime.utcnow(),
            updated_at=datetime.utcnow(),
        )

        outcome2 = OutcomeModel(
            id="outcome_2",
            market_id="market_2",
            name="YES",
            clob_token_id="token_2",
            price=Decimal("0.65"),
            created_at=datetime.utcnow(),
            updated_at=datetime.utcnow(),
        )

        mock_session = MagicMock()
        mock_database.session.return_value.__enter__.return_value = mock_session
        mock_database.session.return_value.__exit__.return_value = False

        position_repo = MagicMock(spec=PositionRepository)
        outcome_repo = MagicMock(spec=OutcomeRepository)

        position_repo.get_all_active_positions.return_value = [
            sample_position_model,
            position2,
        ]

        def get_outcome(outcome_id):
            if outcome_id == "outcome_1":
                return sample_outcome_model
            elif outcome_id == "outcome_2":
                return outcome2
            return None

        outcome_repo.get.side_effect = get_outcome

        with patch(
            "polytrader.execution.polymarket.position_price_update.PositionRepository",
            return_value=position_repo,
        ), patch(
            "polytrader.execution.polymarket.position_price_update.OutcomeRepository",
            return_value=outcome_repo,
        ):
            service = PositionPriceUpdateService(database=mock_database)
            updated_count = service.update_all_positions()

            assert updated_count == 2
            assert sample_position_model.current_price == Decimal("0.55")
            assert position2.current_price == Decimal("0.65")
