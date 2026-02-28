"""
Integration tests for signal deduplication.

These tests validate the end-to-end flow of signal persistence with deduplication,
ensuring that:
1. Signals are persisted correctly with the new schema
2. Deduplication works as expected (same bucket signals are deduplicated)
3. Downstream consumers (IC computation) still work correctly
4. Signal quality is not degraded

Requires PostgreSQL database with migration 073 applied.

Run migration first:
    psql $DATABASE_URL -f migrations/073_add_signal_deduplication.sql

Then run tests:
    pytest tests/integration/test_signal_deduplication.py -v
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from decimal import Decimal
import pytest
from sqlalchemy import text

from polytrader.core.models import Signal, SignalDirection
from polytrader.data.storage import get_database
from polytrader.data.storage.models import SignalModel
from polytrader.data.storage.repositories.signal_repository import SignalRepository
from tests.integration.conftest import requires_postgres_compatible_db


def _migration_073_applied() -> bool:
    """Check if migration 073 (signal_bucket column) has been applied."""
    try:
        db = get_database()
        with db.engine.connect() as conn:
            result = conn.execute(text(
                "SELECT column_name FROM information_schema.columns "
                "WHERE table_name = 'signals' AND column_name = 'signal_bucket'"
            ))
            return result.fetchone() is not None
    except Exception:
        return False


requires_migration_073 = pytest.mark.skipif(
    not _migration_073_applied(),
    reason="Migration 073 (signal_bucket column) not applied. Run: psql $DATABASE_URL -f migrations/073_add_signal_deduplication.sql"
)


@requires_postgres_compatible_db
@requires_migration_073
class TestSignalDeduplicationIntegration:
    """Integration tests for signal deduplication."""

    @pytest.fixture
    def db(self):
        """Get database connection."""
        return get_database()

    @pytest.fixture
    def cleanup_signals(self, db):
        """Clean up test signals after each test."""
        test_market_id = "test_dedup_market_12345"
        yield test_market_id
        # Cleanup
        with db.session() as session:
            session.query(SignalModel).filter(
                SignalModel.market_id == test_market_id
            ).delete()
            session.commit()

    def _create_signal(
        self,
        market_id: str,
        outcome_id: str = "test_outcome_1",
        source: str = "test_strategy",
        direction: SignalDirection = SignalDirection.LONG,
        strength: float = 0.75,
        timestamp: datetime = None,
    ) -> Signal:
        """Helper to create test signals."""
        return Signal(
            market_id=market_id,
            outcome_id=outcome_id,
            outcome_direction="Yes",
            direction=direction,
            strength=strength,
            timestamp=timestamp or datetime.now(timezone.utc),
            source=source,
            metadata={"test": True},
        )

    def test_signal_persists_with_bucket(self, db, cleanup_signals):
        """Test that signals are persisted with correct signal_bucket."""
        market_id = cleanup_signals

        with db.session() as session:
            repo = SignalRepository(session)

            # Create a signal at a specific time
            ts = datetime(2026, 2, 19, 10, 3, 45)  # Should bucket to 10:00
            signal = self._create_signal(market_id=market_id, timestamp=ts)

            result = repo.create_or_update(signal)
            session.commit()

            assert result is not None
            assert result.signal_bucket == datetime(2026, 2, 19, 10, 0, 0)
            assert result.market_id == market_id

    def test_deduplication_skips_unchanged_signal(self, db, cleanup_signals):
        """Test that unchanged signals within same bucket are skipped."""
        market_id = cleanup_signals

        with db.session() as session:
            repo = SignalRepository(session)

            base_time = datetime(2026, 2, 19, 10, 0, 0)

            # Create first signal
            signal1 = self._create_signal(
                market_id=market_id,
                strength=0.75,
                timestamp=base_time,
            )
            result1 = repo.create_or_update(signal1)
            session.commit()
            assert result1 is not None

            # Create second signal with same direction, minor strength change (2%)
            signal2 = self._create_signal(
                market_id=market_id,
                strength=0.77,  # 2% change, below 5% threshold
                timestamp=base_time + timedelta(minutes=2),
            )
            result2 = repo.create_or_update(signal2)
            session.commit()

            # Should be skipped (None returned)
            assert result2 is None

            # Verify only one signal in DB
            signals = repo.get_recent(market_id=market_id, limit=10)
            assert len(signals) == 1
            assert float(signals[0].strength) == pytest.approx(0.75, abs=0.01)

    def test_deduplication_updates_on_significant_change(self, db, cleanup_signals):
        """Test that signals with >5% strength change are updated."""
        market_id = cleanup_signals

        with db.session() as session:
            repo = SignalRepository(session)

            base_time = datetime(2026, 2, 19, 10, 0, 0)

            # Create first signal
            signal1 = self._create_signal(
                market_id=market_id,
                strength=0.50,
                timestamp=base_time,
            )
            result1 = repo.create_or_update(signal1)
            session.commit()
            assert result1 is not None

            # Create second signal with 10% strength change
            signal2 = self._create_signal(
                market_id=market_id,
                strength=0.60,  # 10% change, above threshold
                timestamp=base_time + timedelta(minutes=2),
            )
            result2 = repo.create_or_update(signal2)
            session.commit()

            # Should be updated (not None)
            assert result2 is not None

            # Verify signal was updated (not duplicated)
            signals = repo.get_recent(market_id=market_id, limit=10)
            assert len(signals) == 1
            assert float(signals[0].strength) == pytest.approx(0.60, abs=0.01)

    def test_deduplication_updates_on_direction_change(self, db, cleanup_signals):
        """Test that direction changes trigger update."""
        market_id = cleanup_signals

        with db.session() as session:
            repo = SignalRepository(session)

            base_time = datetime(2026, 2, 19, 10, 0, 0)

            # Create LONG signal
            signal1 = self._create_signal(
                market_id=market_id,
                direction=SignalDirection.LONG,
                strength=0.75,
                timestamp=base_time,
            )
            result1 = repo.create_or_update(signal1)
            session.commit()
            assert result1 is not None
            assert result1.direction == 1  # LONG

            # Create SHORT signal with same strength
            signal2 = self._create_signal(
                market_id=market_id,
                direction=SignalDirection.SHORT,
                strength=0.75,  # Same strength
                timestamp=base_time + timedelta(minutes=2),
            )
            result2 = repo.create_or_update(signal2)
            session.commit()

            # Should be updated (direction changed)
            assert result2 is not None

            # Verify signal was updated to SHORT
            signals = repo.get_recent(market_id=market_id, limit=10)
            assert len(signals) == 1
            assert signals[0].direction == -1  # SHORT

    def test_different_buckets_create_separate_signals(self, db, cleanup_signals):
        """Test that signals in different 5-minute buckets are separate."""
        market_id = cleanup_signals

        with db.session() as session:
            repo = SignalRepository(session)

            # Create signal in first bucket (10:00-10:04)
            signal1 = self._create_signal(
                market_id=market_id,
                strength=0.50,
                timestamp=datetime(2026, 2, 19, 10, 2, 0),
            )
            repo.create_or_update(signal1)
            session.commit()

            # Create signal in second bucket (10:05-10:09)
            signal2 = self._create_signal(
                market_id=market_id,
                strength=0.60,
                timestamp=datetime(2026, 2, 19, 10, 7, 0),
            )
            repo.create_or_update(signal2)
            session.commit()

            # Both signals should exist
            signals = repo.get_recent(market_id=market_id, limit=10)
            assert len(signals) == 2

            # Verify different buckets
            buckets = {s.signal_bucket for s in signals}
            assert datetime(2026, 2, 19, 10, 0, 0) in buckets
            assert datetime(2026, 2, 19, 10, 5, 0) in buckets

    def test_different_sources_not_deduplicated(self, db, cleanup_signals):
        """Test that signals from different sources are not deduplicated."""
        market_id = cleanup_signals

        with db.session() as session:
            repo = SignalRepository(session)

            base_time = datetime(2026, 2, 19, 10, 2, 0)

            # Create signal from strategy A
            signal1 = self._create_signal(
                market_id=market_id,
                source="strategy_A",
                strength=0.50,
                timestamp=base_time,
            )
            repo.create_or_update(signal1)
            session.commit()

            # Create signal from strategy B (same bucket, same strength)
            signal2 = self._create_signal(
                market_id=market_id,
                source="strategy_B",
                strength=0.50,
                timestamp=base_time + timedelta(minutes=1),
            )
            repo.create_or_update(signal2)
            session.commit()

            # Both signals should exist (different sources)
            signals = repo.get_recent(market_id=market_id, limit=10)
            assert len(signals) == 2

            sources = {s.source for s in signals}
            assert sources == {"strategy_A", "strategy_B"}

    def test_get_recent_with_source_filter(self, db, cleanup_signals):
        """Test that get_recent source filter works correctly."""
        market_id = cleanup_signals

        with db.session() as session:
            repo = SignalRepository(session)

            base_time = datetime(2026, 2, 19, 10, 0, 0)

            # Create signals from different sources
            for i, source in enumerate(["alpha", "beta", "gamma"]):
                signal = self._create_signal(
                    market_id=market_id,
                    source=source,
                    timestamp=base_time + timedelta(minutes=i * 5),
                )
                repo.create_or_update(signal)
            session.commit()

            # Filter by source
            alpha_signals = repo.get_recent(market_id=market_id, source="alpha", limit=10)
            assert len(alpha_signals) == 1
            assert alpha_signals[0].source == "alpha"

    def test_volume_reduction_simulation(self, db, cleanup_signals):
        """Simulate rapid signal generation and verify deduplication reduces volume."""
        market_id = cleanup_signals

        with db.session() as session:
            repo = SignalRepository(session)

            base_time = datetime(2026, 2, 19, 10, 0, 0)
            signals_generated = 0
            signals_persisted = 0

            # Simulate 1-minute signal generation for 30 minutes
            # With small random fluctuations (simulating unchanged signals)
            for minute in range(30):
                ts = base_time + timedelta(minutes=minute)
                # Strength varies slightly (within 3% - below threshold)
                strength = 0.50 + (minute % 3) * 0.01

                signal = self._create_signal(
                    market_id=market_id,
                    strength=strength,
                    timestamp=ts,
                )
                signals_generated += 1

                result = repo.create_or_update(signal)
                if result is not None:
                    signals_persisted += 1

            session.commit()

            # With 5-minute buckets, we should have ~6 signals (30 min / 5 min)
            # Strength changes are within threshold, so only bucket boundaries create new signals
            actual_signals = repo.get_recent(market_id=market_id, limit=100)

            print(f"Generated: {signals_generated}, Persisted: {signals_persisted}, In DB: {len(actual_signals)}")

            # Should be around 6 signals (one per 5-minute bucket)
            assert len(actual_signals) <= 10  # Allow some margin
            assert len(actual_signals) >= 4   # At least 4 buckets

            # Volume reduction should be significant
            reduction = 1 - (len(actual_signals) / signals_generated)
            assert reduction >= 0.7, f"Expected >70% reduction, got {reduction:.1%}"


@requires_postgres_compatible_db
@requires_migration_073
class TestSignalDeduplicationDownstreamCompatibility:
    """Tests ensuring downstream consumers work with deduplicated signals."""

    @pytest.fixture
    def db(self):
        """Get database connection."""
        return get_database()

    @pytest.fixture
    def cleanup_signals(self, db):
        """Clean up test signals after each test."""
        test_market_id = "test_downstream_market_99999"
        yield test_market_id
        # Cleanup
        with db.session() as session:
            session.query(SignalModel).filter(
                SignalModel.market_id == test_market_id
            ).delete()
            session.commit()

    def test_ic_computation_signal_matching(self, db, cleanup_signals):
        """Test that IC computation can still match signals after deduplication."""
        market_id = cleanup_signals

        with db.session() as session:
            repo = SignalRepository(session)

            # Create a few signals over time (simulating what IC computation would see)
            base_time = datetime(2026, 2, 19, 10, 0, 0)

            for i in range(3):
                signal = Signal(
                    market_id=market_id,
                    outcome_id="outcome_1",
                    outcome_direction="Yes",
                    direction=SignalDirection.LONG,
                    strength=0.60 + i * 0.10,  # Increasing strength
                    timestamp=base_time + timedelta(minutes=i * 10),
                    source="test_strategy",
                    metadata={},
                )
                repo.create_or_update(signal)
            session.commit()

            # Simulate IC computation lookup
            min_time = base_time - timedelta(hours=1)
            signals = repo.get_recent(
                market_id=market_id,
                since=min_time,
                limit=500,
            )

            # Should have signals to match
            assert len(signals) >= 1

            # Create signal index (as IC computation does)
            signal_index = {}
            for sig in signals:
                key = (sig.market_id, sig.timestamp.replace(second=0, microsecond=0))
                if key not in signal_index:
                    signal_index[key] = sig

            # Verify we can look up signals by timestamp
            assert len(signal_index) >= 1

            # Verify signal data is complete
            for sig in signals:
                assert sig.direction is not None
                assert sig.strength is not None
                assert sig.source is not None
                assert sig.signal_bucket is not None  # New field present
