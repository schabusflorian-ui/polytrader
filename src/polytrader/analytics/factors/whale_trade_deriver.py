"""
Whale Trade Deriver.

Derives trade history from consecutive whale position snapshots.

Algorithm:
1. For each (whale, market, outcome) tuple in snapshots:
   - Order snapshots by timestamp
   - Compare consecutive snapshots
   - Position appears → trade opened
   - Position disappears → trade closed
   - Calculate realized P&L on close

This enables accurate win rate and Sharpe calculations based on
resolved trades rather than unrealized P&L.
"""

from __future__ import annotations

import asyncio
import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta
from decimal import Decimal
from typing import Dict, List, Optional, Tuple

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from polytrader.core.logging import get_logger

logger = get_logger(__name__)


@dataclass
class TradeEvent:
    """Detected trade event from snapshot comparison."""

    event_type: str  # 'opened', 'closed', 'increased', 'decreased'
    timestamp: datetime
    whale_address: str
    market_id: str
    outcome_id: str

    # Position state
    previous_shares: Decimal
    current_shares: Decimal
    shares_delta: Decimal

    # Price at event time
    price_at_event: Decimal
    value_at_event: Decimal

    # P&L at event time (unrealized for open, realized for close)
    pnl_at_event: Optional[Decimal]

    # Snapshot references
    previous_snapshot_id: Optional[uuid.UUID]
    current_snapshot_id: uuid.UUID

    # Context
    market_title: Optional[str] = None
    outcome_title: Optional[str] = None

    # Previous snapshot PnL (for close events — the last snapshot where shares > 0)
    previous_pnl: Optional[Decimal] = None


@dataclass
class DerivedTrade:
    """A derived trade record."""

    id: uuid.UUID
    whale_address: str
    market_id: str
    outcome_id: str
    trade_status: str  # 'open', 'closed'

    # Entry
    entry_timestamp: datetime
    entry_shares: Decimal
    entry_price: Optional[Decimal]
    entry_value_usd: Decimal

    # Exit (None if open)
    exit_timestamp: Optional[datetime] = None
    exit_shares: Optional[Decimal] = None
    exit_price: Optional[Decimal] = None
    exit_value_usd: Optional[Decimal] = None

    # P&L
    realized_pnl: Optional[Decimal] = None
    return_pct: Optional[Decimal] = None
    duration_hours: Optional[Decimal] = None

    # Context
    market_title: Optional[str] = None
    outcome_title: Optional[str] = None


class WhaleTradeDeriver:
    """
    Derives trade history from whale position snapshots.

    This class processes position snapshots to detect trade entries and exits,
    creating a proper trade history that enables accurate quality scoring.

    Usage:
        deriver = WhaleTradeDeriver(session)

        # Process all whales
        stats = await deriver.derive_all_trades()

        # Process specific whale
        events = await deriver.derive_trades_for_whale("0x1234...")

        # Backfill historical data
        stats = await deriver.backfill_historical_trades()
    """

    def __init__(self, session: AsyncSession, tma_lock: Optional[asyncio.Lock] = None):
        """Initialize the trade deriver.

        Args:
            session: Database session.
            tma_lock: Shared lock for serializing trader_market_activity writes.
        """
        self.session = session
        self.logger = logger
        self._tma_lock = tma_lock or asyncio.Lock()

    async def derive_all_trades(
        self,
        since_timestamp: Optional[datetime] = None,
        batch_size: int = 100,
    ) -> Dict[str, int]:
        """
        Derive trades for all whales with new snapshots.

        Args:
            since_timestamp: Only process snapshots after this time.
            batch_size: Maximum whales to process in one run.

        Returns:
            Statistics dictionary.
        """
        stats = {
            "whales_processed": 0,
            "events_detected": 0,
            "trades_opened": 0,
            "trades_closed": 0,
            "errors": 0,
        }

        try:
            # Get whales with unprocessed snapshots
            whales = await self._get_whales_with_new_snapshots(since_timestamp, batch_size)

            self.logger.info(
                "trade_derivation_starting",
                whale_count=len(whales),
                since=since_timestamp.isoformat() if since_timestamp else "all",
            )

            for whale_address in whales:
                try:
                    events = await self.derive_trades_for_whale(
                        whale_address,
                        since_timestamp=since_timestamp,
                    )

                    stats["whales_processed"] += 1
                    stats["events_detected"] += len(events)
                    stats["trades_opened"] += sum(1 for e in events if e.event_type == "opened")
                    stats["trades_closed"] += sum(1 for e in events if e.event_type == "closed")

                except Exception as e:
                    # Rollback to clear aborted transaction state
                    try:
                        await self.session.rollback()
                    except (RuntimeError, AttributeError):
                        pass  # Session may already be closed or invalid
                    stats["errors"] += 1
                    self.logger.error(
                        "trade_derivation_whale_failed",
                        address=whale_address[:10],
                        error=str(e),
                    )

            self.logger.info(
                "trade_derivation_complete",
                **stats,
            )

        except Exception as e:
            self.logger.error(
                "trade_derivation_failed",
                error=str(e),
            )

        return stats

    async def derive_trades_for_whale(
        self,
        whale_address: str,
        since_timestamp: Optional[datetime] = None,
    ) -> List[TradeEvent]:
        """
        Process snapshots for a single whale and derive trade events.

        Args:
            whale_address: Whale wallet address.
            since_timestamp: Only process snapshots after this time.

        Returns:
            List of detected trade events.
        """
        events: List[TradeEvent] = []

        # Get all unique (market_id, outcome_id) pairs for this whale
        positions = await self._get_position_keys(whale_address, since_timestamp)

        for market_id, outcome_id in positions:
            try:
                # Get consecutive snapshots for this position
                snapshots = await self._get_ordered_snapshots(
                    whale_address, market_id, outcome_id, since_timestamp
                )

                if len(snapshots) < 2:
                    # Need at least 2 snapshots to detect changes
                    # But if this is the first snapshot, create an open trade
                    if len(snapshots) == 1:
                        await self._handle_first_snapshot(snapshots[0])
                        # Track for stats so trades_opened count is accurate
                        if snapshots[0]["shares"] > Decimal("0"):
                            events.append(TradeEvent(
                                event_type="opened",
                                timestamp=snapshots[0]["snapshot_timestamp"],
                                whale_address=snapshots[0]["whale_address"],
                                market_id=snapshots[0]["market_id"],
                                outcome_id=snapshots[0]["outcome_id"],
                                previous_shares=Decimal("0"),
                                current_shares=snapshots[0]["shares"],
                                shares_delta=snapshots[0]["shares"],
                                price_at_event=snapshots[0]["current_price"],
                                value_at_event=snapshots[0]["position_value_usd"],
                                pnl_at_event=snapshots[0]["unrealized_pnl"],
                                previous_snapshot_id=None,
                                current_snapshot_id=snapshots[0]["id"],
                                market_title=snapshots[0].get("market_title"),
                                outcome_title=snapshots[0].get("outcome_title"),
                            ))
                        # Save derivation state for single-snapshot positions too
                        await self._update_derivation_state(
                            whale_address,
                            market_id,
                            outcome_id,
                            snapshots[0],
                        )
                    continue

                # Compare consecutive snapshots
                for i in range(1, len(snapshots)):
                    prev_snap = snapshots[i - 1]
                    curr_snap = snapshots[i]

                    event = self._detect_position_change(prev_snap, curr_snap)
                    if event:
                        events.append(event)
                        await self._process_trade_event(event)

                # Update derivation state
                await self._update_derivation_state(
                    whale_address,
                    market_id,
                    outcome_id,
                    snapshots[-1],
                )

            except Exception as e:
                # Rollback to clear aborted transaction state
                try:
                    await self.session.rollback()
                except (RuntimeError, AttributeError):
                    pass  # Session may already be closed or invalid
                self.logger.error(
                    "trade_derivation_position_failed",
                    address=whale_address[:10],
                    market_id=market_id[:20] if market_id else None,
                    error=str(e),
                )

        return events

    async def _get_whales_with_new_snapshots(
        self,
        since_timestamp: Optional[datetime],
        limit: int,
    ) -> List[str]:
        """Get list of whales with unprocessed snapshots."""
        if since_timestamp:
            query = text("""
                SELECT DISTINCT whale_address
                FROM whale_position_snapshots
                WHERE snapshot_timestamp > :since
                ORDER BY whale_address
                LIMIT :limit
            """)
            result = await self.session.execute(
                query, {"since": since_timestamp, "limit": limit}
            )
        else:
            # Get whales that don't have derivation state yet, or have new snapshots
            query = text("""
                SELECT DISTINCT wps.whale_address
                FROM whale_position_snapshots wps
                LEFT JOIN whale_trade_derivation_state wtds
                    ON wps.whale_address = wtds.whale_address
                    AND wps.market_id = wtds.market_id
                    AND wps.outcome_id = wtds.outcome_id
                WHERE wtds.last_processed_timestamp IS NULL
                   OR wps.snapshot_timestamp > wtds.last_processed_timestamp
                ORDER BY wps.whale_address
                LIMIT :limit
            """)
            result = await self.session.execute(query, {"limit": limit})

        return [row[0] for row in result.fetchall()]

    async def _get_position_keys(
        self,
        whale_address: str,
        since_timestamp: Optional[datetime],
    ) -> List[Tuple[str, str]]:
        """Get unique (market_id, outcome_id) pairs for a whale."""
        if since_timestamp:
            query = text("""
                SELECT DISTINCT market_id, outcome_id
                FROM whale_position_snapshots
                WHERE whale_address = :whale_address
                  AND snapshot_timestamp > :since
            """)
            result = await self.session.execute(
                query, {"whale_address": whale_address, "since": since_timestamp}
            )
        else:
            query = text("""
                SELECT DISTINCT market_id, outcome_id
                FROM whale_position_snapshots
                WHERE whale_address = :whale_address
            """)
            result = await self.session.execute(query, {"whale_address": whale_address})

        return [(row[0], row[1]) for row in result.fetchall()]

    async def _get_ordered_snapshots(
        self,
        whale_address: str,
        market_id: str,
        outcome_id: str,
        since_timestamp: Optional[datetime],
    ) -> List[Dict]:
        """Get snapshots for a position ordered by timestamp."""
        if since_timestamp:
            # Include one snapshot before since_timestamp for comparison
            query = text("""
                (SELECT id, snapshot_timestamp, shares, entry_price, current_price,
                        position_value_usd, unrealized_pnl, market_title, outcome_title
                 FROM whale_position_snapshots
                 WHERE whale_address = :whale_address
                   AND market_id = :market_id
                   AND outcome_id = :outcome_id
                   AND snapshot_timestamp <= :since
                 ORDER BY snapshot_timestamp DESC
                 LIMIT 1)
                UNION ALL
                (SELECT id, snapshot_timestamp, shares, entry_price, current_price,
                        position_value_usd, unrealized_pnl, market_title, outcome_title
                 FROM whale_position_snapshots
                 WHERE whale_address = :whale_address
                   AND market_id = :market_id
                   AND outcome_id = :outcome_id
                   AND snapshot_timestamp > :since
                 ORDER BY snapshot_timestamp ASC)
            """)
            result = await self.session.execute(
                query,
                {
                    "whale_address": whale_address,
                    "market_id": market_id,
                    "outcome_id": outcome_id,
                    "since": since_timestamp,
                },
            )
        else:
            query = text("""
                SELECT id, snapshot_timestamp, shares, entry_price, current_price,
                       position_value_usd, unrealized_pnl, market_title, outcome_title
                FROM whale_position_snapshots
                WHERE whale_address = :whale_address
                  AND market_id = :market_id
                  AND outcome_id = :outcome_id
                ORDER BY snapshot_timestamp ASC
            """)
            result = await self.session.execute(
                query,
                {
                    "whale_address": whale_address,
                    "market_id": market_id,
                    "outcome_id": outcome_id,
                },
            )

        rows = result.fetchall()
        return [
            {
                "id": row.id,
                "snapshot_timestamp": row.snapshot_timestamp,
                "shares": Decimal(str(row.shares)) if row.shares else Decimal("0"),
                "entry_price": Decimal(str(row.entry_price)) if row.entry_price else None,
                "current_price": Decimal(str(row.current_price)) if row.current_price else Decimal("0"),
                "position_value_usd": Decimal(str(row.position_value_usd)) if row.position_value_usd else Decimal("0"),
                "unrealized_pnl": Decimal(str(row.unrealized_pnl)) if row.unrealized_pnl else None,
                "market_title": row.market_title,
                "outcome_title": row.outcome_title,
                "whale_address": whale_address,
                "market_id": market_id,
                "outcome_id": outcome_id,
            }
            for row in rows
        ]

    def _detect_position_change(
        self,
        prev_snapshot: Dict,
        curr_snapshot: Dict,
    ) -> Optional[TradeEvent]:
        """
        Detect position changes between two consecutive snapshots.

        Returns TradeEvent if significant change detected.
        """
        prev_shares = prev_snapshot["shares"]
        curr_shares = curr_snapshot["shares"]

        # No change - skip
        if prev_shares == curr_shares:
            return None

        shares_delta = curr_shares - prev_shares

        # Determine event type
        if prev_shares == Decimal("0") and curr_shares > Decimal("0"):
            event_type = "opened"
        elif prev_shares > Decimal("0") and curr_shares == Decimal("0"):
            event_type = "closed"
        elif shares_delta > Decimal("0"):
            event_type = "increased"
        else:
            event_type = "decreased"

        return TradeEvent(
            event_type=event_type,
            timestamp=curr_snapshot["snapshot_timestamp"],
            whale_address=curr_snapshot["whale_address"],
            market_id=curr_snapshot["market_id"],
            outcome_id=curr_snapshot["outcome_id"],
            previous_shares=prev_shares,
            current_shares=curr_shares,
            shares_delta=shares_delta,
            price_at_event=curr_snapshot["current_price"],
            value_at_event=curr_snapshot["position_value_usd"],
            pnl_at_event=curr_snapshot["unrealized_pnl"],
            previous_snapshot_id=prev_snapshot.get("id"),
            current_snapshot_id=curr_snapshot["id"],
            market_title=curr_snapshot.get("market_title"),
            outcome_title=curr_snapshot.get("outcome_title"),
            previous_pnl=prev_snapshot.get("unrealized_pnl"),
        )

    async def _handle_first_snapshot(self, snapshot: Dict) -> None:
        """Handle first snapshot - create open trade if position exists."""
        if snapshot["shares"] > Decimal("0"):
            # Position exists in first snapshot - create open trade
            await self._create_open_trade(
                TradeEvent(
                    event_type="opened",
                    timestamp=snapshot["snapshot_timestamp"],
                    whale_address=snapshot["whale_address"],
                    market_id=snapshot["market_id"],
                    outcome_id=snapshot["outcome_id"],
                    previous_shares=Decimal("0"),
                    current_shares=snapshot["shares"],
                    shares_delta=snapshot["shares"],
                    price_at_event=snapshot["current_price"],
                    value_at_event=snapshot["position_value_usd"],
                    pnl_at_event=snapshot["unrealized_pnl"],
                    previous_snapshot_id=None,
                    current_snapshot_id=snapshot["id"],
                    market_title=snapshot.get("market_title"),
                    outcome_title=snapshot.get("outcome_title"),
                )
            )

    async def _process_trade_event(self, event: TradeEvent) -> None:
        """Process a trade event and update derived_trades table."""
        if event.event_type == "opened":
            await self._create_open_trade(event)
        elif event.event_type == "closed":
            await self._close_existing_trade(event)
        elif event.event_type == "increased":
            await self._update_trade_add_shares(event)
        elif event.event_type == "decreased":
            await self._update_trade_remove_shares(event)

    async def _create_open_trade(self, event: TradeEvent) -> None:
        """Create a new open trade record."""
        query = text("""
            INSERT INTO whale_derived_trades (
                whale_address, market_id, outcome_id, trade_status,
                entry_timestamp, entry_shares, entry_price, entry_value_usd,
                entry_snapshot_id, market_title, outcome_title,
                peak_value_usd, peak_unrealized_pnl
            ) VALUES (
                :whale_address, :market_id, :outcome_id, 'open',
                :entry_timestamp, :entry_shares, :entry_price, :entry_value_usd,
                :entry_snapshot_id, :market_title, :outcome_title,
                :peak_value_usd, :peak_unrealized_pnl
            )
            ON CONFLICT (whale_address, market_id, outcome_id, entry_timestamp)
            DO NOTHING
        """)

        await self.session.execute(
            query,
            {
                "whale_address": event.whale_address,
                "market_id": event.market_id,
                "outcome_id": event.outcome_id,
                "entry_timestamp": event.timestamp,
                "entry_shares": float(event.current_shares),
                "entry_price": float(event.price_at_event) if event.price_at_event else None,
                "entry_value_usd": float(event.value_at_event),
                "entry_snapshot_id": event.current_snapshot_id,
                "market_title": event.market_title,
                "outcome_title": event.outcome_title,
                "peak_value_usd": float(event.value_at_event),
                "peak_unrealized_pnl": float(event.pnl_at_event) if event.pnl_at_event else None,
            },
        )
        await self.session.commit()

        self.logger.debug(
            "trade_opened",
            address=event.whale_address[:10],
            market=event.market_id[:20] if event.market_id else None,
            shares=float(event.current_shares),
            value=float(event.value_at_event),
        )

    async def _close_existing_trade(self, event: TradeEvent) -> None:
        """Close an existing open trade."""
        # Find the open trade for this position
        find_query = text("""
            SELECT id, entry_value_usd, entry_timestamp
            FROM whale_derived_trades
            WHERE whale_address = :whale_address
              AND market_id = :market_id
              AND outcome_id = :outcome_id
              AND trade_status = 'open'
            ORDER BY entry_timestamp DESC
            LIMIT 1
        """)

        result = await self.session.execute(
            find_query,
            {
                "whale_address": event.whale_address,
                "market_id": event.market_id,
                "outcome_id": event.outcome_id,
            },
        )
        trade = result.fetchone()

        if not trade:
            self.logger.warning(
                "trade_close_no_open_trade",
                address=event.whale_address[:10],
                market=event.market_id[:20] if event.market_id else None,
            )
            return

        # Calculate P&L and duration
        entry_value = Decimal(str(trade.entry_value_usd))
        # Use the PREVIOUS snapshot's unrealized PnL — it's the last snapshot
        # where shares > 0, so its unrealized_pnl captures actual P&L before
        # the position closed. event.pnl_at_event is from the zero-shares
        # snapshot and is typically 0 or NULL.
        realized_pnl = Decimal("0")
        if event.previous_pnl and event.previous_pnl != Decimal("0"):
            realized_pnl = event.previous_pnl
        elif event.pnl_at_event and event.pnl_at_event != Decimal("0"):
            realized_pnl = event.pnl_at_event  # fallback
        duration_hours = (event.timestamp - trade.entry_timestamp).total_seconds() / 3600
        return_pct = (realized_pnl / entry_value * 100) if entry_value > 0 else Decimal("0")

        # Update the trade
        update_query = text("""
            UPDATE whale_derived_trades
            SET trade_status = 'closed',
                exit_timestamp = :exit_timestamp,
                exit_shares = :exit_shares,
                exit_price = :exit_price,
                exit_value_usd = 0,
                exit_snapshot_id = :exit_snapshot_id,
                realized_pnl = :realized_pnl,
                return_pct = :return_pct,
                duration_hours = :duration_hours,
                updated_at = NOW()
            WHERE id = :trade_id
        """)

        await self.session.execute(
            update_query,
            {
                "trade_id": trade.id,
                "exit_timestamp": event.timestamp,
                "exit_shares": float(event.previous_shares),
                "exit_price": float(event.price_at_event) if event.price_at_event else None,
                "exit_snapshot_id": event.current_snapshot_id,
                "realized_pnl": float(realized_pnl),
                "return_pct": float(return_pct),
                "duration_hours": duration_hours,
            },
        )
        await self.session.commit()

        self.logger.debug(
            "trade_closed",
            address=event.whale_address[:10],
            market=event.market_id[:20] if event.market_id else None,
            pnl=float(realized_pnl),
            duration_hours=round(duration_hours, 1),
        )

    async def _update_trade_add_shares(self, event: TradeEvent) -> None:
        """Handle position increase - update existing trade."""
        # For simplicity, we update the peak values and snapshot reference
        # A more sophisticated approach would create separate trade legs
        update_query = text("""
            UPDATE whale_derived_trades
            SET peak_value_usd = GREATEST(peak_value_usd, :current_value),
                peak_unrealized_pnl = GREATEST(COALESCE(peak_unrealized_pnl, 0), COALESCE(:current_pnl, 0)),
                last_update_snapshot_id = :snapshot_id,
                last_updated_at = NOW(),
                updated_at = NOW()
            WHERE whale_address = :whale_address
              AND market_id = :market_id
              AND outcome_id = :outcome_id
              AND trade_status = 'open'
        """)

        await self.session.execute(
            update_query,
            {
                "whale_address": event.whale_address,
                "market_id": event.market_id,
                "outcome_id": event.outcome_id,
                "current_value": float(event.value_at_event),
                "current_pnl": float(event.pnl_at_event) if event.pnl_at_event else None,
                "snapshot_id": event.current_snapshot_id,
            },
        )
        await self.session.commit()

    async def _update_trade_remove_shares(self, event: TradeEvent) -> None:
        """Handle position decrease - update existing trade."""
        # Similar to increase, just track the update
        await self._update_trade_add_shares(event)

    async def _update_derivation_state(
        self,
        whale_address: str,
        market_id: str,
        outcome_id: str,
        last_snapshot: Dict,
    ) -> None:
        """Update the derivation state for a position."""
        query = text("""
            INSERT INTO whale_trade_derivation_state (
                whale_address, market_id, outcome_id,
                last_processed_timestamp, last_known_shares
            ) VALUES (
                :whale_address, :market_id, :outcome_id,
                :last_processed_timestamp, :last_known_shares
            )
            ON CONFLICT (whale_address, market_id, outcome_id)
            DO UPDATE SET
                last_processed_timestamp = EXCLUDED.last_processed_timestamp,
                last_known_shares = EXCLUDED.last_known_shares,
                updated_at = NOW()
        """)

        await self.session.execute(
            query,
            {
                "whale_address": whale_address,
                "market_id": market_id,
                "outcome_id": outcome_id,
                "last_processed_timestamp": last_snapshot["snapshot_timestamp"],
                "last_known_shares": float(last_snapshot["shares"]),
            },
        )
        await self.session.commit()

    async def backfill_historical_trades(
        self,
        whale_addresses: Optional[List[str]] = None,
    ) -> Dict[str, int]:
        """
        Backfill derived trades from all historical snapshots.

        This should be run once after deployment to populate historical data.

        Args:
            whale_addresses: Optional list of whales to process. If None, process all.

        Returns:
            Statistics dictionary.
        """
        stats = {
            "whales_processed": 0,
            "events_detected": 0,
            "trades_opened": 0,
            "trades_closed": 0,
            "errors": 0,
        }

        if whale_addresses:
            whales = whale_addresses
        else:
            query = text("SELECT DISTINCT whale_address FROM whale_position_snapshots")
            result = await self.session.execute(query)
            whales = [row[0] for row in result.fetchall()]

        self.logger.info(
            "trade_backfill_starting",
            whale_count=len(whales),
        )

        for whale_address in whales:
            try:
                events = await self.derive_trades_for_whale(
                    whale_address,
                    since_timestamp=None,  # Process all snapshots
                )

                stats["whales_processed"] += 1
                stats["events_detected"] += len(events)
                stats["trades_opened"] += sum(1 for e in events if e.event_type == "opened")
                stats["trades_closed"] += sum(1 for e in events if e.event_type == "closed")

                if stats["whales_processed"] % 10 == 0:
                    self.logger.info(
                        "trade_backfill_progress",
                        processed=stats["whales_processed"],
                        total=len(whales),
                        events=stats["events_detected"],
                    )

            except Exception as e:
                # Rollback to clear aborted transaction state
                try:
                    await self.session.rollback()
                except (RuntimeError, AttributeError):
                    pass  # Session may already be closed or invalid
                stats["errors"] += 1
                self.logger.error(
                    "trade_backfill_whale_failed",
                    address=whale_address[:10],
                    error=str(e),
                )

        self.logger.info(
            "trade_backfill_complete",
            **stats,
        )

        return stats

    async def sync_to_trader_profiles(self) -> Dict[str, int]:
        """
        Sync whale tracking data to trader_profiles table.

        This bridges the gap between whale_derived_trades and the factor
        calculation system which uses trader_profiles.

        Returns:
            Statistics dictionary.
        """
        stats = {"synced": 0, "errors": 0}

        try:
            # Sync position-related metrics from derived trades to trader_profiles.
            # Win rate, profitable_trades, total_trades, and total_pnl are NOT
            # set here — those come from profile_trader_from_api() which fetches
            # authoritative cashPnl data from the Polymarket API.
            sync_query = text("""
                INSERT INTO trader_profiles (
                    trader_id,
                    unrealized_pnl,
                    avg_position_size,
                    max_position_size,
                    total_volume_traded,
                    avg_hold_duration_hours,
                    trader_tier,
                    first_trade_date,
                    last_trade_date,
                    total_trades,
                    profitable_trades,
                    losing_trades,
                    win_rate,
                    updated_at
                )
                SELECT
                    whale_address as trader_id,
                    COALESCE(SUM(peak_unrealized_pnl) FILTER (WHERE trade_status = 'open'), 0) as unrealized_pnl,
                    AVG(entry_value_usd) as avg_position_size,
                    MAX(entry_value_usd) as max_position_size,
                    SUM(entry_value_usd) as total_volume_traded,
                    AVG(duration_hours) FILTER (WHERE trade_status = 'closed') as avg_hold_duration_hours,
                    'whale' as trader_tier,
                    MIN(entry_timestamp) as first_trade_date,
                    MAX(COALESCE(exit_timestamp, entry_timestamp)) as last_trade_date,
                    NULL as total_trades,       -- API profiler is source of truth
                    NULL as profitable_trades,  -- API profiler is source of truth
                    NULL as losing_trades,      -- API profiler is source of truth
                    NULL as win_rate,           -- API profiler is source of truth
                    NOW() as updated_at
                FROM whale_derived_trades
                GROUP BY whale_address
                ON CONFLICT (trader_id) DO UPDATE SET
                    unrealized_pnl = EXCLUDED.unrealized_pnl,
                    avg_position_size = EXCLUDED.avg_position_size,
                    max_position_size = EXCLUDED.max_position_size,
                    total_volume_traded = EXCLUDED.total_volume_traded,
                    avg_hold_duration_hours = EXCLUDED.avg_hold_duration_hours,
                    trader_tier = 'whale',
                    last_trade_date = EXCLUDED.last_trade_date,
                    updated_at = NOW()
            """)

            result = await self.session.execute(sync_query)
            await self.session.commit()

            # Count synced
            count_query = text("SELECT COUNT(DISTINCT whale_address) FROM whale_derived_trades")
            count_result = await self.session.execute(count_query)
            stats["synced"] = count_result.scalar() or 0

            self.logger.info(
                "trader_profiles_synced",
                synced=stats["synced"],
            )

        except Exception as e:
            # Rollback to clear aborted transaction state
            try:
                await self.session.rollback()
            except (RuntimeError, AttributeError):
                pass  # Session may already be closed or invalid
            stats["errors"] += 1
            self.logger.error(
                "trader_profiles_sync_failed",
                error=str(e),
            )

        return stats

    async def sync_to_trader_market_activity(self) -> Dict[str, int]:
        """
        Sync whale activity per market to trader_market_activity table.

        This enables factor calculation to see whale activity in specific markets.
        Only syncs markets that exist in the markets table.

        whale_derived_trades stores condition_id (hex) as market_id, while
        trader_market_activity.market_id is an FK to markets.id (numeric).
        We resolve via markets.condition_id to bridge the format gap.

        Returns:
            Statistics dictionary.
        """
        stats = {"synced": 0, "errors": 0}

        # Resolve condition_id (hex) in whale_derived_trades to numeric
        # markets.id via the markets.condition_id column.
        sync_query = text("""
            INSERT INTO trader_market_activity (
                trader_id,
                market_id,
                total_trades,
                total_volume,
                last_trade_timestamp
            )
            SELECT
                wdt.whale_address as trader_id,
                m.id as market_id,
                COUNT(*) as total_trades,
                SUM(wdt.entry_value_usd) as total_volume,
                MAX(COALESCE(wdt.exit_timestamp, wdt.entry_timestamp)) as last_trade_timestamp
            FROM whale_derived_trades wdt
            INNER JOIN markets m ON m.condition_id = wdt.market_id
            WHERE wdt.market_id IS NOT NULL AND wdt.market_id != ''
            GROUP BY wdt.whale_address, m.id
            ON CONFLICT (trader_id, market_id) DO UPDATE SET
                total_trades = EXCLUDED.total_trades,
                total_volume = GREATEST(trader_market_activity.total_volume, EXCLUDED.total_volume),
                last_trade_timestamp = GREATEST(trader_market_activity.last_trade_timestamp, EXCLUDED.last_trade_timestamp),
                updated_at = NOW()
        """)

        max_retries = 3
        for attempt in range(max_retries):
            try:
                async with self._tma_lock:
                    result = await self.session.execute(sync_query)
                    await self.session.commit()

                # Count synced (read-only, no lock needed)
                count_query = text("""
                    SELECT COUNT(*)
                    FROM (
                        SELECT DISTINCT wdt.whale_address, m.id
                        FROM whale_derived_trades wdt
                        INNER JOIN markets m ON m.condition_id = wdt.market_id
                        WHERE wdt.market_id IS NOT NULL AND wdt.market_id != ''
                    ) sub
                """)
                count_result = await self.session.execute(count_query)
                stats["synced"] = count_result.scalar() or 0

                self.logger.info(
                    "trader_market_activity_synced",
                    synced=stats["synced"],
                )
                break  # Success

            except Exception as e:
                await self.session.rollback()
                err_msg = str(e).lower()
                if "deadlock" in err_msg and attempt < max_retries - 1:
                    await asyncio.sleep(0.5 * (attempt + 1))
                    self.logger.warning(
                        "tma_sync_deadlock_retry",
                        attempt=attempt + 1,
                    )
                    continue
                stats["errors"] += 1
                self.logger.error(
                    "trader_market_activity_sync_failed",
                    error=str(e),
                )
                break

        return stats

    async def create_whale_alerts_from_trades(self) -> Dict[str, int]:
        """
        Create whale_alerts from recent derived trade events.

        This enables the WhaleSignalProvider to see whale activity.
        Only creates alerts for markets/outcomes that exist in the DB.

        Returns:
            Statistics dictionary.
        """
        stats = {"created": 0, "errors": 0}

        try:
            # Create alerts for open trades (entries) from last 24 hours
            # Only for markets/outcomes that exist (to satisfy FK constraints)
            # Resolve condition_id (hex) in whale_derived_trades to numeric
            # markets.id via markets.condition_id column.
            alerts_query = text("""
                INSERT INTO whale_alerts (
                    trader_id,
                    market_id,
                    outcome_id,
                    alert_type,
                    trade_size,
                    position_change,
                    trader_win_rate,
                    timestamp
                )
                SELECT
                    wdt.whale_address as trader_id,
                    m.id as market_id,
                    o.id as outcome_id,
                    CASE
                        WHEN wdt.trade_status = 'open' THEN 'position_opened_high'
                        WHEN wdt.trade_status = 'closed' THEN 'position_closed_high'
                        ELSE 'position_change_medium'
                    END as alert_type,
                    wdt.entry_value_usd as trade_size,
                    wdt.entry_shares as position_change,
                    COALESCE(tp.win_rate, 0.5) as trader_win_rate,
                    COALESCE(wdt.exit_timestamp, wdt.entry_timestamp) as timestamp
                FROM whale_derived_trades wdt
                INNER JOIN markets m ON m.condition_id = wdt.market_id
                INNER JOIN outcomes o ON m.id = o.market_id
                LEFT JOIN trader_profiles tp ON wdt.whale_address = tp.trader_id
                WHERE (wdt.entry_timestamp >= NOW() - INTERVAL '24 hours'
                   OR wdt.exit_timestamp >= NOW() - INTERVAL '24 hours')
                ON CONFLICT DO NOTHING
            """)

            result = await self.session.execute(alerts_query)
            await self.session.commit()

            # Count created
            count_query = text("""
                SELECT COUNT(*)
                FROM whale_alerts
                WHERE timestamp >= NOW() - INTERVAL '24 hours'
            """)
            count_result = await self.session.execute(count_query)
            stats["created"] = count_result.scalar() or 0

            self.logger.info(
                "whale_alerts_created",
                created=stats["created"],
            )

        except Exception as e:
            await self.session.rollback()
            stats["errors"] += 1
            self.logger.error(
                "whale_alerts_creation_failed",
                error=str(e),
            )

        return stats

    async def sync_all_downstream(self) -> Dict[str, Dict[str, int]]:
        """
        Sync all downstream tables for factor calculation.

        Call this after deriving trades to update:
        - trader_profiles
        - trader_market_activity
        - whale_alerts

        Returns:
            Combined statistics.
        """
        results = {
            "trader_profiles": await self.sync_to_trader_profiles(),
            "trader_market_activity": await self.sync_to_trader_market_activity(),
            "whale_alerts": await self.create_whale_alerts_from_trades(),
        }

        self.logger.info(
            "downstream_sync_complete",
            profiles=results["trader_profiles"]["synced"],
            market_activity=results["trader_market_activity"]["synced"],
            alerts=results["whale_alerts"]["created"],
        )

        return results
