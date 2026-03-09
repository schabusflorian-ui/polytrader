"""
End-to-end tests for paper trading bankruptcy reset.

Verifies the full flow:
1. Drawdown breach detected
2. Paper trading fast path: positions deleted directly (no market orders)
3. Account reset to $10k
4. Drawdown state reset
5. Emergency halt cleared
6. Bankruptcy event recorded with position detail
7. BANKRUPTCY_RESET transaction recorded
8. PaperExecutionService auto-clears bankruptcy flag
"""

import json
from decimal import Decimal
from unittest.mock import MagicMock, patch, call

import pytest

from polytrader.core.models import Account
from polytrader.risk.polymarket.max_drawdown_protector import MaximumDrawdownProtector
from polytrader.risk.polymarket.drawdown_protection import (
    DrawdownProtection,
    DrawdownStatus,
)


# ============================================================================
# FIXTURES
# ============================================================================


def _make_position(
    pos_id: int,
    market_id: str,
    outcome_id: str,
    quantity: Decimal,
    entry_price: Decimal,
    current_price: Decimal,
    strategy_id: str = "test_strategy",
):
    """Create a mock PositionModel."""
    pos = MagicMock()
    pos.id = pos_id
    pos.market_id = market_id
    pos.outcome_id = outcome_id
    pos.quantity = quantity
    pos.outcome_token_quantity = None
    pos.entry_price = entry_price
    pos.current_price = current_price
    pos.strategy_id = strategy_id
    return pos


@pytest.fixture
def drawdown_protection():
    """DrawdownProtection with 20% threshold."""
    return DrawdownProtection(
        max_drawdown_threshold=0.20,
        hard_stop_threshold=0.25,
        cooldown_hours=24,
        recovery_threshold=0.15,
        warning_threshold=0.15,
    )


@pytest.fixture
def mock_account_service():
    """Mock account service."""
    mock = MagicMock()
    account = MagicMock(spec=Account)
    account.equity = Decimal("10000")
    account.cash = Decimal("10000")
    mock.get_account.return_value = account
    mock.calculate_equity.return_value = Decimal("10000")
    return mock


@pytest.fixture
def mock_database():
    """Mock database with session context manager."""
    mock = MagicMock()
    session_mock = MagicMock()
    mock.session.return_value.__enter__.return_value = session_mock
    mock.session.return_value.__exit__.return_value = False
    return mock


@pytest.fixture
def positions():
    """Sample positions for testing."""
    return [
        _make_position(
            pos_id=1,
            market_id="market_001",
            outcome_id="outcome_yes_001",
            quantity=Decimal("100"),
            entry_price=Decimal("0.60"),
            current_price=Decimal("0.30"),
            strategy_id="momentum",
        ),
        _make_position(
            pos_id=2,
            market_id="market_002",
            outcome_id="outcome_yes_002",
            quantity=Decimal("-200"),
            entry_price=Decimal("0.40"),
            current_price=Decimal("0.70"),
            strategy_id="spread_capture",
        ),
        _make_position(
            pos_id=3,
            market_id="market_003",
            outcome_id="outcome_no_003",
            quantity=Decimal("50"),
            entry_price=Decimal("0.80"),
            current_price=Decimal("0.50"),
            strategy_id="momentum",
        ),
    ]


@pytest.fixture
def paper_protector(drawdown_protection, mock_account_service, mock_database):
    """Drawdown protector in paper trading mode."""
    return MaximumDrawdownProtector(
        drawdown_protection=drawdown_protection,
        account_service=mock_account_service,
        execution_service=MagicMock(),  # Won't be used in paper trading
        database=mock_database,
        require_execution_service=False,
        paper_trading=True,
    )


# ============================================================================
# TEST PAPER TRADING FAST PATH
# ============================================================================


class TestPaperBankruptcyReset:
    """Test the paper trading bankruptcy reset fast path."""

    def test_paper_trading_dispatches_to_fast_path(
        self, paper_protector, mock_database, positions
    ):
        """Paper trading should use _close_all_positions_paper, not market orders."""
        with patch.object(
            paper_protector, "_close_all_positions_paper"
        ) as mock_paper, patch.object(
            paper_protector, "_close_single_position_with_retry"
        ) as mock_market:
            paper_protector._close_all_positions(
                peak_equity=Decimal("10000"),
                equity_at_breach=Decimal("2500"),
                drawdown_pct=0.75,
            )

            mock_paper.assert_called_once()
            mock_market.assert_not_called()

    def test_live_trading_does_not_use_fast_path(
        self, drawdown_protection, mock_account_service, mock_database
    ):
        """Live trading should NOT use the paper fast path."""
        live_protector = MaximumDrawdownProtector(
            drawdown_protection=drawdown_protection,
            account_service=mock_account_service,
            execution_service=MagicMock(),
            database=mock_database,
            require_execution_service=False,
            paper_trading=False,  # Live trading
        )

        with patch.object(
            live_protector, "_close_all_positions_paper"
        ) as mock_paper:
            # Mock PositionRepository to return no positions (simplify test)
            session = mock_database.session.return_value.__enter__.return_value
            pos_repo = MagicMock()
            pos_repo.get_all_active_positions.return_value = []

            with patch(
                "polytrader.risk.polymarket.max_drawdown_protector.PositionRepository",
                return_value=pos_repo,
            ):
                live_protector._close_all_positions(
                    peak_equity=Decimal("10000"),
                    equity_at_breach=Decimal("7000"),
                    drawdown_pct=0.30,
                )

            mock_paper.assert_not_called()

    def test_positions_deleted_directly(
        self, paper_protector, mock_database, positions
    ):
        """Paper reset should delete positions via bulk DB delete, not market orders."""
        session = mock_database.session.return_value.__enter__.return_value

        pos_repo = MagicMock()
        pos_repo.get_all_active_positions.return_value = positions

        account_repo = MagicMock()
        db_account = MagicMock()
        db_account.cash = Decimal("500")
        account_repo.get.return_value = db_account

        tx_repo = MagicMock()

        # Mock the query chain for bulk delete
        query_mock = MagicMock()
        filter_mock = MagicMock()
        query_mock.filter.return_value = filter_mock
        session.query.return_value = query_mock

        with patch(
            "polytrader.risk.polymarket.max_drawdown_protector.PositionRepository",
            return_value=pos_repo,
        ), patch(
            "polytrader.risk.polymarket.max_drawdown_protector.AccountRepository",
            return_value=account_repo,
        ), patch(
            "polytrader.risk.polymarket.max_drawdown_protector.AccountTransactionRepository",
            return_value=tx_repo,
        ), patch.object(
            paper_protector, "_record_bankruptcy_event"
        ), patch.object(
            paper_protector, "_set_emergency_halt"
        ):
            paper_protector._close_all_positions_paper(
                peak_equity=Decimal("10000"),
                equity_at_breach=Decimal("2500"),
                drawdown_pct=0.75,
            )

            # Verify bulk delete was called
            filter_mock.delete.assert_called_once_with(synchronize_session="fetch")

            # Verify account reset was called
            account_repo.reset.assert_called_once_with("default", Decimal("10000"))

            # Verify session committed (once for bankruptcy reset, once for cooldown storage)
            assert session.commit.call_count >= 1

    def test_bankruptcy_transaction_recorded(
        self, paper_protector, mock_database, positions
    ):
        """BANKRUPTCY_RESET transaction should be recorded with correct fields."""
        session = mock_database.session.return_value.__enter__.return_value

        pos_repo = MagicMock()
        pos_repo.get_all_active_positions.return_value = positions

        account_repo = MagicMock()
        db_account = MagicMock()
        db_account.cash = Decimal("500")
        account_repo.get.return_value = db_account

        tx_repo = MagicMock()

        query_mock = MagicMock()
        query_mock.filter.return_value = MagicMock()
        session.query.return_value = query_mock

        with patch(
            "polytrader.risk.polymarket.max_drawdown_protector.PositionRepository",
            return_value=pos_repo,
        ), patch(
            "polytrader.risk.polymarket.max_drawdown_protector.AccountRepository",
            return_value=account_repo,
        ), patch(
            "polytrader.risk.polymarket.max_drawdown_protector.AccountTransactionRepository",
            return_value=tx_repo,
        ), patch.object(
            paper_protector, "_record_bankruptcy_event"
        ), patch.object(
            paper_protector, "_set_emergency_halt"
        ):
            paper_protector._close_all_positions_paper(
                peak_equity=Decimal("10000"),
                equity_at_breach=Decimal("2500"),
                drawdown_pct=0.75,
            )

            # Verify transaction recorded
            tx_repo.create.assert_called_once()
            tx_call = tx_repo.create.call_args
            assert tx_call.kwargs["transaction_type"] == "BANKRUPTCY_RESET"
            assert tx_call.kwargs["amount"] == Decimal("10000")
            assert tx_call.kwargs["balance_before"] == Decimal("500")
            assert tx_call.kwargs["balance_after"] == Decimal("10000")
            assert tx_call.kwargs["equity_before"] == Decimal("2500")
            assert tx_call.kwargs["equity_after"] == Decimal("10000")
            assert tx_call.kwargs["metadata"]["positions_closed"] == 3

    def test_enriched_bankruptcy_event_recorded(
        self, paper_protector, mock_database, positions
    ):
        """Bankruptcy event should include position-level detail."""
        session = mock_database.session.return_value.__enter__.return_value

        pos_repo = MagicMock()
        pos_repo.get_all_active_positions.return_value = positions

        account_repo = MagicMock()
        db_account = MagicMock()
        db_account.cash = Decimal("500")
        account_repo.get.return_value = db_account

        tx_repo = MagicMock()

        query_mock = MagicMock()
        query_mock.filter.return_value = MagicMock()
        session.query.return_value = query_mock

        with patch(
            "polytrader.risk.polymarket.max_drawdown_protector.PositionRepository",
            return_value=pos_repo,
        ), patch(
            "polytrader.risk.polymarket.max_drawdown_protector.AccountRepository",
            return_value=account_repo,
        ), patch(
            "polytrader.risk.polymarket.max_drawdown_protector.AccountTransactionRepository",
            return_value=tx_repo,
        ), patch.object(
            paper_protector, "_record_bankruptcy_event"
        ) as mock_record, patch.object(
            paper_protector, "_set_emergency_halt"
        ):
            paper_protector._close_all_positions_paper(
                peak_equity=Decimal("10000"),
                equity_at_breach=Decimal("2500"),
                drawdown_pct=0.75,
            )

            mock_record.assert_called_once()
            call_kwargs = mock_record.call_args.kwargs
            assert call_kwargs["auto_reset"] is True
            assert call_kwargs["reset_capital"] == Decimal("10000")
            assert call_kwargs["positions_total"] == 3
            assert call_kwargs["positions_closed"] == 3
            assert call_kwargs["positions_failed"] == 0

            # Verify position detail
            detail = call_kwargs["position_detail"]
            assert len(detail) == 3
            assert detail[0]["market_id"] == "market_001"
            assert detail[0]["strategy_id"] == "momentum"
            assert detail[1]["market_id"] == "market_002"
            assert detail[1]["strategy_id"] == "spread_capture"

    def test_drawdown_state_reset_after_bankruptcy(
        self, paper_protector, mock_database, positions
    ):
        """Drawdown protection state should be reset after bankruptcy."""
        session = mock_database.session.return_value.__enter__.return_value

        pos_repo = MagicMock()
        pos_repo.get_all_active_positions.return_value = positions

        account_repo = MagicMock()
        db_account = MagicMock()
        db_account.cash = Decimal("500")
        account_repo.get.return_value = db_account

        tx_repo = MagicMock()

        query_mock = MagicMock()
        query_mock.filter.return_value = MagicMock()
        session.query.return_value = query_mock

        with patch(
            "polytrader.risk.polymarket.max_drawdown_protector.PositionRepository",
            return_value=pos_repo,
        ), patch(
            "polytrader.risk.polymarket.max_drawdown_protector.AccountRepository",
            return_value=account_repo,
        ), patch(
            "polytrader.risk.polymarket.max_drawdown_protector.AccountTransactionRepository",
            return_value=tx_repo,
        ), patch.object(
            paper_protector, "_record_bankruptcy_event"
        ), patch.object(
            paper_protector, "_set_emergency_halt"
        ) as mock_halt:
            paper_protector._close_all_positions_paper(
                peak_equity=Decimal("10000"),
                equity_at_breach=Decimal("2500"),
                drawdown_pct=0.75,
            )

            # Verify _positions_closed flag is reset
            assert paper_protector._positions_closed is False

            # Verify emergency halt cleared
            mock_halt.assert_called_with(
                False,
                reason="Paper trading auto-reset after bankruptcy",
            )

    def test_no_positions_exits_early(
        self, paper_protector, mock_database
    ):
        """No positions should exit early without resetting account."""
        session = mock_database.session.return_value.__enter__.return_value

        pos_repo = MagicMock()
        pos_repo.get_all_active_positions.return_value = []

        with patch(
            "polytrader.risk.polymarket.max_drawdown_protector.PositionRepository",
            return_value=pos_repo,
        ), patch(
            "polytrader.risk.polymarket.max_drawdown_protector.AccountRepository",
        ) as MockAccountRepo, patch.object(
            paper_protector, "_record_bankruptcy_event"
        ) as mock_record:
            paper_protector._close_all_positions_paper(
                peak_equity=Decimal("10000"),
                equity_at_breach=Decimal("7000"),
                drawdown_pct=0.30,
            )

            # Account should NOT be reset when there are no positions
            MockAccountRepo.return_value.reset.assert_not_called()
            mock_record.assert_not_called()

    def test_failure_sets_emergency_halt(
        self, paper_protector, mock_database
    ):
        """If paper reset fails, emergency halt should be set."""
        session = mock_database.session.return_value.__enter__.return_value

        pos_repo = MagicMock()
        pos_repo.get_all_active_positions.side_effect = RuntimeError("DB connection lost")

        with patch(
            "polytrader.risk.polymarket.max_drawdown_protector.PositionRepository",
            return_value=pos_repo,
        ), patch.object(
            paper_protector, "_set_emergency_halt"
        ) as mock_halt:
            with pytest.raises(Exception):
                paper_protector._close_all_positions_paper(
                    peak_equity=Decimal("10000"),
                    equity_at_breach=Decimal("2500"),
                    drawdown_pct=0.75,
                )

            mock_halt.assert_called_once()
            assert mock_halt.call_args.args[0] is True  # active=True


# ============================================================================
# TEST FULL FLOW: check_and_protect → reset → trading resumes
# ============================================================================


class TestFullBankruptcyResetFlow:
    """Test the complete flow from drawdown breach to trading resumption."""

    def test_check_and_protect_triggers_paper_reset(
        self, paper_protector, mock_account_service, drawdown_protection, mock_database, positions
    ):
        """check_and_protect() with breach should trigger paper reset and allow trading after."""
        # 1. Establish peak equity at $10k
        drawdown_protection.update_equity(Decimal("10000"))

        # 2. Drop equity to trigger breach (75% drawdown)
        account = MagicMock(spec=Account)
        account.equity = Decimal("2500")
        mock_account_service.get_account.return_value = account

        # Mock the paper reset to succeed
        with patch.object(
            paper_protector, "_close_all_positions_paper"
        ) as mock_paper_reset:
            state = paper_protector.check_and_protect()

            # Should have triggered the paper fast path
            mock_paper_reset.assert_called_once()
            call_kwargs = mock_paper_reset.call_args.kwargs
            assert call_kwargs["peak_equity"] == Decimal("10000")
            assert call_kwargs["equity_at_breach"] == Decimal("2500")

    def test_position_pnl_calculation_correct(
        self, paper_protector, mock_database
    ):
        """PnL should be (current_price - entry_price) * quantity for each position."""
        session = mock_database.session.return_value.__enter__.return_value

        # Position with known PnL:
        # entry=0.60, current=0.30, qty=100 → pnl = (0.30-0.60)*100 = -30.0
        pos = _make_position(
            pos_id=1,
            market_id="m1",
            outcome_id="o1",
            quantity=Decimal("100"),
            entry_price=Decimal("0.60"),
            current_price=Decimal("0.30"),
        )

        pos_repo = MagicMock()
        pos_repo.get_all_active_positions.return_value = [pos]

        account_repo = MagicMock()
        db_account = MagicMock()
        db_account.cash = Decimal("500")
        account_repo.get.return_value = db_account

        tx_repo = MagicMock()

        query_mock = MagicMock()
        query_mock.filter.return_value = MagicMock()
        session.query.return_value = query_mock

        with patch(
            "polytrader.risk.polymarket.max_drawdown_protector.PositionRepository",
            return_value=pos_repo,
        ), patch(
            "polytrader.risk.polymarket.max_drawdown_protector.AccountRepository",
            return_value=account_repo,
        ), patch(
            "polytrader.risk.polymarket.max_drawdown_protector.AccountTransactionRepository",
            return_value=tx_repo,
        ), patch.object(
            paper_protector, "_record_bankruptcy_event"
        ) as mock_record, patch.object(
            paper_protector, "_set_emergency_halt"
        ):
            paper_protector._close_all_positions_paper(
                peak_equity=Decimal("10000"),
                equity_at_breach=Decimal("2500"),
                drawdown_pct=0.75,
            )

            detail = mock_record.call_args.kwargs["position_detail"]
            assert len(detail) == 1
            # PnL = (0.30 - 0.60) * 100 = -30.0000
            assert detail[0]["realized_pnl"] == str(Decimal("-30.0000"))


# ============================================================================
# TEST SELF-HEALING BANKRUPTCY FLAG
# ============================================================================


class TestSelfHealingBankruptcyFlag:
    """Test PaperExecutionService auto-clears bankruptcy after reset."""

    def test_bankruptcy_flag_clears_when_equity_restored(self):
        """After account reset, bankruptcy flag should auto-clear on next order."""
        from polytrader.execution.polymarket.paper_execution import PaperExecutionService
        from polytrader.core.types import OrderSide, OrderType, OrderStatus

        mock_db = MagicMock()
        session_mock = MagicMock()
        mock_db.session.return_value.__enter__.return_value = session_mock
        mock_db.session.return_value.__exit__.return_value = None

        with patch(
            "polytrader.execution.polymarket.paper_execution.AccountService"
        ) as MockAS:
            mock_as = MockAS.return_value
            # After reset, equity is back to $10k
            mock_as.calculate_equity.return_value = Decimal("10000")
            mock_as.get_account.return_value = MagicMock(cash=Decimal("10000"))

            service = PaperExecutionService(database=mock_db)

            # Simulate bankruptcy state
            service._bankruptcy_triggered = True
            service._initial_capital = Decimal("10000")

            # Now submit an order — should auto-clear bankruptcy
            order = MagicMock()
            order.id = "test-order-1"
            order.side = OrderSide.BUY
            order.quantity = Decimal("10")
            order.order_type = OrderType.MARKET
            order.price = Decimal("0.50")
            order.outcome_id = "outcome_1"
            order.metadata = {}
            order.status = OrderStatus.PENDING

            market = MagicMock()
            market.id = "market_1"

            # The order should NOT be rejected after reset
            assert service._bankruptcy_triggered is True
            # Trigger the self-healing check by calling execute_order
            # We just need to verify that _bankruptcy_triggered gets cleared
            # Mock the rest of the execution to avoid needing full setup
            with patch.object(service, "simulator") as mock_sim:
                mock_sim.fee_rate = Decimal("0.025")
                # The execution will proceed past bankruptcy check
                # and may fail later — that's OK, we just need to verify
                # the flag was cleared
                try:
                    service.execute_order(order, market)
                except Exception:
                    pass  # We expect errors from incomplete mocking

            # The key assertion: bankruptcy flag should be cleared
            assert service._bankruptcy_triggered is False

    def test_bankruptcy_flag_stays_when_still_bankrupt(self):
        """If equity is still below threshold, flag should NOT clear."""
        from polytrader.execution.polymarket.paper_execution import PaperExecutionService
        from polytrader.core.types import OrderSide, OrderType, OrderStatus

        mock_db = MagicMock()
        session_mock = MagicMock()
        mock_db.session.return_value.__enter__.return_value = session_mock
        mock_db.session.return_value.__exit__.return_value = None

        with patch(
            "polytrader.execution.polymarket.paper_execution.AccountService"
        ) as MockAS:
            mock_as = MockAS.return_value
            # Still bankrupt — equity below threshold
            mock_as.calculate_equity.return_value = Decimal("500")

            service = PaperExecutionService(database=mock_db)
            service._bankruptcy_triggered = True
            service._initial_capital = Decimal("10000")

            order = MagicMock()
            order.id = "test-order-2"
            order.side = OrderSide.BUY
            order.quantity = Decimal("10")
            order.order_type = OrderType.MARKET
            order.status = OrderStatus.PENDING
            order.metadata = {}

            market = MagicMock()
            market.id = "market_1"

            result = service.execute_order(order, market)

            # Should still be bankrupt
            assert service._bankruptcy_triggered is True
            assert result.status == OrderStatus.REJECTED


# ============================================================================
# TEST _record_bankruptcy_event WITH ENRICHED DATA
# ============================================================================


class TestEnrichedBankruptcyEvent:
    """Test that _record_bankruptcy_event stores enriched data correctly."""

    def test_enriched_event_includes_position_detail(
        self, paper_protector, mock_database
    ):
        """Event stored in system_state should include position detail."""
        session = mock_database.session.return_value.__enter__.return_value
        system_state_repo = MagicMock()
        system_state_repo.get.return_value = None  # No existing events

        stored_value = {}

        def capture_set(**kwargs):
            stored_value.update(kwargs)

        system_state_repo.set.side_effect = capture_set

        with patch(
            "polytrader.risk.polymarket.max_drawdown_protector.SystemStateRepository",
            return_value=system_state_repo,
        ):
            paper_protector._record_bankruptcy_event(
                peak_equity=Decimal("10000"),
                equity_at_breach=Decimal("2500"),
                drawdown_pct=0.75,
                positions_total=3,
                positions_closed=3,
                positions_failed=0,
                auto_reset=True,
                reset_capital=Decimal("10000"),
                position_detail=[
                    {
                        "market_id": "m1",
                        "strategy_id": "momentum",
                        "quantity": "100",
                        "entry_price": "0.60",
                        "close_price": "0.30",
                        "realized_pnl": "-30.0000",
                    }
                ],
            )

            # Parse the stored JSON
            events = json.loads(stored_value["value"])
            assert len(events) == 1

            event = events[0]
            assert event["auto_reset"] is True
            assert event["reset_capital"] == "10000"
            assert event["paper_trading"] is True
            assert event["positions_total"] == 3
            assert event["positions_closed"] == 3
            assert event["positions_failed"] == 0
            assert len(event["position_detail"]) == 1
            assert event["position_detail"][0]["market_id"] == "m1"
            assert event["position_detail"][0]["realized_pnl"] == "-30.0000"

    def test_backwards_compatible_event_without_detail(
        self, paper_protector, mock_database
    ):
        """Events without position detail should still work (live trading path)."""
        session = mock_database.session.return_value.__enter__.return_value
        system_state_repo = MagicMock()
        system_state_repo.get.return_value = None

        stored_value = {}

        def capture_set(**kwargs):
            stored_value.update(kwargs)

        system_state_repo.set.side_effect = capture_set

        with patch(
            "polytrader.risk.polymarket.max_drawdown_protector.SystemStateRepository",
            return_value=system_state_repo,
        ):
            paper_protector._record_bankruptcy_event(
                peak_equity=Decimal("10000"),
                equity_at_breach=Decimal("7000"),
                drawdown_pct=0.30,
                positions_total=2,
                positions_closed=2,
                positions_failed=0,
            )

            events = json.loads(stored_value["value"])
            assert len(events) == 1

            event = events[0]
            # Should NOT have auto_reset or position_detail
            assert "auto_reset" not in event
            assert "position_detail" not in event
            assert "reset_capital" not in event
            # But should have standard fields
            assert event["positions_total"] == 2
            assert event["drawdown_pct"] == 0.3
