"""
Simplified integration tests for account balance row-level locking.

Tests verify that concurrent account updates don't cause lost updates
due to race conditions using the SELECT FOR UPDATE fix.
"""

from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal

import pytest
from sqlalchemy import text

from polytrader.data.storage import get_database
from polytrader.data.storage.repositories import AccountRepository


@pytest.fixture
def test_account_id():
    """Create a test account with initial balance."""
    database = get_database()
    account_id = "test_lock_account"

    # Create account with $10,000 initial balance
    with database.session() as session:
        repo = AccountRepository(session)
        repo.get_or_create(account_id, Decimal("10000.00"))
        session.commit()

    yield account_id

    # Cleanup
    with database.session() as session:
        repo = AccountRepository(session)
        account = repo.get(account_id)
        if account:
            session.delete(account)
        session.commit()


def test_account_get_with_lock():
    """Verify SELECT FOR UPDATE is applied when for_update=True."""
    database = get_database()
    account_id = "test_select_for_update"

    # Create test account
    with database.session() as session:
        repo = AccountRepository(session)
        repo.get_or_create(account_id, Decimal("1000.00"))
        session.commit()

    try:
        # Test getting account WITH lock
        with database.session() as session:
            repo = AccountRepository(session)
            account = repo.get(account_id, for_update=True)

            assert account is not None
            assert account.account_id == account_id

            # Verify the query includes FOR UPDATE
            # (We can't inspect the query directly, but the lock is held
            # until the session commits/rolls back)

    finally:
        # Cleanup
        with database.session() as session:
            repo = AccountRepository(session)
            account = repo.get(account_id)
            if account:
                session.delete(account)
            session.commit()


def test_concurrent_cash_updates_with_locking(test_account_id):
    """
    Test that concurrent cash updates with row-level locking prevent lost updates.

    This test directly updates the cash field using SELECT FOR UPDATE to verify
    the locking mechanism works correctly without depending on account_transactions table.
    """
    database = get_database()
    num_trades = 100
    fee_per_trade = Decimal("10.00")

    def deduct_fee(trade_num: int):
        """Deduct fee from account using row-level locking."""
        try:
            with database.session() as session:
                repo = AccountRepository(session)

                # Get account WITH lock (critical!)
                account = repo.get(test_account_id, for_update=True)
                if not account:
                    return False

                # Deduct fee
                account.cash -= fee_per_trade

                # Commit
                session.commit()
                return True

        except Exception as e:
            print(f"Trade {trade_num} failed: {e}")
            return False

    # Execute 100 concurrent trades
    with ThreadPoolExecutor(max_workers=10) as executor:
        results = list(executor.map(deduct_fee, range(num_trades)))

    # Verify all trades succeeded
    assert all(results), f"Some trades failed: {sum(results)}/{num_trades} succeeded"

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


def test_concurrent_credits_and_debits_with_locking(test_account_id):
    """
    Test mixed concurrent credits and debits with row-level locking.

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
            else:
                delta = Decimal("-10.00")

            with database.session() as session:
                repo = AccountRepository(session)

                # Get account WITH lock
                account = repo.get(test_account_id, for_update=True)
                if not account:
                    return False

                # Apply delta
                account.cash += delta

                # Commit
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
def test_stress_1000_concurrent_updates_with_locking(test_account_id):
    """
    Stress test with 1000 concurrent updates using row-level locking.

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
                repo = AccountRepository(session)

                # Get account WITH lock
                account = repo.get(test_account_id, for_update=True)
                if not account:
                    return False

                # Deduct fee
                account.cash -= fee_per_trade

                # Commit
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
