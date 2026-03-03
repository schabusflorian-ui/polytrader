"""
Repository for OHLCV bar operations.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from decimal import Decimal
from typing import Optional, Iterator, Generator

from sqlalchemy import and_, desc, func
from sqlalchemy.orm import Session

from polytrader.core.logging import get_logger, sampled_debug
from polytrader.core.models import OHLCVBar
from polytrader.data.storage.latency_wrapper import track_query_latency
from polytrader.data.storage.models import OHLCVBarModel

logger = get_logger(__name__)


class OHLCVBarRepository:
    """Repository for OHLCV bar operations."""

    def __init__(self, session: Session) -> None:
        """Initialize repository with session.

        Args:
            session: Database session.
        """
        self.session = session

    def create(self, bar: OHLCVBar) -> OHLCVBarModel:
        """Create a new OHLCV bar.

        Args:
            bar: OHLCVBar model.

        Returns:
            Created bar model.
        """
        db_bar = OHLCVBarModel(
            symbol=bar.symbol,
            market_id=bar.market_id,
            outcome_id=bar.outcome_id,
            timestamp=bar.timestamp,
            timeframe=bar.timeframe.value,
            open=bar.open,
            high=bar.high,
            low=bar.low,
            close=bar.close,
            volume=bar.volume,
        )
        self.session.add(db_bar)
        self.session.flush()  # Ensure bar is persisted before calculating metrics
        
        # Trigger real-time metrics calculation for Polymarket bars
        if bar.market_id and bar.outcome_id:
            self._trigger_metric_calculation(db_bar)
        
        return db_bar
    
    def _trigger_metric_calculation(self, bar: OHLCVBarModel) -> None:
        """Calculate and save metrics after new bar creation.
        
        This triggers real-time metric calculation whenever a new OHLCV bar
        is created, ensuring metrics are always up-to-date.
        
        Calculates both basic market metrics AND expert metrics:
        - Market metrics (liquidity, volatility, value, risk)
        - Expert metrics will be calculated when strategies place bets
        
        Args:
            bar: The newly created OHLCV bar.
        """
        try:
            from polytrader.data.metrics.calculator import MarketMetricsCalculator
            from polytrader.data.storage.repositories.metrics_repository import MarketMetricsRepository

            # Use a SAVEPOINT so metric failure doesn't abort the bar transaction
            nested = self.session.begin_nested()
            try:
                calculator = MarketMetricsCalculator(self.session)
                metrics_repo = MarketMetricsRepository(self.session)

                # Calculate basic market metrics
                metrics = calculator.calculate_all_metrics(
                    market_id=bar.market_id,
                    outcome_id=bar.outcome_id,
                    timeframe=bar.timeframe
                )

                # Save metrics
                metrics_repo.create(metrics)
                nested.commit()

                logger.debug(
                    "metrics_calculated_on_bar_creation",
                    market_id=bar.market_id[:16],
                    outcome_id=bar.outcome_id[:16] if bar.outcome_id else None,
                    timeframe=bar.timeframe
                )
            except Exception as e:
                try:
                    nested.rollback()
                except Exception:
                    # Savepoint rollback failed; session is in aborted state.
                    # Re-raise so the caller's session context manager handles
                    # the full rollback (prevents poisoned session cascading).
                    raise
                logger.warning(
                    "metrics_calculation_failed",
                    market_id=bar.market_id[:16] if bar.market_id else None,
                    error=str(e),
                )

        except Exception as e:
            # Savepoint rollback itself failed — session is poisoned.
            # Re-raise so the caller's session context manager does a
            # full rollback (silently swallowing would leave the session
            # in "aborted" state, causing cascading query failures).
            logger.error(
                "metrics_calculation_failed_session_poisoned",
                market_id=bar.market_id[:16] if bar.market_id else None,
                error=str(e),
                exc_info=True
            )
            raise

    @track_query_latency("ohlcv_get_recent")
    def get_recent(
        self,
        market_id: Optional[str] = None,
        outcome_id: Optional[str] = None,
        symbol: Optional[str] = None,
        timeframe: Optional[str] = None,
        limit: int = 100,
        since: Optional[datetime] = None,
    ) -> list[OHLCVBarModel]:
        """Get recent OHLCV bars.

        Args:
            market_id: Market ID (for Polymarket).
            outcome_id: Outcome ID (for Polymarket).
            symbol: Symbol (for traditional trading).
            timeframe: Timeframe filter.
            limit: Maximum number of results.
            since: Get bars since this time (optional).

        Returns:
            List of bar models.
        """
        query = self.session.query(OHLCVBarModel)

        if market_id and outcome_id:
            query = query.filter(
                and_(
                    OHLCVBarModel.market_id == market_id,
                    OHLCVBarModel.outcome_id == outcome_id,
                )
            )
        elif symbol:
            query = query.filter(OHLCVBarModel.symbol == symbol)

        if timeframe:
            # Convert Timeframe enum to string value for database query
            timeframe_value = timeframe.value if hasattr(timeframe, "value") else str(timeframe)
            query = query.filter(OHLCVBarModel.timeframe == timeframe_value)

        if since:
            query = query.filter(OHLCVBarModel.timestamp >= since)

        return query.order_by(desc(OHLCVBarModel.timestamp)).limit(limit).all()

    def get_recent_batch(
        self,
        market_outcome_pairs: list[tuple[str, str]],
        timeframe: Optional[str] = None,
        limit: int = 100,
        since: Optional[datetime] = None,
        until: Optional[datetime] = None,
    ) -> dict[tuple[str, str], list[OHLCVBarModel]]:
        """Batch load recent OHLCV bars for multiple markets.

        OPTIMIZATION: Load data for N markets in a single query instead of N queries.

        Args:
            market_outcome_pairs: List of (market_id, outcome_id) tuples.
            timeframe: Timeframe filter.
            limit: Maximum bars per market/outcome pair.
            since: Only include bars at or after this timestamp.
            until: Only include bars at or before this timestamp.

        Returns:
            Dict mapping (market_id, outcome_id) → list of bars.
        """
        if not market_outcome_pairs:
            return {}

        # Build query for all pairs
        from sqlalchemy import or_

        conditions = [
            and_(
                OHLCVBarModel.market_id == market_id,
                OHLCVBarModel.outcome_id == outcome_id
            )
            for market_id, outcome_id in market_outcome_pairs
        ]

        query = self.session.query(OHLCVBarModel).filter(or_(*conditions))

        if timeframe:
            timeframe_value = timeframe.value if hasattr(timeframe, "value") else str(timeframe)
            query = query.filter(OHLCVBarModel.timeframe == timeframe_value)

        if since:
            query = query.filter(OHLCVBarModel.timestamp >= since)

        if until:
            query = query.filter(OHLCVBarModel.timestamp <= until)

        # Fetch all bars
        all_bars = query.order_by(
            OHLCVBarModel.market_id,
            OHLCVBarModel.outcome_id,
            desc(OHLCVBarModel.timestamp)
        ).all()

        # Group by (market_id, outcome_id) and limit per group
        result = {}
        for pair in market_outcome_pairs:
            result[pair] = []

        for bar in all_bars:
            key = (bar.market_id, bar.outcome_id)
            if key in result and len(result[key]) < limit:
                result[key].append(bar)

        logger.debug(
            "batch_ohlcv_loaded",
            pairs_requested=len(market_outcome_pairs),
            total_bars=len(all_bars),
            pairs_with_data=len([v for v in result.values() if v])
        )

        return result

    def bulk_create(self, bars: list[OHLCVBar]) -> list[OHLCVBarModel]:
        """Bulk create OHLCV bars.

        Args:
            bars: List of OHLCVBar models.

        Returns:
            List of created bar models.
        """
        db_bars = [
            OHLCVBarModel(
                symbol=bar.symbol,
                market_id=bar.market_id,
                outcome_id=bar.outcome_id,
                timestamp=bar.timestamp,
                timeframe=bar.timeframe.value,
                open=bar.open,
                high=bar.high,
                low=bar.low,
                close=bar.close,
                volume=bar.volume,
            )
            for bar in bars
        ]

        self.session.bulk_save_objects(db_bars)
        return db_bars

    def get_recent_prices_for_markets(
        self,
        market_ids: list[str],
        hours: int = 168,  # 7 days
        timeframe: str = "1h",
    ) -> dict[str, list[tuple[datetime, Decimal]]]:
        """Get recent prices for correlation calculation.

        Returns closing prices for each market over the specified time window.
        Uses one outcome per market (MIN outcome_id) to avoid mixing YES/NO
        token prices which would corrupt correlation calculations.

        Args:
            market_ids: List of market IDs to fetch prices for.
            hours: Number of hours to look back (default: 168 = 7 days).
            timeframe: Timeframe of OHLCV bars (default: "1h").

        Returns:
            Dictionary mapping market_id to list of (timestamp, price) tuples,
            ordered by timestamp ascending.
        """
        if not market_ids:
            return {}

        since = datetime.now(timezone.utc) - timedelta(hours=hours)

        # Subquery: pick one outcome_id per market (MIN for deterministic selection).
        # This prevents mixing YES and NO token prices in the same series,
        # which would create false volatility and corrupt correlations.
        outcome_subq = (
            self.session.query(
                OHLCVBarModel.market_id,
                func.min(OHLCVBarModel.outcome_id).label("selected_outcome_id"),
            )
            .filter(
                and_(
                    OHLCVBarModel.market_id.in_(market_ids),
                    OHLCVBarModel.timeframe == timeframe,
                    OHLCVBarModel.timestamp >= since,
                )
            )
            .group_by(OHLCVBarModel.market_id)
            .subquery()
        )

        # Main query: only return bars for the selected outcome per market
        query = (
            self.session.query(OHLCVBarModel)
            .join(
                outcome_subq,
                and_(
                    OHLCVBarModel.market_id == outcome_subq.c.market_id,
                    OHLCVBarModel.outcome_id == outcome_subq.c.selected_outcome_id,
                ),
            )
            .filter(
                and_(
                    OHLCVBarModel.timeframe == timeframe,
                    OHLCVBarModel.timestamp >= since,
                )
            )
            .order_by(OHLCVBarModel.market_id, OHLCVBarModel.timestamp)
        )

        bars = query.all()

        # Group by market_id
        prices_by_market: dict[str, list[tuple[datetime, Decimal]]] = {
            market_id: [] for market_id in market_ids
        }

        for bar in bars:
            if bar.market_id in prices_by_market:
                prices_by_market[bar.market_id].append(
                    (bar.timestamp, bar.close)
                )

        sampled_debug(
            logger,
            "prices_fetched_for_correlation",
            num_markets=len(market_ids),
            num_bars=len(bars),
            hours=hours,
            timeframe=timeframe,
        )

        return prices_by_market

    def stream_prices_for_markets(
        self,
        market_ids: list[str],
        hours: int = 168,  # 7 days
        timeframe: str = "1h",
        batch_size: int = 5000,
    ) -> Generator[tuple[str, datetime, Decimal], None, None]:
        """Stream prices for correlation calculation without loading all into memory.

        Memory-efficient alternative to get_recent_prices_for_markets.
        Uses server-side cursor to stream results.
        Filters to one outcome per market to avoid mixing YES/NO token prices.

        Args:
            market_ids: List of market IDs to fetch prices for.
            hours: Number of hours to look back (default: 168 = 7 days).
            timeframe: Timeframe of OHLCV bars (default: "1h").
            batch_size: Number of rows to fetch per server round-trip.

        Yields:
            Tuples of (market_id, timestamp, close_price).
        """
        if not market_ids:
            return

        since = datetime.now(timezone.utc) - timedelta(hours=hours)

        # Subquery: pick one outcome_id per market (MIN for deterministic selection).
        # Prevents mixing YES/NO token prices in the same series.
        outcome_subq = (
            self.session.query(
                OHLCVBarModel.market_id,
                func.min(OHLCVBarModel.outcome_id).label("selected_outcome_id"),
            )
            .filter(
                and_(
                    OHLCVBarModel.market_id.in_(market_ids),
                    OHLCVBarModel.timeframe == timeframe,
                    OHLCVBarModel.timestamp >= since,
                )
            )
            .group_by(OHLCVBarModel.market_id)
            .subquery()
        )

        # Use yield_per for server-side cursor streaming
        query = (
            self.session.query(
                OHLCVBarModel.market_id,
                OHLCVBarModel.timestamp,
                OHLCVBarModel.close,
            )
            .join(
                outcome_subq,
                and_(
                    OHLCVBarModel.market_id == outcome_subq.c.market_id,
                    OHLCVBarModel.outcome_id == outcome_subq.c.selected_outcome_id,
                ),
            )
            .filter(
                and_(
                    OHLCVBarModel.timeframe == timeframe,
                    OHLCVBarModel.timestamp >= since,
                )
            )
            .order_by(OHLCVBarModel.market_id, OHLCVBarModel.timestamp)
            .yield_per(batch_size)
        )

        for market_id, timestamp, close in query:
            yield (market_id, timestamp, close)

    def stream_bars(
        self,
        market_id: Optional[str] = None,
        outcome_id: Optional[str] = None,
        timeframe: Optional[str] = None,
        since: Optional[datetime] = None,
        until: Optional[datetime] = None,
        batch_size: int = 5000,
    ) -> Generator[OHLCVBarModel, None, None]:
        """Stream OHLCV bars without loading all into memory.

        Memory-efficient alternative to get_recent for large datasets.
        Uses server-side cursor to stream results.

        Args:
            market_id: Market ID filter.
            outcome_id: Outcome ID filter.
            timeframe: Timeframe filter.
            since: Start timestamp filter.
            until: End timestamp filter.
            batch_size: Number of rows to fetch per server round-trip.

        Yields:
            OHLCVBarModel instances one at a time.
        """
        query = self.session.query(OHLCVBarModel)

        if market_id and outcome_id:
            query = query.filter(
                and_(
                    OHLCVBarModel.market_id == market_id,
                    OHLCVBarModel.outcome_id == outcome_id,
                )
            )
        elif market_id:
            query = query.filter(OHLCVBarModel.market_id == market_id)

        if timeframe:
            timeframe_value = timeframe.value if hasattr(timeframe, "value") else str(timeframe)
            query = query.filter(OHLCVBarModel.timeframe == timeframe_value)

        if since:
            query = query.filter(OHLCVBarModel.timestamp >= since)

        if until:
            query = query.filter(OHLCVBarModel.timestamp <= until)

        # Use yield_per for server-side cursor streaming
        for bar in query.order_by(OHLCVBarModel.timestamp).yield_per(batch_size):
            yield bar

    def create_or_update(self, bar: OHLCVBar) -> OHLCVBarModel:
        """Create or update an OHLCV bar (upsert pattern).
        
        Uses the unique constraint (market_id, outcome_id, timestamp, timeframe)
        to determine if an existing bar should be updated.
        
        Args:
            bar: OHLCVBar model.
            
        Returns:
            Created or updated bar model.
        """
        # Check if bar already exists
        existing = self.session.query(OHLCVBarModel).filter(
            and_(
                OHLCVBarModel.market_id == bar.market_id,
                OHLCVBarModel.outcome_id == bar.outcome_id,
                OHLCVBarModel.timestamp == bar.timestamp,
                OHLCVBarModel.timeframe == bar.timeframe.value,
            )
        ).first()
        
        if existing:
            # Update existing bar
            existing.open = bar.open
            existing.high = bar.high
            existing.low = bar.low
            existing.close = bar.close
            existing.volume = bar.volume
            self.session.flush()
            
            logger.debug(
                "ohlcv_bar_updated",
                market_id=bar.market_id[:16] if bar.market_id else None,
                timestamp=bar.timestamp.isoformat(),
            )
            
            return existing
        else:
            # Create new bar
            return self.create(bar)

    def bulk_create_or_update(self, bars: list[OHLCVBar]) -> tuple[int, int]:
        """Bulk create or update OHLCV bars using PostgreSQL upsert.
        
        Uses ON CONFLICT DO UPDATE for efficient bulk upserts.
        
        Args:
            bars: List of OHLCVBar models.
            
        Returns:
            Tuple of (created_count, updated_count).
        """
        if not bars:
            return (0, 0)
        
        from sqlalchemy.dialects.postgresql import insert
        from sqlalchemy import text
        
        # Prepare data for bulk insert
        values = [
            {
                "symbol": bar.symbol,
                "market_id": bar.market_id,
                "outcome_id": bar.outcome_id,
                "timestamp": bar.timestamp,
                "timeframe": bar.timeframe.value,
                "open": bar.open,
                "high": bar.high,
                "low": bar.low,
                "close": bar.close,
                "volume": bar.volume,
            }
            for bar in bars
        ]
        
        # Use PostgreSQL INSERT ... ON CONFLICT DO UPDATE
        stmt = insert(OHLCVBarModel).values(values)
        stmt = stmt.on_conflict_do_update(
            constraint="uq_ohlcv_bars_market_outcome_time",
            set_={
                "open": stmt.excluded.open,
                "high": stmt.excluded.high,
                "low": stmt.excluded.low,
                "close": stmt.excluded.close,
                "volume": stmt.excluded.volume,
            }
        )
        
        result = self.session.execute(stmt)
        self.session.flush()
        
        # Note: PostgreSQL doesn't easily distinguish created vs updated in bulk upsert
        # We return total rows affected
        affected = result.rowcount
        
        logger.info(
            "bulk_upsert_complete",
            total_bars=len(bars),
            rows_affected=affected,
        )
        
        return (affected, 0)  # Can't distinguish created vs updated
