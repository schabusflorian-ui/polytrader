"""
Simplified integration tests for database-backed idempotency.

Tests verify that idempotency uses database-backed storage in production
to prevent duplicate orders on service restart.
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
    request_hash = "hash_abc"

    # Check and record key
    record = store1.get(test_key)
    assert record is None, "Key should not exist initially"

    store1.set(test_key, request_hash=request_hash, result={"amount": 100, "user_id": "user_123"}, status="completed")
    record = store1.get(test_key)
    assert record is not None, "Key should exist after recording"

    # Simulate service restart by creating new store instance
    # (same database, new object)
    store2 = get_idempotency_store(database=database)

    # Verify key persisted
    record2 = store2.get(test_key)
    assert record2 is not None, "Idempotency key should persist across service restart"
    assert record2.result["amount"] == 100
    assert record2.result["user_id"] == "user_123"

    # Cleanup
    store2.delete(test_key)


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
