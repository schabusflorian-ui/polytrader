"""
Unit tests for data quality fixes (P2/P3).

Tests three critical fixes:
1. Outcome upsert atomic ON CONFLICT (eliminates race conditions)
2. Resolution monitor market ID validation
3. Market ingestion ID validation
"""

import pytest
import uuid
from decimal import Decimal
from unittest.mock import Mock, MagicMock, patch

from polytrader.core.models_polymarket import Outcome
from polytrader.data.storage.repositories.market_repository import OutcomeRepository
from polytrader.execution.polymarket.resolution_monitor import ResolutionMonitor


class TestOutcomeUpsert:
    """Test OutcomeRepository.upsert() atomic operation."""

    def test_upsert_creates_new_outcome(self, db_session_with_market):
        """Test upsert creates new outcome when it doesn't exist."""
        repo = OutcomeRepository(db_session_with_market)
        market_id = db_session_with_market.info['test_market_id']

        # Use unique ID to avoid conflicts from previous test runs
        unique_id = f"outcome_{uuid.uuid4().hex[:12]}"

        outcome = Outcome(
            id=unique_id,
            market_id=market_id,
            name="Yes",
            clob_token_id="999999",
            price=Decimal("0.65"),
            resolved_price=None,
            is_winning=None,
        )

        result = repo.upsert(outcome)
        db_session_with_market.commit()

        assert result is not None
        assert result.id == unique_id
        assert result.market_id == market_id
        assert result.name == "Yes"
        assert result.price == Decimal("0.65")

    def test_upsert_updates_existing_outcome(self, db_session_with_market):
        """Test upsert updates existing outcome on conflict.

        NOTE: The id is NOT updated on conflict to preserve FK integrity.
        Only mutable fields (price, clob_token_id, etc.) are updated.
        """
        repo = OutcomeRepository(db_session_with_market)
        market_id = db_session_with_market.info['test_market_id']

        # Create initial outcome
        outcome1 = Outcome(
            id="test_outcome_002",
            market_id=market_id,
            name="No",
            clob_token_id="888888",
            price=Decimal("0.40"),
            resolved_price=None,
            is_winning=None,
        )
        repo.upsert(outcome1)
        db_session_with_market.commit()

        # Upsert with same market_id + name but different data
        outcome2 = Outcome(
            id="test_outcome_002_updated",
            market_id=market_id,
            name="No",  # Same market_id + name triggers conflict
            clob_token_id="777777",
            price=Decimal("0.55"),
            resolved_price=None,
            is_winning=None,
        )
        result = repo.upsert(outcome2)
        db_session_with_market.commit()

        # Should update existing record but PRESERVE original id (FK safety)
        assert result is not None
        assert result.id == "test_outcome_002"  # Original id preserved (FK safety)
        assert result.price == Decimal("0.55")  # Updated
        assert result.clob_token_id == "777777"  # Updated

        # Verify only one record exists
        all_outcomes = repo.get_by_market(market_id)
        no_outcomes = [o for o in all_outcomes if o.name == "No"]
        assert len(no_outcomes) == 1

    def test_upsert_handles_concurrent_inserts(self, db_session_with_market):
        """Test upsert is truly atomic (no race condition).

        NOTE: The first insert's id is preserved even when second upsert
        provides a different id. This preserves FK integrity with
        orderbook_snapshots and other referencing tables.
        """
        repo = OutcomeRepository(db_session_with_market)
        market_id = db_session_with_market.info['test_market_id']

        # Simulate two workers trying to insert same outcome simultaneously
        outcome_worker1 = Outcome(
            id="worker1_outcome",
            market_id=market_id,
            name="Yes",
            clob_token_id="111111",
            price=Decimal("0.50"),
            resolved_price=None,
            is_winning=None,
        )

        outcome_worker2 = Outcome(
            id="worker2_outcome",
            market_id=market_id,
            name="Yes",  # Same market_id + name
            clob_token_id="222222",
            price=Decimal("0.55"),
            resolved_price=None,
            is_winning=None,
        )

        # Both should succeed without exception
        result1 = repo.upsert(outcome_worker1)
        db_session_with_market.commit()
        result2 = repo.upsert(outcome_worker2)
        db_session_with_market.commit()

        assert result1 is not None
        assert result2 is not None

        # Second upsert updates price/clob_token_id but PRESERVES original id (FK safety)
        final = repo.get_by_market_and_name(market_id, "Yes")
        assert final.id == "worker1_outcome"  # Original id preserved (FK safety)
        assert final.price == Decimal("0.55")  # Updated by second upsert


class TestResolutionMonitorValidation:
    """Test ResolutionMonitor._is_valid_market_id() validation."""

    def test_valid_numeric_market_id(self):
        """Test valid numeric market IDs are accepted."""
        monitor = ResolutionMonitor()

        assert monitor._is_valid_market_id("123456789") is True
        assert monitor._is_valid_market_id("1") is True
        assert monitor._is_valid_market_id("999999999999") is True

    def test_invalid_slug_rejected(self):
        """Test market slugs with hyphens are rejected."""
        monitor = ResolutionMonitor()

        # Real error case from logs
        assert monitor._is_valid_market_id("will-khabib-win-his-ufc-254-fight") is False
        assert monitor._is_valid_market_id("trump-2024-election") is False
        assert monitor._is_valid_market_id("test-market-slug") is False

    def test_invalid_condition_id_rejected(self):
        """Test condition IDs (0x...) are rejected."""
        monitor = ResolutionMonitor()

        assert monitor._is_valid_market_id("0x1234567890abcdef") is False
        assert monitor._is_valid_market_id("0xabc123") is False
        assert monitor._is_valid_market_id("0X1234") is False  # Uppercase

    def test_empty_id_rejected(self):
        """Test empty or None IDs are rejected."""
        monitor = ResolutionMonitor()

        assert monitor._is_valid_market_id("") is False
        assert monitor._is_valid_market_id(None) is False

    def test_alphanumeric_ids_rejected(self):
        """Test alphanumeric IDs are rejected (Polymarket uses numeric only)."""
        monitor = ResolutionMonitor()

        # Polymarket market IDs are always numeric strings
        # Alpha numeric IDs should be rejected
        assert monitor._is_valid_market_id("abc123") is False
        assert monitor._is_valid_market_id("ABC123XYZ") is False

    def test_check_market_resolution_rejects_invalid_id(self, monkeypatch):
        """Test check_market_resolution() rejects invalid IDs before API call."""
        monitor = ResolutionMonitor()

        # Mock gamma_client so no real API calls (get_market and get_market_by_slug)
        mock_get_market = Mock()
        monkeypatch.setattr(monitor.gamma_client, "get_market", mock_get_market)
        monkeypatch.setattr(monitor.gamma_client, "get_market_by_slug", Mock(return_value=None))

        # Mock DB so slug is not resolved to numeric id (test assumes invalid slug stays invalid)
        mock_repo = MagicMock()
        mock_repo.get_by_slug.return_value = None
        mock_repo.get_by_condition_id.return_value = None
        with patch("polytrader.execution.polymarket.resolution_monitor.MarketRepository", return_value=mock_repo):
            result = monitor.check_market_resolution("will-khabib-win-his-ufc-254-fight")

        # Should return False without calling get_market (invalid slug not resolved)
        assert result is False
        mock_get_market.assert_not_called()


class TestMarketRepositoryValidation:
    """Test MarketRepository._validate_market_id() validation."""

    def test_validate_accepts_numeric_ids(self):
        """Test numeric IDs pass validation."""
        from polytrader.data.storage.repositories.market_repository import MarketRepository

        # Should not raise
        MarketRepository._validate_market_id("123456789")
        MarketRepository._validate_market_id("1")
        MarketRepository._validate_market_id("999999999999")

    def test_validate_rejects_condition_ids(self):
        """Test condition IDs (0x...) are rejected."""
        from polytrader.data.storage.repositories.market_repository import MarketRepository

        with pytest.raises(ValueError, match="Condition IDs"):
            MarketRepository._validate_market_id("0x1234567890abcdef")

        with pytest.raises(ValueError, match="Condition IDs"):
            MarketRepository._validate_market_id("0xabc123")

    def test_validate_rejects_slugs(self):
        """Test market slugs with hyphens are rejected."""
        from polytrader.data.storage.repositories.market_repository import MarketRepository

        with pytest.raises(ValueError, match="slugs"):
            MarketRepository._validate_market_id("will-khabib-win-his-ufc-254-fight")

        with pytest.raises(ValueError, match="slugs"):
            MarketRepository._validate_market_id("trump-2024-election")

    def test_validate_rejects_empty_ids(self):
        """Test empty IDs are rejected."""
        from polytrader.data.storage.repositories.market_repository import MarketRepository

        with pytest.raises(ValueError, match="cannot be empty"):
            MarketRepository._validate_market_id("")

        with pytest.raises(ValueError, match="cannot be empty"):
            MarketRepository._validate_market_id(None)

    def test_validate_rejects_special_characters(self):
        """Test IDs with special characters are rejected."""
        from polytrader.data.storage.repositories.market_repository import MarketRepository

        with pytest.raises(ValueError, match="alphanumeric"):
            MarketRepository._validate_market_id("abc@123")

        with pytest.raises(ValueError, match="alphanumeric"):
            MarketRepository._validate_market_id("market#456")

    def test_create_validates_market_id(self, db_session):
        """Test create() calls validation."""
        from polytrader.data.storage.repositories.market_repository import MarketRepository
        from polytrader.core.models_polymarket import Market, MarketStatus, MarketType

        repo = MarketRepository(db_session)

        # Try to create market with invalid slug ID
        market = Market(
            id="invalid-slug-with-hyphens",
            slug="test-slug",
            question="Test?",
            description="Test",
            category="test",
            status=MarketStatus.OPEN,
            market_type=MarketType.BINARY,
            volume_total=Decimal("1000"),
            volume_24h=Decimal("100"),
            liquidity=Decimal("500"),
        )

        with pytest.raises(ValueError, match="slugs"):
            repo.create(market)


class TestIntegrationScenarios:
    """Integration tests for real-world scenarios."""

    def test_concurrent_outcome_collection_no_duplicate_errors(self, db_session_with_market):
        """Test intelligence collector scenario with concurrent workers."""
        repo = OutcomeRepository(db_session_with_market)
        market_id = db_session_with_market.info['test_market_id']

        # Simulate 3 workers collecting same market outcomes simultaneously
        workers = [
            {"worker": "worker1", "price": Decimal("0.60")},
            {"worker": "worker2", "price": Decimal("0.61")},
            {"worker": "worker3", "price": Decimal("0.62")},
        ]

        for worker_data in workers:
            outcome = Outcome(
                id=f"{worker_data['worker']}_outcome",
                market_id=market_id,
                name="Yes",  # All workers see same outcome name
                clob_token_id="123456",
                price=worker_data["price"],
                resolved_price=None,
                is_winning=None,
            )

            # Should not raise IntegrityError
            result = repo.upsert(outcome)
            db_session_with_market.commit()
            assert result is not None

        # Verify only one outcome exists (last write wins)
        outcomes = repo.get_by_market(market_id)
        yes_outcomes = [o for o in outcomes if o.name == "Yes"]
        assert len(yes_outcomes) == 1
        assert yes_outcomes[0].price == Decimal("0.62")  # Last worker won

    def test_resolution_monitor_filters_invalid_ids_from_database(self, monkeypatch):
        """Test resolution monitor handles invalid IDs gracefully."""
        monitor = ResolutionMonitor()

        # Mock database so slugs/condition IDs are not resolved (no DB lookup success)
        mock_repo = MagicMock()
        mock_repo.get_by_slug.return_value = None
        mock_repo.get_by_condition_id.return_value = None

        # Mock gamma_client to track API calls and avoid slug fallback
        monkeypatch.setattr(monitor.gamma_client, "get_market_by_slug", Mock(return_value=None))
        api_calls = []
        def mock_get_market(market_id):
            api_calls.append(market_id)
            raise Exception("Should not be called for invalid IDs")

        monkeypatch.setattr(monitor.gamma_client, "get_market", mock_get_market)

        invalid_market_ids = [
            "will-khabib-win-his-ufc-254-fight",  # Slug
            "0x1234567890abcdef",  # Condition ID
            "123456789",  # Valid
            "trump-2024-election",  # Slug
            "999999999",  # Valid
        ]

        with patch("polytrader.execution.polymarket.resolution_monitor.MarketRepository", return_value=mock_repo):
            for market_id in invalid_market_ids:
                monitor.check_market_resolution(market_id)

        # Only valid numeric IDs should have reached API (slugs/condition IDs not resolved)
        assert len(api_calls) == 2
        assert "123456789" in api_calls
        assert "999999999" in api_calls
        assert "will-khabib-win-his-ufc-254-fight" not in api_calls


@pytest.fixture
def db_session():
    """Provide a test database session."""
    from polytrader.data.storage import get_database

    db = get_database()
    with db.session() as session:
        yield session
        # Cleanup after test
        session.rollback()


@pytest.fixture
def db_session_with_market():
    """Provide a test database session with a test market created."""
    from polytrader.data.storage import get_database
    from polytrader.data.storage.repositories.market_repository import MarketRepository
    from polytrader.core.models_polymarket import Market, MarketStatus, MarketType
    from polytrader.data.storage.models import OutcomeModel, MarketModel

    db = get_database()
    with db.session() as session:
        # Clean up any existing test data first
        # Use numeric ID (Polymarket standard)
        test_market_id = "999888777"
        try:
            session.query(OutcomeModel).filter(
                OutcomeModel.market_id == test_market_id
            ).delete()
            session.query(MarketModel).filter(
                MarketModel.id == test_market_id
            ).delete()
            session.commit()
        except Exception:
            session.rollback()

        # Create test market
        market_repo = MarketRepository(session)
        test_market = Market(
            id=test_market_id,
            slug="test-market-slug-upsert-test",
            question="Test market for outcome upsert tests?",
            description="Test",
            category="test",
            status=MarketStatus.OPEN,
            market_type=MarketType.BINARY,
            volume_total=Decimal("1000"),
            volume_24h=Decimal("100"),
            liquidity=Decimal("500"),
        )
        market_repo.create(test_market)
        session.commit()

        # Store market_id in session for test access
        session.info['test_market_id'] = test_market_id

        yield session

        # Cleanup after test
        try:
            session.query(OutcomeModel).filter(
                OutcomeModel.market_id == test_market_id
            ).delete()
            session.query(MarketModel).filter(
                MarketModel.id == test_market_id
            ).delete()
            session.commit()
        except Exception:
            session.rollback()
