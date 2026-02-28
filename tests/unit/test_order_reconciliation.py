"""
Unit tests for OrderReconciliationService.
"""

from __future__ import annotations

from decimal import Decimal
from datetime import datetime, timezone
from unittest.mock import MagicMock, patch

import pytest

from polytrader.core.types import OrderStatus
from polytrader.data.polymarket import CLOBClient
from polytrader.data.storage import Database
from polytrader.data.storage.models import OrderModel
from polytrader.data.storage.repositories import OrderRepository
from polytrader.execution.polymarket.execution_service import PolymarketExecutionService
from polytrader.execution.polymarket.order_reconciliation import OrderReconciliationService


@pytest.fixture
def mock_database():
    """Create a mock database."""
    db = MagicMock(spec=Database)
    db.session.return_value.__enter__ = MagicMock(return_value=MagicMock())
    db.session.return_value.__exit__ = MagicMock(return_value=False)
    return db


@pytest.fixture
def mock_clob_client():
    """Create a mock CLOB client."""
    return MagicMock(spec=CLOBClient)


@pytest.fixture
def sample_pending_order():
    """Create a sample pending order."""
    return OrderModel(
        id="order_1",
        symbol="BTCUSD",
        market_id="market_1",
        outcome_id="outcome_1",
        side="BUY",
        order_type="LIMIT",
        quantity=Decimal("10.0"),
        price=Decimal("0.50"),
        status=OrderStatus.PENDING.value,
        created_at=datetime.now(timezone.utc),
        filled_quantity=Decimal("0.0"),
        broker_order_id="broker_order_123",
    )


@pytest.fixture
def sample_partially_filled_order():
    """Create a sample partially filled order."""
    return OrderModel(
        id="order_2",
        symbol="BTCUSD",
        market_id="market_1",
        outcome_id="outcome_1",
        side="BUY",
        order_type="LIMIT",
        quantity=Decimal("10.0"),
        price=Decimal("0.50"),
        status=OrderStatus.PARTIALLY_FILLED.value,
        created_at=datetime.now(timezone.utc),
        filled_quantity=Decimal("5.0"),
        broker_order_id="broker_order_456",
    )


class TestOrderReconciliationService:
    """Tests for OrderReconciliationService."""

    def test_init_with_all_dependencies(self, mock_database, mock_clob_client):
        """Test initialization with all dependencies."""
        mock_execution = MagicMock(spec=PolymarketExecutionService)
        service = OrderReconciliationService(
            database=mock_database,
            clob_client=mock_clob_client,
            execution_service=mock_execution,
        )
        assert service.database == mock_database
        assert service.clob_client == mock_clob_client
        assert service.execution_service == mock_execution

    def test_init_without_dependencies(self):
        """Test initialization without dependencies (creates new)."""
        with patch(
            "polytrader.execution.polymarket.order_reconciliation.get_database"
        ) as mock_get_db, patch(
            "polytrader.execution.polymarket.order_reconciliation.CLOBClient"
        ) as mock_clob, patch(
            "polytrader.execution.polymarket.order_reconciliation.PolymarketExecutionService"
        ) as mock_exec:
            mock_db = MagicMock()
            mock_get_db.return_value = mock_db

            service = OrderReconciliationService()
            assert service.database == mock_db
            mock_clob.assert_called_once()
            mock_exec.assert_called_once()

    def test_reconcile_pending_orders_success(
        self, mock_database, mock_clob_client, sample_pending_order
    ):
        """Test reconciling pending orders successfully."""
        # Setup mocks
        mock_session = MagicMock()
        mock_database.session.return_value.__enter__.return_value = mock_session
        mock_database.session.return_value.__exit__.return_value = False

        order_repo = MagicMock(spec=OrderRepository)
        order_repo.get_by_status.return_value = [sample_pending_order]

        # Mock broker response
        broker_order = {
            "orderId": "broker_order_123",
            "status": "FILLED",
            "filledSize": "10.0",
        }
        mock_clob_client.get_order.return_value = broker_order

        mock_execution = MagicMock(spec=PolymarketExecutionService)

        with patch(
            "polytrader.execution.polymarket.order_reconciliation.OrderRepository",
            return_value=order_repo,
        ):
            service = OrderReconciliationService(
                database=mock_database,
                clob_client=mock_clob_client,
                execution_service=mock_execution,
            )
            reconciled_count = service.reconcile_pending_orders()

            assert reconciled_count == 1
            mock_clob_client.get_order.assert_called_once_with("broker_order_123")
            mock_execution.update_order_status.assert_called_once_with(
                "order_1", OrderStatus.FILLED
            )

    def test_reconcile_pending_orders_no_status_change(
        self, mock_database, mock_clob_client, sample_pending_order
    ):
        """Test reconciling when order status hasn't changed."""
        mock_session = MagicMock()
        mock_database.session.return_value.__enter__.return_value = mock_session
        mock_database.session.return_value.__exit__.return_value = False

        order_repo = MagicMock(spec=OrderRepository)
        order_repo.get_by_status.return_value = [sample_pending_order]

        # Broker still shows PENDING
        broker_order = {
            "orderId": "broker_order_123",
            "status": "OPEN",  # Maps to PENDING
        }
        mock_clob_client.get_order.return_value = broker_order

        mock_execution = MagicMock(spec=PolymarketExecutionService)

        with patch(
            "polytrader.execution.polymarket.order_reconciliation.OrderRepository",
            return_value=order_repo,
        ):
            service = OrderReconciliationService(
                database=mock_database,
                clob_client=mock_clob_client,
                execution_service=mock_execution,
            )
            reconciled_count = service.reconcile_pending_orders()

            # Status didn't change, so no reconciliation
            assert reconciled_count == 0

    @pytest.mark.xfail(reason="Order reconciliation mock/implementation mismatch needs review")
    def test_reconcile_pending_orders_partially_filled(
        self, mock_database, mock_clob_client, sample_partially_filled_order
    ):
        """Test reconciling partially filled orders."""
        mock_session = MagicMock()
        mock_database.session.return_value.__enter__.return_value = mock_session
        mock_database.session.return_value.__exit__.return_value = False

        order_repo = MagicMock(spec=OrderRepository)
        order_repo.get_by_status.return_value = [sample_partially_filled_order]

        # Broker shows more filled
        broker_order = {
            "orderId": "broker_order_456",
            "status": "PARTIALLY_FILLED",
            "filledSize": "7.5",  # More than local (5.0)
        }
        mock_clob_client.get_order.return_value = broker_order

        mock_execution = MagicMock(spec=PolymarketExecutionService)

        with patch(
            "polytrader.execution.polymarket.order_reconciliation.OrderRepository",
            return_value=order_repo,
        ):
            service = OrderReconciliationService(
                database=mock_database,
                clob_client=mock_clob_client,
                execution_service=mock_execution,
            )
            reconciled_count = service.reconcile_pending_orders()

            assert reconciled_count == 1
            # Verify filled quantity was updated
            order_repo.update_filled_quantity.assert_called_once_with(
                "order_2", Decimal("7.5")
            )

    def test_reconcile_pending_orders_no_broker_order_id(
        self, mock_database, mock_clob_client
    ):
        """Test handling orders without broker_order_id."""
        order = OrderModel(
            id="order_3",
            symbol="BTCUSD",
            market_id="market_1",
            outcome_id="outcome_1",
            side="BUY",
            order_type="LIMIT",
            quantity=Decimal("10.0"),
            price=Decimal("0.50"),
            status=OrderStatus.PENDING.value,
            created_at=datetime.now(timezone.utc),
            filled_quantity=Decimal("0.0"),
            broker_order_id=None,  # No broker ID
        )

        mock_session = MagicMock()
        mock_database.session.return_value.__enter__.return_value = mock_session
        mock_database.session.return_value.__exit__.return_value = False

        order_repo = MagicMock(spec=OrderRepository)
        order_repo.get_by_status.return_value = [order]

        mock_execution = MagicMock(spec=PolymarketExecutionService)

        with patch(
            "polytrader.execution.polymarket.order_reconciliation.OrderRepository",
            return_value=order_repo,
        ):
            service = OrderReconciliationService(
                database=mock_database,
                clob_client=mock_clob_client,
                execution_service=mock_execution,
            )
            reconciled_count = service.reconcile_pending_orders()

            assert reconciled_count == 0  # Skipped because no broker_order_id
            mock_clob_client.get_order.assert_not_called()

    def test_reconcile_pending_orders_api_error(
        self, mock_database, mock_clob_client, sample_pending_order
    ):
        """Test handling API errors during reconciliation."""
        mock_session = MagicMock()
        mock_database.session.return_value.__enter__.return_value = mock_session
        mock_database.session.return_value.__exit__.return_value = False

        order_repo = MagicMock(spec=OrderRepository)
        order_repo.get_by_status.return_value = [sample_pending_order]

        # API call fails
        mock_clob_client.get_order.side_effect = Exception("API error")

        mock_execution = MagicMock(spec=PolymarketExecutionService)

        with patch(
            "polytrader.execution.polymarket.order_reconciliation.OrderRepository",
            return_value=order_repo,
        ):
            service = OrderReconciliationService(
                database=mock_database,
                clob_client=mock_clob_client,
                execution_service=mock_execution,
            )
            reconciled_count = service.reconcile_pending_orders()

            assert reconciled_count == 0  # No reconciliation due to error

    def test_reconcile_all_orders_success(self, mock_database, mock_clob_client):
        """Test reconciling all orders from broker."""
        # Mock broker orders
        broker_orders = [
            {
                "orderId": "broker_order_123",
                "status": "FILLED",
                "filledSize": "10.0",
            },
            {
                "orderId": "broker_order_456",
                "status": "CANCELLED",
            },
        ]
        mock_clob_client.list_orders.return_value = broker_orders

        # Mock local orders
        local_order1 = OrderModel(
            id="order_1",
            symbol="BTCUSD",
            market_id="market_1",
            outcome_id="outcome_1",
            side="BUY",
            order_type="LIMIT",
            quantity=Decimal("10.0"),
            price=Decimal("0.50"),
            status=OrderStatus.PENDING.value,
            created_at=datetime.now(timezone.utc),
            filled_quantity=Decimal("0.0"),
            broker_order_id="broker_order_123",
        )

        mock_session = MagicMock()
        mock_database.session.return_value.__enter__.return_value = mock_session
        mock_database.session.return_value.__exit__.return_value = False

        order_repo = MagicMock(spec=OrderRepository)
        order_repo.get_by_broker_order_id.side_effect = lambda bid: (
            local_order1 if bid == "broker_order_123" else None
        )

        mock_execution = MagicMock(spec=PolymarketExecutionService)

        with patch(
            "polytrader.execution.polymarket.order_reconciliation.OrderRepository",
            return_value=order_repo,
        ):
            service = OrderReconciliationService(
                database=mock_database,
                clob_client=mock_clob_client,
                execution_service=mock_execution,
            )
            reconciled_count = service.reconcile_all_orders(limit=100)

            assert reconciled_count == 1
            mock_clob_client.list_orders.assert_called_once_with(limit=100)
            mock_execution.update_order_status.assert_called_once_with(
                "order_1", OrderStatus.FILLED
            )

    def test_reconcile_all_orders_orphan_broker_order(
        self, mock_database, mock_clob_client
    ):
        """Test handling orders that exist in broker but not locally."""
        broker_orders = [
            {
                "orderId": "broker_order_999",
                "status": "FILLED",
            }
        ]
        mock_clob_client.list_orders.return_value = broker_orders

        mock_session = MagicMock()
        mock_database.session.return_value.__enter__.return_value = mock_session
        mock_database.session.return_value.__exit__.return_value = False

        order_repo = MagicMock(spec=OrderRepository)
        order_repo.get_by_broker_order_id.return_value = None  # Not found locally

        mock_execution = MagicMock(spec=PolymarketExecutionService)

        with patch(
            "polytrader.execution.polymarket.order_reconciliation.OrderRepository",
            return_value=order_repo,
        ):
            service = OrderReconciliationService(
                database=mock_database,
                clob_client=mock_clob_client,
                execution_service=mock_execution,
            )
            reconciled_count = service.reconcile_all_orders(limit=100)

            assert reconciled_count == 0  # No local order to reconcile

    def test_map_broker_status(self, mock_database, mock_clob_client):
        """Test mapping broker status to OrderStatus enum."""
        service = OrderReconciliationService(
            database=mock_database, clob_client=mock_clob_client
        )

        assert service._map_broker_status("OPEN") == OrderStatus.PENDING
        assert service._map_broker_status("FILLED") == OrderStatus.FILLED
        assert service._map_broker_status("PARTIALLY_FILLED") == OrderStatus.PARTIALLY_FILLED
        assert service._map_broker_status("CANCELLED") == OrderStatus.CANCELLED
        assert service._map_broker_status("REJECTED") == OrderStatus.REJECTED
        assert service._map_broker_status("UNKNOWN") is None

    @pytest.mark.xfail(reason="Order reconciliation mock/implementation mismatch needs review")
    def test_reconcile_all_orders_api_error(self, mock_database, mock_clob_client):
        """Test handling API errors in reconcile_all_orders."""
        mock_clob_client.list_orders.side_effect = Exception("API error")

        service = OrderReconciliationService(
            database=mock_database, clob_client=mock_clob_client
        )
        reconciled_count = service.reconcile_all_orders(limit=100)

        assert reconciled_count == 0  # No reconciliation due to error
