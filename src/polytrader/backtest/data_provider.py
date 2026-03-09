"""
Historical data provider for backtesting.

Loads historical market data with strict time boundaries to prevent look-ahead bias.

PERFORMANCE OPTIMIZATION:
- Use prefetch_market_data() at backtest start to load all data in batch
- Reduces queries from O(markets * timesteps) to O(1)
- Typical speedup: 100-1000x for multi-day backtests
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from decimal import Decimal
from functools import lru_cache
from typing import Optional

import pandas as pd

from polytrader.core.logging import get_logger
from polytrader.core.models import OHLCVBar
from polytrader.core.models_polymarket import Market, OrderbookSnapshot, Outcome
from polytrader.core.orderbook_utils import complement_orderbook, is_binary_no_outcome
from polytrader.core.types import Timeframe
from polytrader.data.storage import (
    Database,
    MarketRepository,
    OHLCVBarRepository,
    OrderbookSnapshotRepository,
    OutcomeRepository,
    get_database,
)
from polytrader.backtest.ohlcv_preprocessor import fill_ohlcv_gaps, should_fill_gaps

logger = get_logger(__name__)


def _ensure_aware(dt: datetime | None) -> datetime | None:
    """Ensure a datetime is timezone-aware (assume UTC if naive)."""
    if dt is None:
        return None
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt


# Memory limits for prefetch data
DEFAULT_MAX_PREFETCH_MB = 2000  # 2GB max prefetch memory
BYTES_PER_OHLCV_BAR = 200
BYTES_PER_ORDERBOOK_SNAPSHOT = 300


class DataProvider:
    """Provides historical data for backtesting with strict time boundaries."""

    def __init__(
        self,
        database: Optional[Database] = None,
        enable_caching: bool = True,
        max_prefetch_mb: int = DEFAULT_MAX_PREFETCH_MB,
    ) -> None:
        """Initialize data provider.

        Args:
            database: Database instance (uses global if None).
            enable_caching: Enable caching of market data for performance.
            max_prefetch_mb: Maximum memory for prefetch data in MB.
        """
        self.database = database or get_database()
        self.enable_caching = enable_caching
        self.max_prefetch_mb = max_prefetch_mb
        
        # Cache for market data
        self._market_cache: dict[str, Market] = {}
        self._ohlcv_cache: dict[tuple[str, str, str, datetime, datetime], list[OHLCVBar]] = {}
        self._orderbook_cache: dict[tuple[str, str, datetime, datetime], list[OrderbookSnapshot]] = {}
        self._market_state_cache: dict[tuple[str, datetime], Optional[dict]] = {}
        
        # Prefetched data for batch operations
        self._prefetched: bool = False
        self._prefetch_start: Optional[datetime] = None
        self._prefetch_end: Optional[datetime] = None
        self._prefetch_ohlcv: dict[str, dict[str, list[OHLCVBar]]] = {}  # market_id -> outcome_id -> bars
        self._prefetch_orderbook: dict[str, dict[str, list[OrderbookSnapshot]]] = {}  # market_id -> outcome_id -> snapshots
        self._prefetch_outcomes: dict[str, list[Outcome]] = {}  # market_id -> outcomes
        self._prefetch_markets: dict[str, Market] = {}  # market_id -> market

    def prefetch_market_data(
        self,
        market_ids: list[str],
        start_date: datetime,
        end_date: datetime,
        timeframes: Optional[list[Timeframe]] = None,
        enable_orderbook_prefetch: bool = True,
    ) -> None:
        """Prefetch all market data for batch backtesting.

        CRITICAL PERFORMANCE OPTIMIZATION:
        Call this ONCE at backtest start to load all data in 3 queries total.
        Subsequent get_market_state_at_timestamp() calls use prefetched data.

        If all requested market_ids are already prefetched for the same date
        range, this is a no-op.  This allows ``run_backtest()`` to be called
        repeatedly (e.g. per-market) without redundant DB round-trips.

        Args:
            market_ids: List of market IDs to prefetch.
            start_date: Start date for data range.
            end_date: End date for data range.
            timeframes: Timeframes to load (default: [1m, 1h, 1d]).
        """
        if not market_ids:
            return

        # Skip if all requested markets are already prefetched for this range
        if (
            self._prefetched
            and self._prefetch_start == start_date
            and self._prefetch_end == end_date
            and all(mid in self._prefetch_markets for mid in market_ids)
        ):
            logger.debug(
                "prefetch_skipped_already_loaded",
                market_count=len(market_ids),
            )
            return
        
        timeframes = timeframes or [Timeframe.MINUTE_1, Timeframe.HOUR_1, Timeframe.DAY_1]
        
        logger.info(
            "prefetching_market_data",
            market_count=len(market_ids),
            start_date=start_date.isoformat(),
            end_date=end_date.isoformat(),
            timeframes=[t.value for t in timeframes],
        )
        
        with self.database.session() as session:
            market_repo = MarketRepository(session)
            outcome_repo = OutcomeRepository(session)
            ohlcv_repo = OHLCVBarRepository(session)
            orderbook_repo = OrderbookSnapshotRepository(session)
            
            # BATCH QUERY 1: Load all markets in one query
            from polytrader.data.storage.models import MarketModel

            db_markets = (
                session.query(MarketModel)
                .filter(MarketModel.id.in_(market_ids))
                .all()
            )
            skipped_condition_id = 0
            for db_market in db_markets:
                # Skip markets with condition_id (0x...) instead of numeric ID
                if db_market.id and str(db_market.id).strip().lower().startswith("0x"):
                    skipped_condition_id += 1
                    continue

                self._prefetch_markets[db_market.id] = Market(
                    id=db_market.id,
                    slug=db_market.slug,
                    question=db_market.question,
                    description=db_market.description,
                    category=db_market.category,
                    status=db_market.status,
                    market_type=db_market.market_type,
                    start_date=db_market.start_date,
                    end_date=db_market.end_date,
                    resolution_date=db_market.resolution_date,
                    resolved_outcome_id=db_market.resolved_outcome_id,
                    volume_total=db_market.volume_total,
                    volume_24h=db_market.volume_24h,
                    liquidity=db_market.liquidity,
                )

            if skipped_condition_id:
                logger.debug(
                    "prefetch_skipped_condition_id_markets",
                    skipped=skipped_condition_id,
                    note="Use numeric Polymarket id; run canonicalization to fix DB.",
                )

            # BATCH QUERY 2: Load all outcomes
            outcomes_by_market = outcome_repo.get_by_markets_batch(market_ids)
            for market_id, db_outcomes in outcomes_by_market.items():
                self._prefetch_outcomes[market_id] = [
                    Outcome(
                        id=o.id,
                        market_id=o.market_id,
                        name=o.name,
                        clob_token_id=o.clob_token_id,
                        price=o.price,
                        resolved_price=o.resolved_price,
                        is_winning=o.is_winning,
                    )
                    for o in db_outcomes
                ]
            
            # BATCH QUERY 3: Load all OHLCV bars using bulk query
            # Build (market_id, outcome_id) pairs for all markets × outcomes
            all_pairs: list[tuple[str, str]] = []
            for market_id in market_ids:
                self._prefetch_ohlcv.setdefault(market_id, {})
                for outcome in self._prefetch_outcomes.get(market_id, []):
                    self._prefetch_ohlcv[market_id].setdefault(outcome.id, [])
                    all_pairs.append((market_id, outcome.id))

            # Fetch in chunks to avoid oversized SQL IN clauses
            PAIR_CHUNK = 500
            for timeframe in timeframes:
                for chunk_start in range(0, len(all_pairs), PAIR_CHUNK):
                    pair_chunk = all_pairs[chunk_start: chunk_start + PAIR_CHUNK]
                    batch = ohlcv_repo.get_recent_batch(
                        market_outcome_pairs=pair_chunk,
                        timeframe=timeframe.value,
                        since=start_date,
                        until=end_date,
                        limit=500000,
                    )
                    for (mid, oid), bars in batch.items():
                        for bar in bars:
                            ohlcv_bar = OHLCVBar(
                                market_id=bar.market_id,
                                outcome_id=bar.outcome_id,
                                timestamp=bar.timestamp,
                                timeframe=Timeframe(bar.timeframe),
                                open=bar.open,
                                high=bar.high,
                                low=bar.low,
                                close=bar.close,
                                volume=bar.volume,
                            )
                            self._prefetch_ohlcv[mid][oid].append(ohlcv_bar)

            # Sort all outcome bars by timestamp
            for market_id in market_ids:
                for outcome_id in self._prefetch_ohlcv.get(market_id, {}):
                    self._prefetch_ohlcv[market_id][outcome_id].sort(
                        key=lambda b: b.timestamp
                    )
            
            # BATCH QUERY 4: Load all orderbook snapshots (skip if disabled)
            if enable_orderbook_prefetch:
                for market_id in market_ids:
                    if market_id not in self._prefetch_orderbook:
                        self._prefetch_orderbook[market_id] = {}
                    
                    outcomes = self._prefetch_outcomes.get(market_id, [])
                    for outcome in outcomes:
                        snapshots = orderbook_repo.get_recent(
                            market_id=market_id,
                            outcome_id=outcome.id,
                            since=start_date,
                            limit=1000,  # Reduced from 100000 - prevent DB overwhelm
                        )
                        
                        # Filter and convert
                        filtered_snapshots = []
                        for s in snapshots:
                            s_ts = _ensure_aware(s.timestamp)
                            if s_ts >= start_date and s_ts <= end_date:
                                filtered_snapshots.append(
                                    OrderbookSnapshot(
                                        id=s.id,
                                        market_id=s.market_id,
                                        outcome_id=s.outcome_id,
                                        timestamp=s.timestamp,
                                        best_bid_price=s.best_bid_price,
                                        best_bid_size=s.best_bid_size,
                                        best_ask_price=s.best_ask_price,
                                        best_ask_size=s.best_ask_size,
                                        midpoint=s.midpoint,
                                        spread=s.spread,
                                        bids=s.bids,
                                        asks=s.asks,
                                    )
                                )
                        
                        # Sort by timestamp
                        filtered_snapshots.sort(key=lambda s: s.timestamp)
                        # Complement prices for binary No outcomes (historical data stored in Yes terms)
                        market = self._prefetch_markets.get(market_id)
                        if market and is_binary_no_outcome(outcome.name, market.market_type):
                            filtered_snapshots = [complement_orderbook(s) for s in filtered_snapshots]
                        self._prefetch_orderbook[market_id][outcome.id] = filtered_snapshots
        
        self._prefetched = True
        self._prefetch_start = start_date
        self._prefetch_end = end_date

        total_bars = sum(
            len(bars)
            for market_data in self._prefetch_ohlcv.values()
            for bars in market_data.values()
        )
        total_snapshots = sum(
            len(snaps)
            for market_data in self._prefetch_orderbook.values()
            for snaps in market_data.values()
        )

        est_mb = self.get_prefetch_memory_mb()
        within_limits = est_mb <= self.max_prefetch_mb
        log_fn = logger.info if within_limits else logger.warning

        log_fn(
            "prefetch_complete",
            markets=len(self._prefetch_markets),
            outcomes=sum(len(o) for o in self._prefetch_outcomes.values()),
            ohlcv_bars=total_bars,
            orderbook_snapshots=total_snapshots,
            estimated_memory_mb=round(est_mb, 1),
            max_memory_mb=self.max_prefetch_mb,
            within_limits=within_limits,
        )

    def get_prefetched_market_state(
        self,
        market_id: str,
        timestamp: datetime,
        timeframe: Timeframe = Timeframe.MINUTE_1,
    ) -> Optional[dict]:
        """Get market state from prefetched data (no database queries).
        
        Args:
            market_id: Market ID.
            timestamp: Timestamp to get state for (only data <= timestamp).
            timeframe: Timeframe for OHLCV bars.
            
        Returns:
            Dictionary with market state, or None if market not prefetched.
        """
        if not self._prefetched:
            logger.warning("get_prefetched_called_without_prefetch")
            return self.get_market_state_at_timestamp(market_id, timestamp, timeframe)

        # Ensure timestamp is tz-aware for consistent comparisons with bar timestamps
        timestamp = _ensure_aware(timestamp) or timestamp

        market = self._prefetch_markets.get(market_id)
        if not market:
            return None

        outcomes = self._prefetch_outcomes.get(market_id, [])

        # Get OHLCV bars up to timestamp
        ohlcv_bars = []
        ohlcv_by_timeframe: dict[str, list[OHLCVBar]] = {}
        ohlcv_by_outcome: dict[str, list[OHLCVBar]] = {}

        for outcome in outcomes:
            outcome_bars = self._prefetch_ohlcv.get(market_id, {}).get(outcome.id, [])

            # Filter by timestamp and timeframe
            filtered_bars = [
                bar for bar in outcome_bars
                if (_ensure_aware(bar.timestamp) or bar.timestamp) <= timestamp
                and bar.timeframe == timeframe
            ]

            # Apply gap filling to handle sparse time series
            if filtered_bars:
                filtered_bars = self._apply_gap_filling_to_bars(filtered_bars, timeframe)

            # Store by outcome
            if filtered_bars:
                ohlcv_by_outcome[outcome.id] = filtered_bars

                # Primary outcome (first one)
                if not ohlcv_bars:
                    ohlcv_bars = filtered_bars
        
        # Get all timeframes for primary outcome
        if outcomes:
            all_bars = self._prefetch_ohlcv.get(market_id, {}).get(outcomes[0].id, [])
            for bar in all_bars:
                if (_ensure_aware(bar.timestamp) or bar.timestamp) <= timestamp:
                    tf_key = bar.timeframe.value
                    if tf_key not in ohlcv_by_timeframe:
                        ohlcv_by_timeframe[tf_key] = []
                    ohlcv_by_timeframe[tf_key].append(bar)
        
        # Get latest orderbook snapshot at or before timestamp
        orderbook = None
        orderbook_history: list[OrderbookSnapshot] = []
        
        for outcome in outcomes:
            outcome_snapshots = self._prefetch_orderbook.get(market_id, {}).get(outcome.id, [])
            filtered_snapshots = [s for s in outcome_snapshots if (_ensure_aware(s.timestamp) or s.timestamp) <= timestamp]
            
            if filtered_snapshots:
                orderbook_history = filtered_snapshots
                orderbook = filtered_snapshots[-1]  # Latest
                break
        
        # Update outcome prices from latest OHLCV bar close for point-in-time accuracy.
        # Without this, outcome.price is the static DB value (often 0.99/0.01 for
        # resolved markets), causing strategies to compute zero edge.
        for outcome in outcomes:
            outcome_bars = ohlcv_by_outcome.get(outcome.id, [])
            if outcome_bars:
                latest_bar = outcome_bars[-1]
                bar_close = getattr(latest_bar, "close", None)
                if bar_close is not None and Decimal(str(bar_close)) > 0:
                    outcome.price = Decimal(str(bar_close))

        return {
            "market": market,
            "outcomes": outcomes,
            "ohlcv_bars": ohlcv_bars,
            "ohlcv_by_timeframe": ohlcv_by_timeframe,
            "ohlcv_by_outcome": ohlcv_by_outcome,
            "orderbook": orderbook,
            "orderbook_history": orderbook_history,
        }

    def get_prefetched_bar_timestamps(self) -> list[datetime]:
        """Return sorted, deduplicated list of all bar timestamps in the prefetch cache.

        Used by the BacktestEngine to build an event-driven timeline:
        instead of stepping through every minute/hour, the engine only
        visits timestamps where at least one market has new data.

        Returns:
            Sorted list of unique timestamps.  Empty if nothing is prefetched.
        """
        if not self._prefetched:
            return []

        ts_set: set[datetime] = set()
        for market_bars in self._prefetch_ohlcv.values():
            for outcome_bars in market_bars.values():
                for bar in outcome_bars:
                    ts_set.add(bar.timestamp)

        return sorted(ts_set)

    def build_bar_timestamp_index(self) -> dict[datetime, set[str]]:
        """Build a reverse index: timestamp → set of market_ids that have a bar.

        This lets the engine skip signal generation for markets that have
        no new data at the current timestamp.  For 200 markets with hourly
        bars over 2 years, this reduces the inner loop from 200 markets
        to typically 1-20 markets per timestamp.

        Returns:
            Dict mapping each bar timestamp to the set of market_ids
            that have at least one bar at that exact timestamp.
            Empty dict if nothing is prefetched.
        """
        if not self._prefetched:
            return {}

        index: dict[datetime, set[str]] = {}
        for market_id, outcome_map in self._prefetch_ohlcv.items():
            for outcome_bars in outcome_map.values():
                for bar in outcome_bars:
                    ts = _ensure_aware(bar.timestamp) or bar.timestamp
                    if ts not in index:
                        index[ts] = set()
                    index[ts].add(market_id)

        logger.debug(
            "bar_timestamp_index_built",
            unique_timestamps=len(index),
            avg_markets_per_ts=round(
                sum(len(v) for v in index.values()) / max(1, len(index)), 1
            ),
        )
        return index

    def clear_prefetch(self) -> None:
        """Clear all prefetched data to free memory."""
        self._prefetched = False
        self._prefetch_start = None
        self._prefetch_end = None
        self._prefetch_ohlcv.clear()
        self._prefetch_orderbook.clear()
        self._prefetch_outcomes.clear()
        self._prefetch_markets.clear()
        logger.debug("prefetch_cleared")

    def get_prefetch_memory_mb(self) -> float:
        """Calculate estimated memory usage of prefetched data in MB.

        Returns:
            Estimated memory usage in MB.
        """
        total_bars = sum(
            len(bars)
            for market_data in self._prefetch_ohlcv.values()
            for bars in market_data.values()
        )
        total_snapshots = sum(
            len(snaps)
            for market_data in self._prefetch_orderbook.values()
            for snaps in market_data.values()
        )
        return (total_bars * BYTES_PER_OHLCV_BAR + total_snapshots * BYTES_PER_ORDERBOOK_SNAPSHOT) / (1024 * 1024)

    def check_prefetch_memory(self) -> bool:
        """Check if prefetch memory is within limits.

        Returns:
            True if within limits, False if exceeds max_prefetch_mb.
        """
        current_mb = self.get_prefetch_memory_mb()
        if current_mb > self.max_prefetch_mb:
            logger.warning(
                "prefetch_memory_exceeded",
                current_mb=round(current_mb, 1),
                max_mb=self.max_prefetch_mb,
            )
            return False
        return True

    def _apply_gap_filling_to_bars(
        self,
        bars: list[OHLCVBar],
        timeframe: Timeframe,
    ) -> list[OHLCVBar]:
        """Apply gap filling to OHLCV bars for sparse time series.

        Args:
            bars: List of OHLCV bars (may have gaps).
            timeframe: Timeframe of bars.

        Returns:
            List of OHLCV bars with gaps filled.
        """
        if not bars or len(bars) < 2:
            return bars

        # Convert bars to pandas DataFrame
        df_data = {
            "timestamp": [bar.timestamp for bar in bars],
            "open": [float(bar.open) for bar in bars],
            "high": [float(bar.high) for bar in bars],
            "low": [float(bar.low) for bar in bars],
            "close": [float(bar.close) for bar in bars],
            "volume": [float(bar.volume) for bar in bars],
        }
        df = pd.DataFrame(df_data)
        df = df.set_index("timestamp")

        # Check if gap filling is needed
        if not should_fill_gaps(df, min_bars=5, min_fill_ratio=0.3):
            logger.debug(
                "gap_filling_skipped_not_needed",
                bars=len(bars),
                timeframe=timeframe.value,
            )
            return bars

        # Determine frequency string for timeframe
        # Note: pandas 2.x uses lowercase 'h' for hours, 'd' for days
        freq_map = {
            Timeframe.MINUTE_1: "1min",
            Timeframe.MINUTE_5: "5min",
            Timeframe.MINUTE_15: "15min",
            Timeframe.HOUR_1: "1h",
            Timeframe.HOUR_4: "4h",
            Timeframe.DAY_1: "1d",
        }
        freq = freq_map.get(timeframe, "1h")

        # Apply gap filling
        original_len = len(df)
        df_filled = fill_ohlcv_gaps(df, freq=freq, method="ffill", max_gap_hours=24)

        if df_filled is None or len(df_filled) == original_len:
            logger.debug(
                "gap_filling_no_change",
                original_bars=original_len,
                timeframe=timeframe.value,
            )
            return bars

        # Convert back to list[OHLCVBar]
        filled_bars = []
        market_id = bars[0].market_id if bars else None
        outcome_id = bars[0].outcome_id if bars else None

        for timestamp, row in df_filled.iterrows():
            filled_bars.append(
                OHLCVBar(
                    market_id=market_id,
                    outcome_id=outcome_id,
                    timestamp=timestamp,
                    timeframe=timeframe,
                    open=Decimal(str(row["open"])),
                    high=Decimal(str(row["high"])),
                    low=Decimal(str(row["low"])),
                    close=Decimal(str(row["close"])),
                    volume=Decimal(str(row["volume"])),
                )
            )

        logger.debug(
            "gap_filling_applied",
            original_bars=original_len,
            filled_bars=len(filled_bars),
            added_bars=len(filled_bars) - original_len,
            timeframe=timeframe.value,
        )

        return filled_bars

    def detect_gaps(
        self,
        bars: list[OHLCVBar],
        timeframe: Timeframe,
        tolerance_factor: float = 1.5,
    ) -> list[tuple[datetime, datetime, int]]:
        """Detect gaps in OHLCV time series data.
        
        Args:
            bars: List of OHLCV bars (must be time-sorted).
            timeframe: Expected timeframe of bars.
            tolerance_factor: Gap detection tolerance (1.5 = 50% over expected interval).
            
        Returns:
            List of (gap_start, gap_end, missing_bars) tuples.
        """
        if len(bars) < 2:
            return []
        
        # Expected intervals in seconds for each timeframe
        expected_intervals = {
            Timeframe.MINUTE_1: 60,
            Timeframe.MINUTE_5: 300,
            Timeframe.MINUTE_15: 900,
            Timeframe.HOUR_1: 3600,
            Timeframe.HOUR_4: 14400,
            Timeframe.DAY_1: 86400,
        }
        
        expected_interval = expected_intervals.get(timeframe, 60)
        threshold = expected_interval * tolerance_factor
        
        gaps = []
        for i in range(1, len(bars)):
            delta_seconds = (bars[i].timestamp - bars[i-1].timestamp).total_seconds()
            
            if delta_seconds > threshold:
                missing_bars = int(delta_seconds / expected_interval) - 1
                gaps.append((bars[i-1].timestamp, bars[i].timestamp, missing_bars))
        
        if gaps:
            logger.warning(
                "ohlcv_gaps_detected",
                gap_count=len(gaps),
                total_missing_bars=sum(g[2] for g in gaps),
                timeframe=timeframe.value,
            )
        
        return gaps

    def get_data_coverage(
        self,
        market_id: str,
        outcome_id: str,
        start_date: datetime,
        end_date: datetime,
        timeframe: Timeframe,
    ) -> dict:
        """Calculate data coverage statistics for a market/outcome.
        
        Args:
            market_id: Market ID.
            outcome_id: Outcome ID.
            start_date: Start of expected range.
            end_date: End of expected range.
            timeframe: Expected timeframe.
            
        Returns:
            Dictionary with coverage statistics:
            - expected_bars: Number of bars expected for the range
            - actual_bars: Number of bars found
            - coverage_pct: Percentage of expected bars present
            - gaps: List of detected gaps
            - first_bar: Timestamp of first bar
            - last_bar: Timestamp of last bar
        """
        bars = self.load_ohlcv_bars(
            market_id=market_id,
            outcome_id=outcome_id,
            start_date=start_date,
            end_date=end_date,
            timeframe=timeframe,
        )
        
        # Expected intervals in seconds
        intervals = {
            Timeframe.MINUTE_1: 60,
            Timeframe.MINUTE_5: 300,
            Timeframe.MINUTE_15: 900,
            Timeframe.HOUR_1: 3600,
            Timeframe.HOUR_4: 14400,
            Timeframe.DAY_1: 86400,
        }
        
        interval = intervals.get(timeframe, 60)
        total_seconds = (end_date - start_date).total_seconds()
        expected_bars = int(total_seconds / interval)
        
        gaps = self.detect_gaps(bars, timeframe) if bars else []
        
        return {
            "expected_bars": expected_bars,
            "actual_bars": len(bars),
            "coverage_pct": (len(bars) / expected_bars * 100) if expected_bars > 0 else 0,
            "gaps": gaps,
            "gap_count": len(gaps),
            "missing_bars": sum(g[2] for g in gaps),
            "first_bar": bars[0].timestamp if bars else None,
            "last_bar": bars[-1].timestamp if bars else None,
        }

    def load_ohlcv_bars(
        self,
        market_id: str,
        outcome_id: str,
        start_date: datetime,
        end_date: datetime,
        timeframe: Timeframe,
        max_timestamp: Optional[datetime] = None,
    ) -> list[OHLCVBar]:
        """Load time-ordered OHLCV bars for a market/outcome.

        Args:
            market_id: Market ID.
            outcome_id: Outcome ID.
            start_date: Start date for data range.
            end_date: End date for data range.
            timeframe: Bar timeframe.
            max_timestamp: Maximum timestamp to include (for no look-ahead).
                If None, uses end_date.

        Returns:
            List of OHLCV bars, time-ordered (oldest first).
        """
        max_ts = max_timestamp if max_timestamp is not None else end_date
        
        # Check cache
        cache_key = (market_id, outcome_id, timeframe.value, start_date, max_ts)
        if self.enable_caching and cache_key in self._ohlcv_cache:
            # Filter cached bars by max_timestamp
            cached_bars = self._ohlcv_cache[cache_key]
            filtered = [
                bar for bar in cached_bars
                if _ensure_aware(bar.timestamp) >= start_date
                and _ensure_aware(bar.timestamp) <= end_date
                and _ensure_aware(bar.timestamp) <= max_ts
            ]
            return filtered

        with self.database.session() as session:
            repo = OHLCVBarRepository(session)
            bars = repo.get_recent(
                market_id=market_id,
                outcome_id=outcome_id,
                timeframe=timeframe.value,
                since=start_date,
                limit=1000,  # Reduced from 100000 - use pagination for longer backtests
            )

            # Filter by timestamp <= max_timestamp and <= end_date
            filtered_bars = [
                bar
                for bar in bars
                if _ensure_aware(bar.timestamp) >= start_date
                and _ensure_aware(bar.timestamp) <= end_date
                and _ensure_aware(bar.timestamp) <= max_ts
            ]

            # Convert to OHLCVBar models and sort by timestamp
            ohlcv_bars = []
            for bar in sorted(filtered_bars, key=lambda b: b.timestamp):
                ohlcv_bars.append(
                    OHLCVBar(
                        market_id=bar.market_id,
                        outcome_id=bar.outcome_id,
                        timestamp=bar.timestamp,
                        timeframe=Timeframe(bar.timeframe),
                        open=bar.open,
                        high=bar.high,
                        low=bar.low,
                        close=bar.close,
                        volume=bar.volume,
                    )
                )

            logger.debug(
                "ohlcv_bars_loaded",
                market_id=market_id,
                outcome_id=outcome_id,
                count=len(ohlcv_bars),
                start_date=start_date.isoformat(),
                end_date=end_date.isoformat(),
            )

            # Cache the full dataset (before max_timestamp filtering)
            if self.enable_caching:
                # Cache with the full end_date to maximize cache hits
                full_cache_key = (market_id, outcome_id, timeframe.value, start_date, end_date)
                self._ohlcv_cache[full_cache_key] = ohlcv_bars

            return ohlcv_bars

    def load_orderbook_snapshots(
        self,
        market_id: str,
        outcome_id: str,
        start_date: datetime,
        end_date: datetime,
        max_timestamp: Optional[datetime] = None,
    ) -> list[OrderbookSnapshot]:
        """Load orderbook snapshots for fill simulation.

        Args:
            market_id: Market ID.
            outcome_id: Outcome ID.
            start_date: Start date for data range.
            end_date: End date for data range.
            max_timestamp: Maximum timestamp to include (for no look-ahead).
                If None, uses end_date.

        Returns:
            List of orderbook snapshots, time-ordered (oldest first).
        """
        max_ts = max_timestamp if max_timestamp is not None else end_date
        
        # Check cache
        cache_key = (market_id, outcome_id, start_date, max_ts)
        if self.enable_caching and cache_key in self._orderbook_cache:
            cached_snapshots = self._orderbook_cache[cache_key]
            filtered = [
                s for s in cached_snapshots
                if _ensure_aware(s.timestamp) >= start_date
                and _ensure_aware(s.timestamp) <= end_date
                and _ensure_aware(s.timestamp) <= max_ts
            ]
            return filtered

        with self.database.session() as session:
            repo = OrderbookSnapshotRepository(session)
            snapshots = repo.get_recent(
                market_id=market_id,
                outcome_id=outcome_id,
                since=start_date,
                limit=1000,  # Reduced from 100000 - use pagination for longer backtests
            )

            # Filter by timestamp <= max_timestamp and <= end_date
            filtered_snapshots = [
                snapshot
                for snapshot in snapshots
                if _ensure_aware(snapshot.timestamp) >= start_date
                and _ensure_aware(snapshot.timestamp) <= end_date
                and _ensure_aware(snapshot.timestamp) <= max_ts
            ]

            # Convert to OrderbookSnapshot models and sort by timestamp
            orderbook_snapshots = []
            for snapshot in sorted(filtered_snapshots, key=lambda s: s.timestamp):
                orderbook_snapshots.append(
                    OrderbookSnapshot(
                        id=snapshot.id,
                        market_id=snapshot.market_id,
                        outcome_id=snapshot.outcome_id,
                        timestamp=snapshot.timestamp,
                        best_bid_price=snapshot.best_bid_price,
                        best_bid_size=snapshot.best_bid_size,
                        best_ask_price=snapshot.best_ask_price,
                        best_ask_size=snapshot.best_ask_size,
                        midpoint=snapshot.midpoint,
                        spread=snapshot.spread,
                        bids=snapshot.bids,
                        asks=snapshot.asks,
                    )
                )

            logger.debug(
                "orderbook_snapshots_loaded",
                market_id=market_id,
                outcome_id=outcome_id,
                count=len(orderbook_snapshots),
                start_date=start_date.isoformat(),
                end_date=end_date.isoformat(),
            )

            # Cache the full dataset
            if self.enable_caching:
                full_cache_key = (market_id, outcome_id, start_date, end_date)
                self._orderbook_cache[full_cache_key] = orderbook_snapshots

            return orderbook_snapshots

    def load_markets(
        self,
        start_date: datetime,
        end_date: datetime,
        status_filter: Optional[str] = None,
        max_markets: Optional[int] = None,
        require_ohlcv_data: bool = False,
        min_liquidity: Optional[Decimal] = None,
        min_price_levels: int = 1,
    ) -> list[Market]:
        """Load markets that were active in the time range.

        IMPORTANT: By default, loads ALL markets (open, closed, resolved) to avoid
        survivorship bias. Only filter by status if explicitly needed for specific testing.

        Args:
            start_date: Start date for market activity.
            end_date: End date for market activity.
            status_filter: Optional status filter ("open", "closed", "resolved").
                          If None, includes ALL markets (recommended for backtesting).
            max_markets: Maximum number of markets to load (for testing/quick runs).
            require_ohlcv_data: If True, only load markets that have OHLCV data.
            min_liquidity: Minimum liquidity threshold. Markets below this are skipped.
                          Default None means no filter. Recommended: Decimal("100") for backtesting.
            min_price_levels: Minimum number of unique price levels required.
                             Default 1 (no filter). Set to 3 to skip flat-price markets.

        Returns:
            List of markets active in the time range.
        """
        with self.database.session() as session:
            from polytrader.data.storage.models import MarketModel
            from sqlalchemy import text

            # If requiring OHLCV data, get market IDs with data first (much faster)
            # Order by volume_total DESC to prioritize high-activity markets.
            # CRITICAL: Do NOT filter/rank by m.liquidity — it reflects CURRENT
            # liquidity, which is 0 for all resolved markets.  volume_total is
            # cumulative and survives resolution, making it a reliable proxy for
            # historical tradability.
            # Filter by min_price_levels to skip flat-price markets
            market_ids_with_data = None
            if require_ohlcv_data:
                # Build query with optional filters
                where_clauses = []
                params = {"limit": max_markets or 10000, "min_price_levels": min_price_levels}

                # Always filter OHLCV bars by date range to avoid full table scans
                if start_date is not None:
                    where_clauses.append("o.timestamp >= :start_ts")
                    params["start_ts"] = start_date
                if end_date is not None:
                    where_clauses.append("o.timestamp <= :end_ts")
                    params["end_ts"] = end_date

                if min_liquidity is not None:
                    # Use GREATEST(liquidity, volume_total/1000) so resolved markets
                    # (liquidity=0) with high historical volume are still included.
                    where_clauses.append(
                        "GREATEST(COALESCE(m.liquidity, 0), COALESCE(m.volume_total, 0) / 1000) >= :min_liq"
                    )
                    params["min_liq"] = float(min_liquidity)

                where_sql = f"WHERE {' AND '.join(where_clauses)}" if where_clauses else ""

                # Use subquery to filter by price levels (market activity)
                result = session.execute(text(f"""
                    SELECT market_id FROM (
                        SELECT o.market_id, m.volume_total, COUNT(DISTINCT o.close) as price_levels
                        FROM ohlcv_bars o
                        JOIN markets m ON o.market_id = m.id
                        {where_sql}
                        GROUP BY o.market_id, m.volume_total
                        HAVING COUNT(DISTINCT o.close) >= :min_price_levels
                    ) sub
                    ORDER BY volume_total DESC NULLS LAST
                    LIMIT :limit
                """), params)
                market_ids_with_data = set(row[0] for row in result.fetchall())
                logger.info(
                    "markets_with_ohlcv_data",
                    count=len(market_ids_with_data),
                    max_limit=max_markets,
                    min_liquidity=str(min_liquidity) if min_liquidity else "none",
                    min_price_levels=min_price_levels,
                )

            # Get markets that were active during the period
            # CRITICAL: Do NOT filter by status to avoid survivorship bias
            # Include all markets (open, closed, resolved) that existed during backtest period
            query = session.query(MarketModel)
            
            # Only apply status filter if explicitly requested
            if status_filter is not None:
                query = query.filter(MarketModel.status == status_filter)
                logger.warning(
                    "status_filter_applied",
                    status=status_filter,
                    message="Filtering by status may introduce survivorship bias"
                )
            
            # Apply minimum liquidity filter using GREATEST(liquidity, volume_total/1000)
            # to avoid excluding resolved markets (liquidity=0) with high historical volume.
            if min_liquidity is not None:
                from sqlalchemy import func
                effective_liq = func.greatest(
                    func.coalesce(MarketModel.liquidity, 0),
                    func.coalesce(MarketModel.volume_total, 0) / 1000,
                )
                query = query.filter(effective_liq >= min_liquidity)
                logger.info("min_liquidity_filter_applied", min_liquidity=str(min_liquidity))

            # Filter to markets with OHLCV data if requested
            if market_ids_with_data is not None:
                query = query.filter(MarketModel.id.in_(market_ids_with_data))

            # Order by volume_total DESC to prioritize high-activity markets
            # (liquidity is 0 for resolved markets, volume_total survives resolution)
            query = query.order_by(MarketModel.volume_total.desc().nullslast())
            
            # Apply limit for fast testing
            if max_markets is not None:
                query = query.limit(max_markets)
                logger.info("max_markets_limit_applied", limit=max_markets)
            
            markets_query = query.all()

            markets = []
            skipped_condition_id = 0
            for db_market in markets_query:
                # Skip markets with condition_id (0x...) instead of numeric ID
                if db_market.id and str(db_market.id).strip().lower().startswith("0x"):
                    skipped_condition_id += 1
                    continue

                # Check if market was active during the period
                # Market is active if:
                # - start_date is None or start_date <= end_date
                # - end_date is None or end_date >= start_date
                market_start = _ensure_aware(db_market.start_date) or datetime.min.replace(tzinfo=timezone.utc)
                market_end = _ensure_aware(db_market.end_date) or datetime.max.replace(tzinfo=timezone.utc)

                if market_start <= _ensure_aware(end_date) and market_end >= _ensure_aware(start_date):
                    markets.append(
                        Market(
                            id=db_market.id,
                            slug=db_market.slug,
                            question=db_market.question,
                            description=db_market.description,
                            category=db_market.category,
                            status=db_market.status,
                            market_type=db_market.market_type,
                            start_date=db_market.start_date,
                            end_date=db_market.end_date,
                            resolution_date=db_market.resolution_date,
                            resolved_outcome_id=db_market.resolved_outcome_id,
                            volume_total=db_market.volume_total,
                            volume_24h=db_market.volume_24h,
                            liquidity=db_market.liquidity,
                        )
                    )

            if skipped_condition_id:
                logger.debug(
                    "load_markets_skipped_condition_id",
                    skipped=skipped_condition_id,
                    note="Use numeric Polymarket id; run canonicalization to fix DB.",
                )

            logger.debug(
                "markets_loaded",
                count=len(markets),
                start_date=start_date.isoformat(),
                end_date=end_date.isoformat(),
                status_filter=status_filter or "all",
            )

            return markets

    def load_markets_by_ids(self, market_ids: list[str]) -> list[Market]:
        """Load Market objects by their IDs in a single bulk query.

        Used by CampaignRunner to convert market ID strings (from the universe
        screener) into the Market objects that BacktestEngine.run_backtest()
        requires.

        Args:
            market_ids: List of market ID strings.

        Returns:
            List of Market objects (order not guaranteed; missing IDs silently skipped).
        """
        if not market_ids:
            return []

        with self.database.session() as session:
            from polytrader.data.storage.models import MarketModel

            db_markets = (
                session.query(MarketModel)
                .filter(MarketModel.id.in_(market_ids))
                .all()
            )

            markets = []
            skipped_condition_id = 0
            for m in db_markets:
                # Skip markets with condition_id (0x...) instead of numeric ID
                if m.id and str(m.id).strip().lower().startswith("0x"):
                    skipped_condition_id += 1
                    continue
                markets.append(
                    Market(
                        id=m.id,
                        slug=m.slug,
                        question=m.question,
                        description=m.description,
                        category=m.category,
                        status=m.status,
                        market_type=m.market_type,
                        start_date=m.start_date,
                        end_date=m.end_date,
                        resolution_date=m.resolution_date,
                        resolved_outcome_id=m.resolved_outcome_id,
                        volume_total=m.volume_total,
                        volume_24h=m.volume_24h,
                        liquidity=m.liquidity,
                    )
                )

            if skipped_condition_id:
                logger.debug(
                    "load_markets_by_ids_skipped_condition_id",
                    skipped=skipped_condition_id,
                    note="Use numeric Polymarket id; run canonicalization to fix DB.",
                )

            logger.debug(
                "markets_loaded_by_ids",
                requested=len(market_ids),
                loaded=len(markets),
            )
            return markets

    def load_resolutions(
        self,
        market_id: str,
        start_date: datetime,
        end_date: datetime,
        max_timestamp: Optional[datetime] = None,
    ) -> Optional[Market]:
        """Load market resolution data.

        Args:
            market_id: Market ID.
            start_date: Start date for resolution range.
            end_date: End date for resolution range.
            max_timestamp: Maximum timestamp to include (for no look-ahead).
                If None, uses end_date.

        Returns:
            Market with resolution data if resolved in range, None otherwise.
        """
        max_ts = max_timestamp if max_timestamp is not None else end_date

        with self.database.session() as session:
            repo = MarketRepository(session)
            db_market = repo.get(market_id)

            if not db_market:
                return None

            # Check if market was resolved in the time range
            res_date = _ensure_aware(db_market.resolution_date)
            if (
                res_date
                and res_date >= _ensure_aware(start_date)
                and res_date <= _ensure_aware(end_date)
                and res_date <= _ensure_aware(max_ts)
            ):
                market = Market(
                    id=db_market.id,
                    slug=db_market.slug,
                    question=db_market.question,
                    description=db_market.description,
                    category=db_market.category,
                    status=db_market.status,
                    market_type=db_market.market_type,
                    start_date=db_market.start_date,
                    end_date=db_market.end_date,
                    resolution_date=db_market.resolution_date,
                    resolved_outcome_id=db_market.resolved_outcome_id,
                    volume_total=db_market.volume_total,
                    volume_24h=db_market.volume_24h,
                    liquidity=db_market.liquidity,
                )

                logger.debug(
                    "market_resolution_loaded",
                    market_id=market_id,
                    resolution_date=db_market.resolution_date.isoformat(),
                )

                return market

            return None

    def get_market_state_at_timestamp(
        self,
        market_id: str,
        timestamp: datetime,
        timeframe: Timeframe = Timeframe.MINUTE_1,
    ) -> Optional[dict]:
        """Get market state at a specific timestamp (no future data).

        Args:
            market_id: Market ID.
            timestamp: Timestamp to get state for.
            timeframe: Timeframe for OHLCV bars.

        Returns:
            Dictionary with market state:
            - market: Market object
            - outcomes: List of outcomes
            - ohlcv_bars: OHLCV bars up to timestamp
            - ohlcv_by_timeframe: Dict of timeframe -> bars (if prefetched)
            - ohlcv_by_outcome: Dict of outcome_id -> bars (if prefetched)
            - orderbook: Latest orderbook snapshot at or before timestamp
            - orderbook_history: List of orderbook snapshots (if prefetched)
        """
        # Use prefetched data if available (fast path)
        if self._prefetched and market_id in self._prefetch_markets:
            return self.get_prefetched_market_state(market_id, timestamp, timeframe)
        
        # Check cache
        cache_key = (market_id, timestamp)
        if self.enable_caching and cache_key in self._market_state_cache:
            return self._market_state_cache[cache_key]
        
        with self.database.session() as session:
            market_repo = MarketRepository(session)
            outcome_repo = OutcomeRepository(session)
            bar_repo = OHLCVBarRepository(session)
            orderbook_repo = OrderbookSnapshotRepository(session)

            # Get market
            db_market = market_repo.get(market_id)
            if not db_market:
                return None

            market = Market(
                id=db_market.id,
                slug=db_market.slug,
                question=db_market.question,
                description=db_market.description,
                category=db_market.category,
                status=db_market.status,
                market_type=db_market.market_type,
                start_date=db_market.start_date,
                end_date=db_market.end_date,
                resolution_date=db_market.resolution_date,
                resolved_outcome_id=db_market.resolved_outcome_id,
                volume_total=db_market.volume_total,
                volume_24h=db_market.volume_24h,
                liquidity=db_market.liquidity,
            )

            # Get outcomes
            db_outcomes = outcome_repo.get_by_market(market_id)
            outcomes = []
            for db_outcome in db_outcomes:
                from polytrader.core.models_polymarket import Outcome

                outcomes.append(
                    Outcome(
                        id=db_outcome.id,
                        market_id=db_outcome.market_id,
                        name=db_outcome.name,
                        clob_token_id=db_outcome.clob_token_id,
                        price=db_outcome.price,
                        resolved_price=db_outcome.resolved_price,
                        is_winning=db_outcome.is_winning,
                    )
                )

            # Get OHLCV bars up to timestamp (no future data)
            # Use a reasonable lookback window (90 days) instead of loading all history
            ohlcv_bars = []
            if outcomes:
                outcome_id = outcomes[0].id
                lookback_start = timestamp - timedelta(days=90) if timestamp else None
                bars = bar_repo.get_recent(
                    market_id=market_id,
                    outcome_id=outcome_id,
                    timeframe=timeframe.value,
                    since=lookback_start,
                    limit=1000,  # Reduced from 10000
                )

                # Filter to only bars <= timestamp
                filtered_bars = [bar for bar in bars if bar.timestamp <= timestamp]
                for bar in sorted(filtered_bars, key=lambda b: b.timestamp):
                    ohlcv_bars.append(
                        OHLCVBar(
                            market_id=bar.market_id,
                            outcome_id=bar.outcome_id,
                            timestamp=bar.timestamp,
                            timeframe=Timeframe(bar.timeframe),
                            open=bar.open,
                            high=bar.high,
                            low=bar.low,
                            close=bar.close,
                            volume=bar.volume,
                        )
                    )

            # Get latest orderbook snapshot at or before timestamp
            # Use a reasonable lookback window (7 days) for orderbook data
            orderbook = None
            if outcomes:
                outcome_id = outcomes[0].id
                ob_lookback_start = timestamp - timedelta(days=7) if timestamp else None
                snapshots = orderbook_repo.get_recent(
                    market_id=market_id,
                    outcome_id=outcome_id,
                    since=ob_lookback_start,
                    limit=1000,
                )

                # Filter to snapshots <= timestamp and get the latest one
                filtered_snapshots = [
                    s for s in snapshots if s.timestamp <= timestamp
                ]
                if filtered_snapshots:
                    latest_snapshot = max(filtered_snapshots, key=lambda s: s.timestamp)
                    orderbook = OrderbookSnapshot(
                        id=latest_snapshot.id,
                        market_id=latest_snapshot.market_id,
                        outcome_id=latest_snapshot.outcome_id,
                        timestamp=latest_snapshot.timestamp,
                        best_bid_price=latest_snapshot.best_bid_price,
                        best_bid_size=latest_snapshot.best_bid_size,
                        best_ask_price=latest_snapshot.best_ask_price,
                        best_ask_size=latest_snapshot.best_ask_size,
                        midpoint=latest_snapshot.midpoint,
                        spread=latest_snapshot.spread,
                        bids=latest_snapshot.bids,
                        asks=latest_snapshot.asks,
                    )
                    # Complement prices for binary No outcomes (historical data in Yes terms)
                    outcome_for_ob = outcomes[0] if outcomes else None
                    if outcome_for_ob and is_binary_no_outcome(outcome_for_ob.name, market.market_type):
                        orderbook = complement_orderbook(orderbook)

            result = {
                "market": market,
                "outcomes": outcomes,
                "ohlcv_bars": ohlcv_bars,
                "orderbook": orderbook,
            }
            
            # Cache result
            if self.enable_caching:
                self._market_state_cache[cache_key] = result
            
            return result
    
    # =========================================================================
    # Subgraph Trade Data (OrderFilledEvents) for improved fill simulation
    # =========================================================================
    
    async def prefetch_subgraph_trades(
        self,
        token_ids: list[str],
        start_date: datetime,
        end_date: datetime,
        limit_per_token: int = 1000,
    ) -> None:
        """Prefetch OrderFilledEvent data from subgraph for fill simulation.
        
        This provides trade-level granularity for more accurate fill simulation.
        
        Args:
            token_ids: List of outcome token IDs.
            start_date: Start of date range.
            end_date: End of date range.
            limit_per_token: Max events per token.
        """
        from polytrader.data.polymarket.subgraph_client import (
            OrderFilledEvent,
            get_subgraph_client,
        )
        
        if not hasattr(self, '_prefetch_subgraph_trades_data'):
            self._prefetch_subgraph_trades_data: dict[str, list[OrderFilledEvent]] = {}
        
        logger.info(
            "prefetching_subgraph_trades",
            token_count=len(token_ids),
            start=start_date.isoformat(),
            end=end_date.isoformat(),
        )
        
        client = get_subgraph_client()
        
        try:
            for token_id in token_ids:
                try:
                    events = await client.query_order_filled_events(
                        token_id=token_id,
                        since=start_date,
                        until=end_date,
                        limit=limit_per_token,
                    )
                    self._prefetch_subgraph_trades_data[token_id] = events
                    logger.debug(
                        "token_trades_fetched",
                        token_id=token_id[:10] + "...",
                        count=len(events),
                    )
                except Exception as e:
                    logger.warning(
                        "subgraph_trades_fetch_failed",
                        token_id=token_id[:10],
                        error=str(e),
                    )
                    self._prefetch_subgraph_trades_data[token_id] = []
        finally:
            await client.close()
        
        total_events = sum(len(e) for e in self._prefetch_subgraph_trades_data.values())
        logger.info(
            "subgraph_trades_prefetched",
            tokens=len(self._prefetch_subgraph_trades_data),
            total_events=total_events,
        )
    
    def get_trade_size_distribution(
        self,
        token_id: str,
        at_timestamp: Optional[datetime] = None,
        lookback_hours: int = 24,
    ) -> dict:
        """Get trade size distribution from subgraph data.
        
        Returns statistics about historical trade sizes for realistic fill modeling.
        
        Args:
            token_id: Outcome token ID.
            at_timestamp: Point in time for analysis (default: use all data).
            lookback_hours: Hours of data to analyze.
            
        Returns:
            Dict with trade size statistics:
            - mean_size: Average trade size in USD
            - median_size: Median trade size
            - percentile_90: 90th percentile trade size
            - whale_threshold: Size above which trade is "large"
            - trade_count: Number of trades analyzed
        """
        from decimal import Decimal
        
        if not hasattr(self, '_prefetch_subgraph_trades_data'):
            return self._default_trade_distribution()
        
        events = self._prefetch_subgraph_trades_data.get(token_id, [])
        
        if not events:
            return self._default_trade_distribution()
        
        # Filter by timestamp if provided
        if at_timestamp:
            cutoff = at_timestamp - timedelta(hours=lookback_hours)
            events = [e for e in events if cutoff <= e.timestamp <= at_timestamp]
        
        if not events:
            return self._default_trade_distribution()
        
        # Calculate trade sizes in USD (divide by 1M for token units)
        sizes = []
        for e in events:
            # maker_amount_filled is the amount of tokens filled
            size_usd = float(e.maker_amount_filled) / 1_000_000
            if size_usd > 0:
                sizes.append(size_usd)
        
        if not sizes:
            return self._default_trade_distribution()
        
        sizes.sort()
        n = len(sizes)
        
        mean_size = sum(sizes) / n
        median_size = sizes[n // 2]
        p90_idx = int(n * 0.9)
        percentile_90 = sizes[p90_idx] if p90_idx < n else sizes[-1]
        
        # Whale threshold is 3x the 90th percentile
        whale_threshold = percentile_90 * 3
        
        return {
            "mean_size": mean_size,
            "median_size": median_size,
            "percentile_90": percentile_90,
            "whale_threshold": whale_threshold,
            "trade_count": n,
            "min_size": sizes[0],
            "max_size": sizes[-1],
        }
    
    def _default_trade_distribution(self) -> dict:
        """Return default trade distribution when no data available."""
        return {
            "mean_size": 500.0,
            "median_size": 200.0,
            "percentile_90": 2000.0,
            "whale_threshold": 6000.0,
            "trade_count": 0,
            "min_size": 10.0,
            "max_size": 10000.0,
        }
    
    def get_market_impact_estimate(
        self,
        token_id: str,
        order_size_usd: float,
        at_timestamp: Optional[datetime] = None,
    ) -> float:
        """Estimate market impact for an order based on historical trades.
        
        Uses trade size distribution to estimate how much slippage an order
        might experience.
        
        Args:
            token_id: Outcome token ID.
            order_size_usd: Size of order in USD.
            at_timestamp: Point in time for analysis.
            
        Returns:
            Estimated market impact as percentage (e.g., 0.01 = 1% slippage).
        """
        dist = self.get_trade_size_distribution(token_id, at_timestamp)
        
        if dist["trade_count"] == 0:
            # No data - use conservative estimate
            if order_size_usd < 100:
                return 0.001  # 0.1% for small orders
            elif order_size_usd < 1000:
                return 0.005  # 0.5% for medium orders
            else:
                return 0.02  # 2% for large orders
        
        # Calculate impact based on order size relative to distribution
        if order_size_usd <= dist["median_size"]:
            # Small order - minimal impact
            return 0.001
        elif order_size_usd <= dist["percentile_90"]:
            # Medium order - linear interpolation
            ratio = (order_size_usd - dist["median_size"]) / (dist["percentile_90"] - dist["median_size"])
            return 0.001 + ratio * 0.009  # 0.1% to 1%
        elif order_size_usd <= dist["whale_threshold"]:
            # Large order - higher impact
            ratio = (order_size_usd - dist["percentile_90"]) / (dist["whale_threshold"] - dist["percentile_90"])
            return 0.01 + ratio * 0.02  # 1% to 3%
        else:
            # Whale order - significant impact
            excess_ratio = order_size_usd / dist["whale_threshold"]
            return min(0.03 + (excess_ratio - 1) * 0.01, 0.10)  # 3% to 10% cap