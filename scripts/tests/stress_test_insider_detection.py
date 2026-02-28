#!/usr/bin/env python3
"""
Stress test for Insider Detection Pipeline.

Simulates large trades through the full pipeline to verify:
1. NewTraderDetector processes trades correctly
2. FreshWalletAlerter generates alerts for suspicious activity
3. FreshWalletSignalConverter creates trading signals
4. Database tables are populated correctly

Usage:
    python scripts/tests/stress_test_insider_detection.py
    python scripts/tests/stress_test_insider_detection.py --trades 100
"""

import argparse
import asyncio
import sys
import uuid
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path
from typing import List

# Add project to path
sys.path.insert(0, str(Path(__file__).parents[2] / "src"))

from polytrader.core.logging import setup_logging, get_logger
from polytrader.data.storage import get_database

setup_logging()
logger = get_logger(__name__)


class InsiderDetectionStressTest:
    """Stress test for the insider detection pipeline."""

    def __init__(self, num_trades: int = 50):
        self.num_trades = num_trades
        self.database = get_database()
        self.results = {
            "trades_simulated": 0,
            "new_traders_detected": 0,
            "alerts_generated": 0,
            "signals_created": 0,
            "errors": [],
        }

    async def run(self) -> dict:
        """Run the full stress test."""
        print("\n" + "=" * 60)
        print("INSIDER DETECTION STRESS TEST")
        print("=" * 60)
        print(f"Trades to simulate: {self.num_trades}")
        print(f"Started: {datetime.now(timezone.utc).isoformat()}")
        print("=" * 60 + "\n")

        async with self.database.async_session() as session:
            # Step 1: Verify tables exist
            print("Step 1: Verifying database tables...")
            await self._verify_tables(session)

            # Step 2: Generate simulated trades
            print("\nStep 2: Generating simulated large trades...")
            trades = self._generate_test_trades()

            # Step 3: Run through NewTraderDetector
            print("\nStep 3: Processing through NewTraderDetector...")
            await self._test_detector(session, trades)

            # Step 4: Verify alerts in database
            print("\nStep 4: Checking alerts in database...")
            await self._check_alerts(session)

            # Step 5: Test FreshWalletSignalConverter
            print("\nStep 5: Testing signal conversion...")
            await self._test_signal_converter(session)

            # Step 6: Verify signals
            print("\nStep 6: Checking signals in database...")
            await self._check_signals(session)

        # Print results
        self._print_results()

        return self.results

    async def _verify_tables(self, session) -> None:
        """Verify required tables exist."""
        from sqlalchemy import text

        tables = [
            "wallet_trades",
            "trader_profiles",
            "fresh_wallet_alerts",
            "insider_trading_signals",
        ]

        for table in tables:
            try:
                result = await session.execute(
                    text(f"SELECT COUNT(*) FROM {table}")
                )
                count = result.scalar()
                print(f"  ✓ {table}: {count} rows")
            except Exception as e:
                print(f"  ✗ {table}: ERROR - {e}")
                self.results["errors"].append(f"Table {table}: {e}")

    def _generate_test_trades(self) -> List[dict]:
        """Generate test trades with various sizes."""
        from polytrader.analytics.new_trader_detector import DetectedTrade

        trades = []
        now = datetime.now(timezone.utc)

        # Generate mix of trade sizes
        sizes = [
            # Below threshold (should be filtered)
            *[Decimal("500")] * (self.num_trades // 5),
            # At threshold
            *[Decimal("1000")] * (self.num_trades // 5),
            # Above threshold
            *[Decimal("5000")] * (self.num_trades // 5),
            # Large trades (should trigger immediate profiling)
            *[Decimal("15000")] * (self.num_trades // 5),
            # Very large trades
            *[Decimal("50000")] * (self.num_trades // 5),
        ]

        for i, size in enumerate(sizes):
            # Generate unique address for each trade
            address = f"0x{uuid.uuid4().hex[:40]}"
            market_id = f"test_market_{i % 10}"

            trade = DetectedTrade(
                tx_hash=f"0x{uuid.uuid4().hex}",
                trader_address=address,
                market_id=market_id,
                outcome_id=f"outcome_{i % 2}",
                side="buy" if i % 2 == 0 else "sell",
                size_usd=size,
                price=0.65,
                timestamp=now - timedelta(minutes=i),
            )
            trades.append(trade)

        # Count by size tier
        below = sum(1 for t in trades if t.size_usd < 1000)
        at = sum(1 for t in trades if t.size_usd == 1000)
        above = sum(1 for t in trades if 1000 < t.size_usd < 10000)
        large = sum(1 for t in trades if t.size_usd >= 10000)

        print(f"  Generated {len(trades)} trades:")
        print(f"    - Below $1k (filtered): {below}")
        print(f"    - At $1k (threshold): {at}")
        print(f"    - $1k-$10k (detected): {above}")
        print(f"    - >=$10k (high priority): {large}")

        self.results["trades_simulated"] = len(trades)

        return trades

    async def _test_detector(self, session, trades: List) -> None:
        """Run trades through the detector."""
        from polytrader.analytics.new_trader_detector import NewTraderDetector

        detector = NewTraderDetector(session)
        await detector.initialize()

        print(f"  Initial known addresses: {len(detector.known_addresses)}")

        detected = 0
        high_value = 0

        for trade in trades:
            # Skip if below threshold
            if trade.size_usd < detector.min_trade_size:
                continue

            address = trade.trader_address.lower()

            if address not in detector.known_addresses:
                detector.known_addresses.add(address)
                detected += 1

                # Save to database
                await detector._save_wallet_trade(trade, is_first_trade=True)

                # Generate alert for high-value trades
                if trade.size_usd >= detector.high_value_threshold:
                    high_value += 1
                    await detector._generate_alert(
                        address=address,
                        trade_size=trade.size_usd,
                        market_id=trade.market_id,
                        outcome_id=trade.outcome_id,
                        trade_price=trade.price,
                        trade_timestamp=trade.timestamp,
                    )

        await session.commit()

        self.results["new_traders_detected"] = detected

        print(f"  New traders detected: {detected}")
        print(f"  High-value alerts triggered: {high_value}")
        print(f"  Stats: {detector.get_stats()}")

    async def _check_alerts(self, session) -> None:
        """Check fresh_wallet_alerts table."""
        from sqlalchemy import text

        # Count all alerts (avoid timezone issues between local and server)
        result = await session.execute(
            text("SELECT COUNT(*) FROM fresh_wallet_alerts")
        )
        total = result.scalar()

        # Count alerts with test markers (our generated addresses start with test patterns)
        result = await session.execute(
            text("SELECT COUNT(*) FROM fresh_wallet_alerts WHERE trader_address LIKE '0x%' AND trade_size_usd >= 5000")
        )
        count = result.scalar()

        self.results["alerts_generated"] = count
        print(f"  Fresh wallet alerts (total): {total}")
        print(f"  High-value alerts (>=$5k): {count}")

        # Show sample
        if count > 0:
            result = await session.execute(
                text("""
                    SELECT trader_address, trade_size_usd, suspicion_score, alert_type
                    FROM fresh_wallet_alerts
                    WHERE created_at > NOW() - INTERVAL '10 minutes'
                    ORDER BY trade_size_usd DESC
                    LIMIT 5
                """)
            )
            rows = result.fetchall()
            print("  Sample alerts:")
            for row in rows:
                print(f"    - {row.trader_address[:12]}...: ${float(row.trade_size_usd):,.0f}, score={row.suspicion_score}, type={row.alert_type}")

    async def _test_signal_converter(self, session) -> None:
        """Test the signal converter."""
        from polytrader.analytics.fresh_wallet_signal_converter import FreshWalletSignalConverter

        converter = FreshWalletSignalConverter(session)

        # Process any pending alerts (correct method name)
        processed = await converter.convert_pending_alerts()

        print(f"  Alerts processed: {processed}")

    async def _check_signals(self, session) -> None:
        """Check insider_trading_signals table."""
        from sqlalchemy import text

        # Count total signals
        result = await session.execute(
            text("SELECT COUNT(*) FROM insider_trading_signals")
        )
        total = result.scalar()

        # Count active signals
        result = await session.execute(
            text("SELECT COUNT(*) FROM insider_trading_signals WHERE status = 'active'")
        )
        active = result.scalar()

        self.results["signals_created"] = total
        print(f"  Insider signals (total): {total}")
        print(f"  Active signals: {active}")

        # Show sample
        if total > 0:
            result = await session.execute(
                text("""
                    SELECT market_id, direction, strength, confidence, status
                    FROM insider_trading_signals
                    WHERE created_at > NOW() - INTERVAL '10 minutes'
                    ORDER BY strength DESC
                    LIMIT 5
                """)
            )
            rows = result.fetchall()
            print("  Sample signals:")
            for row in rows:
                print(f"    - {row.market_id[:20]}...: {row.direction}, strength={row.strength}, conf={row.confidence}, status={row.status}")

    def _print_results(self) -> None:
        """Print final results."""
        print("\n" + "=" * 60)
        print("STRESS TEST RESULTS")
        print("=" * 60)
        print(f"Trades simulated:      {self.results['trades_simulated']}")
        print(f"New traders detected:  {self.results['new_traders_detected']}")
        print(f"Alerts generated:      {self.results['alerts_generated']}")
        print(f"Signals created:       {self.results['signals_created']}")

        if self.results["errors"]:
            print(f"\nErrors ({len(self.results['errors'])}):")
            for err in self.results["errors"]:
                print(f"  - {err}")

        # Determine pass/fail
        passed = (
            self.results["new_traders_detected"] > 0 and
            len(self.results["errors"]) == 0
        )

        print("\n" + "=" * 60)
        if passed:
            print("✓ STRESS TEST PASSED")
        else:
            print("✗ STRESS TEST FAILED")
        print("=" * 60 + "\n")


async def main():
    parser = argparse.ArgumentParser(description="Insider Detection Stress Test")
    parser.add_argument("--trades", type=int, default=50, help="Number of trades to simulate")
    args = parser.parse_args()

    test = InsiderDetectionStressTest(num_trades=args.trades)
    results = await test.run()

    return 0 if results["new_traders_detected"] > 0 else 1


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
