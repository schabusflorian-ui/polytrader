"""
Integration tests for database-backed idempotency.

Tests verify that idempotency keys persist across service restarts to prevent
duplicate orders.
"""

import os
import pytest

from polytrader.core.idempotency import (
    get_idempotency_store,
    DatabaseIdempotencyStore,
    IdempotencyStore,
)
from polytrader.data.storage import get_database


def test_idempotency_store_database_backed_in_production():
    """Test that idempotency store is database-backed in production environment."""
    # Temporarily set environment to production
    original_env = os.environ.get("ENVIRONMENT")
    os.environ["ENVIRONMENT"] = "production"

    try:
        database = get_database()
        store = get_idempotency_store(database=database)

        # Verify it's database-backed
        assert isinstance(
            store, DatabaseIdempotencyStore
        ), "Idempotency store must be database-backed in production"

    finally:
        # Restore original environment
        if original_env is None:
            os.environ.pop("ENVIRONMENT", None)
        else:
            os.environ["ENVIRONMENT"] = original_env


def test_idempotency_store_auto_creates_database():
    """Test that idempotency store auto-creates database if not provided."""
    # Temporarily set environment to production
    original_env = os.environ.get("ENVIRONMENT")
    os.environ["ENVIRONMENT"] = "production"

    try:
        # Call without database parameter - should auto-create
        store = get_idempotency_store(database=None)

        # Verify it's database-backed
        assert isinstance(
            store, DatabaseIdempotencyStore
        ), "Idempotency store should auto-create database in production"

    finally:
        # Restore original environment
        if original_env is None:
            os.environ.pop("ENVIRONMENT", None)
        else:
            os.environ["ENVIRONMENT"] = original_env


def test_idempotency_store_memory_in_test_environment():
    """Test that in-memory store is allowed in test environment."""
    # Temporarily set environment to test
    original_env = os.environ.get("ENVIRONMENT")
    os.environ["ENVIRONMENT"] = "test"

    try:
        # Call without database - should get in-memory store in test
        store = get_idempotency_store(database=None)

        # Verify it's in-memory
        assert isinstance(
            store, IdempotencyStore
        ), "Idempotency store should be in-memory in test environment"

    finally:
        # Restore original environment
        if original_env is None:
            os.environ.pop("ENVIRONMENT", None)
        else:
            os.environ["ENVIRONMENT"] = original_env


def test_idempotency_keys_persist_across_restarts():
    """Test that idempotency keys persist after service restart simulation."""
    database = get_database()

    # Create first store instance
    store1 = get_idempotency_store(database=database)
    test_key = "test_order_restart_123"

    # Check and record key
    assert not store1.has_been_processed(test_key), "Key should not exist initially"
    store1.record(test_key, {"amount": 100, "user_id": "user_123"})
    assert store1.has_been_processed(test_key), "Key should exist after recording"

    # Simulate service restart by creating new store instance
    # (same database, new object)
    store2 = get_idempotency_store(database=database)

    # Verify key persisted
    assert store2.has_been_processed(
        test_key
    ), "Idempotency key should persist across service restart"

    # Get original request data
    result = store2.get_result(test_key)
    assert result is not None, "Result should persist"
    assert result["amount"] == 100
    assert result["user_id"] == "user_123"

    # Cleanup
    with database.session() as session:
        from sqlalchemy import text

        session.execute(
            text("DELETE FROM idempotency_keys WHERE key = :key"), {"key": test_key}
        )
        session.commit()


def test_idempotency_prevents_duplicate_orders():
    """Test that duplicate order submission is prevented via idempotency."""
    database = get_database()
    store = get_idempotency_store(database=database)
    test_key = "order_duplicate_test_456"

    try:
        # First submission
        if not store.has_been_processed(test_key):
            store.record(test_key, {"status": "placed", "order_id": "order_001"})
            first_submission = True
        else:
            first_submission = False

        assert first_submission, "First submission should succeed"

        # Second submission (duplicate) - simulate restart first
        store2 = get_idempotency_store(database=database)

        if not store2.has_been_processed(test_key):
            store2.record(test_key, {"status": "placed", "order_id": "order_002"})
            second_submission = True
        else:
            # Duplicate detected - return original result
            original_result = store2.get_result(test_key)
            second_submission = False

        assert not second_submission, "Second submission should be rejected as duplicate"
        assert (
            original_result["order_id"] == "order_001"
        ), "Should return original order_id"

    finally:
        # Cleanup
        with database.session() as session:
            from sqlalchemy import text

            session.execute(
                text("DELETE FROM idempotency_keys WHERE key = :key"), {"key": test_key}
            )
            session.commit()


def test_trading_orchestrator_validates_idempotency():
    """Test that TradingOrchestrator validates idempotency on startup."""
    from polytrader.orchestration.trading_loop import TradingOrchestrator

    # Temporarily set environment to production
    original_env = os.environ.get("ENVIRONMENT")
    os.environ["ENVIRONMENT"] = "production"

    try:
        database = get_database()

        # Should not raise - validation passes with database-backed store
        orchestrator = TradingOrchestrator(database=database)

        # Verify orchestrator initialized successfully
        assert orchestrator.database is not None

    finally:
        # Restore original environment
        if original_env is None:
            os.environ.pop("ENVIRONMENT", None)
        else:
            os.environ["ENVIRONMENT"] = original_env


def test_in_memory_idempotency_loses_data_on_restart():
    """Test that in-memory idempotency store loses data on restart (test-only)."""
    # This test demonstrates WHY we need database-backed store
    # It only runs in test environment where in-memory is allowed

    original_env = os.environ.get("ENVIRONMENT")
    os.environ["ENVIRONMENT"] = "test"

    try:
        # Create in-memory store
        store1 = get_idempotency_store(database=None)
        assert isinstance(store1, IdempotencyStore), "Should be in-memory in test"

        test_key = "memory_test_789"
        store1.record(test_key, {"amount": 100})
        assert store1.has_been_processed(test_key), "Key should exist in memory"

        # Simulate restart - create new in-memory instance
        store2 = get_idempotency_store(database=None)

        # Data LOST because it was in-memory only
        assert not store2.has_been_processed(
            test_key
        ), "In-memory store loses data on restart"

    finally:
        # Restore original environment
        if original_env is None:
            os.environ.pop("ENVIRONMENT", None)
        else:
            os.environ["ENVIRONMENT"] = original_env
