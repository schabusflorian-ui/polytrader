"""
Concurrency tests for position updates with row-level locking.

Tests that SELECT FOR UPDATE prevents race conditions when multiple
threads update the same position simultaneously.
"""

import pytest
from concurrent.futures import ThreadPoolExecutor, as_completed
from decimal import Decimal
from datetime import datetime

from polytrader.core.models import Trade, OrderSide
from polytrader.data.storage.database import get_engine
from polytrader.data.storage.models import PositionModel, TradeModel
from polytrader.data.storage.repositories.position_repository import PositionRepository
from polytrader.data.storage.repositories.trade_repository import TradeRepository


class TestPositionConcurrency:
    """Test concurrent position updates with row-level locking."""

    @pytest.fixture(autouse=True)
    def setup_teardown(self):
        """Setup and teardown for each test."""
        self.engine = get_engine()

        # Create test position
        with self.engine.connect() as conn:
            conn.execute(
                """
                INSERT INTO positions (
                    market_id, outcome_id, quantity, entry_price, current_price
                ) VALUES (
                    'test_market_concurrent', 'test_outcome_yes', 100, 0.50, 0.50
                )
                ON CONFLICT (market_id, outcome_id) DO UPDATE
                SET quantity = 100, entry_price = 0.50, current_price = 0.50
                """
            )
            conn.commit()

        yield

        # Cleanup
        with self.engine.connect() as conn:
            conn.execute(
                "DELETE FROM positions WHERE market_id = 'test_market_concurrent'"
            )
            conn.commit()

    def test_concurrent_buy_updates_with_locking(self):
        """
        Test that 10 concurrent BUY trades correctly update position.

        Without SELECT FOR UPDATE: Final quantity could be anywhere from 110-200 (race condition).
        With SELECT FOR UPDATE: Final quantity should be exactly 200 (100 + 10*10).
        """
        market_id = "test_market_concurrent"
        outcome_id = "test_outcome_yes"
        num_threads = 10
        quantity_per_trade = Decimal("10")

        def execute_trade(thread_id: int) -> Decimal:
            """Execute a single trade in a thread."""
            from sqlalchemy.orm import Session

            with Session(self.engine) as session:
                try:
                    position_repo = PositionRepository(session)

                    # Lock the position row (critical for preventing race conditions)
                    position = position_repo.get(
                        market_id=market_id,
                        outcome_id=outcome_id,
                        for_update=True,  # SELECT FOR UPDATE
                    )

                    if not position:
                        return Decimal("0")

                    # Simulate BUY trade
                    old_quantity = position.quantity
                    position.quantity += quantity_per_trade

                    session.commit()

                    return position.quantity

                except Exception as e:
                    session.rollback()
                    raise RuntimeError(f"Thread {thread_id} failed: {e}") from e

        # Execute trades concurrently
        with ThreadPoolExecutor(max_workers=num_threads) as executor:
            futures = [
                executor.submit(execute_trade, i) for i in range(num_threads)
            ]

            results = []
            for future in as_completed(futures):
                try:
                    final_qty = future.result()
                    results.append(final_qty)
                except Exception as e:
                    pytest.fail(f"Concurrent trade failed: {e}")

        # Verify final position
        with Session(self.engine) as session:
            position_repo = PositionRepository(session)
            position = position_repo.get(
                market_id=market_id, outcome_id=outcome_id
            )

            assert position is not None, "Position should exist"

            expected_quantity = Decimal("100") + (num_threads * quantity_per_trade)
            assert (
                position.quantity == expected_quantity
            ), f"Expected {expected_quantity}, got {position.quantity} (race condition detected)"

    def test_concurrent_mixed_trades_with_locking(self):
        """
        Test mixed BUY/SELL trades with locking.

        5 BUY trades of +10 each = +50
        5 SELL trades of -10 each = -50
        Initial position: 100
        Expected final: 100 (no net change)
        """
        market_id = "test_market_concurrent"
        outcome_id = "test_outcome_yes"
        num_buy = 5
        num_sell = 5
        quantity_per_trade = Decimal("10")

        def execute_buy_trade(thread_id: int) -> None:
            """Execute BUY trade."""
            from sqlalchemy.orm import Session

            with Session(self.engine) as session:
                try:
                    position_repo = PositionRepository(session)
                    position = position_repo.get(
                        market_id=market_id,
                        outcome_id=outcome_id,
                        for_update=True,
                    )

                    if position:
                        position.quantity += quantity_per_trade
                        session.commit()

                except Exception as e:
                    session.rollback()
                    raise RuntimeError(f"BUY thread {thread_id} failed: {e}") from e

        def execute_sell_trade(thread_id: int) -> None:
            """Execute SELL trade."""
            from sqlalchemy.orm import Session

            with Session(self.engine) as session:
                try:
                    position_repo = PositionRepository(session)
                    position = position_repo.get(
                        market_id=market_id,
                        outcome_id=outcome_id,
                        for_update=True,
                    )

                    if position:
                        position.quantity -= quantity_per_trade
                        session.commit()

                except Exception as e:
                    session.rollback()
                    raise RuntimeError(f"SELL thread {thread_id} failed: {e}") from e

        # Execute mixed trades concurrently
        with ThreadPoolExecutor(max_workers=10) as executor:
            buy_futures = [executor.submit(execute_buy_trade, i) for i in range(num_buy)]
            sell_futures = [executor.submit(execute_sell_trade, i) for i in range(num_sell)]

            for future in as_completed(buy_futures + sell_futures):
                try:
                    future.result()
                except Exception as e:
                    pytest.fail(f"Concurrent trade failed: {e}")

        # Verify final position (should be unchanged)
        with Session(self.engine) as session:
            position_repo = PositionRepository(session)
            position = position_repo.get(
                market_id=market_id, outcome_id=outcome_id
            )

            expected_quantity = Decimal("100")  # No net change
            assert (
                position.quantity == expected_quantity
            ), f"Expected {expected_quantity}, got {position.quantity} (race condition detected)"


if __name__ == "__main__":
    pytest.main([__file__, "-v", "-s"])
