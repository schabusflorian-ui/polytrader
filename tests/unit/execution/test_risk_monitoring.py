"""
Unit tests for PositionMonitoringService.

Tests that risk controls (stop-loss, take-profit, time-based exit) trigger
correctly and execute exit orders through the execution service.
"""

from datetime import datetime, timedelta, timezone
from decimal import Decimal
from unittest.mock import MagicMock, patch, PropertyMock
import uuid

import pytest

from polytrader.core.models import Order, RiskControl
from polytrader.core.types import (
    OrderSide, OrderStatus, OrderType,
    RiskControlStatus, RiskControlType,
)
from polytrader.execution.risk_monitoring import PositionMonitoringService


@pytest.fixture
def mock_database():
    """Create mock database."""
    db = MagicMock()
    session_mock = MagicMock()
    db.session.return_value.__enter__.return_value = session_mock
    db.session.return_value.__exit__.return_value = None
    return db


@pytest.fixture
def mock_execution_service():
    """Create mock execution service."""
    svc = MagicMock()
    # execute_order returns a filled order by default
    def _execute(order, market, orderbook=None, current_price=None):
        order.status = OrderStatus.FILLED
        order.filled_price = current_price or Decimal("0.25")
        order.filled_quantity = order.quantity
        return order
    svc.execute_order = MagicMock(side_effect=_execute)
    return svc


@pytest.fixture
def service(mock_database, mock_execution_service):
    """Create PositionMonitoringService with mocked dependencies."""
    return PositionMonitoringService(
        database=mock_database,
        execution_service=mock_execution_service,
    )


@pytest.fixture
def mock_position():
    """Create a mock DB position (long, entry at $0.12)."""
    pos = MagicMock()
    pos.id = uuid.uuid4()
    pos.market_id = "1477563"
    pos.outcome_id = "72223647"
    pos.quantity = Decimal("5000")
    pos.entry_price = Decimal("0.12")
    pos.current_price = Decimal("0.25")
    return pos


@pytest.fixture
def mock_db_market():
    """Create a mock DB market."""
    m = MagicMock()
    m.id = "1477563"
    m.slug = "test-market"
    m.question = "Will X happen?"
    m.description = "Test"
    m.category = "politics"
    m.status = "open"
    m.market_type = "binary"
    m.start_date = datetime(2026, 1, 1, tzinfo=timezone.utc)
    m.end_date = datetime(2026, 6, 1, tzinfo=timezone.utc)
    m.resolution_date = None
    m.resolved_outcome_id = None
    m.volume_total = Decimal("100000")
    m.volume_24h = Decimal("5000")
    m.liquidity = Decimal("10000")
    m.condition_id = None
    return m


def _make_control(
    control_type: RiskControlType,
    trigger_pnl_pct: float = None,
    trigger_time: datetime = None,
    market_id: str = "1477563",
    outcome_id: str = "72223647",
) -> RiskControl:
    """Helper to create a RiskControl."""
    return RiskControl(
        control_id=str(uuid.uuid4()),
        position_id=str(uuid.uuid4()),
        market_id=market_id,
        outcome_id=outcome_id,
        control_type=control_type,
        trigger_pnl_pct=trigger_pnl_pct,
        time_based_exit_at=trigger_time,
        status=RiskControlStatus.ACTIVE,
        created_at=datetime.now(timezone.utc),
    )


class TestPlaceExitOrder:
    """Tests for _place_exit_order executing through execution service."""

    def test_take_profit_executes_through_execution_service(
        self, service, mock_execution_service, mock_position, mock_db_market,
    ):
        """Take-profit exit should call execution_service.execute_order."""
        control = _make_control(RiskControlType.TAKE_PROFIT, trigger_pnl_pct=0.80)
        current_price = Decimal("0.25")

        session = MagicMock()
        # Mock MarketRepository.get to return our market
        with patch(
            "polytrader.data.storage.repositories.MarketRepository"
        ) as MockMarketRepo:
            MockMarketRepo.return_value.get.return_value = mock_db_market

            with patch(
                "polytrader.data.storage.repositories.OrderbookSnapshotRepository"
            ) as MockOBRepo:
                MockOBRepo.return_value.get_latest.return_value = None

                order_id = service._place_exit_order(
                    session=session,
                    control=control,
                    position=mock_position,
                    current_price=current_price,
                )

        # Should have called execute_order
        assert mock_execution_service.execute_order.called
        call_args = mock_execution_service.execute_order.call_args
        executed_order = call_args.kwargs.get("order") or call_args[1].get("order") if call_args[1] else call_args[0][0]
        assert executed_order.side == OrderSide.SELL  # Exit a long
        assert executed_order.quantity == Decimal("5000")
        assert executed_order.price == current_price
        assert executed_order.metadata["auto_exit"] is True
        assert executed_order.metadata["is_exit"] is True
        assert order_id is not None
        assert service.exit_orders_placed == 1

    def test_stop_loss_executes_sell_order(
        self, service, mock_execution_service, mock_position, mock_db_market,
    ):
        """Stop-loss should also execute through execution service."""
        control = _make_control(RiskControlType.STOP_LOSS, trigger_pnl_pct=-0.50)
        current_price = Decimal("0.06")  # 50% loss from $0.12

        session = MagicMock()
        with patch(
            "polytrader.data.storage.repositories.MarketRepository"
        ) as MockMarketRepo:
            MockMarketRepo.return_value.get.return_value = mock_db_market
            with patch(
                "polytrader.data.storage.repositories.OrderbookSnapshotRepository"
            ) as MockOBRepo:
                MockOBRepo.return_value.get_latest.return_value = None

                order_id = service._place_exit_order(
                    session=session,
                    control=control,
                    position=mock_position,
                    current_price=current_price,
                )

        assert mock_execution_service.execute_order.called
        call_args = mock_execution_service.execute_order.call_args
        executed_order = call_args.kwargs.get("order") or call_args[0][0]
        assert executed_order.side == OrderSide.SELL
        assert executed_order.price == current_price
        assert order_id is not None

    def test_market_not_found_returns_none(
        self, service, mock_execution_service, mock_position,
    ):
        """If market is not in DB, exit order should fail gracefully."""
        control = _make_control(RiskControlType.TAKE_PROFIT, trigger_pnl_pct=0.80)

        session = MagicMock()
        with patch(
            "polytrader.data.storage.repositories.MarketRepository"
        ) as MockMarketRepo:
            MockMarketRepo.return_value.get.return_value = None

            order_id = service._place_exit_order(
                session=session,
                control=control,
                position=mock_position,
                current_price=Decimal("0.25"),
            )

        assert order_id is None
        assert not mock_execution_service.execute_order.called

    def test_execution_failure_returns_none(
        self, service, mock_execution_service, mock_position, mock_db_market,
    ):
        """If execution service throws, should return None gracefully."""
        control = _make_control(RiskControlType.TAKE_PROFIT, trigger_pnl_pct=0.80)

        mock_execution_service.execute_order.side_effect = Exception("connection error")

        session = MagicMock()
        with patch(
            "polytrader.data.storage.repositories.MarketRepository"
        ) as MockMarketRepo:
            MockMarketRepo.return_value.get.return_value = mock_db_market
            with patch(
                "polytrader.data.storage.repositories.OrderbookSnapshotRepository"
            ) as MockOBRepo:
                MockOBRepo.return_value.get_latest.return_value = None

                order_id = service._place_exit_order(
                    session=session,
                    control=control,
                    position=mock_position,
                    current_price=Decimal("0.25"),
                )

        assert order_id is None

    def test_session_committed_before_execution(
        self, service, mock_execution_service, mock_position, mock_db_market,
    ):
        """Session should be committed before calling execution service."""
        control = _make_control(RiskControlType.TAKE_PROFIT, trigger_pnl_pct=0.80)

        session = MagicMock()
        call_order = []
        session.commit.side_effect = lambda: call_order.append("commit")
        mock_execution_service.execute_order.side_effect = lambda **kw: (
            call_order.append("execute"),
            setattr(kw.get("order", kw.get("order")), "status", OrderStatus.FILLED),
            kw.get("order"),
        )[-1]

        with patch(
            "polytrader.data.storage.repositories.MarketRepository"
        ) as MockMarketRepo:
            MockMarketRepo.return_value.get.return_value = mock_db_market
            with patch(
                "polytrader.data.storage.repositories.OrderbookSnapshotRepository"
            ) as MockOBRepo:
                MockOBRepo.return_value.get_latest.return_value = None

                service._place_exit_order(
                    session=session,
                    control=control,
                    position=mock_position,
                    current_price=Decimal("0.25"),
                )

        assert call_order == ["commit", "execute"]


class TestShouldTriggerPnl:
    """Tests that P&L-based triggers fire correctly."""

    def test_take_profit_triggers_at_80pct_gain(self):
        """Take-profit at 80% should trigger when PnL >= 80%."""
        control = _make_control(RiskControlType.TAKE_PROFIT, trigger_pnl_pct=0.80)
        assert control.should_trigger_pnl(0.80) is True
        assert control.should_trigger_pnl(1.50) is True
        assert control.should_trigger_pnl(0.79) is False

    def test_stop_loss_triggers_at_50pct_loss(self):
        """Stop-loss at -50% should trigger when PnL <= -50%."""
        control = _make_control(RiskControlType.STOP_LOSS, trigger_pnl_pct=-0.50)
        assert control.should_trigger_pnl(-0.50) is True
        assert control.should_trigger_pnl(-0.80) is True
        assert control.should_trigger_pnl(-0.49) is False

    def test_inactive_control_does_not_trigger(self):
        """Cancelled controls should not trigger."""
        control = _make_control(RiskControlType.TAKE_PROFIT, trigger_pnl_pct=0.80)
        control.status = RiskControlStatus.CANCELLED
        assert control.should_trigger_pnl(1.50) is False


class TestBinaryMarketTakeProfit:
    """Tests specific to binary market take-profit behavior.

    In binary markets, tokens resolve to $1.00 or $0.00.
    An insider buying at $0.12 expects $1.00 payoff (733% gain).
    Current take-profit at 80% exits at $0.216 — leaving most upside.
    """

    def test_take_profit_pnl_calculation(self):
        """Verify PnL calculation for binary market insider trade."""
        entry_price = Decimal("0.12")

        # At $0.216 (80% gain)
        price_at_80pct = entry_price * Decimal("1.80")
        pnl_at_80pct = float((price_at_80pct - entry_price) / entry_price)
        assert abs(pnl_at_80pct - 0.80) < 0.01

        # At $1.00 resolution (733% gain)
        resolution_price = Decimal("1.00")
        pnl_at_resolution = float((resolution_price - entry_price) / entry_price)
        assert pnl_at_resolution > 7.0  # 733%

        # 80% TP exits at $0.216, missing $0.784 of upside per share
        upside_captured = float(price_at_80pct - entry_price)  # $0.096
        upside_total = float(resolution_price - entry_price)  # $0.88
        capture_ratio = upside_captured / upside_total
        assert capture_ratio < 0.12  # Captures less than 12% of total upside
