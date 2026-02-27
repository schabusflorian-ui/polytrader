"""
Whale Lifecycle Manager.

Manages whale tracking lifecycle: discovery → tracking → validation → removal.

States:
- pending: Just discovered, waiting for minimum data
- tracking: Actively monitoring, collecting trade history
- validated: Quality score calculated, tier assigned
- inactive: No recent activity
- removed: False positive, no longer tracking

Removal Rules:
- Quality score < 0.25 after 30 days → removed
- Tier = "noise" for 14+ consecutive days → removed
- No activity for 60 days → inactive
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from typing import Dict, List, Optional, Tuple

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from polytrader.core.logging import get_logger
from polytrader.analytics.factors.whale_quality_scorer import WhaleQualityScorer
from polytrader.analytics.factors.whale_activity_tracker import WhaleActivityTracker, WhaleTier

logger = get_logger(__name__)


@dataclass
class LifecycleCheckResult:
    """Result of a lifecycle check for a whale."""

    whale_address: str
    previous_status: str
    new_status: str
    action_taken: str  # 'none', 'validated', 'removed', 'marked_inactive'
    reason: Optional[str] = None
    quality_score: Optional[float] = None
    tier: Optional[str] = None
    trade_count: Optional[int] = None
    days_tracked: Optional[int] = None


class WhaleLifecycleManager:
    """
    Manages whale tracking lifecycle.

    This service runs daily to:
    1. Check whales ready for quality scoring (min 5 trades, 7 days)
    2. Remove false positives (quality < 0.25 after 30 days)
    3. Mark inactive whales (no activity for 60 days)
    4. Update tracking status

    Usage:
        manager = WhaleLifecycleManager(session)
        results = await manager.run_lifecycle_check()

        # Results contain actions taken for each whale
        for result in results:
            if result.action_taken == 'removed':
                print(f"Removed {result.whale_address}: {result.reason}")
    """

    # Thresholds for lifecycle transitions
    MIN_TRADES_FOR_SCORING = 5  # Need at least 5 resolved trades
    MIN_DAYS_FOR_SCORING = 7  # Need at least 7 days of tracking
    MIN_DAYS_FOR_REMOVAL = 30  # Can only remove after 30 days
    NOISE_DAYS_FOR_REMOVAL = 14  # 14 consecutive days of "noise" tier
    INACTIVE_DAYS = 60  # No activity for 60 days = inactive
    MIN_QUALITY_SCORE = 0.25  # Below this after 30 days = removed

    def __init__(self, session: AsyncSession):
        """Initialize the lifecycle manager.

        Args:
            session: Database session.
        """
        self.session = session
        self.logger = logger
        self.quality_scorer = WhaleQualityScorer()

    async def run_lifecycle_check(self) -> List[LifecycleCheckResult]:
        """
        Run lifecycle check for all tracked whales.

        This is the main entry point, called daily.

        Returns:
            List of results for each whale checked.
        """
        results: List[LifecycleCheckResult] = []

        try:
            # Get all tracked whales
            whales = await self._get_tracked_whales()

            self.logger.info(
                "lifecycle_check_starting",
                whale_count=len(whales),
            )

            for whale_info in whales:
                try:
                    result = await self._check_whale_lifecycle(whale_info)
                    results.append(result)

                    if result.action_taken != "none":
                        self.logger.info(
                            "lifecycle_action_taken",
                            address=result.whale_address[:10],
                            action=result.action_taken,
                            reason=result.reason,
                        )

                except Exception as e:
                    self.logger.error(
                        "lifecycle_check_whale_failed",
                        address=whale_info["address"][:10],
                        error=str(e),
                    )

            # Log summary
            actions = {}
            for r in results:
                actions[r.action_taken] = actions.get(r.action_taken, 0) + 1

            self.logger.info(
                "lifecycle_check_complete",
                total_checked=len(results),
                **actions,
            )

        except Exception as e:
            self.logger.error(
                "lifecycle_check_failed",
                error=str(e),
            )

        return results

    async def _get_tracked_whales(self) -> List[Dict]:
        """Get all whales currently being tracked."""
        query = text("""
            SELECT
                whale_address,
                tracking_status,
                tracking_started_at,
                last_activity_timestamp,
                last_quality_check_at,
                current_tier
            FROM whale_activity_tiers
            WHERE tracking_status IN ('pending', 'tracking', 'validated')
            ORDER BY tracking_started_at ASC
        """)

        result = await self.session.execute(query)
        rows = result.fetchall()

        return [
            {
                "address": row.whale_address,
                "status": row.tracking_status,
                "started_at": row.tracking_started_at,
                "last_activity": row.last_activity_timestamp,
                "last_quality_check": row.last_quality_check_at,
                "tier": row.current_tier,
            }
            for row in rows
        ]

    async def _check_whale_lifecycle(self, whale_info: Dict) -> LifecycleCheckResult:
        """Check lifecycle status for a single whale."""
        address = whale_info["address"]
        current_status = whale_info["status"]
        started_at = whale_info["started_at"]
        last_activity = whale_info["last_activity"]

        now = datetime.now(timezone.utc)
        days_tracked = (now - started_at).days if started_at else 0
        days_inactive = (now - last_activity).days if last_activity else days_tracked

        # Get trade count
        trade_count = await self._get_resolved_trade_count(address)

        # Check for inactivity
        if days_inactive >= self.INACTIVE_DAYS:
            return await self._mark_inactive(
                address,
                current_status,
                reason=f"no_activity_{days_inactive}_days",
                days_tracked=days_tracked,
                trade_count=trade_count,
            )

        # Check if ready for quality scoring
        can_score = (
            trade_count >= self.MIN_TRADES_FOR_SCORING
            and days_tracked >= self.MIN_DAYS_FOR_SCORING
        )

        if can_score:
            # Calculate quality score
            quality = self.quality_scorer.calculate_quality_score(
                whale_address=address,
                lookback_days=90,
            )

            # Check for removal conditions
            should_remove, reason = await self._should_remove_whale(
                address=address,
                quality_score=quality.overall_quality_score,
                tier=quality.tier,
                days_tracked=days_tracked,
            )

            if should_remove:
                return await self._remove_whale(
                    address=address,
                    previous_status=current_status,
                    reason=reason,
                    quality_score=quality.overall_quality_score,
                    tier=quality.tier,
                    trade_count=trade_count,
                    days_tracked=days_tracked,
                )

            # Update to validated status if not already
            if current_status != "validated":
                return await self._validate_whale(
                    address=address,
                    previous_status=current_status,
                    quality_score=quality.overall_quality_score,
                    tier=quality.tier,
                    trade_count=trade_count,
                    days_tracked=days_tracked,
                )

            # Update quality check timestamp
            await self._update_quality_check_timestamp(address)

            return LifecycleCheckResult(
                whale_address=address,
                previous_status=current_status,
                new_status=current_status,
                action_taken="none",
                quality_score=quality.overall_quality_score,
                tier=quality.tier,
                trade_count=trade_count,
                days_tracked=days_tracked,
            )

        # Not enough data yet - keep in current status
        return LifecycleCheckResult(
            whale_address=address,
            previous_status=current_status,
            new_status=current_status,
            action_taken="none",
            reason=f"waiting_for_data_trades={trade_count}_days={days_tracked}",
            trade_count=trade_count,
            days_tracked=days_tracked,
        )

    async def _get_resolved_trade_count(self, address: str) -> int:
        """Get count of resolved (closed) trades for a whale."""
        query = text("""
            SELECT COUNT(*) as count
            FROM whale_derived_trades
            WHERE whale_address = :address
              AND trade_status = 'closed'
        """)

        result = await self.session.execute(query, {"address": address})
        row = result.fetchone()
        return row.count if row else 0

    async def _should_remove_whale(
        self,
        address: str,
        quality_score: float,
        tier: str,
        days_tracked: int,
    ) -> Tuple[bool, str]:
        """Determine if whale should be removed from tracking.

        Returns:
            (should_remove, reason)
        """
        # Not enough time to make a decision
        if days_tracked < self.MIN_DAYS_FOR_REMOVAL:
            return False, "pending_minimum_days"

        # Low quality score after 30 days
        if quality_score < self.MIN_QUALITY_SCORE:
            return True, f"low_quality_score_{quality_score:.2f}"

        # Check for consecutive noise days
        if tier == "noise":
            noise_days = await self._get_consecutive_noise_days(address)
            if noise_days >= self.NOISE_DAYS_FOR_REMOVAL:
                return True, f"noise_tier_{noise_days}_days"

        return False, "active"

    async def _get_consecutive_noise_days(self, address: str) -> int:
        """Get number of consecutive days whale has been in noise tier."""
        # This would require tracking tier history
        # For now, approximate from quality check history
        query = text("""
            SELECT
                EXTRACT(DAY FROM NOW() - last_tier_change) as days_since_change,
                current_tier
            FROM whale_activity_tiers
            WHERE whale_address = :address
        """)

        result = await self.session.execute(query, {"address": address})
        row = result.fetchone()

        if row and row.current_tier == 3:  # Tier 3 = COLD, but we need to check quality tier
            # Approximate: if tier hasn't changed recently and quality is noise
            return int(row.days_since_change) if row.days_since_change else 0

        return 0

    async def _remove_whale(
        self,
        address: str,
        previous_status: str,
        reason: str,
        quality_score: float,
        tier: str,
        trade_count: int,
        days_tracked: int,
    ) -> LifecycleCheckResult:
        """Remove whale from tracking."""
        query = text("""
            UPDATE whale_activity_tiers
            SET tracking_status = 'removed',
                removal_reason = :reason,
                updated_at = NOW()
            WHERE whale_address = :address
        """)

        await self.session.execute(
            query,
            {"address": address, "reason": reason},
        )
        await self.session.commit()

        self.logger.info(
            "whale_removed",
            address=address[:10],
            reason=reason,
            quality_score=quality_score,
            tier=tier,
            trade_count=trade_count,
            days_tracked=days_tracked,
        )

        return LifecycleCheckResult(
            whale_address=address,
            previous_status=previous_status,
            new_status="removed",
            action_taken="removed",
            reason=reason,
            quality_score=quality_score,
            tier=tier,
            trade_count=trade_count,
            days_tracked=days_tracked,
        )

    async def _mark_inactive(
        self,
        address: str,
        previous_status: str,
        reason: str,
        days_tracked: int,
        trade_count: int,
    ) -> LifecycleCheckResult:
        """Mark whale as inactive (keep history but stop monitoring)."""
        query = text("""
            UPDATE whale_activity_tiers
            SET tracking_status = 'inactive',
                removal_reason = :reason,
                updated_at = NOW()
            WHERE whale_address = :address
        """)

        await self.session.execute(
            query,
            {"address": address, "reason": reason},
        )
        await self.session.commit()

        return LifecycleCheckResult(
            whale_address=address,
            previous_status=previous_status,
            new_status="inactive",
            action_taken="marked_inactive",
            reason=reason,
            trade_count=trade_count,
            days_tracked=days_tracked,
        )

    async def _validate_whale(
        self,
        address: str,
        previous_status: str,
        quality_score: float,
        tier: str,
        trade_count: int,
        days_tracked: int,
    ) -> LifecycleCheckResult:
        """Validate whale - has enough data and passes quality threshold."""
        query = text("""
            UPDATE whale_activity_tiers
            SET tracking_status = 'validated',
                last_quality_check_at = NOW(),
                updated_at = NOW()
            WHERE whale_address = :address
        """)

        await self.session.execute(query, {"address": address})
        await self.session.commit()

        self.logger.info(
            "whale_validated",
            address=address[:10],
            quality_score=quality_score,
            tier=tier,
            trade_count=trade_count,
        )

        return LifecycleCheckResult(
            whale_address=address,
            previous_status=previous_status,
            new_status="validated",
            action_taken="validated",
            reason=f"quality_score={quality_score:.2f}_tier={tier}",
            quality_score=quality_score,
            tier=tier,
            trade_count=trade_count,
            days_tracked=days_tracked,
        )

    async def _update_quality_check_timestamp(self, address: str) -> None:
        """Update the last quality check timestamp."""
        query = text("""
            UPDATE whale_activity_tiers
            SET last_quality_check_at = NOW(),
                updated_at = NOW()
            WHERE whale_address = :address
        """)

        await self.session.execute(query, {"address": address})
        await self.session.commit()

    async def reactivate_whale(
        self,
        address: str,
        reason: str = "manual_reactivation",
    ) -> bool:
        """Reactivate a previously removed/inactive whale.

        Args:
            address: Whale wallet address.
            reason: Reason for reactivation.

        Returns:
            True if reactivated, False if not found.
        """
        query = text("""
            UPDATE whale_activity_tiers
            SET tracking_status = 'tracking',
                removal_reason = NULL,
                last_activity_timestamp = NOW(),
                updated_at = NOW()
            WHERE whale_address = :address
              AND tracking_status IN ('removed', 'inactive')
            RETURNING whale_address
        """)

        result = await self.session.execute(query, {"address": address})
        row = result.fetchone()
        await self.session.commit()

        if row:
            self.logger.info(
                "whale_reactivated",
                address=address[:10],
                reason=reason,
            )
            return True

        return False
