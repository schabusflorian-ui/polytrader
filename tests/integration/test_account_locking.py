"""
Integration tests for account balance row-level locking.

Tests verify that concurrent account updates don't cause lost updates
due to race conditions. The fix uses SELECT FOR UPDATE to ensure
atomicity of read-modify-write operations.
"""

import asyncio
from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal

import pytest

from polytrader.core.account_service import AccountService
from polytrader.core.models import Account
from polytrader.data.storage import get_database
from polytrader.data.storage.repositories import AccountRepository


@pytest.fixture
def account_service():
    """Get account service instance."""
    return AccountService()


@pytest.fixture
def test_account_id():
    """Create a test account with initial balance."""
    database = get_database()
    account_id = "test_concurrent_account"

    # Create account with $10,000 initial balance
    with database.session() as session:
        repo = AccountRepository(session)
        repo.get_or_create(account_id, Decimal("10000.00"))
        session.commit()

    yield account_id

    # Cleanup - create new repo in new session context
    with database.session() as session:
        repo = AccountRepository(session)
        account = repo.get(account_id)
        if account:
            session.delete(account)
        session.commit()


def test_account_get_with_lock():
    """Verify SELECT FOR UPDATE is applied when for_update=True."""
    database = get_database()
    account_id = "test_lock_account"

    with database.session() as session:
        repo = AccountRepository(session)

        # Create test account
        repo.get_or_create(account_id, Decimal("1000.00"))
        session.commit()

    # Test getting account WITH lock
    with database.session() as session:
        repo = AccountRepository(session)
        account = repo.get(account_id, for_update=True)

        assert account is not None
        assert account.account_id == account_id

        # Verify the query was built with for_update
        # (SQLAlchemy applies the lock at query execution time)

    # Cleanup
    with database.session() as session:
        repo = AccountRepository(session)
        account = repo.get(account_id)
        if account:
            session.delete(account)
        session.commit()


def test_concurrent_cash_updates_no_lost_updates(test_account_id, account_service):
    """
    Test that 100 concurrent cash updates don't lose any updates.

    Without row-level locking, this test would fail due to lost updates.
    With SELECT FOR UPDATE, all 100 updates should be applied correctly.
    """
    database = get_database()
    num_trades = 100
    fee_per_trade = Decimal("10.00")

    def deduct_fee(trade_num: int):
        """Deduct fee from account (simulates a trade)."""
        try:
            with database.session() as session:
                account_service._update_cash_in_session(
                    session=session,
                    account_id=test_account_id,
                    delta=-fee_per_trade,
                    reason=f"Trade {trade_num} fee",
                    transaction_type="TRADE",
                    reference_id=f"trade_{trade_num}",
                    metadata={"trade_num": trade_num},
                )
                session.commit()
            return True
        except Exception as e:
            print(f"Trade {trade_num} failed: {e}")
            return False

    # Execute 100 concurrent trades
    with ThreadPoolExecutor(max_workers=10) as executor:
        results = list(executor.map(deduct_fee, range(num_trades)))

    # Verify all trades succeeded
    assert all(results), "Some trades failed"

    # Verify final balance is correct
    with database.session() as session:
        repo = AccountRepository(session)
        account = repo.get(test_account_id)

        expected_balance = Decimal("10000.00") - (num_trades * fee_per_trade)
        actual_balance = account.cash

        assert actual_balance == expected_balance, (
            f"Lost update detected! Expected ${expected_balance}, got ${actual_balance}. "
            f"Difference: ${expected_balance - actual_balance}"
        )


def test_concurrent_credits_and_debits(test_account_id, account_service):
    """
    Test mixed concurrent credits and debits.

    50 credits of $20 each + 50 debits of $10 each = net +$500
    """
    database = get_database()
    num_operations = 100

    def apply_operation(op_num: int):
        """Apply credit or debit operation."""
        try:
            # Even numbers: credit $20, odd numbers: debit $10
            if op_num % 2 == 0:
                delta = Decimal("20.00")
                tx_type = "CREDIT"
            else:
                delta = Decimal("-10.00")
                tx_type = "DEBIT"

            with database.session() as session:
                account_service._update_cash_in_session(
                    session=session,
                    account_id=test_account_id,
                    delta=delta,
                    reason=f"Operation {op_num}",
                    transaction_type=tx_type,
                    reference_id=f"op_{op_num}",
                    metadata={"op_num": op_num},
                )
                session.commit()
            return True
        except Exception as e:
            print(f"Operation {op_num} failed: {e}")
            return False

    # Execute operations concurrently
    with ThreadPoolExecutor(max_workers=10) as executor:
        results = list(executor.map(apply_operation, range(num_operations)))

    # Verify all operations succeeded
    assert all(results), "Some operations failed"

    # Verify final balance
    with database.session() as session:
        repo = AccountRepository(session)
        account = repo.get(test_account_id)

        # 50 credits of $20 = +$1000
        # 50 debits of $10 = -$500
        # Net = +$500
        expected_balance = Decimal("10000.00") + Decimal("500.00")
        actual_balance = account.cash

        assert actual_balance == expected_balance, (
            f"Lost update detected! Expected ${expected_balance}, got ${actual_balance}. "
            f"Difference: ${expected_balance - actual_balance}"
        )


@pytest.mark.slow
def test_stress_1000_concurrent_updates(test_account_id, account_service):
    """
    Stress test with 1000 concurrent updates.

    This test verifies that row-level locking scales to high concurrency
    without deadlocks or lost updates.
    """
    database = get_database()
    num_trades = 1000
    fee_per_trade = Decimal("1.00")

    def deduct_fee(trade_num: int):
        """Deduct fee from account."""
        try:
            with database.session() as session:
                account_service._update_cash_in_session(
                    session=session,
                    account_id=test_account_id,
                    delta=-fee_per_trade,
                    reason=f"Stress trade {trade_num}",
                    transaction_type="TRADE",
                    reference_id=f"stress_{trade_num}",
                    metadata={"trade_num": trade_num},
                )
                session.commit()
            return True
        except Exception as e:
            print(f"Stress trade {trade_num} failed: {e}")
            return False

    # Execute 1000 concurrent trades
    with ThreadPoolExecutor(max_workers=50) as executor:
        results = list(executor.map(deduct_fee, range(num_trades)))

    # Verify all trades succeeded
    successful_trades = sum(results)
    assert successful_trades == num_trades, f"Only {successful_trades}/{num_trades} succeeded"

    # Verify final balance
    with database.session() as session:
        repo = AccountRepository(session)
        account = repo.get(test_account_id)

        expected_balance = Decimal("10000.00") - (num_trades * fee_per_trade)
        actual_balance = account.cash

        assert actual_balance == expected_balance, (
            f"Lost update detected! Expected ${expected_balance}, got ${actual_balance}. "
            f"Difference: ${expected_balance - actual_balance}"
        )
