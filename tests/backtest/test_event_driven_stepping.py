"""
Tests for event-driven timestep optimization.

Validates that the BacktestEngine can build an event timeline from
prefetched OHLCV bar timestamps, resolution dates, and daily equity
samples — and that the generator correctly falls back to fixed stepping
when no prefetched data is available.
"""

from datetime import datetime, timedelta
from decimal import Decimal
from unittest.mock import MagicMock, patch

import pytest

from polytrader.backtest.engine import BacktestConfig, BacktestEngine
from polytrader.backtest.data_provider import DataProvider
from polytrader.core.models_polymarket import Market
from polytrader.core.types import Timeframe


def _make_market(
    market_id: str = "m1",
    resolution_date: datetime | None = None,
    start_date: datetime | None = None,
    end_date: datetime | None = None,
) -> Market:
    """Create a minimal Market for testing."""
    return Market(
        id=market_id,
        slug=f"slug-{market_id}",
        question=f"Question for {market_id}?",
        description="",
        category="test",
        status="open",
        market_type="binary",
        start_date=start_date,
        end_date=end_date,
        resolution_date=resolution_date,
    )


def _make_engine(
    use_event_driven: bool = True,
    timestep_minutes: int = 60,
) -> BacktestEngine:
    """Create a BacktestEngine with a mocked database."""
    config = BacktestConfig(
        use_event_driven_stepping=use_event_driven,
        timestep_minutes=timestep_minutes,
    )
    engine = BacktestEngine.__new__(BacktestEngine)
    engine.config = config
    engine.data_provider = DataProvider.__new__(DataProvider)
    engine.data_provider._prefetched = False
    engine.data_provider._prefetch_ohlcv = {}
    return engine


class TestBuildEventTimeline:
    """Tests for _build_event_timeline."""

    def test_includes_bar_timestamps(self):
        """Bar timestamps from prefetch appear in the timeline."""
        engine = _make_engine()
        engine.data_provider._prefetched = True

        # Create mock bar data with specific timestamps
        bar_times = [
            datetime(2025, 1, 1, 10, 0),
            datetime(2025, 1, 1, 14, 0),
            datetime(2025, 1, 2, 9, 0),
        ]

        # Mock the DataProvider method
        engine.data_provider.get_prefetched_bar_timestamps = MagicMock(
            return_value=bar_times
        )

        markets = [_make_market()]
        start = datetime(2025, 1, 1, 0, 0)
        end = datetime(2025, 1, 3, 0, 0)

        timeline = engine._build_event_timeline(markets, start, end)

        for bt in bar_times:
            assert bt in timeline

    def test_includes_resolution_dates(self):
        """Market resolution dates appear in the timeline."""
        engine = _make_engine()
        engine.data_provider._prefetched = True
        engine.data_provider.get_prefetched_bar_timestamps = MagicMock(
            return_value=[]
        )

        res_date = datetime(2025, 1, 2, 15, 30)
        markets = [_make_market(resolution_date=res_date)]
        start = datetime(2025, 1, 1, 0, 0)
        end = datetime(2025, 1, 3, 0, 0)

        timeline = engine._build_event_timeline(markets, start, end)

        assert res_date in timeline

    def test_excludes_out_of_range_resolution(self):
        """Resolution dates outside [start, end] are excluded."""
        engine = _make_engine()
        engine.data_provider._prefetched = True
        engine.data_provider.get_prefetched_bar_timestamps = MagicMock(
            return_value=[]
        )

        res_date = datetime(2025, 2, 1, 0, 0)  # After end_date
        markets = [_make_market(resolution_date=res_date)]
        start = datetime(2025, 1, 1, 0, 0)
        end = datetime(2025, 1, 3, 0, 0)

        timeline = engine._build_event_timeline(markets, start, end)

        assert res_date not in timeline

    def test_includes_daily_midnights(self):
        """Daily midnight timestamps appear for equity-curve regularity."""
        engine = _make_engine()
        engine.data_provider._prefetched = True
        engine.data_provider.get_prefetched_bar_timestamps = MagicMock(
            return_value=[]
        )

        markets = [_make_market()]
        start = datetime(2025, 1, 1, 0, 0)
        end = datetime(2025, 1, 5, 0, 0)

        timeline = engine._build_event_timeline(markets, start, end)

        for day_offset in range(5):
            midnight = datetime(2025, 1, 1 + day_offset, 0, 0)
            assert midnight in timeline, f"Missing midnight for day offset {day_offset}"

    def test_includes_start_and_end(self):
        """Start and end timestamps always appear in the timeline."""
        engine = _make_engine()
        engine.data_provider._prefetched = True
        engine.data_provider.get_prefetched_bar_timestamps = MagicMock(
            return_value=[]
        )

        start = datetime(2025, 1, 1, 6, 30)  # Non-midnight start
        end = datetime(2025, 1, 3, 18, 45)

        timeline = engine._build_event_timeline([_make_market()], start, end)

        assert start in timeline
        assert end in timeline

    def test_sorted_and_deduplicated(self):
        """Timeline is sorted and contains no duplicates."""
        engine = _make_engine()
        engine.data_provider._prefetched = True

        # Deliberately create duplicates (bar at midnight = daily sample)
        bar_times = [
            datetime(2025, 1, 1, 0, 0),  # Same as daily midnight
            datetime(2025, 1, 1, 12, 0),
            datetime(2025, 1, 2, 0, 0),  # Same as daily midnight
        ]
        engine.data_provider.get_prefetched_bar_timestamps = MagicMock(
            return_value=bar_times
        )

        start = datetime(2025, 1, 1, 0, 0)
        end = datetime(2025, 1, 3, 0, 0)

        timeline = engine._build_event_timeline([_make_market()], start, end)

        # No duplicates
        assert len(timeline) == len(set(timeline))
        # Sorted
        assert timeline == sorted(timeline)

    def test_compression_ratio(self):
        """Event timeline is much smaller than fixed-step equivalent."""
        engine = _make_engine()
        engine.data_provider._prefetched = True

        # 5 bars over 30 days
        bar_times = [
            datetime(2025, 1, 1, 10, 0),
            datetime(2025, 1, 5, 14, 0),
            datetime(2025, 1, 10, 9, 0),
            datetime(2025, 1, 20, 16, 0),
            datetime(2025, 1, 28, 11, 0),
        ]
        engine.data_provider.get_prefetched_bar_timestamps = MagicMock(
            return_value=bar_times
        )

        start = datetime(2025, 1, 1, 0, 0)
        end = datetime(2025, 1, 31, 0, 0)

        timeline = engine._build_event_timeline([_make_market()], start, end)

        # Fixed-step at 1-minute: 30 days * 1440 min/day = 43,200 steps
        # Event-driven: 31 daily + 5 bar times + start/end ≈ ~35
        assert len(timeline) < 50  # Much less than 43,200
        assert len(timeline) >= 31  # At least one per day


class TestGenerateTimeline:
    """Tests for _generate_timeline."""

    def test_event_driven_when_prefetched(self):
        """Uses event timeline when prefetched data exists and flag is on."""
        engine = _make_engine(use_event_driven=True)
        engine.data_provider._prefetched = True
        engine.data_provider.get_prefetched_bar_timestamps = MagicMock(
            return_value=[
                datetime(2025, 1, 1, 10, 0),
                datetime(2025, 1, 1, 14, 0),
            ]
        )

        start = datetime(2025, 1, 1, 0, 0)
        end = datetime(2025, 1, 2, 0, 0)
        timestep = timedelta(minutes=60)

        timestamps = list(
            engine._generate_timeline([_make_market()], start, end, timestep)
        )

        # Should be ~4 timestamps (start, 2 bars, 2 midnights, end)
        # Much less than 25 (hourly fixed-step over 24h)
        assert len(timestamps) < 10
        assert timestamps[0] == start
        assert timestamps[-1] == end

    def test_fixed_step_when_not_prefetched(self):
        """Falls back to fixed stepping when no prefetch data."""
        engine = _make_engine(use_event_driven=True, timestep_minutes=60)
        engine.data_provider._prefetched = False

        start = datetime(2025, 1, 1, 0, 0)
        end = datetime(2025, 1, 2, 0, 0)
        timestep = timedelta(minutes=60)

        timestamps = list(
            engine._generate_timeline([_make_market()], start, end, timestep)
        )

        # 24 hours + 1 (inclusive) = 25 timestamps
        assert len(timestamps) == 25
        # Regular spacing
        for i in range(1, len(timestamps)):
            assert timestamps[i] - timestamps[i - 1] == timedelta(hours=1)

    def test_fixed_step_when_flag_disabled(self):
        """Falls back to fixed stepping when event-driven flag is off."""
        engine = _make_engine(use_event_driven=False, timestep_minutes=60)
        engine.data_provider._prefetched = True
        engine.data_provider.get_prefetched_bar_timestamps = MagicMock(
            return_value=[datetime(2025, 1, 1, 10, 0)]
        )

        start = datetime(2025, 1, 1, 0, 0)
        end = datetime(2025, 1, 2, 0, 0)
        timestep = timedelta(minutes=60)

        timestamps = list(
            engine._generate_timeline([_make_market()], start, end, timestep)
        )

        # Should use fixed stepping: 25 timestamps
        assert len(timestamps) == 25


class TestGetPrefetchedBarTimestamps:
    """Tests for DataProvider.get_prefetched_bar_timestamps."""

    def test_empty_when_not_prefetched(self):
        dp = DataProvider.__new__(DataProvider)
        dp._prefetched = False
        dp._prefetch_ohlcv = {}

        assert dp.get_prefetched_bar_timestamps() == []

    def test_extracts_unique_timestamps(self):
        dp = DataProvider.__new__(DataProvider)
        dp._prefetched = True

        t1 = datetime(2025, 1, 1, 10, 0)
        t2 = datetime(2025, 1, 1, 11, 0)
        t3 = datetime(2025, 1, 1, 12, 0)

        # Create mock bars with timestamps
        bar1 = MagicMock(timestamp=t1)
        bar2 = MagicMock(timestamp=t2)
        bar3 = MagicMock(timestamp=t3)
        bar_dup = MagicMock(timestamp=t1)  # Duplicate of t1

        dp._prefetch_ohlcv = {
            "market_1": {
                "outcome_a": [bar1, bar2],
                "outcome_b": [bar_dup, bar3],
            },
        }

        timestamps = dp.get_prefetched_bar_timestamps()

        assert len(timestamps) == 3  # t1, t2, t3 (deduplicated)
        assert timestamps == sorted(timestamps)
        assert t1 in timestamps
        assert t2 in timestamps
        assert t3 in timestamps

    def test_multi_market(self):
        dp = DataProvider.__new__(DataProvider)
        dp._prefetched = True

        t1 = datetime(2025, 1, 1, 10, 0)
        t2 = datetime(2025, 1, 2, 10, 0)
        t3 = datetime(2025, 1, 3, 10, 0)

        dp._prefetch_ohlcv = {
            "m1": {"o1": [MagicMock(timestamp=t1)]},
            "m2": {"o2": [MagicMock(timestamp=t2), MagicMock(timestamp=t3)]},
        }

        timestamps = dp.get_prefetched_bar_timestamps()

        assert len(timestamps) == 3
        assert timestamps == [t1, t2, t3]
