"""
Whale Deception Scorer

Detects whales that deliberately trap followers by building visible positions,
attracting followers, then reversing to profit from follower liquidity.

Scoring approach:
1. Identify "reversals" — trades closed <24h with <5% return
2. Cross-reference with wallet_trades to detect followers during hold period
3. A "trap" = reversal where 2+ followers entered the same direction
4. deception_score = weighted combination of trap rate, frequency, severity

Bayesian shrinkage (BayesianEdgeCalibrator pattern):
- Low-sample whales shrink toward 0 (innocent until proven guilty)
- Minimum 5 closed trades for any non-zero score

Integration:
- WhaleQualityScorer calls get_deception_score() to apply penalty
- Scores cached for 1 hour (same TTL as WhaleQualityCache)
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Dict, List, Optional

from sqlalchemy import text

from polytrader.core.logging import get_logger
from polytrader.data.storage import get_database

logger = get_logger(__name__)


# ============================================================================
# Constants
# ============================================================================

# Reversal classification
REVERSAL_MAX_HOLD_HOURS = 24.0
REVERSAL_MAX_GAIN_PCT = 5.0  # return_pct uses percentage scale (4.8 = 4.8%)

# Trap classification
MIN_FOLLOWERS_FOR_TRAP = 2
FOLLOWER_SIDE = "buy"  # wallet_trades.side is lowercase

# Scoring thresholds
MIN_TRADES_FOR_SCORING = 5

# Bayesian shrinkage
PRIOR_DECEPTION_SCORE = 0.0  # Innocent until proven guilty
PRIOR_STRENGTH = 10.0  # Equivalent sample size for prior

# Scoring weights
WEIGHT_TRAP_RATE = 0.50  # How often reversals trap followers
WEIGHT_TRAP_FREQUENCY = 0.25  # Repeated pattern (capped at 10)
WEIGHT_FOLLOWER_SEVERITY = 0.25  # Dollar impact on followers

# Severity normalization: $10K+ follower exposure per trap = max severity
SEVERITY_CAP_USD = 10_000.0

# Cache TTL
CACHE_TTL_SECONDS = 3600  # 1 hour


# ============================================================================
# Data Classes
# ============================================================================


@dataclass
class WhaleDeceptionProfile:
    """Complete deception analysis for a single whale."""

    whale_address: str

    # Trade statistics
    total_completed_trades: int
    reversal_count: int
    reversal_rate: float  # reversal_count / total_completed_trades

    # Trap statistics
    trap_count: int
    trap_rate: float  # trap_count / total_completed_trades

    # Timing metrics
    avg_hold_before_reversal_hours: float

    # Follower impact
    avg_follower_count_per_trap: float
    avg_follower_usd_per_trap: float
    total_estimated_extraction_usd: float

    # Scores
    raw_deception_score: float  # Before Bayesian shrinkage (0.0-1.0)
    deception_score: float  # After shrinkage (0.0-1.0)
    confidence: float  # How much we trust the score (0.0-1.0)

    # Metadata
    last_updated: datetime


# ============================================================================
# Scorer
# ============================================================================


class WhaleDeceptionScorer:
    """Calculate deception scores for whale traders.

    Sync implementation (matches WhaleQualityScorer pattern).
    Uses get_database() singleton with session() context manager.
    """

    def __init__(self) -> None:
        self.db = get_database()

    def score_whale(
        self,
        whale_address: str,
        lookback_days: int = 90,
    ) -> WhaleDeceptionProfile:
        """Calculate deception score for a single whale.

        Args:
            whale_address: Wallet address.
            lookback_days: How far back to look for trades.

        Returns:
            WhaleDeceptionProfile with scores and metadata.
        """
        cutoff = datetime.now(timezone.utc) - timedelta(days=lookback_days)

        with self.db.session() as session:
            # Step 1: Get all closed trades for this whale
            trades = self._get_closed_trades(session, whale_address, cutoff)

            if len(trades) < MIN_TRADES_FOR_SCORING:
                return self._create_default_profile(whale_address)

            # Step 2: Classify reversals
            reversals = self._classify_reversals(trades)

            # Step 3: Detect traps (reversals with followers)
            traps = self._detect_traps(session, whale_address, reversals)

            # Step 4: Calculate scores
            return self._calculate_profile(
                whale_address=whale_address,
                total_trades=len(trades),
                reversals=reversals,
                traps=traps,
            )

    def score_all_tracked_whales(
        self,
        lookback_days: int = 90,
    ) -> List[WhaleDeceptionProfile]:
        """Score all whales with sufficient trade history.

        Returns:
            List of WhaleDeceptionProfile sorted by deception_score descending.
        """
        cutoff = datetime.now(timezone.utc) - timedelta(days=lookback_days)

        with self.db.session() as session:
            # Find whales with enough closed positions (derived from snapshots)
            # A position is "closed" if its last snapshot is >2h old
            query = text("""
                SELECT whale_address, COUNT(*) as trade_count
                FROM (
                    SELECT whale_address, market_id, outcome_id
                    FROM whale_position_snapshots
                    WHERE snapshot_timestamp >= :cutoff
                    GROUP BY whale_address, market_id, outcome_id
                    HAVING COUNT(*) >= 2
                       AND MAX(snapshot_timestamp) < NOW() - INTERVAL '2 hours'
                ) closed_positions
                GROUP BY whale_address
                HAVING COUNT(*) >= :min_trades
                ORDER BY COUNT(*) DESC
            """)
            rows = session.execute(query, {
                "cutoff": cutoff,
                "min_trades": MIN_TRADES_FOR_SCORING,
            }).fetchall()

        logger.info("scoring_all_whales", whale_count=len(rows))

        profiles = []
        for row in rows:
            try:
                profile = self.score_whale(row.whale_address, lookback_days)
                profiles.append(profile)
            except Exception as e:
                logger.warning(
                    "whale_scoring_failed",
                    whale_address=row.whale_address[:12],
                    error=str(e),
                )

        profiles.sort(key=lambda p: p.deception_score, reverse=True)
        return profiles

    def get_deception_score(self, whale_address: str) -> float:
        """Quick lookup: returns deception score or 0.0 if unknown.

        This is the integration point for WhaleQualityScorer.
        Uses cached scorer instance for performance.
        """
        try:
            profile = self.score_whale(whale_address)
            return profile.deception_score
        except Exception as e:
            logger.warning(
                "deception_score_lookup_failed",
                whale_address=whale_address[:12],
                error=str(e),
            )
            return 0.0  # Fail open

    # ========================================================================
    # Private Methods
    # ========================================================================

    def _get_closed_trades(
        self, session, whale_address: str, cutoff: datetime
    ) -> List[dict]:
        """Get closed trades for a whale since cutoff.

        Derives trades from whale_position_snapshots because
        whale_derived_trades has a bug: the API stops returning positions
        when whales exit (no shares=0 snapshot), so trades never get
        marked 'closed'. A position is 'closed' when its last snapshot
        is >2h old.
        """
        # Aggregate per position to get entry/exit timestamps
        agg_query = text("""
            SELECT market_id, outcome_id,
                   MIN(snapshot_timestamp) AS entry_timestamp,
                   MAX(snapshot_timestamp) AS exit_timestamp,
                   EXTRACT(EPOCH FROM (MAX(snapshot_timestamp) - MIN(snapshot_timestamp)))
                       / 3600.0 AS duration_hours,
                   COUNT(*) AS snap_count
            FROM whale_position_snapshots
            WHERE whale_address = :whale_address
              AND snapshot_timestamp >= :cutoff
            GROUP BY market_id, outcome_id
            HAVING COUNT(*) >= 2
               AND MAX(snapshot_timestamp) < NOW() - INTERVAL '2 hours'
        """)
        agg_rows = session.execute(agg_query, {
            "whale_address": whale_address,
            "cutoff": cutoff,
        }).fetchall()

        if not agg_rows:
            return []

        trades = []
        for r in agg_rows:
            dur = float(r.duration_hours) if r.duration_hours else 0

            # Fetch entry/exit values for return calculation
            entry_exit = session.execute(text("""
                SELECT e.position_value_usd AS entry_value, e.market_title,
                       x.position_value_usd AS exit_value
                FROM (SELECT position_value_usd, market_title
                      FROM whale_position_snapshots
                      WHERE whale_address = :addr AND market_id = :mid AND outcome_id = :oid
                      ORDER BY snapshot_timestamp ASC LIMIT 1) e,
                     (SELECT position_value_usd
                      FROM whale_position_snapshots
                      WHERE whale_address = :addr AND market_id = :mid AND outcome_id = :oid
                      ORDER BY snapshot_timestamp DESC LIMIT 1) x
            """), {"addr": whale_address, "mid": r.market_id, "oid": r.outcome_id}).fetchone()

            if not entry_exit:
                continue

            ev = float(entry_exit.entry_value) if entry_exit.entry_value else 0
            xv = float(entry_exit.exit_value) if entry_exit.exit_value else 0
            ret = ((xv - ev) / ev * 100.0) if ev > 0 else 0

            trades.append({
                "market_id": r.market_id,
                "outcome_id": r.outcome_id,
                "market_title": entry_exit.market_title,
                "entry_timestamp": r.entry_timestamp,
                "exit_timestamp": r.exit_timestamp,
                "duration_hours": dur,
                "return_pct": ret,
                "realized_pnl": xv - ev,
                "entry_value_usd": ev,
            })

        return trades

    def _classify_reversals(self, trades: List[dict]) -> List[dict]:
        """Classify which trades are reversals (quick exit, minimal gain)."""
        reversals = []
        for trade in trades:
            is_reversal = (
                trade["duration_hours"] <= REVERSAL_MAX_HOLD_HOURS
                and abs(trade["return_pct"]) <= REVERSAL_MAX_GAIN_PCT
            )
            if is_reversal:
                reversals.append(trade)
        return reversals

    def _detect_traps(
        self,
        session,
        whale_address: str,
        reversals: List[dict],
    ) -> List[dict]:
        """Detect which reversals trapped followers.

        A trap = reversal where >= MIN_FOLLOWERS_FOR_TRAP other wallets
        entered the same outcome during the whale's hold period.
        """
        if not reversals:
            return []

        # NOTE: Join on outcome_id only. whale_position_snapshots stores
        # market_id as hex while wallet_trades stores it as decimal.
        # outcome_id is decimal in both tables.
        follower_query = text("""
            SELECT
                COUNT(DISTINCT trader_address) as follower_count,
                COALESCE(SUM(size_usd), 0) as total_usd
            FROM wallet_trades
            WHERE outcome_id = :outcome_id
              AND side = :side
              AND timestamp > :entry_ts
              AND timestamp < :exit_ts
              AND trader_address != :whale_address
        """)

        traps = []
        for reversal in reversals:
            if reversal["exit_timestamp"] is None:
                continue

            result = session.execute(follower_query, {
                "outcome_id": reversal["outcome_id"],
                "side": FOLLOWER_SIDE,
                "entry_ts": reversal["entry_timestamp"],
                "exit_ts": reversal["exit_timestamp"],
                "whale_address": whale_address,
            }).fetchone()

            if result and int(result.follower_count) >= MIN_FOLLOWERS_FOR_TRAP:
                trap = {
                    **reversal,
                    "follower_count": int(result.follower_count),
                    "follower_total_usd": float(result.total_usd),
                }
                traps.append(trap)

        return traps

    def _calculate_profile(
        self,
        whale_address: str,
        total_trades: int,
        reversals: List[dict],
        traps: List[dict],
    ) -> WhaleDeceptionProfile:
        """Calculate the deception profile from classified trades."""

        reversal_count = len(reversals)
        trap_count = len(traps)
        reversal_rate = reversal_count / total_trades if total_trades > 0 else 0
        trap_rate = trap_count / total_trades if total_trades > 0 else 0

        # Timing
        reversal_holds = [r["duration_hours"] for r in reversals]
        avg_hold_reversal = (
            sum(reversal_holds) / len(reversal_holds) if reversal_holds else 0
        )

        # Follower impact
        trap_follower_counts = [t["follower_count"] for t in traps]
        trap_follower_usds = [t["follower_total_usd"] for t in traps]

        avg_follower_count = (
            sum(trap_follower_counts) / len(trap_follower_counts)
            if trap_follower_counts else 0
        )
        avg_follower_usd = (
            sum(trap_follower_usds) / len(trap_follower_usds)
            if trap_follower_usds else 0
        )
        total_extraction = sum(trap_follower_usds)

        # ---- Raw Score ----

        # Component 1: Trap rate (how often trades trap followers)
        trap_rate_component = min(1.0, trap_rate * 5.0)
        # Scale: 20%+ trap rate → 1.0

        # Component 2: Trap frequency (repeated behavior)
        trap_freq_component = min(1.0, trap_count / 10.0)
        # Scale: 10+ traps → 1.0

        # Component 3: Follower severity (dollar impact)
        severity_component = min(1.0, avg_follower_usd / SEVERITY_CAP_USD)
        # Scale: $10K+ avg follower exposure per trap → 1.0

        raw_score = (
            WEIGHT_TRAP_RATE * trap_rate_component
            + WEIGHT_TRAP_FREQUENCY * trap_freq_component
            + WEIGHT_FOLLOWER_SEVERITY * severity_component
        )
        raw_score = max(0.0, min(1.0, raw_score))

        # ---- Bayesian Shrinkage ----
        # Shrink toward prior based on sample size
        calibrated_score = self._bayesian_shrink(
            observed=raw_score,
            sample_size=total_trades,
        )

        # ---- Confidence ----
        confidence = self._calculate_confidence(total_trades, trap_count)

        return WhaleDeceptionProfile(
            whale_address=whale_address,
            total_completed_trades=total_trades,
            reversal_count=reversal_count,
            reversal_rate=reversal_rate,
            trap_count=trap_count,
            trap_rate=trap_rate,
            avg_hold_before_reversal_hours=avg_hold_reversal,
            avg_follower_count_per_trap=avg_follower_count,
            avg_follower_usd_per_trap=avg_follower_usd,
            total_estimated_extraction_usd=total_extraction,
            raw_deception_score=raw_score,
            deception_score=calibrated_score,
            confidence=confidence,
            last_updated=datetime.now(timezone.utc),
        )

    def _bayesian_shrink(
        self,
        observed: float,
        sample_size: int,
    ) -> float:
        """Apply Bayesian shrinkage toward prior (BayesianEdgeCalibrator pattern).

        Formula: calibrated = (observed * n + prior * strength) / (n + strength)

        With n=5 and strength=10: calibrated = observed * 0.33
        With n=20 and strength=10: calibrated = observed * 0.67
        With n=50 and strength=10: calibrated = observed * 0.83
        """
        total_weight = sample_size + PRIOR_STRENGTH
        if total_weight <= 0:
            return PRIOR_DECEPTION_SCORE

        calibrated = (
            observed * sample_size + PRIOR_DECEPTION_SCORE * PRIOR_STRENGTH
        ) / total_weight

        return max(0.0, min(1.0, calibrated))

    def _calculate_confidence(
        self,
        total_trades: int,
        trap_count: int,
    ) -> float:
        """Calculate confidence in the deception score.

        Low confidence = we don't have enough data to be sure.
        """
        if total_trades < MIN_TRADES_FOR_SCORING:
            return 0.0

        # Base confidence from sample size
        # 5 trades → 0.25, 10 → 0.50, 20 → 0.75, 40+ → 1.0
        sample_confidence = min(1.0, total_trades / 40.0)

        # Boost if traps are present (confirms the pattern)
        if trap_count >= 5:
            trap_confidence = 1.0
        elif trap_count >= 3:
            trap_confidence = 0.8
        elif trap_count >= 1:
            trap_confidence = 0.5
        else:
            trap_confidence = 0.3  # No traps → score is near 0, low confidence is fine

        return min(1.0, sample_confidence * trap_confidence)

    def _create_default_profile(
        self, whale_address: str
    ) -> WhaleDeceptionProfile:
        """Create default profile for whale with insufficient data."""
        return WhaleDeceptionProfile(
            whale_address=whale_address,
            total_completed_trades=0,
            reversal_count=0,
            reversal_rate=0.0,
            trap_count=0,
            trap_rate=0.0,
            avg_hold_before_reversal_hours=0.0,
            avg_follower_count_per_trap=0.0,
            avg_follower_usd_per_trap=0.0,
            total_estimated_extraction_usd=0.0,
            raw_deception_score=0.0,
            deception_score=0.0,
            confidence=0.0,
            last_updated=datetime.now(timezone.utc),
        )


# ============================================================================
# Cached Scorer (mirrors WhaleQualityCache pattern)
# ============================================================================


class WhaleDeceptionCache:
    """Cache deception scores to avoid recalculating every time.

    Scores cached for 1 hour (configurable).
    """

    def __init__(self, ttl_seconds: int = CACHE_TTL_SECONDS) -> None:
        self.cache: Dict[str, tuple[WhaleDeceptionProfile, datetime]] = {}
        self.ttl_seconds = ttl_seconds
        self.scorer = WhaleDeceptionScorer()

    def get_deception_score(
        self,
        whale_address: str,
        force_refresh: bool = False,
    ) -> float:
        """Get deception score from cache or calculate if expired.

        Returns:
            Deception score (0.0-1.0). Returns 0.0 on error (fail open).
        """
        try:
            profile = self.get_profile(whale_address, force_refresh)
            return profile.deception_score
        except Exception as e:
            logger.warning(
                "deception_cache_lookup_failed",
                whale_address=whale_address[:12],
                error=str(e),
            )
            return 0.0

    def get_profile(
        self,
        whale_address: str,
        force_refresh: bool = False,
    ) -> WhaleDeceptionProfile:
        """Get full deception profile from cache or calculate."""
        if not force_refresh and whale_address in self.cache:
            profile, cached_at = self.cache[whale_address]
            age = (datetime.now(timezone.utc) - cached_at).total_seconds()
            if age < self.ttl_seconds:
                return profile

        profile = self.scorer.score_whale(whale_address)
        self.cache[whale_address] = (profile, datetime.now(timezone.utc))
        return profile

    def clear_cache(self, whale_address: Optional[str] = None) -> None:
        """Clear cache for specific whale or all whales."""
        if whale_address:
            self.cache.pop(whale_address, None)
        else:
            self.cache.clear()


# ============================================================================
# Global Instance
# ============================================================================

_deception_cache: Optional[WhaleDeceptionCache] = None


def get_whale_deception_scorer() -> WhaleDeceptionCache:
    """Get global whale deception scorer with caching."""
    global _deception_cache
    if _deception_cache is None:
        _deception_cache = WhaleDeceptionCache(ttl_seconds=CACHE_TTL_SECONDS)
    return _deception_cache