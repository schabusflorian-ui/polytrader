"""
Whale Activity Tracker.

Tracks whale activity levels and manages tier assignments for tiered monitoring.

Tier System:
- Tier 1 (HOT): 2 min interval - active in last 24h OR has open positions
- Tier 2 (WARM): 5 min interval - active in last 7 days
- Tier 3 (COLD): 15 min interval - all other curated whales

Promotion: Any activity → Tier 1 (HOT)
Demotion: 24h no activity (and no positions) → Tier 2 (WARM)
Demotion: 7d no activity → Tier 3 (COLD)
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from enum import IntEnum
from typing import Dict, List, Optional, Set

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from polytrader.core.logging import get_logger
from polytrader.core.config import get_settings

logger = get_logger(__name__)


def _as_utc(dt: Optional[datetime]) -> Optional[datetime]:
    """Normalize to UTC-aware for subtraction. DB may return aware or naive."""
    if dt is None:
        return None
    if dt.tzinfo is not None:
        return dt
    return dt.replace(tzinfo=timezone.utc)


class WhaleTier(IntEnum):
    """Whale activity tier classification."""

    HOT = 1  # 2 min interval - active in last 24h OR has open positions
    WARM = 2  # 5 min interval - active in last 7 days
    COLD = 3  # 15 min interval - all other curated whales


@dataclass
class WhaleActivityState:
    """Tracks activity state for a single whale."""

    address: str
    tier: WhaleTier = WhaleTier.COLD
    last_activity_timestamp: Optional[datetime] = None
    last_position_change_timestamp: Optional[datetime] = None
    has_open_positions: bool = False
    open_position_count: int = 0
    total_position_value_usd: Decimal = Decimal("0")
    last_tier_change: Optional[datetime] = None
    previous_tier: Optional[WhaleTier] = None
    consecutive_inactive_checks: int = 0
    tracking_status: str = "tracking"

    def __post_init__(self):
        if self.last_tier_change is None:
            self.last_tier_change = datetime.now(timezone.utc)


@dataclass
class TierStats:
    """Statistics for a whale tier."""

    tier: WhaleTier
    whale_count: int
    total_position_value_usd: Decimal
    avg_position_value_usd: Decimal
    whales_with_open_positions: int
    last_updated: datetime = field(default_factory=lambda: datetime.now(timezone.utc))


class WhaleActivityTracker:
    """
    Tracks whale activity and manages tier assignments.

    This service:
    1. Maintains in-memory state of whale activity levels
    2. Promotes/demotes whales based on activity patterns
    3. Provides tier-based whale lists for the scheduler
    4. Persists state changes to database for recovery

    API Budget Calculation (10 req/sec, 20 burst):
    - Tier 1 (20 whales @ 2 min): 20 / 120 = 0.17 req/sec
    - Tier 2 (50 whales @ 5 min): 50 / 300 = 0.17 req/sec
    - Tier 3 (100 whales @ 15 min): 100 / 900 = 0.11 req/sec
    - Total sustained: ~0.45 req/sec (well under 10 req/sec limit)

    Usage:
        tracker = WhaleActivityTracker(session)
        await tracker.initialize_from_database()

        # Get whales by tier for monitoring
        hot_whales = await tracker.get_whales_by_tier(WhaleTier.HOT)

        # Record activity (promotes to HOT)
        await tracker.record_activity("0x1234...", "position_change")

        # Check for demotions (run periodically)
        demotions = await tracker.check_demotions()
    """

    def __init__(self, session: AsyncSession):
        """Initialize the activity tracker.

        Args:
            session: Database session for persistence.
        """
        self.session = session
        self.settings = get_settings()

        # In-memory whale state
        self._whale_states: Dict[str, WhaleActivityState] = {}

        # Tier caches for quick access
        self._tier_hot: Set[str] = set()
        self._tier_warm: Set[str] = set()
        self._tier_cold: Set[str] = set()

        # Configuration
        self._hot_window_hours = getattr(self.settings, "whale_activity_hot_window_hours", 24)
        self._warm_window_days = getattr(self.settings, "whale_activity_warm_window_days", 7)
        self._tier1_max_count = getattr(self.settings, "whale_tier1_max_count", 20)

        # Last sync timestamps
        self._last_db_sync: Optional[datetime] = None
        self._initialized = False

        logger.info(
            "whale_activity_tracker_initialized",
            hot_window_hours=self._hot_window_hours,
            warm_window_days=self._warm_window_days,
            tier1_max=self._tier1_max_count,
        )

    async def initialize_from_database(self) -> None:
        """Load whale activity state from database."""
        try:
            query = text("""
                SELECT
                    whale_address,
                    current_tier,
                    last_activity_timestamp,
                    last_position_change_timestamp,
                    has_open_positions,
                    open_position_count,
                    total_position_value_usd,
                    last_tier_change,
                    previous_tier,
                    consecutive_inactive_checks,
                    tracking_status
                FROM whale_activity_tiers
                WHERE tracking_status IN ('tracking', 'validated', 'pending')
            """)

            result = await self.session.execute(query)
            rows = result.fetchall()

            for row in rows:
                state = WhaleActivityState(
                    address=row.whale_address,
                    tier=WhaleTier(row.current_tier),
                    last_activity_timestamp=_as_utc(row.last_activity_timestamp),
                    last_position_change_timestamp=_as_utc(row.last_position_change_timestamp),
                    has_open_positions=row.has_open_positions or False,
                    open_position_count=row.open_position_count or 0,
                    total_position_value_usd=Decimal(str(row.total_position_value_usd or 0)),
                    last_tier_change=_as_utc(row.last_tier_change),
                    previous_tier=WhaleTier(row.previous_tier) if row.previous_tier else None,
                    consecutive_inactive_checks=row.consecutive_inactive_checks or 0,
                    tracking_status=row.tracking_status or "tracking",
                )
                self._whale_states[row.whale_address] = state

                # Update tier caches
                if state.tier == WhaleTier.HOT:
                    self._tier_hot.add(row.whale_address)
                elif state.tier == WhaleTier.WARM:
                    self._tier_warm.add(row.whale_address)
                else:
                    self._tier_cold.add(row.whale_address)

            self._initialized = True
            self._last_db_sync = datetime.now(timezone.utc)

            logger.info(
                "whale_activity_tracker_loaded",
                total_whales=len(self._whale_states),
                tier1_hot=len(self._tier_hot),
                tier2_warm=len(self._tier_warm),
                tier3_cold=len(self._tier_cold),
            )

        except Exception as e:
            logger.error(
                "whale_activity_tracker_load_failed",
                error=str(e),
            )
            # Continue with empty state
            self._initialized = True

    async def get_whales_by_tier(self, tier: WhaleTier) -> List[str]:
        """Get list of whale addresses for a specific tier.

        Args:
            tier: Whale tier to query.

        Returns:
            List of whale addresses in that tier.
        """
        if not self._initialized:
            await self.initialize_from_database()

        if tier == WhaleTier.HOT:
            return list(self._tier_hot)
        elif tier == WhaleTier.WARM:
            return list(self._tier_warm)
        else:
            return list(self._tier_cold)

    async def get_all_active_whales(self) -> List[str]:
        """Get all whales that are actively tracked (not removed/inactive)."""
        if not self._initialized:
            await self.initialize_from_database()

        return list(self._whale_states.keys())

    async def record_activity(
        self,
        address: str,
        activity_type: str,
        timestamp: Optional[datetime] = None,
        position_value_change: Optional[Decimal] = None,
        open_positions: Optional[int] = None,
    ) -> Optional[WhaleTier]:
        """Record whale activity and potentially trigger tier promotion.

        Args:
            address: Whale wallet address.
            activity_type: Type of activity ('trade', 'position_change', 'position_opened', 'position_closed').
            timestamp: Activity timestamp (defaults to now).
            position_value_change: Change in position value.
            open_positions: Number of open positions (if known).

        Returns:
            New tier if promotion occurred, None otherwise.
        """
        timestamp = timestamp or datetime.now(timezone.utc)

        state = self._whale_states.get(address)
        if not state:
            # New whale discovered - add to tracking
            state = WhaleActivityState(
                address=address,
                tier=WhaleTier.HOT,  # New activity = HOT
                last_activity_timestamp=timestamp,
                tracking_status="pending",
            )
            self._whale_states[address] = state
            self._tier_hot.add(address)

            await self._persist_whale_state(state)

            logger.info(
                "whale_discovered_and_tracked",
                address=address[:10],
                activity_type=activity_type,
            )
            return WhaleTier.HOT

        # Update activity timestamp
        state.last_activity_timestamp = timestamp
        state.consecutive_inactive_checks = 0

        if activity_type in ("position_change", "position_opened"):
            state.last_position_change_timestamp = timestamp

        if open_positions is not None:
            state.has_open_positions = open_positions > 0
            state.open_position_count = open_positions

        # Check for promotion
        old_tier = state.tier
        new_tier = await self._evaluate_promotion(state, activity_type)

        if new_tier and new_tier != old_tier:
            await self._change_tier(state, new_tier, reason=f"activity_{activity_type}")
            return new_tier

        # Just update the state
        await self._persist_whale_state(state)
        return None

    async def _evaluate_promotion(
        self,
        state: WhaleActivityState,
        activity_type: str,
    ) -> Optional[WhaleTier]:
        """Evaluate if whale should be promoted based on activity.

        Promotion triggers:
        1. Any trade/position activity → Immediately promote to Tier 1 (HOT)
        2. Has open positions → Always Tier 1 (HOT)
        """
        # Any activity promotes to HOT
        if activity_type in ("trade", "position_change", "position_opened", "position_closed"):
            if state.tier != WhaleTier.HOT:
                # Check if we're at capacity for HOT tier
                if len(self._tier_hot) < self._tier1_max_count:
                    return WhaleTier.HOT

        return None

    async def check_demotions(self) -> Dict[str, WhaleTier]:
        """Check all whales for potential demotion due to inactivity.

        Called periodically (e.g., every 15 minutes) to demote inactive whales.

        Returns:
            Dictionary of address -> new_tier for demoted whales.
        """
        if not self._initialized:
            await self.initialize_from_database()

        now = datetime.now(timezone.utc)
        hot_window = timedelta(hours=self._hot_window_hours)
        warm_window = timedelta(days=self._warm_window_days)

        demotions: Dict[str, WhaleTier] = {}

        # Check Tier 1 (HOT) for demotion to Tier 2 (WARM)
        for address in list(self._tier_hot):
            state = self._whale_states.get(address)
            if not state:
                continue

            # Don't demote if whale has open positions
            if state.has_open_positions:
                continue

            # Check if last activity exceeds hot window
            last_ts = _as_utc(state.last_activity_timestamp)
            if last_ts is not None:
                inactive_duration = now - last_ts
                if inactive_duration > hot_window:
                    await self._change_tier(state, WhaleTier.WARM, reason="inactivity_24h")
                    demotions[address] = WhaleTier.WARM

        # Check Tier 2 (WARM) for demotion to Tier 3 (COLD)
        for address in list(self._tier_warm):
            state = self._whale_states.get(address)
            if not state:
                continue

            last_ts = _as_utc(state.last_activity_timestamp)
            if last_ts is not None:
                inactive_duration = now - last_ts
                if inactive_duration > warm_window:
                    await self._change_tier(state, WhaleTier.COLD, reason="inactivity_7d")
                    demotions[address] = WhaleTier.COLD

        if demotions:
            logger.info(
                "whale_demotions_processed",
                demotion_count=len(demotions),
                demotions={addr[:10]: tier.name for addr, tier in demotions.items()},
            )

        return demotions

    async def _change_tier(
        self,
        state: WhaleActivityState,
        new_tier: WhaleTier,
        reason: str,
    ) -> None:
        """Change whale tier and update caches."""
        old_tier = state.tier

        # Update tier caches
        if old_tier == WhaleTier.HOT:
            self._tier_hot.discard(state.address)
        elif old_tier == WhaleTier.WARM:
            self._tier_warm.discard(state.address)
        else:
            self._tier_cold.discard(state.address)

        if new_tier == WhaleTier.HOT:
            self._tier_hot.add(state.address)
        elif new_tier == WhaleTier.WARM:
            self._tier_warm.add(state.address)
        else:
            self._tier_cold.add(state.address)

        # Update state
        state.previous_tier = old_tier
        state.tier = new_tier
        state.last_tier_change = datetime.now(timezone.utc)

        # Persist
        await self._persist_whale_state(state)

        is_promotion = new_tier < old_tier
        logger.info(
            "whale_promoted" if is_promotion else "whale_demoted",
            address=state.address[:10],
            old_tier=old_tier.name,
            new_tier=new_tier.name,
            reason=reason,
        )

    async def sync_open_positions(
        self,
        position_data: Dict[str, List[dict]],
    ) -> None:
        """Sync open position data from monitoring cycle.

        Whales with open positions are automatically Tier 1.

        Args:
            position_data: Dict mapping whale address to list of open positions.
        """
        for address, positions in position_data.items():
            state = self._whale_states.get(address)
            if not state:
                state = WhaleActivityState(address=address)
                self._whale_states[address] = state
                self._tier_cold.add(address)

            # Update position state
            open_positions = [p for p in positions if float(p.get("size", 0)) > 0]
            state.has_open_positions = len(open_positions) > 0
            state.open_position_count = len(open_positions)
            state.total_position_value_usd = sum(
                Decimal(str(p.get("currentValue", 0))) for p in open_positions
            )

            # If whale has open positions and not already HOT, promote
            if state.has_open_positions and state.tier != WhaleTier.HOT:
                if len(self._tier_hot) < self._tier1_max_count:
                    await self._change_tier(state, WhaleTier.HOT, reason="has_open_positions")
            else:
                await self._persist_whale_state(state)

    async def _persist_whale_state(self, state: WhaleActivityState) -> None:
        """Persist whale state to database."""
        query = text("""
            INSERT INTO whale_activity_tiers (
                whale_address, current_tier, last_activity_timestamp,
                last_position_change_timestamp, has_open_positions,
                open_position_count, total_position_value_usd,
                last_tier_change, previous_tier, consecutive_inactive_checks,
                tracking_status, updated_at
            ) VALUES (
                :whale_address, :current_tier, :last_activity_timestamp,
                :last_position_change_timestamp, :has_open_positions,
                :open_position_count, :total_position_value_usd,
                :last_tier_change, :previous_tier, :consecutive_inactive_checks,
                :tracking_status, NOW()
            )
            ON CONFLICT (whale_address)
            DO UPDATE SET
                current_tier = EXCLUDED.current_tier,
                last_activity_timestamp = EXCLUDED.last_activity_timestamp,
                last_position_change_timestamp = EXCLUDED.last_position_change_timestamp,
                has_open_positions = EXCLUDED.has_open_positions,
                open_position_count = EXCLUDED.open_position_count,
                total_position_value_usd = EXCLUDED.total_position_value_usd,
                last_tier_change = EXCLUDED.last_tier_change,
                previous_tier = EXCLUDED.previous_tier,
                consecutive_inactive_checks = EXCLUDED.consecutive_inactive_checks,
                tracking_status = EXCLUDED.tracking_status,
                updated_at = NOW()
        """)

        await self.session.execute(
            query,
            {
                "whale_address": state.address,
                "current_tier": state.tier.value,
                "last_activity_timestamp": state.last_activity_timestamp,
                "last_position_change_timestamp": state.last_position_change_timestamp,
                "has_open_positions": state.has_open_positions,
                "open_position_count": state.open_position_count,
                "total_position_value_usd": float(state.total_position_value_usd),
                "last_tier_change": state.last_tier_change,
                "previous_tier": state.previous_tier.value if state.previous_tier else None,
                "consecutive_inactive_checks": state.consecutive_inactive_checks,
                "tracking_status": state.tracking_status,
            },
        )
        await self.session.commit()

    def get_tier_stats(self) -> Dict[WhaleTier, TierStats]:
        """Get statistics for each tier.

        Returns:
            Dict mapping tier to stats.
        """
        stats = {}

        for tier in WhaleTier:
            if tier == WhaleTier.HOT:
                addresses = self._tier_hot
            elif tier == WhaleTier.WARM:
                addresses = self._tier_warm
            else:
                addresses = self._tier_cold

            total_value = Decimal("0")
            with_positions = 0

            for addr in addresses:
                state = self._whale_states.get(addr)
                if state:
                    total_value += state.total_position_value_usd
                    if state.has_open_positions:
                        with_positions += 1

            whale_count = len(addresses)
            avg_value = total_value / whale_count if whale_count > 0 else Decimal("0")

            stats[tier] = TierStats(
                tier=tier,
                whale_count=whale_count,
                total_position_value_usd=total_value,
                avg_position_value_usd=avg_value,
                whales_with_open_positions=with_positions,
            )

        return stats

    async def add_whale_to_tracking(
        self,
        address: str,
        initial_tier: WhaleTier = WhaleTier.COLD,
        tracking_status: str = "pending",
    ) -> None:
        """Add a new whale to tracking.

        Args:
            address: Whale wallet address.
            initial_tier: Starting tier (default COLD).
            tracking_status: Initial tracking status.
        """
        if address in self._whale_states:
            return  # Already tracking

        state = WhaleActivityState(
            address=address,
            tier=initial_tier,
            tracking_status=tracking_status,
        )
        self._whale_states[address] = state

        if initial_tier == WhaleTier.HOT:
            self._tier_hot.add(address)
        elif initial_tier == WhaleTier.WARM:
            self._tier_warm.add(address)
        else:
            self._tier_cold.add(address)

        await self._persist_whale_state(state)

        logger.info(
            "whale_added_to_tracking",
            address=address[:10],
            tier=initial_tier.name,
            status=tracking_status,
        )

    async def remove_whale_from_tracking(
        self,
        address: str,
        reason: str,
    ) -> None:
        """Remove a whale from active tracking.

        Args:
            address: Whale wallet address.
            reason: Removal reason.
        """
        state = self._whale_states.get(address)
        if not state:
            return

        # Update tracking status
        state.tracking_status = "removed"

        # Remove from tier caches
        self._tier_hot.discard(address)
        self._tier_warm.discard(address)
        self._tier_cold.discard(address)

        # Persist with removal reason
        query = text("""
            UPDATE whale_activity_tiers
            SET tracking_status = 'removed',
                removal_reason = :reason,
                updated_at = NOW()
            WHERE whale_address = :whale_address
        """)

        await self.session.execute(
            query,
            {"whale_address": address, "reason": reason},
        )
        await self.session.commit()

        # Remove from in-memory state
        del self._whale_states[address]

        logger.info(
            "whale_removed_from_tracking",
            address=address[:10],
            reason=reason,
        )

    async def initialize_curated_whales(self) -> Dict[str, int]:
        """Initialize all curated whales into the tracking system.

        This ensures all whales from curated_whales.py are in whale_activity_tiers
        so they can be monitored. Whales without existing snapshots are added
        as COLD tier in 'pending' status.

        Returns:
            Dictionary with counts of whales initialized.
        """
        from polytrader.analytics.factors.curated_whales import (
            get_all_whale_addresses,
            get_whale_info,
            async_load_discovered_whales_from_db,
        )

        # Bootstrap: load previously discovered whales from DB into memory
        # before get_all_whale_addresses() so they're included in this cycle.
        await async_load_discovered_whales_from_db(self.session)

        all_curated = get_all_whale_addresses()
        already_tracked = set(self._whale_states.keys())

        added_count = 0
        skipped_count = 0

        for address in all_curated:
            if address in already_tracked:
                skipped_count += 1
                continue

            # Get whale info for name/notes
            whale_info = get_whale_info(address)
            name = whale_info.name if whale_info else "Unknown"

            # Add to tracking as COLD tier (will be promoted on activity)
            state = WhaleActivityState(
                address=address,
                tier=WhaleTier.COLD,
                tracking_status="tracking",
            )
            self._whale_states[address] = state
            self._tier_cold.add(address)

            await self._persist_whale_state(state)
            added_count += 1

            logger.info(
                "curated_whale_initialized",
                address=address[:10],
                name=name[:30] if name else "Unknown",
                tier="COLD",
            )

        logger.info(
            "curated_whales_initialization_complete",
            total_curated=len(all_curated),
            added=added_count,
            skipped_already_tracked=skipped_count,
            total_tracked=len(self._whale_states),
        )

        return {
            "total_curated": len(all_curated),
            "added": added_count,
            "skipped": skipped_count,
            "total_tracked": len(self._whale_states),
        }
