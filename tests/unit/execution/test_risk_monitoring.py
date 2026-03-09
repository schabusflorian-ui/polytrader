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


class TestInsiderStrategyNoTakeProfit:
    """Tests that InsiderSignalStrategy has NO PnL-based take-profit.

    Insider signals are resolution bets — the insider believes the market
    resolves YES ($1.00). A take-profit exits when the thesis is confirmed.
    Only stop-loss + time-based exit should be created.
    """

    @staticmethod
    def _make_strategy():
        """Create InsiderSignalStrategy with minimal init."""
        from polytrader.signals.polymarket.strategies.insider_signal_strategy import InsiderSignalStrategy
        strategy = InsiderSignalStrategy.__new__(InsiderSignalStrategy)
        strategy._name = "insider_signal"
        strategy._version = "1.0"
        return strategy

    @staticmethod
    def _make_signal(metadata=None):
        from polytrader.core.models import Signal
        from polytrader.core.types import SignalDirection
        return Signal(
            market_id="test-market",
            outcome_id="test-outcome",
            direction=SignalDirection.LONG,
            strength=0.8,
            source="insider_signal",
            timestamp=datetime.now(timezone.utc),
            metadata=metadata or {},
        )

    def test_no_take_profit_control(self):
        """Insider strategy should NOT create a take-profit control."""
        strategy = self._make_strategy()
        signal = self._make_signal()

        controls = strategy.get_risk_controls_for_signal(
            signal=signal,
            position_id="pos-123",
            entry_price=Decimal("0.12"),
        )

        tp_controls = [c for c in controls if c.control_type == RiskControlType.TAKE_PROFIT]
        assert len(tp_controls) == 0

    def test_has_stop_loss(self):
        """Insider strategy should create a stop-loss at -50%."""
        strategy = self._make_strategy()
        signal = self._make_signal()

        controls = strategy.get_risk_controls_for_signal(
            signal=signal,
            position_id="pos-123",
            entry_price=Decimal("0.12"),
        )

        sl_controls = [c for c in controls if c.control_type == RiskControlType.STOP_LOSS]
        assert len(sl_controls) == 1
        assert sl_controls[0].trigger_pnl_pct == -0.50

    def test_has_time_based_exit(self):
        """Insider strategy should create a time-based exit (default 72h)."""
        strategy = self._make_strategy()
        signal = self._make_signal()

        controls = strategy.get_risk_controls_for_signal(
            signal=signal,
            position_id="pos-123",
            entry_price=Decimal("0.12"),
        )

        time_controls = [c for c in controls if c.control_type == RiskControlType.TIME_BASED_EXIT]
        assert len(time_controls) == 1
        assert time_controls[0].time_based_exit_at is not None

    def test_only_two_controls(self):
        """Insider strategy should create exactly 2 controls: stop-loss + time exit."""
        strategy = self._make_strategy()
        signal = self._make_signal()

        controls = strategy.get_risk_controls_for_signal(
            signal=signal,
            position_id="pos-123",
            entry_price=Decimal("0.12"),
        )

        assert len(controls) == 2
        types = {c.control_type for c in controls}
        assert types == {RiskControlType.STOP_LOSS, RiskControlType.TIME_BASED_EXIT}
