"""
Leaderboard Verifier for Polymarket.

Validates that trader classifications and leaderboard rankings are accurate.
Professional quant approach: Trust but verify - validate claimed performance.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta
from decimal import Decimal
from typing import Dict, List, Optional

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from polytrader.core.logging import get_logger

logger = get_logger(__name__)


@dataclass
class TraderVerification:
    """Verification results for a single trader."""
    
    trader_id: str
    claimed_win_rate: float
    verified_win_rate: float
    win_rate_divergence: float
    claimed_total_pnl: Decimal
    verified_total_pnl: Decimal
    pnl_divergence_pct: float
    claimed_tier: str
    is_accurate: bool
    accuracy_score: float  # 0-1
    markets_checked: int


@dataclass
class LeaderboardIntegrity:
    """Overall leaderboard integrity metrics."""
    
    traders_verified: int
    accurate_count: int
    inaccurate_count: int
    avg_win_rate_divergence: float
    max_win_rate_divergence: float
    correlation_claimed_vs_verified: float  # Rank correlation
    integrity_score: float  # 0-1, overall accuracy


class LeaderboardVerifier:
    """
    Verifies leaderboard rankings reflect actual performance.
    
    Professional Insight (from Quantitative Trading):
    - "Smart money" must be actually smart
    - Leaderboard drift: Top performers mean-revert (D.E. Shaw)
    - API data can be stale, wrong, or gamed
    - Verify before trusting
    
    Method:
    1. Track trader bets from API  
    2. Wait for market resolutions
    3. Calculate actual win rate from resolved markets
    4. Compare to claimed win rate from leaderboard/API
    5. Alert if divergence > 10%
    
    Why This Matters:
    - If "whales" aren't actually winning, our factors are worthless
    - Prevents following fake winners
    - Detects API errors or data staleness
    """
    
    def __init__(self, session: AsyncSession):
        """
        Initialize the leaderboard verifier.
        
        Args:
            session: Database session for querying trader data
        """
        self.session = session
        self.logger = logger
    
    async def verify_trader_classification(
        self,
        trader_id: str,
        verification_days: int = 90
    ) -> TraderVerification:
        """
        Verify a trader is correctly classified.
        
        Professional Method:
        1. Get claimed performance from trader_profiles (from API)
        2. Calculate verified performance from resolved markets we tracked
        3. Compare and score
        
        Args:
            trader_id: Trader to verify
            verification_days: Days of history to check
            
        Returns:
            TraderVerification with divergence metrics
        """
        try:
            cutoff_date = datetime.utcnow() - timedelta(days=verification_days)
            
            # Get claimed performance from trader_profiles
            claimed_query = text("""
                SELECT 
                    win_rate as claimed_win_rate,
                    total_pnl as claimed_total_pnl,
                    trader_tier as claimed_tier,
                    total_trades as claimed_trades
                FROM trader_profiles
                WHERE trader_id = :trader_id
            """)
            
            claimed_result = await self.session.execute(claimed_query, {"trader_id": trader_id})
            claimed_row = claimed_result.fetchone()
            
            if not claimed_row:
                self.logger.warning("trader_not_found", trader_id=trader_id)
                raise ValueError(f"Trader {trader_id} not found in profiles")
            
            # Calculate verified performance from resolved markets
            # We track positions via whale_position_snapshots
            verified_query = text("""
                WITH trader_markets AS (
                    -- Get all markets this trader was active in
                    SELECT DISTINCT 
                        tma.market_id,
                        m.resolved_outcome_id
                    FROM trader_market_activity tma
                    JOIN markets m ON tma.market_id = m.id
                    WHERE tma.trader_id = :trader_id
                      AND tma.last_activity >= :cutoff_date
                      AND m.resolved_outcome_id IS NOT NULL
                      AND m.resolution_date IS NOT NULL
                ),
                position_outcomes AS (
                    -- Check if trader's positions won or lost
                    SELECT 
                        tm.market_id,
                        tm.resolved_outcome_id,
                        -- Extract trader position from latest snapshot before resolution
                        (
                            SELECT 
                                CASE 
                                    WHEN SUM((pos->>'size')::numeric) > 0 THEN 'WIN'
                                    ELSE 'LOSS'
                                END
                            FROM jsonb_array_elements(
                                (SELECT positions_data 
                                 FROM whale_position_snapshots
                                 WHERE trader_id = :trader_id
                                   AND timestamp <= (SELECT resolution_date FROM markets WHERE id = tm.market_id)
                                 ORDER BY timestamp DESC
                                 LIMIT 1)
                            ) AS pos
                            WHERE pos->>'condition_id' = tm.resolved_outcome_id
                        ) as outcome
                    FROM trader_markets tm
                )
                SELECT 
                    COUNT(*) as total_markets,
                    COUNT(*) FILTER (WHERE outcome = 'WIN') as winning_markets,
                    COALESCE(
                        COUNT(*) FILTER (WHERE outcome = 'WIN')::numeric / NULLIF(COUNT(*), 0),
                        0
                    ) as verified_win_rate
                FROM position_outcomes
                WHERE outcome IS NOT NULL
            """)
            
            verified_result = await self.session.execute(verified_query, {
                "trader_id": trader_id,
                "cutoff_date": cutoff_date
            })
            verified_row = verified_result.fetchone()
            
            # Calculate metrics
            claimed_win_rate = float(claimed_row.claimed_win_rate)
            verified_win_rate = float(verified_row.verified_win_rate) if verified_row.total_markets > 0 else 0.0
            win_rate_divergence = abs(claimed_win_rate - verified_win_rate)
            
            claimed_total_pnl = Decimal(str(claimed_row.claimed_total_pnl))
            # For verified P&L, we'd need actual trade data - use placeholder for now
            verified_total_pnl = Decimal("0")  # TODO: Calculate from resolved trades
            pnl_divergence_pct = 0.0  # TODO: Calculate when we have verified P&L
            
            # Accuracy scoring
            # Perfect match = 1.0, each 10% divergence = -0.2
            accuracy_score = max(0.0, 1.0 - (win_rate_divergence / 0.05))  # 5% divergence = 0 score
            
            # Is this trader accurately classified?
            # Alert threshold: 10% divergence in win rate
            is_accurate = win_rate_divergence < 0.10
            
            self.logger.info(
                "trader_verification_complete",
                trader_id=trader_id,
                claimed_win_rate=claimed_win_rate,
                verified_win_rate=verified_win_rate,
                divergence=win_rate_divergence,
                is_accurate=is_accurate
            )
            
            # Store verification result
            await self._store_verification(
                trader_id=trader_id,
                claimed_win_rate=claimed_win_rate,
                verified_win_rate=verified_win_rate,
                win_rate_divergence=win_rate_divergence,
                claimed_total_pnl=claimed_total_pnl,
                verified_total_pnl=verified_total_pnl,
                pnl_divergence_pct=pnl_divergence_pct,
                claimed_tier=claimed_row.claimed_tier,
                is_accurate=is_accurate,
                accuracy_score=accuracy_score,
                markets_checked=verified_row.total_markets,
                verification_start=cutoff_date,
                verification_end=datetime.utcnow()
            )
            
            return TraderVerification(
                trader_id=trader_id,
                claimed_win_rate=claimed_win_rate,
                verified_win_rate=verified_win_rate,
                win_rate_divergence=win_rate_divergence,
                claimed_total_pnl=claimed_total_pnl,
                verified_total_pnl=verified_total_pnl,
                pnl_divergence_pct=pnl_divergence_pct,
                claimed_tier=claimed_row.claimed_tier,
                is_accurate=is_accurate,
                accuracy_score=accuracy_score,
                markets_checked=verified_row.total_markets
            )
            
        except Exception as e:
            self.logger.error(
                "trader_verification_failed",
                trader_id=trader_id,
                error=str(e)
            )
            raise
    
    async def _store_verification(
        self,
        trader_id: str,
        claimed_win_rate: float,
        verified_win_rate: float,
        win_rate_divergence: float,
        claimed_total_pnl: Decimal,
        verified_total_pnl: Decimal,
        pnl_divergence_pct: float,
        claimed_tier: str,
        is_accurate: bool,
        accuracy_score: float,
        markets_checked: int,
        verification_start: datetime,
        verification_end: datetime
    ):
        """Store verification result in database."""
        query = text("""
            INSERT INTO leaderboard_verification (
                trader_id,
                verified_at,
                claimed_win_rate,
                claimed_total_pnl,
                claimed_tier,
                verified_win_rate,
                verified_total_pnl,
                win_rate_divergence,
                pnl_divergence_pct,
                is_accurate,
                accuracy_score,
                markets_checked,
                verification_start_date,
                verification_end_date
            ) VALUES (
                :trader_id,
                NOW(),
                :claimed_win_rate,
                :claimed_total_pnl,
                :claimed_tier,
                :verified_win_rate,
                :verified_total_pnl,
                :win_rate_divergence,
                :pnl_divergence_pct,
                :is_accurate,
                :accuracy_score,
                :markets_checked,
                :verification_start,
                :verification_end
            )
        """)
        
        await self.session.execute(query, {
            "trader_id": trader_id,
            "claimed_win_rate": claimed_win_rate,
            "claimed_total_pnl": claimed_total_pnl,
            "claimed_tier": claimed_tier,
            "verified_win_rate": verified_win_rate,
            "verified_total_pnl": verified_total_pnl,
            "win_rate_divergence": win_rate_divergence,
            "pnl_divergence_pct": pnl_divergence_pct,
            "is_accurate": is_accurate,
            "accuracy_score": accuracy_score,
            "markets_checked": markets_checked,
            "verification_start": verification_start,
            "verification_end": verification_end
        })
    
    async def verify_leaderboard_integrity(
        self,
        top_n: int = 100,
        verification_days: int = 90
    ) -> LeaderboardIntegrity:
        """
        Verify entire leaderboard accuracy.
        
        Professional Method:
        - Check top N traders (sample, not exhaustive)
        - Calculate correlation between claimed and verified performance
        - Overall integrity score
        
        Args:
            top_n: Number of top traders to verify
            verification_days: Days to look back
            
        Returns:
            LeaderboardIntegrity with overall metrics
        """
        try:
            # Get top N traders by composite score
            top_traders_query = text("""
                SELECT trader_id
                FROM trader_composite_scores
                ORDER BY composite_score DESC
                LIMIT :top_n
            """)
            
            result = await self.session.execute(top_traders_query, {"top_n": top_n})
            top_trader_ids = [row.trader_id for row in result.fetchall()]
            
            if not top_trader_ids:
                self.logger.warning("no_traders_to_verify")
                return LeaderboardIntegrity(
                    traders_verified=0,
                    accurate_count=0,
                    inaccurate_count=0,
                    avg_win_rate_divergence=0.0,
                    max_win_rate_divergence=0.0,
                    correlation_claimed_vs_verified=0.0,
                    integrity_score=0.0
                )
            
            # Verify each trader
            verifications = []
            for trader_id in top_trader_ids:
                try:
                    verification = await self.verify_trader_classification(
                        trader_id,
                        verification_days=verification_days
                    )
                    verifications.append(verification)
                except Exception as e:
                    self.logger.warning(
                        "trader_verification_skipped",
                        trader_id=trader_id,
                        error=str(e)
                    )
            
            if not verifications:
                return LeaderboardIntegrity(
                    traders_verified=0,
                    accurate_count=0,
                    inaccurate_count=0,
                    avg_win_rate_divergence=0.0,
                    max_win_rate_divergence=0.0,
                    correlation_claimed_vs_verified=0.0,
                    integrity_score=0.0
                )
            
            # Calculate aggregate metrics
            accurate_count = sum(1 for v in verifications if v.is_accurate)
            inaccurate_count = len(verifications) - accurate_count
            
            avg_divergence = sum(v.win_rate_divergence for v in verifications) / len(verifications)
            max_divergence = max(v.win_rate_divergence for v in verifications)
            
            # Calculate rank correlation between claimed and verified
            from scipy import stats
            claimed_rates = [v.claimed_win_rate for v in verifications]
            verified_rates = [v.verified_win_rate for v in verifications]
            correlation, _ = stats.spearmanr(claimed_rates, verified_rates)
            
            # Overall integrity score (higher = better)
            # Based on: % accurate, avg divergence, correlation
            pct_accurate = accurate_count / len(verifications)
            low_divergence_score = max(0.0, 1.0 - (avg_divergence / 0.15))  # 15% avg = 0 score
            integrity_score = (pct_accurate * 0.4 + low_divergence_score * 0.3 + correlation * 0.3)
            
            self.logger.info(
                "leaderboard_integrity_verified",
                traders_verified=len(verifications),
                accurate_count=accurate_count,
                inaccurate_count=inaccurate_count,
                integrity_score=f"{integrity_score:.3f}"
            )
            
            return LeaderboardIntegrity(
                traders_verified=len(verifications),
                accurate_count=accurate_count,
                inaccurate_count=inaccurate_count,
                avg_win_rate_divergence=avg_divergence,
                max_win_rate_divergence=max_divergence,
                correlation_claimed_vs_verified=correlation,
                integrity_score=integrity_score
            )
            
        except Exception as e:
            self.logger.error(
                "leaderboard_integrity_verification_failed",
                error=str(e)
            )
            raise
    
    async def get_problematic_traders(
        self,
        min_divergence: float = 0.15
    ) -> List[Dict]:
        """
        Get traders with high win rate divergence (potential issues).
        
        Args:
            min_divergence: Minimum divergence to flag
            
        Returns:
            List of problematic trader records
        """
        query = text("""
            SELECT 
                lv.trader_id,
                tp.trader_tier,
                lv.claimed_win_rate,
                lv.verified_win_rate,
                lv.win_rate_divergence,
                lv.accuracy_score,
                lv.markets_checked,
                lv.verified_at
            FROM leaderboard_verification lv
            JOIN trader_profiles tp ON lv.trader_id = tp.trader_id
            WHERE lv.win_rate_divergence >= :min_divergence
              AND lv.verified_at = (
                  SELECT MAX(verified_at)
                  FROM leaderboard_verification
                  WHERE trader_id = lv.trader_id
              )
            ORDER BY lv.win_rate_divergence DESC
            LIMIT 50
        """)
        
        result = await self.session.execute(query, {"min_divergence": min_divergence})
        rows = result.fetchall()
        
        return [
            {
                'trader_id': row.trader_id,
                'trader_tier': row.trader_tier,
                'claimed_win_rate': float(row.claimed_win_rate),
                'verified_win_rate': float(row.verified_win_rate),
                'divergence': float(row.win_rate_divergence),
                'accuracy_score': float(row.accuracy_score),
                'markets_checked': row.markets_checked,
                'verified_at': row.verified_at
            }
            for row in rows
        ]
