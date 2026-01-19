"""
Historical data provider for backtesting.

Loads historical market data with strict time boundaries to prevent look-ahead bias.
"""

from __future__ import annotations

from datetime import datetime
from functools import lru_cache
from typing import Optional

from polytrader.core.logging import get_logger
from polytrader.core.models import OHLCVBar
from polytrader.core.models_polymarket import Market, OrderbookSnapshot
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
    ) -> list[Market]:
        """Load markets that were active in the time range.

        IMPORTANT: By default, loads ALL markets (open, closed, resolved) to avoid
        survivorship bias. Only filter by status if explicitly needed for specific testing.

        Args:
            start_date: Start date for market activity.
            end_date: End date for market activity.
            status_filter: Optional status filter ("open", "closed", "resolved").
                          If None, includes ALL markets (recommended for backtesting).

        Returns:
            List of markets active in the time range.
        """
        with self.database.session() as session:
            from polytrader.data.storage.models import MarketModel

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
            - orderbook: Latest orderbook snapshot at or before timestamp
        """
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
            ohlcv_bars = []
            if outcomes:
                outcome_id = outcomes[0].id
                bars = bar_repo.get_recent(
                    market_id=market_id,
                    outcome_id=outcome_id,
                    timeframe=timeframe.value,
                    since=timestamp.replace(year=2000) if timestamp else None,  # Get all bars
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
            orderbook = None
            if outcomes:
                outcome_id = outcomes[0].id
                snapshots = orderbook_repo.get_recent(
                    market_id=market_id,
                    outcome_id=outcome_id,
                    since=timestamp.replace(year=2000) if timestamp else None,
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