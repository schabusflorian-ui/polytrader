"""
Whale Position Monitor.

Monitors whale position changes in real-time by:
1. Periodically fetching positions for all known whales
2. Detecting significant position changes
3. Generating alerts for large moves
4. Tracking position history for analysis
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from typing import Dict, List, Optional, Set

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from polytrader.core.logging import get_logger
from polytrader.data.polymarket.data_client import DataClient
from polytrader.analytics.factors.curated_whales import get_all_whale_addresses

logger = get_logger(__name__)


@dataclass
class PositionChange:
    """Detected change in a whale's position."""
    
    whale_address: str
    market_id: str
    outcome_id: str
    market_title: str
    outcome_name: str
    
    # Position changes
    previous_size: Decimal
    current_size: Decimal
    size_delta: Decimal
    percent_change: float
    
    # Value changes
    previous_value: Decimal
    current_value: Decimal
    value_delta: Decimal
    
    # P&L changes
    previous_pnl: Decimal
    current_pnl: Decimal
    pnl_delta: Decimal
    
    # Metadata
    timestamp: datetime
    change_type: str  # 'increase', 'decrease', 'new', 'closed'
    significance: str  # 'low', 'medium', 'high', 'critical'


@dataclass
class WhaleSnapshot:
    """Snapshot of a whale's positions at a point in time."""
    
    whale_address: str
    timestamp: datetime
    positions: List[dict]
    total_value: Decimal
    total_pnl: Decimal
    position_count: int


class WhalePositionMonitor:
    """
    Service for monitoring whale position changes in real-time.
    
    This service:
    1. Periodically fetches positions for all known whales
    2. Compares with previous snapshots to detect changes
    3. Generates alerts for significant changes
    4. Stores position history for analysis
    
    Typical usage:
    - Run every 15 minutes via scheduled task
    - Generate alerts for position changes > $10k
    - Track whale activity for factor analysis
    """
    
    def __init__(
        self,
        session: AsyncSession,
        data_client: Optional[DataClient] = None
    ):
        """
        Initialize the whale position monitor.
        
        Args:
            session: Database session
            data_client: Polymarket Data API client
        """
        self.session = session
        self.data_client = data_client or DataClient()
        self.logger = logger
        
        # Cache of previous snapshots (in-memory for quick comparison)
        self._snapshot_cache: Dict[str, WhaleSnapshot] = {}
    
    async def monitor_whale(
        self,
        whale_address: str,
        alert_threshold: Decimal = Decimal("10000")
    ) -> List[PositionChange]:
        """
        Monitor a single whale for position changes.
        
        Args:
            whale_address: Wallet address to monitor
            alert_threshold: Minimum value change to generate alert (default: $10k)
            
        Returns:
            List of detected position changes
        """
        try:
            # Fetch current positions from API
            current_positions = self.data_client.get_user_positions(
                user=whale_address,
                limit=500,
                sort_by="CASHPNL",
                sort_direction="DESC"
            )
            
            if not current_positions:
                self.logger.debug(
                    "no_positions_for_whale",
                    address=whale_address[:10]
                )
                return []
            
            # Create current snapshot
            current_snapshot = WhaleSnapshot(
                whale_address=whale_address,
                timestamp=datetime.now(timezone.utc),
                positions=current_positions,
                total_value=sum(Decimal(str(p.get('currentValue', 0))) for p in current_positions),
                total_pnl=sum(Decimal(str(p.get('cashPnl', 0))) for p in current_positions),
                position_count=len(current_positions)
            )
            
            # Get previous snapshot
            previous_snapshot = await self._get_previous_snapshot(whale_address)
            
            if not previous_snapshot:
                # First time monitoring this whale - store snapshot and return
                await self._save_snapshot(current_snapshot)
                self._snapshot_cache[whale_address] = current_snapshot
                self.logger.info(
                    "whale_monitoring_started",
                    address=whale_address[:10],
                    positions=current_snapshot.position_count
                )
                return []
            
            # Detect changes
            changes = self._detect_changes(
                previous_snapshot,
                current_snapshot,
                alert_threshold
            )
            
            # Save current snapshot
            await self._save_snapshot(current_snapshot)
            self._snapshot_cache[whale_address] = current_snapshot
            
            # Generate alerts for significant changes
            for change in changes:
                if change.significance in ['high', 'critical']:
                    await self._create_whale_alert(change)
            
            if changes:
                self.logger.info(
                    "whale_changes_detected",
                    address=whale_address[:10],
                    changes=len(changes),
                    significant=len([c for c in changes if c.significance in ['high', 'critical']])
                )
            
            return changes
            
        except Exception as e:
            self.logger.error(
                "whale_monitoring_failed",
                address=whale_address[:10],
                error=str(e)
            )
            return []
    
    async def monitor_all_whales(
        self,
        alert_threshold: Decimal = Decimal("10000")
    ) -> Dict[str, List[PositionChange]]:
        """
        Monitor all known whales for position changes.
        
        Args:
            alert_threshold: Minimum value change to generate alert
            
        Returns:
            Dictionary mapping whale addresses to their position changes
        """
        whale_addresses = get_all_whale_addresses()
        
        if not whale_addresses:
            self.logger.warning("no_whales_to_monitor")
            return {}
        
        results = {}
        
        for address in whale_addresses:
            changes = await self.monitor_whale(address, alert_threshold)
            if changes:
                results[address] = changes
        
        self.logger.info(
            "whale_monitoring_complete",
            whales_monitored=len(whale_addresses),
            whales_with_changes=len(results),
            total_changes=sum(len(changes) for changes in results.values())
        )
        
        return results
    
    async def save_historical_snapshots(
        self,
        whale_addresses: Optional[List[str]] = None,
        limit_per_whale: int = 100
    ) -> Dict[str, int]:
        """
        Save historical position snapshots for whales (scheduled task).
        
        This method should be called every 6 hours to build historical data.
        It fetches current positions and stores them as snapshots without
        comparing to previous states.
        
        Args:
            whale_addresses: List of whale addresses to snapshot (uses all if None)
            limit_per_whale: Maximum positions to fetch per whale
            
        Returns:
            Dictionary with statistics: whales processed, positions saved, errors
        """
        if whale_addresses is None:
            whale_addresses = get_all_whale_addresses()
        
        stats = {
            "whales_processed": 0,
            "total_positions_saved": 0,
            "errors": 0
        }
        
        self.logger.info(
            "starting_historical_snapshot_collection",
            whale_count=len(whale_addresses)
        )
        
        for address in whale_addresses:
            try:
                # Fetch current positions from API
                current_positions = self.data_client.get_user_positions(
                    user=address,
                    limit=limit_per_whale,
                    sort_by="CASHPNL",
                    sort_direction="DESC"
                )
                
                if not current_positions:
                    self.logger.debug(
                        "no_positions_for_whale_snapshot",
                        address=address[:10]
                    )
                    stats["whales_processed"] += 1
                    continue
                
                # Create snapshot
                snapshot = WhaleSnapshot(
                    whale_address=address,
                    timestamp=datetime.now(timezone.utc),
                    positions=current_positions,
                    total_value=sum(Decimal(str(p.get('currentValue', 0))) for p in current_positions),
                    total_pnl=sum(Decimal(str(p.get('cashPnl', 0))) for p in current_positions),
                    position_count=len(current_positions)
                )
                
                # Save to database
                await self._save_snapshot(snapshot)
                
                stats["whales_processed"] += 1
                stats["total_positions_saved"] += len(current_positions)
                
                self.logger.debug(
                    "whale_snapshot_saved",
                    address=address[:10],
                    positions=len(current_positions),
                    total_value=float(snapshot.total_value)
                )
                
            except Exception as e:
                stats["errors"] += 1
                self.logger.error(
                    "whale_snapshot_failed",
                    address=address[:10],
                    error=str(e)
                )
        
        self.logger.info(
            "historical_snapshot_collection_complete",
            **stats
        )
        
        return stats
    
    def _detect_changes(
        self,
        previous: WhaleSnapshot,
        current: WhaleSnapshot,
        threshold: Decimal
    ) -> List[PositionChange]:
        """
        Detect position changes between two snapshots.
        
        Args:
            previous: Previous snapshot
            current: Current snapshot
            threshold: Minimum value change to report
            
        Returns:
            List of detected changes
        """
        changes = []
        
        # Build position maps for comparison
        prev_positions = {
            p.get('conditionId'): p for p in previous.positions
        }
        curr_positions = {
            p.get('conditionId'): p for p in current.positions
        }
        
        # Check for new positions
        for condition_id, curr_pos in curr_positions.items():
            if condition_id not in prev_positions:
                # New position
                current_value = Decimal(str(curr_pos.get('currentValue', 0)))
                
                if current_value >= threshold:
                    changes.append(PositionChange(
                        whale_address=current.whale_address,
                        market_id=curr_pos.get('slug', 'unknown'),
                        outcome_id=condition_id,
                        market_title=curr_pos.get('title', 'Unknown'),
                        outcome_name=curr_pos.get('outcome', 'Unknown'),
                        previous_size=Decimal("0"),
                        current_size=Decimal(str(curr_pos.get('size', 0))),
                        size_delta=Decimal(str(curr_pos.get('size', 0))),
                        percent_change=float('inf'),
                        previous_value=Decimal("0"),
                        current_value=current_value,
                        value_delta=current_value,
                        previous_pnl=Decimal("0"),
                        current_pnl=Decimal(str(curr_pos.get('cashPnl', 0))),
                        pnl_delta=Decimal(str(curr_pos.get('cashPnl', 0))),
                        timestamp=current.timestamp,
                        change_type='new',
                        significance=self._calculate_significance(current_value, threshold)
                    ))
        
        # Check for closed positions
        for condition_id, prev_pos in prev_positions.items():
            if condition_id not in curr_positions:
                # Position closed
                previous_value = Decimal(str(prev_pos.get('currentValue', 0)))
                
                if previous_value >= threshold:
                    changes.append(PositionChange(
                        whale_address=current.whale_address,
                        market_id=prev_pos.get('slug', 'unknown'),
                        outcome_id=condition_id,
                        market_title=prev_pos.get('title', 'Unknown'),
                        outcome_name=prev_pos.get('outcome', 'Unknown'),
                        previous_size=Decimal(str(prev_pos.get('size', 0))),
                        current_size=Decimal("0"),
                        size_delta=-Decimal(str(prev_pos.get('size', 0))),
                        percent_change=-100.0,
                        previous_value=previous_value,
                        current_value=Decimal("0"),
                        value_delta=-previous_value,
                        previous_pnl=Decimal(str(prev_pos.get('cashPnl', 0))),
                        current_pnl=Decimal("0"),
                        pnl_delta=-Decimal(str(prev_pos.get('cashPnl', 0))),
                        timestamp=current.timestamp,
                        change_type='closed',
                        significance=self._calculate_significance(previous_value, threshold)
                    ))
        
        # Check for size changes in existing positions
        for condition_id in set(prev_positions.keys()) & set(curr_positions.keys()):
            prev_pos = prev_positions[condition_id]
            curr_pos = curr_positions[condition_id]
            
            prev_size = Decimal(str(prev_pos.get('size', 0)))
            curr_size = Decimal(str(curr_pos.get('size', 0)))
            size_delta = curr_size - prev_size
            
            prev_value = Decimal(str(prev_pos.get('currentValue', 0)))
            curr_value = Decimal(str(curr_pos.get('currentValue', 0)))
            value_delta = curr_value - prev_value
            
            # Only report if change exceeds threshold
            if abs(value_delta) >= threshold:
                percent_change = float(size_delta / prev_size * 100) if prev_size > 0 else 0
                
                changes.append(PositionChange(
                    whale_address=current.whale_address,
                    market_id=curr_pos.get('slug', 'unknown'),
                    outcome_id=condition_id,
                    market_title=curr_pos.get('title', 'Unknown'),
                    outcome_name=curr_pos.get('outcome', 'Unknown'),
                    previous_size=prev_size,
                    current_size=curr_size,
                    size_delta=size_delta,
                    percent_change=percent_change,
                    previous_value=prev_value,
                    current_value=curr_value,
                    value_delta=value_delta,
                    previous_pnl=Decimal(str(prev_pos.get('cashPnl', 0))),
                    current_pnl=Decimal(str(curr_pos.get('cashPnl', 0))),
                    pnl_delta=Decimal(str(curr_pos.get('cashPnl', 0))) - Decimal(str(prev_pos.get('cashPnl', 0))),
                    timestamp=current.timestamp,
                    change_type='increase' if size_delta > 0 else 'decrease',
                    significance=self._calculate_significance(abs(value_delta), threshold)
                ))
        
        return changes
    
    def _calculate_significance(self, value_change: Decimal, threshold: Decimal) -> str:
        """Calculate significance level of a position change.
        
        Args:
            value_change: Absolute value of the change
            threshold: Base threshold for alerts
            
        Returns:
            Significance level: 'low', 'medium', 'high', or 'critical'
        """
        if value_change >= threshold * 10:  # >$100k
            return 'critical'
        elif value_change >= threshold * 5:  # >$50k
            return 'high'
        elif value_change >= threshold * 2:  # >$20k
            return 'medium'
        else:
            return 'low'
    
    async def _get_previous_snapshot(self, whale_address: str) -> Optional[WhaleSnapshot]:
        """Get the most recent snapshot for a whale.
        
        Args:
            whale_address: Wallet address
            
        Returns:
            Previous snapshot if found, None otherwise
        """
        # Check in-memory cache first
        if whale_address in self._snapshot_cache:
            return self._snapshot_cache[whale_address]
        
        # Query from database (per-row schema from migration 026d; aggregate to snapshot)
        try:
            query = text("""
                SELECT
                    snapshot_timestamp,
                    whale_address,
                    COUNT(*) as position_count,
                    COALESCE(SUM(position_value_usd), 0) as total_value,
                    COALESCE(SUM(unrealized_pnl), 0) as total_pnl
                FROM whale_position_snapshots
                WHERE whale_address = :whale_address
                GROUP BY snapshot_timestamp, whale_address
                ORDER BY snapshot_timestamp DESC
                LIMIT 1
            """)
            result = await self.session.execute(query, {"whale_address": whale_address})
            row = result.fetchone()
            if not row:
                return None

            snapshot = WhaleSnapshot(
                whale_address=whale_address,
                timestamp=row.snapshot_timestamp,
                positions=[],  # Individual positions not aggregated here
                total_value=Decimal(str(row.total_value)) if row.total_value else Decimal("0"),
                total_pnl=Decimal(str(row.total_pnl)) if row.total_pnl else Decimal("0"),
                position_count=row.position_count or 0,
            )
            self._snapshot_cache[whale_address] = snapshot
            return snapshot
        except Exception as e:
            self.logger.warning(
                "previous_snapshot_query_failed",
                address=whale_address[:10],
                error=str(e),
            )
            return None
    
    async def _save_snapshot(self, snapshot: WhaleSnapshot) -> None:
        """Save a whale position snapshot to database (per-row schema from migration 026d).

        Each position is stored as a separate row with whale_address, market_id,
        outcome_id, shares, current_price, position_value_usd, unrealized_pnl.

        Args:
            snapshot: Snapshot to save
        """
        try:
            # Round timestamp to nearest 15-minute interval for trade derivation
            # This gives sufficient granularity to detect trade entries/exits
            snapshot_timestamp = snapshot.timestamp.replace(
                minute=(snapshot.timestamp.minute // 15) * 15,
                second=0,
                microsecond=0
            )

            # Insert per-position rows (skip if no structured positions available)
            # Use savepoints to handle individual position failures gracefully
            insert_query = text("""
                INSERT INTO whale_position_snapshots (
                    snapshot_timestamp,
                    whale_address,
                    market_id,
                    outcome_id,
                    shares,
                    entry_price,
                    current_price,
                    position_value_usd,
                    unrealized_pnl,
                    trader_tier,
                    created_at
                ) VALUES (
                    :snapshot_timestamp,
                    :whale_address,
                    :market_id,
                    :outcome_id,
                    :shares,
                    :entry_price,
                    :current_price,
                    :position_value_usd,
                    :unrealized_pnl,
                    :trader_tier,
                    :created_at
                )
                ON CONFLICT (snapshot_timestamp, whale_address, market_id, outcome_id)
                DO UPDATE SET
                    shares = EXCLUDED.shares,
                    current_price = EXCLUDED.current_price,
                    position_value_usd = EXCLUDED.position_value_usd,
                    unrealized_pnl = EXCLUDED.unrealized_pnl
            """)

            positions_saved = 0
            if snapshot.positions:
                for pos in snapshot.positions:
                    # Handle both dict and object positions
                    # API returns: conditionId (market), asset (token ID - unique per outcome)
                    # outcomeIndex is just 0 or 1, not suitable for unique constraint
                    if isinstance(pos, dict):
                        market_id = pos.get("market_id", pos.get("conditionId", ""))
                        # Use asset (token ID) as outcome_id - it's unique per outcome
                        outcome_id = pos.get("outcome_id", pos.get("asset", pos.get("outcomeIndex", "")))
                        shares = pos.get("shares", pos.get("size", 0))
                        entry_price = pos.get("entry_price", pos.get("avgPrice", 0))
                        current_price = pos.get("current_price", pos.get("curPrice", 0))
                        value = pos.get("position_value_usd", pos.get("currentValue", 0))
                        # API returns cashPnl, not pnl
                        pnl = pos.get("unrealized_pnl", pos.get("cashPnl", 0))
                    else:
                        market_id = getattr(pos, "market_id", "")
                        outcome_id = getattr(pos, "outcome_id", "")
                        shares = getattr(pos, "shares", 0)
                        entry_price = getattr(pos, "entry_price", 0)
                        current_price = getattr(pos, "current_price", 0)
                        value = getattr(pos, "position_value_usd", 0)
                        pnl = getattr(pos, "unrealized_pnl", 0)

                    # Use savepoint for each position to handle failures gracefully
                    try:
                        async with self.session.begin_nested():
                            await self.session.execute(insert_query, {
                                "snapshot_timestamp": snapshot_timestamp,
                                "whale_address": snapshot.whale_address,
                                "market_id": str(market_id),
                                "outcome_id": str(outcome_id),
                                "shares": float(shares) if shares else 0,
                                "entry_price": float(entry_price) if entry_price else None,
                                "current_price": float(current_price) if current_price else 0,
                                "position_value_usd": float(value) if value else 0,
                                "unrealized_pnl": float(pnl) if pnl else None,
                                "trader_tier": "whale",
                                "created_at": snapshot.timestamp,
                            })
                        positions_saved += 1
                    except Exception as pos_err:
                        # Log and continue - individual position failures shouldn't break batch
                        # Use WARNING so it's visible in Railway logs (not hidden at DEBUG)
                        self.logger.warning(
                            "position_insert_skipped",
                            address=snapshot.whale_address[:10],
                            market_id=str(market_id)[:20],
                            error=str(pos_err)[:100],
                        )

            # Log summary of positions saved for this snapshot
            if snapshot.positions:
                self.logger.info(
                    "whale_positions_batch_complete",
                    address=snapshot.whale_address[:10],
                    positions_saved=positions_saved,
                    positions_attempted=len(snapshot.positions),
                )

            # Commit whale_position_snapshots first (critical data)
            await self.session.commit()

            # Update trader_market_activity for factor calculations (best-effort)
            # Group positions by condition_id (hex) to aggregate per-market activity
            try:
                market_activity = {}
                for pos in snapshot.positions:
                    if isinstance(pos, dict):
                        condition_id = pos.get("market_id", pos.get("conditionId", ""))
                        value = float(pos.get("position_value_usd", pos.get("currentValue", 0)) or 0)
                        volume = float(pos.get("total_bought", pos.get("initialValue", value)) or 0)
                    else:
                        condition_id = getattr(pos, "market_id", "")
                        value = float(getattr(pos, "position_value_usd", 0) or 0)
                        volume = float(getattr(pos, "total_bought", value) or 0)

                    if condition_id:
                        if condition_id not in market_activity:
                            market_activity[condition_id] = {"count": 0, "volume": 0, "value": 0}
                        market_activity[condition_id]["count"] += 1
                        market_activity[condition_id]["volume"] += volume
                        market_activity[condition_id]["value"] += value

                # Resolve condition_ids (hex) to numeric market IDs via markets.condition_id.
                # trader_market_activity.market_id is an FK to markets.id (numeric).
                condition_ids_to_check = list(market_activity.keys())
                condition_to_market_id = {}
                if condition_ids_to_check:
                    resolve_query = text(
                        "SELECT id, condition_id FROM markets WHERE condition_id = ANY(:condition_ids)"
                    )
                    resolve_result = await self.session.execute(
                        resolve_query,
                        {"condition_ids": condition_ids_to_check}
                    )
                    condition_to_market_id = {
                        row.condition_id: row.id for row in resolve_result.fetchall()
                    }

                # Upsert TMA with retry for deadlock resilience.
                # WhaleTradeDeriver.sync_to_trader_market_activity() runs concurrently
                # (every 5 min) and can deadlock with these per-row upserts.
                max_retries = 3
                for attempt in range(max_retries):
                    try:
                        for condition_id, activity in market_activity.items():
                            numeric_market_id = condition_to_market_id.get(condition_id)
                            if not numeric_market_id:
                                # Market not in our DB — skip to prevent FK constraint violations
                                continue

                            # Upsert TMA: only update volume and timestamp from snapshots.
                            # total_trades is owned by WhaleTradeDeriver which detects
                            # actual trade events from position deltas — snapshots are
                            # observations, not trades, so we don't increment trade count.
                            activity_query = text("""
                                INSERT INTO trader_market_activity
                                (trader_id, market_id, total_trades, total_volume,
                                 last_trade_timestamp, updated_at)
                                VALUES
                                (:trader_id, :market_id, 0, :total_volume,
                                 :last_trade_timestamp, NOW())
                                ON CONFLICT (trader_id, market_id)
                                DO UPDATE SET
                                    total_volume = GREATEST(trader_market_activity.total_volume, EXCLUDED.total_volume),
                                    last_trade_timestamp = GREATEST(trader_market_activity.last_trade_timestamp, EXCLUDED.last_trade_timestamp),
                                    updated_at = NOW()
                            """)

                            await self.session.execute(activity_query, {
                                "trader_id": snapshot.whale_address,
                                "market_id": numeric_market_id,
                                "total_volume": activity["volume"],
                                "last_trade_timestamp": snapshot_timestamp,
                            })

                        await self.session.commit()
                        break  # Success
                    except Exception as retry_err:
                        await self.session.rollback()
                        err_msg = str(retry_err).lower()
                        if "deadlock" in err_msg and attempt < max_retries - 1:
                            import asyncio
                            await asyncio.sleep(0.5 * (attempt + 1))
                            self.logger.debug(
                                "tma_deadlock_retry",
                                address=snapshot.whale_address[:10],
                                attempt=attempt + 1,
                            )
                            continue
                        # Non-deadlock error or final attempt — give up
                        self.logger.debug(
                            "trader_market_activity_update_skipped",
                            address=snapshot.whale_address[:10],
                            reason=str(retry_err)[:100],
                        )
                        break
            except Exception as activity_err:
                # trader_market_activity update is best-effort, don't fail the snapshot
                # Rollback to reset transaction state and prevent cascading savepoint errors
                await self.session.rollback()
                self.logger.debug(
                    "trader_market_activity_update_skipped",
                    address=snapshot.whale_address[:10],
                    reason=str(activity_err)[:100],
                )
            self._snapshot_cache[snapshot.whale_address] = snapshot
            self.logger.debug(
                "snapshot_saved",
                address=snapshot.whale_address[:10],
                positions=snapshot.position_count,
                total_value=float(snapshot.total_value),
                snapshot_time=snapshot_timestamp.isoformat(),
                market_activity_records=len(market_activity),
            )
        except Exception as e:
            self.logger.error(
                "snapshot_save_failed",
                address=snapshot.whale_address[:10],
                error=str(e),
            )
            await self.session.rollback()
    
    async def _create_whale_alert(self, change: PositionChange) -> None:
        """Create an alert for a significant position change.

        Args:
            change: Position change to alert on
        """
        try:
            # Verify market exists in our DB before inserting (prevents FK violation spam).
            # The whale service tracks ALL Polymarket markets but our markets table only has
            # a subset discovered by the collection service.
            market_check = text("SELECT 1 FROM markets WHERE id = :market_id LIMIT 1")
            result = await self.session.execute(market_check, {"market_id": change.market_id})
            if not result.fetchone():
                self.logger.debug(
                    "whale_alert_skipped_unknown_market",
                    market_id=change.market_id[:40] if change.market_id else None,
                    address=change.whale_address[:10],
                )
                return

            # Get trader info for the alert
            query = text("""
                SELECT win_rate, trader_tier
                FROM trader_profiles
                WHERE trader_id = :trader_id
            """)

            result = await self.session.execute(query, {"trader_id": change.whale_address})
            row = result.fetchone()

            win_rate = row.win_rate if row else None
            trader_tier = row.trader_tier if row else "unknown"

            # Insert whale alert
            alert_query = text("""
                INSERT INTO whale_alerts (
                    trader_id,
                    market_id,
                    outcome_id,
                    alert_type,
                    trade_size,
                    position_change,
                    trader_win_rate,
                    timestamp
                ) VALUES (
                    :trader_id,
                    :market_id,
                    :outcome_id,
                    :alert_type,
                    :trade_size,
                    :position_change,
                    :trader_win_rate,
                    :timestamp
                )
            """)

            await self.session.execute(alert_query, {
                "trader_id": change.whale_address,
                "market_id": change.market_id,
                "outcome_id": change.outcome_id,
                "alert_type": f"{change.change_type}_{change.significance}",
                "trade_size": float(abs(change.value_delta)),
                "position_change": float(change.size_delta),
                "trader_win_rate": win_rate,
                "timestamp": change.timestamp
            })

            await self.session.commit()

            self.logger.info(
                "whale_alert_created",
                address=change.whale_address[:10],
                market=change.market_title[:50],
                change_type=change.change_type,
                significance=change.significance,
                value_delta=float(change.value_delta)
            )

        except Exception as e:
            self.logger.error(
                "whale_alert_creation_failed",
                address=change.whale_address[:10],
                error=str(e)
            )
            await self.session.rollback()
