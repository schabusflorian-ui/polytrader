"""
Dynamic Whale Quality Scoring System

Professional-grade whale quality evaluation that weights recent performance,
risk-adjusted returns, market expertise, and trading skill.

This is Phase 1 of the Agent 4 enhancement roadmap.
Expected impact: +30% alpha by filtering noise and focusing on high-quality signals.
"""

from datetime import datetime, timedelta, timezone
from typing import Dict, List, Optional
from decimal import Decimal
from dataclasses import dataclass
import numpy as np
from sqlalchemy import select, and_
from polytrader.core.logging import get_logger
from polytrader.data.storage import get_database

logger = get_logger(__name__)


@dataclass
class WhaleQualityMetrics:
    """Detailed quality metrics for a whale trader."""
    
    whale_address: str
    overall_quality_score: float  # 0-1, higher is better
    
    # Component scores (0-1 each)
    recent_win_rate_score: float  # 30% weight
    sharpe_ratio_score: float     # 25% weight
    market_expertise_score: float # 20% weight
    conviction_score: float       # 15% weight
    timing_accuracy_score: float  # 10% weight
    
    # Raw metrics
    win_rate_30d: float
    win_rate_90d: float
    sharpe_ratio: float
    total_trades: int
    profitable_trades: int
    avg_position_size: Decimal
    recent_pnl_30d: Decimal
    recent_pnl_90d: Decimal
    
    # Tier classification
    tier: str  # "god", "elite", "strong", "average", "cold", "noise"
    
    # Metadata
    calculated_at: datetime
    lookback_days: int


class WhaleQualityScorer:
    """
    Calculate dynamic quality scores for whale traders.
    
    Not all whales are equal. This system weights:
    - Recent performance (30%) - Are they hot or cold right now?
    - Sharpe ratio (25%) - Risk-adjusted returns matter
    - Market expertise (20%) - Track record in specific categories
    - Conviction (15%) - Position sizing relative to portfolio
    - Timing (10%) - Entry/exit timing skill
    
    Usage:
        scorer = WhaleQualityScorer()
        quality = scorer.calculate_quality_score("0x1234...")
        
        if quality.overall_quality_score > 0.7:
            # High quality - follow this whale!
        elif quality.overall_quality_score < 0.3:
            # Low quality - ignore or reduce weight
    """
    
    def __init__(self):
        """Initialize the quality scorer."""
        self.db = get_database()

    def batch_calculate_quality_scores(
        self,
        whale_addresses: List[str],
        market_category: Optional[str] = None,
    ) -> Dict[str, WhaleQualityMetrics]:
        """Calculate quality scores for multiple whales using batch DB queries.

        Instead of N x 3-5 sequential queries, does 2-3 batch queries total.
        Reuses existing pure-Python scoring methods for identical results.

        Returns dict keyed by whale_address -> WhaleQualityMetrics.
        """
        if not whale_addresses:
            return {}

        # Batch fetch: 1 query for 90d trades
        trades_90d_map = self._batch_get_whale_trades(whale_addresses, days=90)

        # Only fetch 30d for whales that have 90d data (93.8% don't)
        whales_with_trades = [a for a in whale_addresses if trades_90d_map.get(a)]
        trades_30d_map = (
            self._batch_get_whale_trades(whales_with_trades, days=30)
            if whales_with_trades
            else {}
        )

        # Batch fetch category performance (1 query)
        category_perf_map = self._batch_get_category_performance(whale_addresses)

        # Compute scores in Python (no more DB calls per whale except deception)
        results: Dict[str, WhaleQualityMetrics] = {}
        for address in whale_addresses:
            trades_90d = trades_90d_map.get(address, [])

            if not trades_90d:
                results[address] = self._create_default_metrics(address, 90)
                continue

            trades_30d = trades_30d_map.get(address, [])

            # Reuse existing computation methods (pure Python, no DB)
            win_rate_score = self._calculate_win_rate_score(trades_30d, trades_90d)
            sharpe_score = self._calculate_sharpe_score(trades_90d)

            # Category expertise from pre-fetched data
            if market_category and address in category_perf_map:
                cat_wr = category_perf_map[address].get("win_rate", 0.5)
                if cat_wr >= 0.65:
                    expertise_score = 1.0
                elif cat_wr >= 0.55:
                    expertise_score = 0.7
                elif cat_wr >= 0.45:
                    expertise_score = 0.5
                else:
                    expertise_score = 0.2
            elif not market_category:
                expertise_score = 0.5
            else:
                expertise_score = 0.3

            conviction_score = self._calculate_conviction_score(trades_90d)
            timing_score = self._calculate_timing_score(trades_90d)

            overall_score = (
                0.30 * win_rate_score
                + 0.25 * sharpe_score
                + 0.20 * expertise_score
                + 0.15 * conviction_score
                + 0.10 * timing_score
            )

            # Deception penalty (uses WhaleDeceptionCache — already cached 1h TTL)
            DECEPTION_FLOOR = 0.35
            deception_penalty = self._get_deception_penalty(address)
            if deception_penalty > 0:
                overall_score = max(
                    DECEPTION_FLOOR, overall_score * (1.0 - deception_penalty)
                )

            # Raw metrics
            win_rate_30d = self._calculate_win_rate(trades_30d)
            win_rate_90d_val = self._calculate_win_rate(trades_90d)
            sharpe_ratio = self._calculate_sharpe_ratio(trades_90d)
            tier = self._assign_tier(overall_score, win_rate_90d_val, sharpe_ratio)

            if deception_penalty > 0.56:
                tier = "noise"

            results[address] = WhaleQualityMetrics(
                whale_address=address,
                overall_quality_score=overall_score,
                recent_win_rate_score=win_rate_score,
                sharpe_ratio_score=sharpe_score,
                market_expertise_score=expertise_score,
                conviction_score=conviction_score,
                timing_accuracy_score=timing_score,
                win_rate_30d=win_rate_30d,
                win_rate_90d=win_rate_90d_val,
                sharpe_ratio=sharpe_ratio,
                total_trades=len(trades_90d),
                profitable_trades=sum(1 for t in trades_90d if t["pnl"] > 0),
                avg_position_size=self._calculate_avg_position_size(trades_90d),
                recent_pnl_30d=Decimal(str(sum(t["pnl"] for t in trades_30d))),
                recent_pnl_90d=Decimal(str(sum(t["pnl"] for t in trades_90d))),
                tier=tier,
                calculated_at=datetime.now(timezone.utc),
                lookback_days=90,
            )

        logger.info(
            "batch_quality_scores_computed",
            total=len(whale_addresses),
            with_trades=len(whales_with_trades),
            defaults=len(whale_addresses) - len(whales_with_trades),
        )

        return results

    def calculate_quality_score(
        self,
        whale_address: str,
        lookback_days: int = 90,
        market_category: Optional[str] = None,
        use_extended_recency: bool = False
    ) -> WhaleQualityMetrics:
        """
        Calculate comprehensive quality score for a whale.

        Args:
            whale_address: Wallet address of the whale
            lookback_days: How far back to look (default 90 days)
            market_category: Optional category for expertise matching
            use_extended_recency: Use longer recency windows for seasonal traders
                                  (45d/120d instead of 30d/90d)

        Returns:
            WhaleQualityMetrics with all scores and metadata
        """
        # Get whale trading history
        # Extended recency for known whales who trade seasonally
        if use_extended_recency:
            trades_all = self._get_whale_trades(whale_address, days=120)
            trades_recent = self._get_whale_trades(whale_address, days=45)
            # Use extended windows for calculations
            trades_90d = trades_all
            trades_30d = trades_recent
        else:
            trades_90d = self._get_whale_trades(whale_address, days=90)
            trades_30d = self._get_whale_trades(whale_address, days=30)
        
        if not trades_90d:
            logger.warning(f"No trades found for whale {whale_address[:10]}...")
            return self._create_default_metrics(whale_address, lookback_days)
        
        # Calculate component scores
        win_rate_score = self._calculate_win_rate_score(trades_30d, trades_90d)
        sharpe_score = self._calculate_sharpe_score(trades_90d)
        expertise_score = self._calculate_expertise_score(
            whale_address, market_category
        )
        conviction_score = self._calculate_conviction_score(trades_90d)
        timing_score = self._calculate_timing_score(trades_90d)
        
        # Weighted average (weights sum to 1.0)
        overall_score = (
            0.30 * win_rate_score +      # Recent performance is most important
            0.25 * sharpe_score +         # Risk-adjusted returns
            0.20 * expertise_score +      # Market-specific track record
            0.15 * conviction_score +     # Position sizing discipline
            0.10 * timing_score           # Entry/exit timing skill
        )

        # Apply deception penalty (reduces score for whales that trap followers).
        # Floor at 0.35 so deception alone can't completely zero out quality
        # — prevents gate massacre when most whales have moderate deception.
        DECEPTION_FLOOR = 0.35
        deception_penalty = self._get_deception_penalty(whale_address)
        if deception_penalty > 0:
            overall_score = max(DECEPTION_FLOOR, overall_score * (1.0 - deception_penalty))
            logger.debug(
                "deception_penalty_applied",
                whale=whale_address[:12],
                penalty=deception_penalty,
                adjusted_score=overall_score,
            )

        # Calculate raw metrics
        win_rate_30d = self._calculate_win_rate(trades_30d)
        win_rate_90d = self._calculate_win_rate(trades_90d)
        sharpe_ratio = self._calculate_sharpe_ratio(trades_90d)
        total_trades = len(trades_90d)
        profitable_trades = sum(1 for t in trades_90d if t['pnl'] > 0)
        avg_position_size = self._calculate_avg_position_size(trades_90d)
        recent_pnl_30d = sum(t['pnl'] for t in trades_30d)
        recent_pnl_90d = sum(t['pnl'] for t in trades_90d)
        
        # Assign tier
        tier = self._assign_tier(overall_score, win_rate_90d, sharpe_ratio)

        # Force "noise" tier for highly deceptive whales regardless of quality
        if deception_penalty > 0.56:  # deception_score > 0.7 * 0.8 cap = 0.56
            tier = "noise"
            logger.warning(
                "whale_tier_forced_to_noise_by_deception",
                whale=whale_address[:12],
                deception_penalty=deception_penalty,
            )

        return WhaleQualityMetrics(
            whale_address=whale_address,
            overall_quality_score=overall_score,
            recent_win_rate_score=win_rate_score,
            sharpe_ratio_score=sharpe_score,
            market_expertise_score=expertise_score,
            conviction_score=conviction_score,
            timing_accuracy_score=timing_score,
            win_rate_30d=win_rate_30d,
            win_rate_90d=win_rate_90d,
            sharpe_ratio=sharpe_ratio,
            total_trades=total_trades,
            profitable_trades=profitable_trades,
            avg_position_size=avg_position_size,
            recent_pnl_30d=recent_pnl_30d,
            recent_pnl_90d=recent_pnl_90d,
            tier=tier,
            calculated_at=datetime.now(timezone.utc),
            lookback_days=lookback_days
        )
    
    def _calculate_win_rate_score(
        self,
        trades_30d: List[Dict],
        trades_90d: List[Dict]
    ) -> float:
        """
        Calculate win rate score with recency bias.
        
        Recent performance (30d) weighted 60%, older (60d prior) weighted 40%.
        """
        if not trades_90d:
            return 0.0
        
        win_rate_30d = self._calculate_win_rate(trades_30d)
        win_rate_90d = self._calculate_win_rate(trades_90d)
        
        # Recency-weighted blend
        blended_win_rate = 0.6 * win_rate_30d + 0.4 * win_rate_90d
        
        # Normalize: 50% = 0.5, 70% = 1.0, 30% = 0.0
        # Linear scaling between 30% and 70%
        if blended_win_rate >= 0.70:
            score = 1.0
        elif blended_win_rate <= 0.30:
            score = 0.0
        else:
            # Linear interpolation
            score = (blended_win_rate - 0.30) / 0.40
        
        # Adaptive bootstrap: reduce penalty for strong performers with limited data
        if len(trades_30d) < 5:
            if len(trades_30d) >= 3 and win_rate_30d >= 0.80:
                # Strong performer with limited data - reduce penalty
                score *= 0.85  # Only 15% penalty instead of 30%
            elif len(trades_30d) >= 2 and win_rate_30d >= 0.90:
                # Very strong with minimal data - light penalty
                score *= 0.90  # Only 10% penalty
            else:
                score *= 0.7  # Original 30% penalty

        return max(0.0, min(1.0, score))
    
    def _calculate_sharpe_score(self, trades: List[Dict]) -> float:
        """
        Calculate Sharpe ratio score.
        
        Sharpe > 2.0 is excellent, < 0.5 is poor.
        """
        sharpe = self._calculate_sharpe_ratio(trades)
        
        # Normalize: Sharpe 0.5 = 0.0, Sharpe 2.0 = 1.0
        if sharpe >= 2.0:
            score = 1.0
        elif sharpe <= 0.5:
            score = 0.0
        else:
            score = (sharpe - 0.5) / 1.5
        
        return max(0.0, min(1.0, score))
    
    def _calculate_expertise_score(
        self,
        whale_address: str,
        market_category: Optional[str]
    ) -> float:
        """
        Calculate market-specific expertise score.
        
        If market_category provided, weight whale's historical performance
        in that category.
        """
        if not market_category:
            # No category specified, use overall performance
            return 0.5  # Neutral
        
        # Get whale's performance by category
        category_performance = self._get_category_performance(
            whale_address, market_category
        )
        
        if not category_performance:
            # No history in this category
            return 0.3  # Penalty for lack of expertise
        
        # Score based on category-specific win rate
        category_win_rate = category_performance.get('win_rate', 0.5)
        
        if category_win_rate >= 0.65:
            score = 1.0  # Expert in this category
        elif category_win_rate >= 0.55:
            score = 0.7  # Good in this category
        elif category_win_rate >= 0.45:
            score = 0.5  # Average
        else:
            score = 0.2  # Poor in this category
        
        return score
    
    def _calculate_conviction_score(self, trades: List[Dict]) -> float:
        """
        Calculate conviction score based on position sizing.
        
        Larger positions (relative to whale's portfolio) indicate conviction.
        Consistent sizing indicates discipline.
        """
        if not trades:
            return 0.0
        
        # Calculate position sizes
        position_sizes = [abs(t['size']) for t in trades]
        avg_size = np.mean(position_sizes)
        std_size = np.std(position_sizes)
        
        # Coefficient of variation (consistency)
        if avg_size > 0:
            cv = std_size / avg_size
        else:
            cv = 0.0
        
        # Lower CV = more consistent = better
        # CV < 0.3 is excellent, CV > 1.0 is erratic
        if cv <= 0.3:
            consistency_score = 1.0
        elif cv >= 1.0:
            consistency_score = 0.3
        else:
            consistency_score = 1.0 - (cv - 0.3) / 0.7
        
        # Average size score (normalized)
        # Larger positions indicate more conviction
        # Assuming $1k-$100k range
        if avg_size >= 50000:
            size_score = 1.0
        elif avg_size >= 10000:
            size_score = 0.7
        elif avg_size >= 1000:
            size_score = 0.4
        else:
            size_score = 0.2
        
        # Blend: 60% consistency, 40% size
        score = 0.6 * consistency_score + 0.4 * size_score
        
        return max(0.0, min(1.0, score))
    
    def _calculate_timing_score(self, trades: List[Dict]) -> float:
        """
        Calculate timing accuracy score.
        
        Good timing = enter early, exit at profit, minimize time in losses.
        """
        if not trades:
            return 0.0
        
        # Calculate average hold time for winners vs losers
        winning_trades = [t for t in trades if t['pnl'] > 0]
        losing_trades = [t for t in trades if t['pnl'] < 0]
        
        if not winning_trades:
            return 0.2  # Poor timing if no winners
        
        # Average time to profit
        avg_win_time = np.mean([t.get('duration_hours', 24) for t in winning_trades])
        
        if losing_trades:
            avg_loss_time = np.mean([t.get('duration_hours', 24) for t in losing_trades])
        else:
            avg_loss_time = avg_win_time * 2  # Assume losses held longer
        
        # Good timing: Quick wins, cut losses fast
        # If losses held 2x longer than wins, that's normal
        # If losses held less than wins, that's excellent (cut losses fast)
        timing_ratio = avg_loss_time / avg_win_time if avg_win_time > 0 else 1.0
        
        if timing_ratio <= 0.8:
            score = 1.0  # Excellent - cuts losses faster than takes profits
        elif timing_ratio <= 1.5:
            score = 0.7  # Good
        elif timing_ratio <= 2.5:
            score = 0.5  # Average
        else:
            score = 0.3  # Poor - holds losers too long
        
        return max(0.0, min(1.0, score))
    
    def _assign_tier(
        self,
        overall_score: float,
        win_rate: float,
        sharpe: float
    ) -> str:
        """
        Assign tier classification based on metrics.

        Uses disjunctive-weighted logic: if 2 of 3 metrics are close to threshold,
        allows tier upgrade. This prevents edge cases like 0.84 score + 65% WR
        + 2.4 Sharpe from being classified as "strong" instead of "elite".

        Tiers:
        - god: 0.85+, 65%+ WR, 2.5+ Sharpe (Theo4/GCR level)
        - elite: 0.70+, 60%+ WR, 2.0+ Sharpe (or near-miss god)
        - strong: 0.55+, 55%+ WR, 1.5+ Sharpe (or near-miss elite)
        - average: 0.40+, 50%+ WR, 1.0+ Sharpe
        - cold: 0.25+, <50% WR or <1.0 Sharpe
        - noise: <0.25, losing money
        """
        # Strict "god" tier - must meet all criteria
        if overall_score >= 0.85 and win_rate >= 0.65 and sharpe >= 2.5:
            return "god"

        # Near-miss god → elite (2 of 3 metrics meet god threshold)
        god_metrics_met = sum([
            overall_score >= 0.85,
            win_rate >= 0.65,
            sharpe >= 2.5
        ])
        if god_metrics_met >= 2 and overall_score >= 0.80:
            return "elite"

        # Standard elite
        if overall_score >= 0.70 and win_rate >= 0.60 and sharpe >= 2.0:
            return "elite"

        # Near-miss elite → strong (very high score + decent WR)
        if overall_score >= 0.75 and win_rate >= 0.58:
            return "elite"

        # Near-miss elite → strong (2 of 3 metrics meet elite threshold)
        elite_metrics_met = sum([
            overall_score >= 0.70,
            win_rate >= 0.60,
            sharpe >= 2.0
        ])
        if elite_metrics_met >= 2 and overall_score >= 0.60:
            return "strong"

        # Standard strong
        if overall_score >= 0.55 and win_rate >= 0.55 and sharpe >= 1.5:
            return "strong"

        # Near-miss strong (high score + decent WR even with lower Sharpe)
        if overall_score >= 0.60 and win_rate >= 0.55:
            return "strong"

        # Standard average
        if overall_score >= 0.40 and win_rate >= 0.50 and sharpe >= 1.0:
            return "average"

        # Near-miss average (decent score + positive edge)
        if overall_score >= 0.35 and win_rate >= 0.52:
            return "average"

        # Cold: below average but not losing
        if overall_score >= 0.25:
            return "cold"

        # Noise: losing money or very poor performance
        return "noise"
    
    def _get_deception_penalty(self, whale_address: str) -> float:
        """Get deception-based penalty for a whale.

        Uses WhaleDeceptionCache to look up pre-computed deception score.
        Penalty = deception_score * 0.8 (capped so quality is never fully zeroed).

        Returns 0.0 on any error (fail open — don't penalize if scorer unavailable).
        """
        try:
            from polytrader.analytics.factors.whale_deception_scorer import (
                get_whale_deception_scorer,
            )

            scorer = get_whale_deception_scorer()
            deception_score = scorer.get_deception_score(whale_address)

            # Cap at 0.8 to never fully zero out quality
            return min(0.8, deception_score * 0.8)
        except Exception as e:
            logger.debug(
                "deception_penalty_unavailable",
                whale=whale_address[:12],
                error=str(e),
            )
            return 0.0

    def _get_whale_trades(
        self,
        whale_address: str,
        days: int
    ) -> List[Dict]:
        """Get whale's DERIVED trades from database for lookback period.

        Uses whale_derived_trades table (populated by WhaleTradeDeriver) instead of
        raw position snapshots. This provides accurate:
        - Win rate from resolved trades (not unrealized P&L)
        - Actual hold duration (not hardcoded 24h)
        - Realized P&L (not unrealized)

        Falls back to snapshot-based approximation if no derived trades exist.
        """
        try:
            cutoff_date = datetime.now(timezone.utc) - timedelta(days=days)

            with self.db.session() as session:
                from sqlalchemy import text

                # First, try to get derived trades (preferred)
                derived_query = text("""
                    SELECT
                        entry_timestamp,
                        exit_timestamp,
                        trade_status,
                        entry_shares,
                        entry_value_usd,
                        exit_value_usd,
                        realized_pnl,
                        duration_hours
                    FROM whale_derived_trades
                    WHERE whale_address = :whale_address
                      AND entry_timestamp >= :cutoff_date
                    ORDER BY entry_timestamp DESC
                """)

                result = session.execute(derived_query, {
                    "whale_address": whale_address,
                    "cutoff_date": cutoff_date
                })
                rows = result.fetchall()

                if rows:
                    # Use derived trades
                    trades = []
                    for row in rows:
                        # Use realized P&L for closed trades, estimate for open
                        if row.trade_status == 'closed' and row.realized_pnl is not None:
                            pnl = float(row.realized_pnl)
                            duration = float(row.duration_hours) if row.duration_hours else 24
                        else:
                            # Open trade - use entry value as size, no P&L yet
                            pnl = 0
                            # Calculate current duration for open trades
                            duration = (datetime.now(timezone.utc) - row.entry_timestamp).total_seconds() / 3600

                        trades.append({
                            "size": float(row.entry_value_usd) if row.entry_value_usd else 0,
                            "pnl": pnl,
                            "duration_hours": duration,
                            "timestamp": row.entry_timestamp,
                            "is_closed": row.trade_status == 'closed',
                        })

                    logger.debug(
                        f"Using {len(trades)} derived trades for {whale_address[:10]}..."
                    )
                    return trades

                # Fallback: Use position snapshots (legacy behavior)
                logger.debug(
                    f"No derived trades for {whale_address[:10]}..., falling back to snapshots"
                )

                snapshot_query = text("""
                    SELECT snapshot_timestamp, shares, unrealized_pnl
                    FROM whale_position_snapshots
                    WHERE whale_address = :whale_address
                      AND snapshot_timestamp >= :cutoff_date
                """)
                result = session.execute(snapshot_query, {
                    "whale_address": whale_address,
                    "cutoff_date": cutoff_date
                })
                rows = result.fetchall()
                trades = [
                    {
                        "size": float(row.shares) if row.shares else 0,
                        "pnl": float(row.unrealized_pnl) if row.unrealized_pnl else 0,
                        "duration_hours": 24,  # Hardcoded fallback
                        "timestamp": row.snapshot_timestamp,
                        "is_closed": False,  # Unknown from snapshots
                    }
                    for row in rows
                ]
                return trades

        except Exception as e:
            logger.error(f"Error fetching whale trades: {e}")
            return []

    def _batch_get_whale_trades(
        self,
        whale_addresses: List[str],
        days: int,
    ) -> Dict[str, List[Dict]]:
        """Batch-fetch derived trades for multiple whales in a single query.

        Returns dict keyed by whale_address -> list of trade dicts.
        Addresses with no trades get empty lists.
        """
        if not whale_addresses:
            return {}

        cutoff_date = datetime.now(timezone.utc) - timedelta(days=days)
        result_map: Dict[str, List[Dict]] = {addr: [] for addr in whale_addresses}

        try:
            with self.db.session() as session:
                from sqlalchemy import text

                query = text("""
                    SELECT
                        whale_address,
                        entry_timestamp,
                        exit_timestamp,
                        trade_status,
                        entry_shares,
                        entry_value_usd,
                        exit_value_usd,
                        realized_pnl,
                        duration_hours
                    FROM whale_derived_trades
                    WHERE whale_address = ANY(:addresses)
                      AND entry_timestamp >= :cutoff_date
                    ORDER BY whale_address, entry_timestamp DESC
                """)
                rows = session.execute(query, {
                    "addresses": whale_addresses,
                    "cutoff_date": cutoff_date,
                }).fetchall()

                for row in rows:
                    addr = row.whale_address
                    if addr not in result_map:
                        continue
                    if row.trade_status == 'closed' and row.realized_pnl is not None:
                        pnl = float(row.realized_pnl)
                        duration = float(row.duration_hours) if row.duration_hours else 24
                    else:
                        pnl = 0
                        duration = (datetime.now(timezone.utc) - row.entry_timestamp).total_seconds() / 3600

                    result_map[addr].append({
                        "size": float(row.entry_value_usd) if row.entry_value_usd else 0,
                        "pnl": pnl,
                        "duration_hours": duration,
                        "timestamp": row.entry_timestamp,
                        "is_closed": row.trade_status == 'closed',
                    })

        except Exception as e:
            logger.error(f"Batch whale trades fetch failed: {e}")

        return result_map

    def _get_category_performance(
        self,
        whale_address: str,
        category: str
    ) -> Optional[Dict]:
        """Get whale's performance in specific market category."""
        try:
            with self.db.session() as session:
                from polytrader.data.storage.trader_models import TraderMarketActivityModel

                query = select(TraderMarketActivityModel).where(
                    TraderMarketActivityModel.trader_id == whale_address
                )

                results = session.execute(query).scalars().all()

                # Filter by category (would need market metadata)
                # For now, return aggregate
                if not results:
                    return None

                total_trades = len(results)
                winning_trades = sum(1 for r in results if r.realized_pnl and r.realized_pnl > 0)
                
                return {
                    'win_rate': winning_trades / total_trades if total_trades > 0 else 0.0,
                    'total_trades': total_trades
                }
                
        except Exception as e:
            logger.error(f"Error fetching category performance: {e}")
            return None

    def _batch_get_category_performance(
        self,
        whale_addresses: List[str],
    ) -> Dict[str, Dict]:
        """Batch-fetch category performance for multiple whales.

        Returns dict keyed by whale_address -> {win_rate, total_trades}.
        """
        if not whale_addresses:
            return {}

        result_map: Dict[str, Dict] = {}

        try:
            with self.db.session() as session:
                from sqlalchemy import text

                query = text("""
                    SELECT
                        trader_id,
                        COUNT(*) AS total_trades,
                        SUM(CASE WHEN realized_pnl > 0 THEN 1 ELSE 0 END) AS winning_trades
                    FROM trader_market_activity
                    WHERE trader_id = ANY(:addresses)
                    GROUP BY trader_id
                """)
                rows = session.execute(query, {
                    "addresses": whale_addresses,
                }).fetchall()

                for row in rows:
                    result_map[row.trader_id] = {
                        "win_rate": row.winning_trades / row.total_trades if row.total_trades > 0 else 0.0,
                        "total_trades": row.total_trades,
                    }

        except Exception as e:
            logger.error(f"Batch category performance fetch failed: {e}")

        return result_map

    def _calculate_win_rate(self, trades: List[Dict]) -> float:
        """Calculate win rate from trades."""
        if not trades:
            return 0.0
        
        winning_trades = sum(1 for t in trades if t['pnl'] > 0)
        return winning_trades / len(trades)
    
    def _calculate_sharpe_ratio(self, trades: List[Dict]) -> float:
        """Calculate Sharpe ratio from trades."""
        if len(trades) < 2:
            return 0.0
        
        pnls = [float(t['pnl']) for t in trades]
        
        mean_return = np.mean(pnls)
        std_return = np.std(pnls)
        
        if std_return == 0:
            return 0.0
        
        # Annualized Sharpe (assuming daily trades)
        sharpe = (mean_return / std_return) * np.sqrt(365)
        
        return sharpe
    
    def _calculate_avg_position_size(self, trades: List[Dict]) -> Decimal:
        """Calculate average position size."""
        if not trades:
            return Decimal("0")
        
        sizes = [abs(t['size']) for t in trades]
        return Decimal(str(np.mean(sizes)))
    
    # Default quality score for whales with positions but no trade history.
    # 0.45 = just above the 0.40 filter so they contribute to count/volume
    # gates, but are weighted below whales with proven track records.
    # 93.8% of snapshot whales lack derived trade history; scoring them 0.0
    # was silently killing all whale signals.
    DEFAULT_UNKNOWN_QUALITY = 0.45

    def _create_default_metrics(
        self,
        whale_address: str,
        lookback_days: int
    ) -> WhaleQualityMetrics:
        """Create default metrics for whale with no trade history.

        Uses a neutral score (DEFAULT_UNKNOWN_QUALITY) rather than 0.0 so
        that whales with active positions still contribute to consensus
        counts and volume gates while being weighted below proven whales.
        """
        return WhaleQualityMetrics(
            whale_address=whale_address,
            overall_quality_score=self.DEFAULT_UNKNOWN_QUALITY,
            recent_win_rate_score=0.5,
            sharpe_ratio_score=0.5,
            market_expertise_score=0.0,
            conviction_score=0.5,
            timing_accuracy_score=0.5,
            win_rate_30d=0.5,
            win_rate_90d=0.5,
            sharpe_ratio=0.0,
            total_trades=0,
            profitable_trades=0,
            avg_position_size=Decimal("0"),
            recent_pnl_30d=Decimal("0"),
            recent_pnl_90d=Decimal("0"),
            tier="unknown",
            calculated_at=datetime.now(timezone.utc),
            lookback_days=lookback_days
        )

    def calculate_cluster_quality_score(
        self,
        cluster_id: int,
        lookback_days: int = 90,
        market_category: Optional[str] = None
    ) -> WhaleQualityMetrics:
        """
        Calculate aggregated quality score for a multi-wallet cluster.

        Multi-wallet whales often split activity across wallets. This method
        aggregates trades from all cluster members to get a true picture
        of the whale's performance.

        Args:
            cluster_id: The wallet cluster ID
            lookback_days: How far back to look (default 90 days)
            market_category: Optional category for expertise matching

        Returns:
            WhaleQualityMetrics with aggregated scores and metadata
        """
        try:
            cutoff_date = datetime.now(timezone.utc) - timedelta(days=lookback_days)
            cutoff_30d = datetime.now(timezone.utc) - timedelta(days=30)

            with self.db.session() as session:
                from sqlalchemy import text

                # Get all trades from all wallets in the cluster
                query = text("""
                    WITH cluster_wallets AS (
                        SELECT trader_address
                        FROM cluster_memberships
                        WHERE cluster_id = :cluster_id
                    )
                    SELECT
                        wps.snapshot_timestamp,
                        wps.shares,
                        wps.unrealized_pnl
                    FROM whale_position_snapshots wps
                    JOIN cluster_wallets cw ON wps.whale_address = cw.trader_address
                    WHERE wps.snapshot_timestamp >= :cutoff_date
                    ORDER BY wps.snapshot_timestamp
                """)

                result = session.execute(query, {
                    "cluster_id": cluster_id,
                    "cutoff_date": cutoff_date
                })
                rows = result.fetchall()

                if not rows:
                    logger.warning(f"No trades found for cluster {cluster_id}")
                    return self._create_default_metrics(f"cluster_{cluster_id}", lookback_days)

                # Convert to trade dicts
                trades_all = [
                    {
                        "size": float(row.shares) if row.shares else 0,
                        "pnl": float(row.unrealized_pnl) if row.unrealized_pnl else 0,
                        "duration_hours": 24,
                        "timestamp": row.snapshot_timestamp,
                    }
                    for row in rows
                ]

                trades_30d = [t for t in trades_all if t['timestamp'] >= cutoff_30d]

                # Calculate metrics using existing methods
                win_rate_score = self._calculate_win_rate_score(trades_30d, trades_all)
                sharpe_score = self._calculate_sharpe_score(trades_all)
                expertise_score = self._calculate_expertise_score(
                    f"cluster_{cluster_id}", market_category
                )
                conviction_score = self._calculate_conviction_score(trades_all)
                timing_score = self._calculate_timing_score(trades_all)

                # Weighted average
                overall_score = (
                    0.30 * win_rate_score +
                    0.25 * sharpe_score +
                    0.20 * expertise_score +
                    0.15 * conviction_score +
                    0.10 * timing_score
                )

                # Calculate raw metrics
                win_rate_30d = self._calculate_win_rate(trades_30d)
                win_rate_90d = self._calculate_win_rate(trades_all)
                sharpe_ratio = self._calculate_sharpe_ratio(trades_all)
                total_trades = len(trades_all)
                profitable_trades = sum(1 for t in trades_all if t['pnl'] > 0)
                avg_position_size = self._calculate_avg_position_size(trades_all)
                recent_pnl_30d = sum(t['pnl'] for t in trades_30d)
                recent_pnl_90d = sum(t['pnl'] for t in trades_all)

                # Assign tier
                tier = self._assign_tier(overall_score, win_rate_90d, sharpe_ratio)

                return WhaleQualityMetrics(
                    whale_address=f"cluster_{cluster_id}",
                    overall_quality_score=overall_score,
                    recent_win_rate_score=win_rate_score,
                    sharpe_ratio_score=sharpe_score,
                    market_expertise_score=expertise_score,
                    conviction_score=conviction_score,
                    timing_accuracy_score=timing_score,
                    win_rate_30d=win_rate_30d,
                    win_rate_90d=win_rate_90d,
                    sharpe_ratio=sharpe_ratio,
                    total_trades=total_trades,
                    profitable_trades=profitable_trades,
                    avg_position_size=avg_position_size,
                    recent_pnl_30d=Decimal(str(recent_pnl_30d)),
                    recent_pnl_90d=Decimal(str(recent_pnl_90d)),
                    tier=tier,
                    calculated_at=datetime.now(timezone.utc),
                    lookback_days=lookback_days
                )

        except Exception as e:
            logger.error(f"Error calculating cluster quality score: {e}")
            return self._create_default_metrics(f"cluster_{cluster_id}", lookback_days)


class WhaleQualityCache:
    """
    Cache whale quality scores to avoid recalculating every time.
    
    Scores are cached for 1 hour (configurable).
    """
    
    def __init__(self, ttl_seconds: int = 3600):
        """Initialize cache."""
        self.cache: Dict[str, tuple[WhaleQualityMetrics, datetime]] = {}
        self.ttl_seconds = ttl_seconds
        self.scorer = WhaleQualityScorer()
    
    def get_quality_score(
        self,
        whale_address: str,
        market_category: Optional[str] = None,
        force_refresh: bool = False
    ) -> WhaleQualityMetrics:
        """
        Get quality score from cache or calculate if expired.
        
        Args:
            whale_address: Wallet address
            market_category: Optional category for expertise matching
            force_refresh: Force recalculation even if cached
            
        Returns:
            WhaleQualityMetrics
        """
        cache_key = f"{whale_address}_{market_category or 'all'}"
        
        # Check cache
        if not force_refresh and cache_key in self.cache:
            metrics, cached_at = self.cache[cache_key]
            age_seconds = (datetime.now(timezone.utc) - cached_at).total_seconds()
            
            if age_seconds < self.ttl_seconds:
                logger.debug(f"Using cached quality score for {whale_address[:10]}...")
                return metrics
        
        # Calculate new score
        logger.debug(f"Calculating quality score for {whale_address[:10]}...")
        metrics = self.scorer.calculate_quality_score(
            whale_address,
            market_category=market_category
        )
        
        # Cache it
        self.cache[cache_key] = (metrics, datetime.now(timezone.utc))
        
        return metrics
    
    def batch_get_quality_scores(
        self,
        whale_addresses: List[str],
        market_category: Optional[str] = None,
    ) -> Dict[str, WhaleQualityMetrics]:
        """Batch quality scores: serve from cache, batch-compute misses.

        Returns dict keyed by whale_address -> WhaleQualityMetrics.
        """
        results: Dict[str, WhaleQualityMetrics] = {}
        uncached: List[str] = []
        now = datetime.now(timezone.utc)

        # Check cache for each address
        for address in whale_addresses:
            cache_key = f"{address}_{market_category or 'all'}"
            if cache_key in self.cache:
                metrics, cached_at = self.cache[cache_key]
                if (now - cached_at).total_seconds() < self.ttl_seconds:
                    results[address] = metrics
                    continue
            uncached.append(address)

        # Batch compute all misses in 2-3 queries
        if uncached:
            logger.debug(
                "batch_quality_cache_miss",
                cached=len(results),
                uncached=len(uncached),
            )
            batch_results = self.scorer.batch_calculate_quality_scores(
                uncached, market_category=market_category
            )
            for address, metrics in batch_results.items():
                cache_key = f"{address}_{market_category or 'all'}"
                self.cache[cache_key] = (metrics, now)
                results[address] = metrics

        return results

    def clear_cache(self, whale_address: Optional[str] = None):
        """Clear cache for specific whale or all whales."""
        if whale_address:
            # Clear all cache entries for this whale
            keys_to_delete = [k for k in self.cache.keys() if k.startswith(whale_address)]
            for key in keys_to_delete:
                del self.cache[key]
        else:
            # Clear entire cache
            self.cache.clear()


# Global cache instance
_quality_cache = None


def get_whale_quality_scorer() -> WhaleQualityCache:
    """Get global whale quality scorer with caching."""
    global _quality_cache
    if _quality_cache is None:
        _quality_cache = WhaleQualityCache(ttl_seconds=3600)  # 1 hour cache
    return _quality_cache
