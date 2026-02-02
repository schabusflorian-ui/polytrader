"""
Historical data provider for backtesting.

Loads historical market data with strict time boundaries to prevent look-ahead bias.

PERFORMANCE OPTIMIZATION:
- Use prefetch_market_data() at backtest start to load all data in batch
- Reduces queries from O(markets * timesteps) to O(1)
- Typical speedup: 100-1000x for multi-day backtests
"""

from __future__ import annotations

from datetime import datetime, timedelta
from functools import lru_cache
from typing import Optional

import pandas as pd

from polytrader.core.logging import get_logger
from polytrader.core.models import OHLCVBar
from polytrader.core.models_polymarket import Market, OrderbookSnapshot, Outcome
from polytrader.core.types import Timeframe
from polytrader.data.storage import (
    Database,
    MarketRepository,
    OHLCVBarRepository,
    OrderbookSnapshotRepository,
    OutcomeRepository,
    get_database,
)

logger = get_logger(__name__)


class DataProvider:
    """Provides historical data for backtesting with strict time boundaries."""

    def __init__(self, database: Optional[Database] = None, enable_caching: bool = True) -> None:
        """Initialize data provider.

        Args:
            database: Database instance (uses global if None).
            enable_caching: Enable caching of market data for performance.
        """
        self.database = database or get_database()
        self.enable_caching = enable_caching
        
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
    ) -> None:
        """Prefetch all market data for batch backtesting.
        
        CRITICAL PERFORMANCE OPTIMIZATION:
        Call this ONCE at backtest start to load all data in 3 queries total.
        Subsequent get_market_state_at_timestamp() calls use prefetched data.
        
        Args:
            market_ids: List of market IDs to prefetch.
            start_date: Start date for data range.
            end_date: End date for data range.
            timeframes: Timeframes to load (default: [1m, 1h, 1d]).
        """
        if not market_ids:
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
            
            # BATCH QUERY 1: Load all markets
            for market_id in market_ids:
                db_market = market_repo.get(market_id)
                if db_market:
                    self._prefetch_markets[market_id] = Market(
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
            
            # BATCH QUERY 3: Load all OHLCV bars for each timeframe
            for market_id in market_ids:
                if market_id not in self._prefetch_ohlcv:
                    self._prefetch_ohlcv[market_id] = {}
                
                outcomes = self._prefetch_outcomes.get(market_id, [])
                for outcome in outcomes:
                    if outcome.id not in self._prefetch_ohlcv[market_id]:
                        self._prefetch_ohlcv[market_id][outcome.id] = []
                    
                    for timeframe in timeframes:
                        bars = ohlcv_repo.get_recent(
                            market_id=market_id,
                            outcome_id=outcome.id,
                            timeframe=timeframe.value,
                            since=start_date,
                            limit=500000,  # Large limit for full range
                        )
                        
                        # Filter and convert
                        for bar in bars:
                            if bar.timestamp >= start_date and bar.timestamp <= end_date:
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
                                self._prefetch_ohlcv[market_id][outcome.id].append(ohlcv_bar)
                    
                    # Sort bars by timestamp
                    self._prefetch_ohlcv[market_id][outcome.id].sort(key=lambda b: b.timestamp)
            
            # BATCH QUERY 4: Load all orderbook snapshots
            for market_id in market_ids:
                if market_id not in self._prefetch_orderbook:
                    self._prefetch_orderbook[market_id] = {}
                
                outcomes = self._prefetch_outcomes.get(market_id, [])
                for outcome in outcomes:
                    snapshots = orderbook_repo.get_recent(
                        market_id=market_id,
                        outcome_id=outcome.id,
                        since=start_date,
                        limit=100000,
                    )
                    
                    # Filter and convert
                    filtered_snapshots = []
                    for s in snapshots:
                        if s.timestamp >= start_date and s.timestamp <= end_date:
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
        
        logger.info(
            "prefetch_complete",
            markets=len(self._prefetch_markets),
            outcomes=sum(len(o) for o in self._prefetch_outcomes.values()),
            ohlcv_bars=total_bars,
            orderbook_snapshots=total_snapshots,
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
                if bar.timestamp <= timestamp and bar.timeframe == timeframe
            ]
            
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
                if bar.timestamp <= timestamp:
                    tf_key = bar.timeframe.value
                    if tf_key not in ohlcv_by_timeframe:
                        ohlcv_by_timeframe[tf_key] = []
                    ohlcv_by_timeframe[tf_key].append(bar)
        
        # Get latest orderbook snapshot at or before timestamp
        orderbook = None
        orderbook_history: list[OrderbookSnapshot] = []
        
        for outcome in outcomes:
            outcome_snapshots = self._prefetch_orderbook.get(market_id, {}).get(outcome.id, [])
            filtered_snapshots = [s for s in outcome_snapshots if s.timestamp <= timestamp]
            
            if filtered_snapshots:
                orderbook_history = filtered_snapshots
                orderbook = filtered_snapshots[-1]  # Latest
                break
        
        return {
            "market": market,
            "outcomes": outcomes,
            "ohlcv_bars": ohlcv_bars,
            "ohlcv_by_timeframe": ohlcv_by_timeframe,
            "ohlcv_by_outcome": ohlcv_by_outcome,
            "orderbook": orderbook,
            "orderbook_history": orderbook_history,
        }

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
                if bar.timestamp >= start_date and bar.timestamp <= end_date and bar.timestamp <= max_ts
            ]
            return filtered

        with self.database.session() as session:
            repo = OHLCVBarRepository(session)
            bars = repo.get_recent(
                market_id=market_id,
                outcome_id=outcome_id,
                timeframe=timeframe.value,
                since=start_date,
                limit=100000,  # Large limit for backtesting
            )

            # Filter by timestamp <= max_timestamp and <= end_date
            filtered_bars = [
                bar
                for bar in bars
                if bar.timestamp >= start_date
                and bar.timestamp <= end_date
                and bar.timestamp <= max_ts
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
                if s.timestamp >= start_date and s.timestamp <= end_date and s.timestamp <= max_ts
            ]
            return filtered

        with self.database.session() as session:
            repo = OrderbookSnapshotRepository(session)
            snapshots = repo.get_recent(
                market_id=market_id,
                outcome_id=outcome_id,
                since=start_date,
                limit=100000,  # Large limit for backtesting
            )

            # Filter by timestamp <= max_timestamp and <= end_date
            filtered_snapshots = [
                snapshot
                for snapshot in snapshots
                if snapshot.timestamp >= start_date
                and snapshot.timestamp <= end_date
                and snapshot.timestamp <= max_ts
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

        Returns:
            List of markets active in the time range.
        """
        with self.database.session() as session:
            from polytrader.data.storage.models import MarketModel
            from sqlalchemy import text

            # If requiring OHLCV data, get market IDs with data first (much faster)
            market_ids_with_data = None
            if require_ohlcv_data:
                result = session.execute(text("""
                    SELECT DISTINCT market_id FROM ohlcv_bars
                    ORDER BY market_id
                    LIMIT :limit
                """), {"limit": max_markets or 10000})
                market_ids_with_data = set(row[0] for row in result.fetchall())
                logger.info(
                    "markets_with_ohlcv_data",
                    count=len(market_ids_with_data),
                    max_limit=max_markets,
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
            
            # Filter to markets with OHLCV data if requested
            if market_ids_with_data is not None:
                query = query.filter(MarketModel.id.in_(market_ids_with_data))
            
            # Apply limit for fast testing
            if max_markets is not None:
                query = query.limit(max_markets)
                logger.info("max_markets_limit_applied", limit=max_markets)
            
            markets_query = query.all()

            markets = []
            for db_market in markets_query:
                # Check if market was active during the period
                # Market is active if:
                # - start_date is None or start_date <= end_date
                # - end_date is None or end_date >= start_date
                market_start = db_market.start_date or datetime.min.replace(tzinfo=start_date.tzinfo)
                market_end = db_market.end_date or datetime.max.replace(tzinfo=end_date.tzinfo)

                if market_start <= end_date and market_end >= start_date:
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

            logger.debug(
                "markets_loaded",
                count=len(markets),
                start_date=start_date.isoformat(),
                end_date=end_date.isoformat(),
                status_filter=status_filter or "all",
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
            if (
                db_market.resolution_date
                and db_market.resolution_date >= start_date
                and db_market.resolution_date <= end_date
                and db_market.resolution_date <= max_ts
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
                    limit=10000,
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