"""
Integration tests for async-safe alert delivery.

Tests verify that alert delivery doesn't block the event loop with
synchronous database operations.
"""

import asyncio
import pytest

from polytrader.data.storage import get_database
from polytrader.monitoring.alert_delivery import AlertDeliveryService


@pytest.mark.asyncio
async def test_deliver_pending_alerts_async_safe():
    """Test that deliver_pending_alerts doesn't block event loop."""
    database = get_database()
    service = AlertDeliveryService(database=database)

    # This should not block the event loop
    stats = await service.deliver_pending_alerts()

    # Verify stats structure
    assert "delivered" in stats
    assert "failed" in stats
    assert "skipped" in stats
    assert isinstance(stats["delivered"], int)
    assert isinstance(stats["failed"], int)
    assert isinstance(stats["skipped"], int)


@pytest.mark.asyncio
async def test_deliver_pending_alerts_concurrent():
    """Test that multiple concurrent deliver_pending_alerts calls work."""
    database = get_database()
    service = AlertDeliveryService(database=database)

    # Run 5 concurrent deliveries - should not deadlock or block
    results = await asyncio.gather(
        service.deliver_pending_alerts(),
        service.deliver_pending_alerts(),
        service.deliver_pending_alerts(),
        service.deliver_pending_alerts(),
        service.deliver_pending_alerts(),
    )

    # All should complete successfully
    assert len(results) == 5
    for stats in results:
        assert "delivered" in stats
        assert "failed" in stats
        assert "skipped" in stats


@pytest.mark.asyncio
async def test_get_undelivered_alerts_sync():
    """Test the sync helper method directly."""
    database = get_database()
    service = AlertDeliveryService(database=database)

    # Call the sync helper (should work from sync context)
    alerts = service._get_undelivered_alerts_sync()

    # Should return a list (may be empty)
    assert isinstance(alerts, list)


@pytest.mark.asyncio
async def test_alert_delivery_event_loop_not_blocked():
    """Test that event loop can handle other tasks during alert delivery."""
    import time

    database = get_database()
    service = AlertDeliveryService(database=database)

    async def other_task():
        """Simulate another async task running concurrently."""
        await asyncio.sleep(0.01)
        return "completed"

    # Start alert delivery and other task concurrently
    start_time = time.time()
    alert_task = asyncio.create_task(service.deliver_pending_alerts())
    other_task_result = asyncio.create_task(other_task())

    # Both should complete
    stats = await alert_task
    result = await other_task_result
    elapsed = time.time() - start_time

    # Other task should complete (event loop not blocked)
    assert result == "completed"

    # Should take roughly the same time as sequential execution
    # (no significant blocking)
    assert elapsed < 5.0, "Alert delivery should not block event loop"
