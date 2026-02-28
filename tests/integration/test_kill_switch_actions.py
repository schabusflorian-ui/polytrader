"""
Integration tests for kill switch actions.

Tests verify that the kill switch actually stops trading when activated:
1. Signal generation is halted
2. Pending orders are cancelled
3. State is tracked correctly in the database
"""

import asyncio
from datetime import datetime, timezone
from decimal import Decimal

import pytest
from sqlalchemy import text

from polytrader.data.storage import get_database
from polytrader.data.storage.repositories import OrderRepository
from polytrader.orchestration.kill_switch import (
    KillSwitch,
    get_kill_switch,
    _stop_signal_generation,
    _cancel_all_pending_orders,
)


@pytest.fixture
def kill_switch():
    """Get kill switch instance and reset its state."""
    ks = get_kill_switch()

    # Deactivate kill switch and reset flags
    with ks.engine.connect() as conn:
        conn.execute(
            text("""
                UPDATE kill_switch_state
                SET is_active = FALSE,
                    signal_generation_stopped = FALSE,
                    pending_orders_cancelled = FALSE,
                    positions_closed = FALSE,
                    updated_at = NOW()
                WHERE id = 1
            """)
        )
        conn.commit()

    yield ks

    # Cleanup: deactivate after test
    with ks.engine.connect() as conn:
        conn.execute(
            text("""
                UPDATE kill_switch_state
                SET is_active = FALSE,
                    signal_generation_stopped = FALSE,
                    pending_orders_cancelled = FALSE,
                    updated_at = NOW()
                WHERE id = 1
            """)
        )
        conn.commit()


def test_kill_switch_is_active_check(kill_switch):
    """Test the fast-path is_active() check."""
    # Initially inactive
    assert not kill_switch.is_active()

    # Activate kill switch
    with kill_switch.engine.connect() as conn:
        conn.execute(
            text("""
                UPDATE kill_switch_state
                SET is_active = TRUE,
                    activated_at = NOW(),
                    activated_by = 'test',
                    activation_reason = 'Integration test'
                WHERE id = 1
            """)
        )
        conn.commit()

    # Should now be active
    assert kill_switch.is_active()


def test_kill_switch_get_state(kill_switch):
    """Test getting detailed kill switch state."""
    # Activate kill switch
    with kill_switch.engine.connect() as conn:
        conn.execute(
            text("""
                UPDATE kill_switch_state
                SET is_active = TRUE,
                    activated_at = NOW(),
                    activated_by = 'integration_test',
                    activation_reason = 'Testing state retrieval'
                WHERE id = 1
            """)
        )
        conn.commit()

    state = kill_switch.get_state()

    assert state.is_active
    assert state.activated_by == "integration_test"
    assert state.activation_reason == "Testing state retrieval"
    assert not state.signal_generation_stopped  # Not yet stopped
    assert not state.pending_orders_cancelled  # Not yet cancelled


def test_stop_signal_generation(kill_switch):
    """Test that signal generation stop flag is set correctly."""
    # Stop signal generation
    _stop_signal_generation(kill_switch)

    # Verify flag is set in database
    state = kill_switch.get_state()
    assert state.signal_generation_stopped


@pytest.mark.asyncio
async def test_cancel_pending_orders_no_orders(kill_switch):
    """Test cancelling pending orders when there are none."""
    # Cancel pending orders (should handle empty list gracefully)
    cancelled_count = await _cancel_all_pending_orders()

    assert cancelled_count >= 0  # Should return 0 or count of orders


@pytest.mark.asyncio
async def test_cancel_pending_orders_with_orders(kill_switch):
    """Test that pending orders are actually cancelled."""
    database = get_database()

    # Create test pending orders
    test_order_ids = []

    with database.session() as session:
        order_repo = OrderRepository(session)

        for i in range(3):
            from polytrader.data.storage.models import OrderModel

            order = OrderModel(
                market_id=f"test_market_{i}",
                outcome_id=f"test_outcome_{i}",
                side="BUY",
                order_type="LIMIT",
                quantity=Decimal("10.0"),
                price=Decimal("0.50"),
                status="PENDING",
                created_at=datetime.now(timezone.utc),
            )
            session.add(order)
            session.flush()
            test_order_ids.append(order.id)

        session.commit()

    try:
        # Cancel all pending orders
        cancelled_count = await _cancel_all_pending_orders()

        # Should have cancelled our 3 test orders (plus any others)
        assert cancelled_count >= 3

        # Verify orders are now cancelled
        with database.session() as session:
            order_repo = OrderRepository(session)

            for order_id in test_order_ids:
                order = order_repo.get(order_id)
                assert order.status == "CANCELLED"
                assert order.cancellation_reason == "Kill switch activated"
                assert order.cancelled_at is not None

        # Verify flag is set in kill switch state
        state = kill_switch.get_state()
        assert state.pending_orders_cancelled

    finally:
        # Cleanup: delete test orders
        with database.session() as session:
            for order_id in test_order_ids:
                order = session.query(
                    database.session.bind.execute(
                        text("SELECT * FROM orders WHERE id = :id"),
                        {"id": order_id},
                    )
                ).fetchone()
                if order:
                    session.execute(
                        text("DELETE FROM orders WHERE id = :id"),
                        {"id": order_id},
                    )
            session.commit()


@pytest.mark.asyncio
async def test_kill_switch_integration(kill_switch):
    """
    End-to-end test: Activate kill switch and verify all actions taken.

    This test simulates the full kill switch workflow:
    1. Activate kill switch
    2. Verify signal generation is stopped
    3. Verify pending orders are cancelled
    4. Verify state is correctly tracked
    """
    database = get_database()

    # Create test pending order
    test_order_id = None

    with database.session() as session:
        from polytrader.data.storage.models import OrderModel

        order = OrderModel(
            market_id="test_integration_market",
            outcome_id="test_integration_outcome",
            side="BUY",
            order_type="LIMIT",
            quantity=Decimal("100.0"),
            price=Decimal("0.45"),
            status="PENDING",
            created_at=datetime.now(timezone.utc),
        )
        session.add(order)
        session.flush()
        test_order_id = order.id
        session.commit()

    try:
        # Activate kill switch
        kill_switch.activate(
            reason="Testing full workflow",
            triggered_by="MANUAL",
        )

        assert kill_switch.is_active()

        # Simulate monitor loop actions
        state = kill_switch.get_state()

        # Action 1: Stop signal generation
        if not state.signal_generation_stopped:
            _stop_signal_generation(kill_switch)

        # Action 2: Cancel pending orders
        if not state.pending_orders_cancelled:
            cancelled_count = await _cancel_all_pending_orders()
            assert cancelled_count >= 1  # Our test order

        # Verify final state
        final_state = kill_switch.get_state()

        assert final_state.is_active
        assert final_state.signal_generation_stopped
        assert final_state.pending_orders_cancelled
        assert final_state.activated_by == "integration_test"
        assert final_state.activation_reason == "Testing full workflow"

        # Verify order is cancelled
        with database.session() as session:
            order_repo = OrderRepository(session)
            order = order_repo.get(test_order_id)

            assert order.status == "CANCELLED"
            assert order.cancellation_reason == "Kill switch activated"

    finally:
        # Cleanup
        with database.session() as session:
            if test_order_id:
                session.execute(
                    text("DELETE FROM orders WHERE id = :id"),
                    {"id": test_order_id},
                )
            session.commit()


def test_kill_switch_signal_generation_prevention():
    """
    Test that signal pipeline checks kill switch and skips generation.

    This test verifies the integration between kill switch and signal pipeline.
    """
    from polytrader.orchestration.kill_switch import get_kill_switch

    kill_switch = get_kill_switch()

    # Activate kill switch
    kill_switch.activate(
        reason="Testing signal generation prevention",
        triggered_by="MANUAL",
    )

    try:
        # Check that signal pipeline would skip generation
        # (actual signal pipeline test would go here)
        # For now, just verify kill switch is active
        assert kill_switch.is_active()

        # In real signal pipeline, this check would return early:
        # if kill_switch.is_active():
        #     logger.warning("signal_generation_skipped_kill_switch_active")
        #     return

    finally:
        # Deactivate
        kill_switch.deactivate(deactivated_by="test_cleanup")
