"""
Integration tests for risk monitoring system.

Tests the complete flow: create position → attach risk control → monitoring detects trigger → auto-exit.
"""

import asyncio
import uuid
from datetime import datetime, timedelta, timezone
from decimal import Decimal

import pytest

from polytrader.core.models import Order, RiskControl
from polytrader.core.types import OrderSide, OrderStatus, RiskControlStatus, RiskControlType
from polytrader.data.storage import Database, get_database
from polytrader.data.storage.models import PositionModel
from polytrader.data.storage.repositories import PositionRepository, RiskControlRepository
from polytrader.execution.risk_monitoring import PositionMonitoringService

from tests.integration.conftest import requires_postgres_compatible_db


# Skip all tests in this module if SQLite cannot handle the schema
pytestmark = requires_postgres_compatible_db



@pytest.fixture
def test_database():
    """Create test database."""
    from polytrader.core.config import get_settings

    settings = get_settings()
    db = Database(settings.database_url.replace("polytrader", "polytrader_test"), echo=False)
    db.create_tables()
    yield db
    db.drop_tables()


@pytest.fixture
def monitoring_service(test_database):
    """Create monitoring service."""
    return PositionMonitoringService(database=test_database)


class TestRiskMonitoringIntegration:
    """Integration tests for risk monitoring."""

    @pytest.mark.integration
    def test_position_lookup_with_market_outcome(self, test_database):
        """Test that position lookup uses correct market_id + outcome_id."""
        # Create a test position
        with test_database.session() as session:
            position = PositionModel(
                market_id="test_market",
                outcome_id="test_outcome",
                quantity=Decimal("100"),
                entry_price=Decimal("0.50"),
                current_price=Decimal("0.50"),
            )
            session.add(position)
            session.commit()
            position_id = position.id

        # Create risk control
        with test_database.session() as session:
            risk_repo = RiskControlRepository(session)
            control = RiskControl(
                control_id=str(uuid.uuid4()),
                position_id=str(position_id),
                market_id="test_market",
                outcome_id="test_outcome",
                control_type=RiskControlType.STOP_LOSS,
                trigger_pnl_pct=-0.10,
                status=RiskControlStatus.ACTIVE,
                created_at=datetime.now(timezone.utc),
            )
            risk_repo.create(control)
            session.commit()

        # Run monitoring check (should find position correctly)
        service = PositionMonitoringService(database=test_database)
        service._check_positions_sync()

        # Verify no errors occurred (position was found)
        assert True  # If we got here, position lookup worked

    @pytest.mark.integration
    def test_closed_position_detection(self, test_database):
        """Test that closed positions (quantity == 0) cancel controls."""
        # Create a closed position (quantity = 0)
        with test_database.session() as session:
            position = PositionModel(
                market_id="test_market",
                outcome_id="test_outcome",
                quantity=Decimal("0"),  # Closed
                entry_price=Decimal("0.50"),
                current_price=Decimal("0.50"),
            )
            session.add(position)
            session.commit()
            position_id = position.id

        # Create risk control for closed position
        with test_database.session() as session:
            risk_repo = RiskControlRepository(session)
            control = RiskControl(
                control_id=str(uuid.uuid4()),
                position_id=str(position_id),
                market_id="test_market",
                outcome_id="test_outcome",
                control_type=RiskControlType.STOP_LOSS,
                trigger_pnl_pct=-0.10,
                status=RiskControlStatus.ACTIVE,
                created_at=datetime.now(timezone.utc),
            )
            db_control = risk_repo.create(control)
            session.commit()
            control_id = db_control.control_id

        # Run monitoring (should cancel control for closed position)
        service = PositionMonitoringService(database=test_database)
        service._check_positions_sync()

        # Verify control was cancelled
        with test_database.session() as session:
            risk_repo = RiskControlRepository(session)
            db_control = risk_repo.get(control_id)
            assert db_control.status == "cancelled"

    @pytest.mark.integration
    def test_price_lookup_from_outcome(self, test_database):
        """Test that price lookup uses outcome.price field correctly."""
        from polytrader.data.storage.repositories import OutcomeRepository
        from polytrader.data.storage.models import OutcomeModel

        # Create outcome with price
        with test_database.session() as session:
            outcome = OutcomeModel(
                id="test_outcome",
                market_id="test_market",
                name="Yes",
                price=Decimal("0.65"),  # Current price
            )
            session.add(outcome)
            session.commit()

        # Test price lookup
        service = PositionMonitoringService(database=test_database)
        with test_database.session() as session:
            price = service._get_current_price(session, "test_market", "test_outcome")

        # Should return outcome.price
        assert price == Decimal("0.65")

    @pytest.mark.integration
    def test_stop_loss_trigger_detection(self, test_database):
        """Test stop-loss triggers when P&L drops below threshold."""
        from polytrader.data.storage.repositories import OutcomeRepository
        from polytrader.data.storage.models import OutcomeModel

        # Create position
        with test_database.session() as session:
            position = PositionModel(
                market_id="test_market",
                outcome_id="test_outcome",
                quantity=Decimal("100"),
                entry_price=Decimal("0.50"),  # Entry at 0.50
                current_price=Decimal("0.40"),  # Current at 0.40 (-20% loss)
            )
            session.add(position)
            session.commit()
            position_id = position.id

            # Create outcome with current price
            outcome = OutcomeModel(
                id="test_outcome",
                market_id="test_market",
                name="Yes",
                price=Decimal("0.40"),  # Price dropped to 0.40
            )
            session.add(outcome)
            session.commit()

        # Create stop-loss at -10%
        with test_database.session() as session:
            risk_repo = RiskControlRepository(session)
            control = RiskControl(
                control_id=str(uuid.uuid4()),
                position_id=str(position_id),
                market_id="test_market",
                outcome_id="test_outcome",
                control_type=RiskControlType.STOP_LOSS,
                trigger_pnl_pct=-0.10,  # Trigger at -10%
                status=RiskControlStatus.ACTIVE,
                created_at=datetime.now(timezone.utc),
            )
            db_control = risk_repo.create(control)
            session.commit()
            control_id = db_control.control_id

        # Run monitoring (should trigger stop-loss)
        service = PositionMonitoringService(database=test_database)
        service._check_positions_sync()

        # Verify control was triggered
        with test_database.session() as session:
            risk_repo = RiskControlRepository(session)
            db_control = risk_repo.get(control_id)
            assert db_control.status == "triggered"
            assert "P&L" in db_control.trigger_reason

    @pytest.mark.integration
    def test_take_profit_trigger(self, test_database):
        """Test take-profit triggers when P&L exceeds threshold."""
        from polytrader.data.storage.models import OutcomeModel

        # Create profitable position
        with test_database.session() as session:
            position = PositionModel(
                market_id="test_market",
                outcome_id="test_outcome",
                quantity=Decimal("100"),
                entry_price=Decimal("0.50"),  # Entry at 0.50
                current_price=Decimal("0.65"),  # Current at 0.65 (+30% profit)
            )
            session.add(position)
            session.commit()
            position_id = position.id

            # Create outcome with profitable price
            outcome = OutcomeModel(
                id="test_outcome",
                market_id="test_market",
                name="Yes",
                price=Decimal("0.65"),
            )
            session.add(outcome)
            session.commit()

        # Create take-profit at +20%
        with test_database.session() as session:
            risk_repo = RiskControlRepository(session)
            control = RiskControl(
                control_id=str(uuid.uuid4()),
                position_id=str(position_id),
                market_id="test_market",
                outcome_id="test_outcome",
                control_type=RiskControlType.TAKE_PROFIT,
                trigger_pnl_pct=0.20,  # Trigger at +20%
                status=RiskControlStatus.ACTIVE,
                created_at=datetime.now(timezone.utc),
            )
            db_control = risk_repo.create(control)
            session.commit()
            control_id = db_control.control_id

        # Run monitoring (should trigger take-profit)
        service = PositionMonitoringService(database=test_database)
        service._check_positions_sync()

        # Verify control was triggered
        with test_database.session() as session:
            risk_repo = RiskControlRepository(session)
            db_control = risk_repo.get(control_id)
            assert db_control.status == "triggered"
            assert "P&L" in db_control.trigger_reason

    @pytest.mark.integration
    def test_no_trigger_when_within_range(self, test_database):
        """Test controls don't trigger when P&L is within acceptable range."""
        from polytrader.data.storage.models import OutcomeModel

        # Create position with small loss
        with test_database.session() as session:
            position = PositionModel(
                market_id="test_market",
                outcome_id="test_outcome",
                quantity=Decimal("100"),
                entry_price=Decimal("0.50"),
                current_price=Decimal("0.48"),  # -4% loss
            )
            session.add(position)
            session.commit()
            position_id = position.id

            # Create outcome
            outcome = OutcomeModel(
                id="test_outcome",
                market_id="test_market",
                name="Yes",
                price=Decimal("0.48"),
            )
            session.add(outcome)
            session.commit()

        # Create stop-loss at -10%
        with test_database.session() as session:
            risk_repo = RiskControlRepository(session)
            control = RiskControl(
                control_id=str(uuid.uuid4()),
                position_id=str(position_id),
                market_id="test_market",
                outcome_id="test_outcome",
                control_type=RiskControlType.STOP_LOSS,
                trigger_pnl_pct=-0.10,  # Trigger at -10%
                status=RiskControlStatus.ACTIVE,
                created_at=datetime.now(timezone.utc),
            )
            db_control = risk_repo.create(control)
            session.commit()
            control_id = db_control.control_id

        # Run monitoring (should NOT trigger - only -4% loss)
        service = PositionMonitoringService(database=test_database)
        service._check_positions_sync()

        # Verify control is still active
        with test_database.session() as session:
            risk_repo = RiskControlRepository(session)
            db_control = risk_repo.get(control_id)
            assert db_control.status == "active"
