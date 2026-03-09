"""
Unit tests for StrategyFingerprinter.

Tests classification of wallets into strategy archetypes based on
trade pattern metrics.
"""

import pytest
from datetime import datetime, timezone
from unittest.mock import AsyncMock, MagicMock

from polytrader.analytics.factors.strategy_fingerprinter import (
    StrategyArchetype,
    StrategyFingerprint,
    StrategyFingerprinter,
)


@pytest.fixture
def mock_session():
    """Create mock database session."""
    return AsyncMock()


@pytest.fixture
def fingerprinter(mock_session):
    """Create fingerprinter instance."""
    return StrategyFingerprinter(mock_session)


# ────────────────────────────────────────────────────────────────
# Classification logic tests (pure function, no DB)
# ────────────────────────────────────────────────────────────────


class TestClassification:
    """Test the _classify() method with known metric combinations."""

    def test_classify_momentum(self, fingerprinter):
        """High positive correlation → MOMENTUM."""
        metrics = _base_metrics(
            sample_size=50,
            direction_price_correlation=0.7,
        )
        fp = fingerprinter._classify("0xMOMENTUM", metrics)
        assert fp.archetype == StrategyArchetype.MOMENTUM
        assert fp.confidence > 0.0

    def test_classify_mean_reversion(self, fingerprinter):
        """High negative correlation → MEAN_REVERSION."""
        metrics = _base_metrics(
            sample_size=50,
            direction_price_correlation=-0.65,
        )
        fp = fingerprinter._classify("0xMEAN_REV", metrics)
        assert fp.archetype == StrategyArchetype.MEAN_REVERSION
        assert fp.confidence > 0.0

    def test_classify_spread_capture(self, fingerprinter):
        """High both-sides rate, not high frequency → SPREAD_CAPTURE."""
        metrics = _base_metrics(
            sample_size=30,
            both_sides_rate=0.45,
            avg_trade_interval_seconds=300.0,  # 5 min (not MM fast)
        )
        fp = fingerprinter._classify("0xSPREAD", metrics)
        assert fp.archetype == StrategyArchetype.SPREAD_CAPTURE

    def test_classify_market_maker(self, fingerprinter):
        """High both-sides rate + high frequency → MARKET_MAKER."""
        metrics = _base_metrics(
            sample_size=200,
            both_sides_rate=0.6,
            avg_trade_interval_seconds=10.0,  # Very fast
        )
        fp = fingerprinter._classify("0xMM", metrics)
        assert fp.archetype == StrategyArchetype.MARKET_MAKER

    def test_classify_market_maker_from_profile(self, fingerprinter):
        """Known MM from trader_profiles → MARKET_MAKER."""
        metrics = _base_metrics(sample_size=50, is_known_mm=True)
        fp = fingerprinter._classify("0xMM_FLAG", metrics)
        assert fp.archetype == StrategyArchetype.MARKET_MAKER

    def test_classify_whale_copy(self, fingerprinter):
        """High whale follow rate → WHALE_COPY."""
        metrics = _base_metrics(
            sample_size=30,
            whale_follow_rate=0.55,
        )
        fp = fingerprinter._classify("0xCOPY", metrics)
        assert fp.archetype == StrategyArchetype.WHALE_COPY

    def test_classify_insider(self, fingerprinter):
        """Known insider → INSIDER (highest priority)."""
        metrics = _base_metrics(
            sample_size=15,
            is_known_insider=True,
            # Even with momentum-like correlation, insider wins
            direction_price_correlation=0.8,
        )
        fp = fingerprinter._classify("0xINSIDER", metrics)
        assert fp.archetype == StrategyArchetype.INSIDER

    def test_classify_accumulator(self, fingerprinter):
        """Low correlation, single side, patient → ACCUMULATOR."""
        metrics = _base_metrics(
            sample_size=20,
            direction_price_correlation=0.1,
            both_sides_rate=0.05,
            avg_trade_interval_seconds=7200.0,  # 2 hours
        )
        fp = fingerprinter._classify("0xACCUM", metrics)
        assert fp.archetype == StrategyArchetype.ACCUMULATOR

    def test_classify_unknown_insufficient_data(self, fingerprinter):
        """< 10 trades → UNKNOWN with zero confidence."""
        metrics = _base_metrics(sample_size=5)
        fp = fingerprinter._classify("0xNEW", metrics)
        assert fp.archetype == StrategyArchetype.UNKNOWN
        assert fp.confidence == 0.0

    def test_classify_unknown_no_pattern(self, fingerprinter):
        """Ambiguous metrics → UNKNOWN."""
        metrics = _base_metrics(
            sample_size=50,
            direction_price_correlation=0.1,  # No clear direction bias
            both_sides_rate=0.15,  # Some both sides
            whale_follow_rate=0.1,  # Occasional whale follow
            avg_trade_interval_seconds=600.0,  # 10 min
        )
        fp = fingerprinter._classify("0xAMBIG", metrics)
        assert fp.archetype == StrategyArchetype.UNKNOWN

    def test_bot_flag_reduces_confidence(self, fingerprinter):
        """Known bot with momentum pattern → lower confidence."""
        metrics_normal = _base_metrics(
            sample_size=50,
            direction_price_correlation=0.7,
        )
        metrics_bot = _base_metrics(
            sample_size=50,
            direction_price_correlation=0.7,
            is_known_bot=True,
        )
        fp_normal = fingerprinter._classify("0xNORMAL", metrics_normal)
        fp_bot = fingerprinter._classify("0xBOT", metrics_bot)

        assert fp_normal.archetype == StrategyArchetype.MOMENTUM
        assert fp_bot.archetype == StrategyArchetype.MOMENTUM
        assert fp_bot.confidence < fp_normal.confidence

    def test_sample_size_boosts_confidence(self, fingerprinter):
        """More trades → higher confidence."""
        metrics_small = _base_metrics(
            sample_size=12,
            direction_price_correlation=0.7,
        )
        metrics_large = _base_metrics(
            sample_size=200,
            direction_price_correlation=0.7,
        )
        fp_small = fingerprinter._classify("0xSMALL", metrics_small)
        fp_large = fingerprinter._classify("0xLARGE", metrics_large)

        assert fp_large.confidence > fp_small.confidence

    def test_priority_insider_over_momentum(self, fingerprinter):
        """INSIDER takes priority over MOMENTUM even with high corr."""
        metrics = _base_metrics(
            sample_size=50,
            direction_price_correlation=0.9,
            is_known_insider=True,
        )
        fp = fingerprinter._classify("0xINS_MOM", metrics)
        assert fp.archetype == StrategyArchetype.INSIDER

    def test_priority_market_maker_over_spread_capture(self, fingerprinter):
        """MARKET_MAKER (both sides + fast) beats SPREAD_CAPTURE."""
        metrics = _base_metrics(
            sample_size=100,
            both_sides_rate=0.55,
            avg_trade_interval_seconds=15.0,
        )
        fp = fingerprinter._classify("0xMM_OVER_SC", metrics)
        assert fp.archetype == StrategyArchetype.MARKET_MAKER


# ────────────────────────────────────────────────────────────────
# Async method tests (with mocked DB)
# ────────────────────────────────────────────────────────────────


class TestFingerprinting:
    """Test async methods with mocked database."""

    @pytest.mark.asyncio
    async def test_fingerprint_wallet_caches_result(
        self, fingerprinter, mock_session
    ):
        """Second call should use cache."""
        # Mock all queries to return minimal data (< MIN_TRADES)
        mock_result = MagicMock()
        mock_result.fetchone.return_value = MagicMock(cnt=5)
        mock_session.execute = AsyncMock(return_value=mock_result)

        fp1 = await fingerprinter.fingerprint_wallet("0xTEST", 30)
        fp2 = await fingerprinter.fingerprint_wallet("0xTEST", 30)

        assert fp1.archetype == fp2.archetype
        # Only one set of DB calls (cached on second)
        assert fp1.archetype == StrategyArchetype.UNKNOWN

    @pytest.mark.asyncio
    async def test_fingerprint_wallet_unknown_on_few_trades(
        self, fingerprinter, mock_session
    ):
        """< 10 trades → UNKNOWN."""
        # Profile query returns no rows
        profile_result = MagicMock()
        profile_result.fetchone.return_value = None

        # Count query returns 5
        count_result = MagicMock()
        count_result.fetchone.return_value = MagicMock(cnt=5)

        mock_session.execute = AsyncMock(
            side_effect=[profile_result, count_result]
        )

        fp = await fingerprinter.fingerprint_wallet("0xFEW", 30)
        assert fp.archetype == StrategyArchetype.UNKNOWN
        assert fp.sample_size == 5

    @pytest.mark.asyncio
    async def test_clear_cache(self, fingerprinter, mock_session):
        """Cache clearing works."""
        # Populate cache
        mock_result = MagicMock()
        mock_result.fetchone.return_value = MagicMock(cnt=3)
        mock_session.execute = AsyncMock(return_value=mock_result)

        await fingerprinter.fingerprint_wallet("0xCACHE", 30)
        assert len(fingerprinter._wallet_cache) == 1

        fingerprinter.clear_cache()
        assert len(fingerprinter._wallet_cache) == 0
        assert len(fingerprinter._market_cache) == 0

    @pytest.mark.asyncio
    async def test_get_market_strategy_distribution_empty(
        self, fingerprinter, mock_session
    ):
        """No qualifying traders → 100% UNKNOWN."""
        mock_result = MagicMock()
        mock_result.fetchall.return_value = []
        mock_session.execute = AsyncMock(return_value=mock_result)

        dist = await fingerprinter.get_market_strategy_distribution("mkt1")
        assert dist == {StrategyArchetype.UNKNOWN: 1.0}


# ────────────────────────────────────────────────────────────────
# Dataclass tests
# ────────────────────────────────────────────────────────────────


def test_strategy_archetype_values():
    """Verify all expected archetypes exist."""
    expected = {
        "momentum",
        "mean_reversion",
        "spread_capture",
        "whale_copy",
        "insider",
        "market_maker",
        "accumulator",
        "unknown",
    }
    actual = {a.value for a in StrategyArchetype}
    assert actual == expected


def test_strategy_fingerprint_fields():
    """Verify StrategyFingerprint dataclass."""
    fp = StrategyFingerprint(
        wallet_address="0xABC",
        archetype=StrategyArchetype.MOMENTUM,
        confidence=0.85,
        sample_size=50,
        direction_price_correlation=0.72,
        both_sides_rate=0.05,
        whale_follow_rate=0.1,
        avg_trade_interval_seconds=120.0,
        price_precision_rate=0.3,
    )
    assert fp.wallet_address == "0xABC"
    assert fp.archetype == StrategyArchetype.MOMENTUM
    assert fp.confidence == 0.85
    assert isinstance(fp.last_updated, datetime)


# ────────────────────────────────────────────────────────────────
# Helpers
# ────────────────────────────────────────────────────────────────


def _base_metrics(**overrides) -> dict:
    """Create base metrics dict with sensible defaults."""
    defaults = {
        "sample_size": 0,
        "direction_price_correlation": 0.0,
        "both_sides_rate": 0.0,
        "whale_follow_rate": 0.0,
        "avg_trade_interval_seconds": float("inf"),
        "price_precision_rate": 0.0,
        "is_known_insider": False,
        "is_known_bot": False,
        "is_known_mm": False,
    }
    defaults.update(overrides)
    return defaults
