"""
Integration tests for AlertManager DTO pattern.

Tests verify that AlertManager returns DTOs instead of ORM instances,
preventing DetachedInstanceError when accessing alert attributes after
the database session closes.
"""

import pytest

from polytrader.data.storage import get_database
from polytrader.observability.alerts import AlertDTO, AlertManager


def test_alert_manager_returns_dtos():
    """Verify that AlertManager returns DTOs, not ORM objects."""
    database = get_database()
    manager = AlertManager(database)

    # Create alert
    alert = manager.create_alert(
        severity="warning",
        title="Test Alert",
        message="Test message for DTO verification",
        component="test_component",
    )

    # Verify it's a DTO, not an ORM instance
    assert isinstance(alert, AlertDTO), f"Expected AlertDTO, got {type(alert)}"
    assert not hasattr(alert, "_sa_instance_state"), "DTO should not have SQLAlchemy state"

    # Verify we can access all attributes after creation (no DetachedInstanceError)
    assert alert.id > 0
    assert alert.severity == "warning"
    assert alert.title == "Test Alert"
    assert alert.message == "Test message for DTO verification"
    assert alert.component == "test_component"
    assert alert.acknowledged is False
    assert alert.resolved is False


def test_get_active_alerts_returns_dto_list():
    """Verify that get_active_alerts returns list of DTOs."""
    database = get_database()
    manager = AlertManager(database)

    # Create a test alert
    manager.create_alert(
        severity="critical",
        title="Critical Test Alert",
        message="Test",
        component="test",
    )

    # Get active alerts
    active_alerts = manager.get_active_alerts(component="test")

    # Verify all are DTOs
    assert isinstance(active_alerts, list)
    for alert in active_alerts:
        assert isinstance(alert, AlertDTO)
        assert not hasattr(alert, "_sa_instance_state")

        # Verify we can access attributes without DetachedInstanceError
        _ = alert.id
        _ = alert.severity
        _ = alert.title
        _ = alert.message


def test_get_all_alerts_returns_dto_list():
    """Verify that get_all_alerts returns list of DTOs."""
    database = get_database()
    manager = AlertManager(database)

    # Get all alerts
    all_alerts = manager.get_all_alerts(limit=10)

    # Verify all are DTOs
    assert isinstance(all_alerts, list)
    for alert in all_alerts:
        assert isinstance(alert, AlertDTO)
        assert not hasattr(alert, "_sa_instance_state")


def test_acknowledge_alert_returns_dto():
    """Verify that acknowledge_alert returns a DTO."""
    database = get_database()
    manager = AlertManager(database)

    # Create and acknowledge alert
    created = manager.create_alert(
        severity="info",
        title="Test Acknowledge",
        message="Test",
    )

    acknowledged = manager.acknowledge_alert(created.id)

    # Verify it's a DTO
    assert acknowledged is not None
    assert isinstance(acknowledged, AlertDTO)
    assert acknowledged.acknowledged is True
    assert acknowledged.acknowledged_at is not None


def test_resolve_alert_returns_dto():
    """Verify that resolve_alert returns a DTO."""
    database = get_database()
    manager = AlertManager(database)

    # Create and resolve alert
    created = manager.create_alert(
        severity="info",
        title="Test Resolve",
        message="Test",
    )

    resolved = manager.resolve_alert(created.id)

    # Verify it's a DTO
    assert resolved is not None
    assert isinstance(resolved, AlertDTO)
    assert resolved.resolved is True
    assert resolved.resolved_at is not None


def test_dto_immutability():
    """Verify that DTOs are immutable (frozen dataclass)."""
    database = get_database()
    manager = AlertManager(database)

    alert = manager.create_alert(
        severity="info",
        title="Immutability Test",
        message="Test",
    )

    # Try to modify - should raise FrozenInstanceError
    with pytest.raises(AttributeError):
        alert.severity = "critical"


def test_alert_iteration_no_detached_error():
    """Verify that iterating over alerts doesn't cause DetachedInstanceError."""
    database = get_database()
    manager = AlertManager(database)

    # Create multiple alerts
    for i in range(3):
        manager.create_alert(
            severity="info",
            title=f"Test Alert {i}",
            message=f"Message {i}",
            component="iteration_test",
        )

    # Get alerts and iterate (this used to cause DetachedInstanceError)
    alerts = manager.get_active_alerts(component="iteration_test")

    # Iterate and access attributes - should not raise DetachedInstanceError
    for alert in alerts:
        alert_id = alert.id
        severity = alert.severity
        title = alert.title
        message = alert.message

        # Verify all accessed successfully
        assert alert_id > 0
        assert severity == "info"
        assert "Test Alert" in title
        assert "Message" in message


@pytest.mark.asyncio
async def test_alert_delivery_with_dtos():
    """Verify that async alert delivery works with DTOs (no DetachedInstanceError)."""
    from polytrader.monitoring.alert_delivery import AlertDeliveryService

    database = get_database()
    manager = AlertManager(database)
    service = AlertDeliveryService(database=database)

    # Create test alert
    manager.create_alert(
        severity="critical",
        title="Async Delivery Test",
        message="Test message",
        component="async_test",
    )

    # Deliver alerts - should not raise DetachedInstanceError
    stats = await service.deliver_pending_alerts()

    # Verify stats (delivery may be skipped due to rate limiting or deduplication)
    assert "delivered" in stats or "skipped" in stats
    assert isinstance(stats, dict)


def test_dto_metadata_mapping():
    """Verify that DTO properly maps alert_metadata ORM column to metadata."""
    database = get_database()
    manager = AlertManager(database)

    # Create alert with metadata
    test_metadata = {"key": "value", "number": 42}
    alert = manager.create_alert(
        severity="info",
        title="Metadata Test",
        message="Test",
        metadata=test_metadata,
    )

    # Verify metadata is accessible via DTO
    assert alert.metadata == test_metadata
    assert alert.metadata["key"] == "value"
    assert alert.metadata["number"] == 42
