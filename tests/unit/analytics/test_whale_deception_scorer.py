"""
Tests for WhaleDeceptionScorer scoring logic.

Tests the pure calculation functions without database access.
Uses mocked trade data to verify:
- Reversal classification
- Trap detection logic
- Deception score formula
- Bayesian shrinkage behavior
- Confidence calculation
- Edge cases (no trades, all reversals, single trade)
"""

import pytest
from datetime import datetime, timedelta, timezone
from unittest.mock import MagicMock, patch

from polytrader.analytics.factors.whale_deception_scorer import (
    WhaleDeceptionScorer,
    WhaleDeceptionProfile,
    WhaleDeceptionCache,
    REVERSAL_MAX_HOLD_HOURS,
    REVERSAL_MAX_GAIN_PCT,
    MIN_FOLLOWERS_FOR_TRAP,
    MIN_TRADES_FOR_SCORING,
    PRIOR_STRENGTH,
    WEIGHT_TRAP_RATE,
    WEIGHT_TRAP_FREQUENCY,
    WEIGHT_FOLLOWER_SEVERITY,
    SEVERITY_CAP_USD,
)


# ============================================================================
# Test Fixtures
# ============================================================================


def make_trade(
    duration_hours: float = 48.0,
    return_pct: float = 10.0,
    realized_pnl: float = 500.0,
    entry_value_usd: float = 5000.0,
    market_id: str = "market_1",
    outcome_id: str = "outcome_1",
    entry_offset_hours: float = 0.0,
) -> dict:
    """Create a mock closed trade."""
    entry = datetime(2026, 3, 1, 12, 0, tzinfo=timezone.utc) - timedelta(hours=entry_offset_hours)
    exit_ts = entry + timedelta(hours=duration_hours)
    return {
        "market_id": market_id,
        "outcome_id": outcome_id,
        "market_title": f"Test Market {market_id}",
        "entry_timestamp": entry,
        "exit_timestamp": exit_ts,
        "duration_hours": duration_hours,
        "return_pct": return_pct,
        "realized_pnl": realized_pnl,
        "entry_value_usd": entry_value_usd,
    }


def make_reversal(**kwargs) -> dict:
    """Create a trade that qualifies as a reversal."""
    defaults = {
        "duration_hours": 6.0,
        "return_pct": 2.0,
        "realized_pnl": 100.0,
    }
    defaults.update(kwargs)
    return make_trade(**defaults)


def make_normal_trade(**kwargs) -> dict:
    """Create a trade that does NOT qualify as a reversal."""
    defaults = {
        "duration_hours": 72.0,
        "return_pct": 15.0,
        "realized_pnl": 1500.0,
    }
    defaults.update(kwargs)
    return make_trade(**defaults)


# ============================================================================
# Test Reversal Classification
# ============================================================================


class TestReversalClassification:
    """Tests for _classify_reversals."""

    def setup_method(self):
        with patch("polytrader.analytics.factors.whale_deception_scorer.get_database"):
            self.scorer = WhaleDeceptionScorer()

    def test_short_hold_low_gain_is_reversal(self):
        """Trade <24h with <5% return is a reversal."""
        trades = [make_trade(duration_hours=6.0, return_pct=2.0)]
        reversals = self.scorer._classify_reversals(trades)
        assert len(reversals) == 1

    def test_long_hold_is_not_reversal(self):
        """Trade >24h is not a reversal even with low return."""
        trades = [make_trade(duration_hours=48.0, return_pct=1.0)]
        reversals = self.scorer._classify_reversals(trades)
        assert len(reversals) == 0

    def test_high_gain_is_not_reversal(self):
        """Trade with >5% return is not a reversal even if short."""
        trades = [make_trade(duration_hours=6.0, return_pct=8.0)]
        reversals = self.scorer._classify_reversals(trades)
        assert len(reversals) == 0

    def test_boundary_24h_is_reversal(self):
        """Trade at exactly 24h is still a reversal."""
        trades = [make_trade(duration_hours=24.0, return_pct=3.0)]
        reversals = self.scorer._classify_reversals(trades)
        assert len(reversals) == 1

    def test_boundary_5pct_is_reversal(self):
        """Trade at exactly 5% return is still a reversal."""
        trades = [make_trade(duration_hours=12.0, return_pct=5.0)]
        reversals = self.scorer._classify_reversals(trades)
        assert len(reversals) == 1

    def test_negative_return_is_reversal(self):
        """Trade with negative return (loss) under threshold is a reversal."""
        trades = [make_trade(duration_hours=8.0, return_pct=-3.0)]
        reversals = self.scorer._classify_reversals(trades)
        assert len(reversals) == 1

    def test_large_negative_return_is_not_reversal(self):
        """Trade with large loss (>5%) is not a reversal."""
        trades = [make_trade(duration_hours=8.0, return_pct=-10.0)]
        reversals = self.scorer._classify_reversals(trades)
        assert len(reversals) == 0

    def test_mixed_trades(self):
        """Correctly classifies mix of reversals and normal trades."""
        trades = [
            make_reversal(),  # reversal
            make_normal_trade(),  # not reversal
            make_reversal(duration_hours=12.0, return_pct=1.0),  # reversal
            make_trade(duration_hours=48.0, return_pct=20.0),  # not reversal
            make_reversal(duration_hours=2.0, return_pct=-1.0),  # reversal
        ]
        reversals = self.scorer._classify_reversals(trades)
        assert len(reversals) == 3

    def test_zero_duration_is_reversal(self):
        """Trade with 0 duration (immediate close) is a reversal."""
        trades = [make_trade(duration_hours=0.0, return_pct=0.0)]
        reversals = self.scorer._classify_reversals(trades)
        assert len(reversals) == 1


# ============================================================================
# Test Bayesian Shrinkage
# ============================================================================


class TestBayesianShrinkage:
    """Tests for _bayesian_shrink."""

    def setup_method(self):
        with patch("polytrader.analytics.factors.whale_deception_scorer.get_database"):
            self.scorer = WhaleDeceptionScorer()

    def test_small_sample_heavy_shrinkage(self):
        """With 5 trades and prior_strength=10, observed is heavily shrunk."""
        # calibrated = (0.8 * 5 + 0.0 * 10) / (5 + 10) = 4.0 / 15 ≈ 0.267
        result = self.scorer._bayesian_shrink(observed=0.8, sample_size=5)
        assert abs(result - 0.267) < 0.01

    def test_large_sample_less_shrinkage(self):
        """With 50 trades, observed dominates."""
        # calibrated = (0.8 * 50 + 0.0 * 10) / (50 + 10) = 40 / 60 ≈ 0.667
        result = self.scorer._bayesian_shrink(observed=0.8, sample_size=50)
        assert abs(result - 0.667) < 0.01

    def test_very_large_sample_minimal_shrinkage(self):
        """With 100+ trades, shrinkage is minimal."""
        # calibrated = (0.8 * 100 + 0.0 * 10) / (100 + 10) = 80 / 110 ≈ 0.727
        result = self.scorer._bayesian_shrink(observed=0.8, sample_size=100)
        assert result > 0.7

    def test_zero_observed_stays_zero(self):
        """If observed is 0.0, calibrated stays at 0.0 (prior is also 0.0)."""
        result = self.scorer._bayesian_shrink(observed=0.0, sample_size=50)
        assert result == 0.0

    def test_zero_sample_returns_prior(self):
        """With 0 trades, returns prior (0.0)."""
        result = self.scorer._bayesian_shrink(observed=0.5, sample_size=0)
        assert result == 0.0

    def test_result_clamped_to_01(self):
        """Result is always in [0, 1]."""
        result = self.scorer._bayesian_shrink(observed=1.5, sample_size=100)
        assert 0.0 <= result <= 1.0


# ============================================================================
# Test Confidence Calculation
# ============================================================================


class TestConfidenceCalculation:
    """Tests for _calculate_confidence."""

    def setup_method(self):
        with patch("polytrader.analytics.factors.whale_deception_scorer.get_database"):
            self.scorer = WhaleDeceptionScorer()

    def test_below_min_trades_zero_confidence(self):
        """Fewer than MIN_TRADES_FOR_SCORING → confidence = 0."""
        result = self.scorer._calculate_confidence(total_trades=3, trap_count=2)
        assert result == 0.0

    def test_many_trades_many_traps_high_confidence(self):
        """40+ trades with 5+ traps → confidence ≈ 1.0."""
        result = self.scorer._calculate_confidence(total_trades=50, trap_count=8)
        assert result == 1.0

    def test_few_trades_no_traps_low_confidence(self):
        """5 trades, no traps → low confidence."""
        result = self.scorer._calculate_confidence(total_trades=5, trap_count=0)
        # sample: 5/40 = 0.125, trap: 0.3 → 0.125 * 0.3 = 0.0375
        assert result < 0.1

    def test_moderate_trades_some_traps(self):
        """20 trades, 3 traps → moderate confidence."""
        result = self.scorer._calculate_confidence(total_trades=20, trap_count=3)
        # sample: 20/40 = 0.5, trap: 0.8 → 0.5 * 0.8 = 0.4
        assert abs(result - 0.4) < 0.01


# ============================================================================
# Test Score Calculation (Profile Building)
# ============================================================================


class TestProfileCalculation:
    """Tests for _calculate_profile."""

    def setup_method(self):
        with patch("polytrader.analytics.factors.whale_deception_scorer.get_database"):
            self.scorer = WhaleDeceptionScorer()

    def test_no_reversals_zero_score(self):
        """Whale with no reversals gets score 0."""
        profile = self.scorer._calculate_profile(
            whale_address="0xabc",
            total_trades=20,
            reversals=[],
            traps=[],
        )
        assert profile.raw_deception_score == 0.0
        assert profile.deception_score == 0.0
        assert profile.reversal_count == 0
        assert profile.trap_count == 0

    def test_reversals_without_traps_low_score(self):
        """Whale with reversals but no follower traps gets low score."""
        reversals = [make_reversal() for _ in range(5)]
        profile = self.scorer._calculate_profile(
            whale_address="0xabc",
            total_trades=20,
            reversals=reversals,
            traps=[],  # No traps — followers didn't pile in
        )
        # trap_rate=0, trap_count=0, severity=0 → raw_score = 0
        assert profile.raw_deception_score == 0.0
        assert profile.reversal_count == 5

    def test_high_trap_rate_high_score(self):
        """Whale with many traps gets high deception score."""
        reversals = [
            make_reversal(market_id=f"m{i}") for i in range(8)
        ]
        traps = [
            {**r, "follower_count": 5, "follower_total_usd": 15000.0}
            for r in reversals
        ]

        profile = self.scorer._calculate_profile(
            whale_address="0xabc",
            total_trades=20,
            reversals=reversals,
            traps=traps,
        )

        assert profile.trap_count == 8
        assert profile.trap_rate == 8 / 20
        assert profile.raw_deception_score > 0.5
        assert profile.deception_score > 0  # After shrinkage

    def test_single_trap_low_score_after_shrinkage(self):
        """Single trap event gives low score due to Bayesian shrinkage."""
        reversals = [make_reversal()]
        traps = [{**reversals[0], "follower_count": 3, "follower_total_usd": 5000.0}]

        profile = self.scorer._calculate_profile(
            whale_address="0xabc",
            total_trades=10,
            reversals=reversals,
            traps=traps,
        )

        # Raw score should be moderate, but shrinkage should reduce it
        assert profile.raw_deception_score > 0
        assert profile.deception_score < profile.raw_deception_score
        assert profile.confidence < 0.5

    def test_extraction_usd_accumulated(self):
        """Total extraction USD sums across all trap events."""
        reversals = [make_reversal(market_id=f"m{i}") for i in range(3)]
        traps = [
            {**reversals[0], "follower_count": 3, "follower_total_usd": 5000.0},
            {**reversals[1], "follower_count": 4, "follower_total_usd": 8000.0},
            {**reversals[2], "follower_count": 2, "follower_total_usd": 3000.0},
        ]

        profile = self.scorer._calculate_profile(
            whale_address="0xabc",
            total_trades=20,
            reversals=reversals,
            traps=traps,
        )

        assert profile.total_estimated_extraction_usd == 16000.0
        assert abs(profile.avg_follower_usd_per_trap - 16000.0 / 3) < 0.01

    def test_avg_hold_reversal_hours(self):
        """Average hold time calculated correctly for reversals."""
        reversals = [
            make_reversal(duration_hours=4.0),
            make_reversal(duration_hours=8.0),
            make_reversal(duration_hours=12.0),
        ]

        profile = self.scorer._calculate_profile(
            whale_address="0xabc",
            total_trades=10,
            reversals=reversals,
            traps=[],
        )

        assert abs(profile.avg_hold_before_reversal_hours - 8.0) < 0.01


# ============================================================================
# Test Default Profile
# ============================================================================


class TestDefaultProfile:
    """Tests for _create_default_profile."""

    def setup_method(self):
        with patch("polytrader.analytics.factors.whale_deception_scorer.get_database"):
            self.scorer = WhaleDeceptionScorer()

    def test_default_profile_is_zero(self):
        """Default profile has zero scores across the board."""
        profile = self.scorer._create_default_profile("0xabc")

        assert profile.whale_address == "0xabc"
        assert profile.deception_score == 0.0
        assert profile.raw_deception_score == 0.0
        assert profile.confidence == 0.0
        assert profile.total_completed_trades == 0
        assert profile.trap_count == 0


# ============================================================================
# Test Cache
# ============================================================================


class TestWhaleDeceptionCache:
    """Tests for WhaleDeceptionCache."""

    def test_cache_returns_zero_on_error(self):
        """Cache returns 0.0 on any error (fail open)."""
        with patch("polytrader.analytics.factors.whale_deception_scorer.get_database"):
            cache = WhaleDeceptionCache(ttl_seconds=60)

        # Mock the scorer to raise
        cache.scorer.score_whale = MagicMock(side_effect=Exception("DB down"))
        score = cache.get_deception_score("0xabc")
        assert score == 0.0

    def test_cache_ttl_respected(self):
        """Cached value returned within TTL."""
        with patch("polytrader.analytics.factors.whale_deception_scorer.get_database"):
            cache = WhaleDeceptionCache(ttl_seconds=3600)

        profile = WhaleDeceptionProfile(
            whale_address="0xabc",
            total_completed_trades=20,
            reversal_count=5,
            reversal_rate=0.25,
            trap_count=3,
            trap_rate=0.15,
            avg_hold_before_reversal_hours=6.0,
            avg_follower_count_per_trap=4.0,
            avg_follower_usd_per_trap=8000.0,
            total_estimated_extraction_usd=24000.0,
            raw_deception_score=0.6,
            deception_score=0.4,
            confidence=0.7,
            last_updated=datetime.now(timezone.utc),
        )

        # Pre-populate cache
        cache.cache["0xabc"] = (profile, datetime.now(timezone.utc))

        # Should return cached value without calling scorer
        cache.scorer.score_whale = MagicMock(side_effect=Exception("Should not be called"))
        result = cache.get_deception_score("0xabc")
        assert result == 0.4

    def test_cache_clear_specific(self):
        """Clear cache for specific whale."""
        with patch("polytrader.analytics.factors.whale_deception_scorer.get_database"):
            cache = WhaleDeceptionCache(ttl_seconds=3600)

        cache.cache["0xabc"] = (MagicMock(), datetime.now(timezone.utc))
        cache.cache["0xdef"] = (MagicMock(), datetime.now(timezone.utc))

        cache.clear_cache("0xabc")
        assert "0xabc" not in cache.cache
        assert "0xdef" in cache.cache

    def test_cache_clear_all(self):
        """Clear entire cache."""
        with patch("polytrader.analytics.factors.whale_deception_scorer.get_database"):
            cache = WhaleDeceptionCache(ttl_seconds=3600)

        cache.cache["0xabc"] = (MagicMock(), datetime.now(timezone.utc))
        cache.cache["0xdef"] = (MagicMock(), datetime.now(timezone.utc))

        cache.clear_cache()
        assert len(cache.cache) == 0


# ============================================================================
# Test Scoring Formula Invariants
# ============================================================================


class TestScoringInvariants:
    """Tests for mathematical properties of the scoring formula."""

    def setup_method(self):
        with patch("polytrader.analytics.factors.whale_deception_scorer.get_database"):
            self.scorer = WhaleDeceptionScorer()

    def test_score_always_in_01_range(self):
        """Deception score is always between 0 and 1."""
        test_cases = [
            (0, [], []),
            (5, [], []),
            (100, [make_reversal()] * 50, []),
            (10, [make_reversal()], [{**make_reversal(), "follower_count": 100, "follower_total_usd": 1_000_000}]),
        ]
        for total_trades, reversals, traps in test_cases:
            if total_trades == 0:
                continue
            profile = self.scorer._calculate_profile("0x", total_trades, reversals, traps)
            assert 0.0 <= profile.raw_deception_score <= 1.0, f"Raw score out of range: {profile.raw_deception_score}"
            assert 0.0 <= profile.deception_score <= 1.0, f"Score out of range: {profile.deception_score}"

    def test_more_traps_higher_score(self):
        """More trap events should increase deception score monotonically."""
        scores = []
        for n_traps in [1, 3, 5, 8]:
            reversals = [make_reversal(market_id=f"m{i}") for i in range(n_traps)]
            traps = [
                {**r, "follower_count": 3, "follower_total_usd": 5000.0}
                for r in reversals
            ]
            profile = self.scorer._calculate_profile(
                "0x", total_trades=20, reversals=reversals, traps=traps,
            )
            scores.append(profile.raw_deception_score)

        for i in range(1, len(scores)):
            assert scores[i] >= scores[i - 1], f"Score not monotonically increasing: {scores}"

    def test_shrinkage_reduces_score(self):
        """Bayesian shrinkage always reduces score (prior is 0)."""
        for sample_size in [5, 10, 20, 50]:
            raw = 0.8
            shrunk = self.scorer._bayesian_shrink(observed=raw, sample_size=sample_size)
            assert shrunk <= raw, f"Shrinkage increased score: raw={raw}, shrunk={shrunk}, n={sample_size}"

    def test_weights_sum_to_one(self):
        """Scoring weights sum to 1.0."""
        total = WEIGHT_TRAP_RATE + WEIGHT_TRAP_FREQUENCY + WEIGHT_FOLLOWER_SEVERITY
        assert abs(total - 1.0) < 1e-6