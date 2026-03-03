"""
Historical data backfill service.

Backfills historical data for markets and outcomes.
"""

from __future__ import annotations

import time
from datetime import datetime, timedelta
from decimal import Decimal
from typing import Optional

from polytrader.core.logging import get_logger
from polytrader.core.models import OHLCVBar
from polytrader.core.types import Timeframe
from polytrader.data.ingestion.ohlcv_builder import OHLCVBuilder
from polytrader.data.polymarket import CLOBClient, DataClient, GammaClient
from polytrader.data.storage import (
    Database,
    OHLCVBarRepository,
    OrderbookSnapshotRepository,
    OutcomeRepository,
    get_database,
)
from polytrader.data.storage.identifier_mapper import IdentifierMapper

logger = get_logger(__name__)


class BackfillService:
    """Service for backfilling historical data."""

    def __init__(
        self,
        database: Optional[Database] = None,
        gamma_client: Optional[GammaClient] = None,
        clob_client: Optional[CLOBClient] = None,
        data_client: Optional[DataClient] = None,
        ohlcv_builder: Optional[OHLCVBuilder] = None,
        identifier_mapper: Optional[IdentifierMapper] = None,
    ) -> None:
        """Initialize backfill service.

        Args:
            database: Database instance (uses global if None).
            gamma_client: Gamma API client (creates new if None).
            clob_client: CLOB API client (creates new if None).
            data_client: Data API client (creates new if None).
            ohlcv_builder: OHLCV builder service (creates new if None).
            identifier_mapper: Identifier mapper service (creates new if None).
        """
        self.database = database or get_database()
        self.gamma_client = gamma_client or GammaClient()
        self.clob_client = clob_client or CLOBClient()
        self.data_client = data_client or DataClient()
        self.ohlcv_builder = ohlcv_builder or OHLCVBuilder()
        self.identifier_mapper = identifier_mapper or IdentifierMapper(database=self.database)

    def backfill_orderbook_snapshots(
        self,
        market_id: str,
        outcome_id: str,
        start_date: datetime,
        end_date: datetime,
        interval_minutes: int = 1,
    ) -> int:
        """Backfill orderbook snapshots for a time range.

        Note: This is a placeholder. Real backfill would require:
        - Historical orderbook data API endpoint (may not exist)
        - Or reconstructing from trade data
        - Or using subgraph data

        Args:
            market_id: Market ID.
            outcome_id: Outcome ID.
            start_date: Start date for backfill.
            end_date: End date for backfill.
            interval_minutes: Interval between snapshots in minutes.

        Returns:
            Number of snapshots backfilled.
        """
        logger.info(
            "backfill_orderbook_started",
            market_id=market_id,
            outcome_id=outcome_id,
            start_date=start_date.isoformat(),
            end_date=end_date.isoformat(),
        )

        # This is a placeholder - actual implementation would need historical data source
        logger.warning(
            "backfill_not_implemented",
            message="Orderbook backfill requires historical data source (subgraph or historical API)",
        )

        return 0

    def backfill_ohlcv_from_api(
        self,
        market_id: str,
        outcome_id: str,  # This is the CLOB token ID for API calls
        timeframe: Timeframe,
        start_date: datetime,
        end_date: datetime,
        rate_limit_delay: float = 0.5,
        skip_existing: bool = True,
        db_outcome_id: Optional[str] = None,  # Database outcome.id (if different from token_id)
    ) -> int:
        """Backfill OHLCV bars using CLOB API historical price endpoint.

        This is the preferred method for backfilling historical data as it
        uses the dedicated historical price API endpoint.

        **Data Availability Notes**:
        - Historical data is typically only available for active/open markets with trading activity
        - Newly created markets often return empty responses until trading begins
        - Older resolved markets may have archived or unavailable data
        - Empty responses are normal for many markets - not necessarily an error

        **Interval Recommendations**:
        - Start with coarse intervals (`max` or `1d`) - they're more likely to return data
        - Fine-grained intervals (`1m`, `5m`) often return empty data even for active markets
        - If empty, try different intervals before assuming data isn't available

        **Date Range Limitations**:
        - API rejects date ranges > ~30 days with "interval is too long" error
        - This method automatically splits long ranges into smaller chunks (7-30 days)
        - If date splitting is triggered, check logs for details

        See `docs/API_HISTORICAL_DATA.md` for comprehensive documentation on data sources and limitations.

        Args:
            market_id: Market ID.
            outcome_id: Outcome ID (CLOB token ID).
            timeframe: Bar timeframe.
            start_date: Start date for backfill.
            end_date: End date for backfill.
            rate_limit_delay: Delay between API calls (seconds).
            skip_existing: Skip bars that already exist in database.

        Returns:
            Number of bars backfilled (0 if no data available, which is normal for many markets).
        """
        logger.info(
            "backfill_ohlcv_from_api_started",
            market_id=market_id,
            outcome_id=outcome_id,
            timeframe=timeframe.value,
            start_date=start_date.isoformat(),
            end_date=end_date.isoformat(),
        )

        try:
            # Convert timeframe to API interval format
            interval_map = {
                Timeframe.MINUTE_1: "1m",
                Timeframe.MINUTE_5: "5m",
                Timeframe.MINUTE_15: "15m",
                Timeframe.MINUTE_30: "30m",
                Timeframe.HOUR_1: "1h",
                Timeframe.HOUR_4: "1h",  # API doesn't support 4h, use 1h and aggregate later
                Timeframe.DAY_1: "1d",
            }
            interval = interval_map.get(timeframe, "1h")

            # Check for existing bars if skipping
            existing_bar_timestamps = set()
            if skip_existing:
                with self.database.session() as session:
                    bar_repo = OHLCVBarRepository(session)
                    existing_bars = bar_repo.get_recent(
                        market_id=market_id,
                        outcome_id=outcome_id,
                        timeframe=timeframe,
                        since=start_date,
                        limit=1000,  # Reduced from 100000 - use batch processing for large backfills
                    )
                    existing_bar_timestamps = {bar.timestamp for bar in existing_bars}
                    logger.info(
                        "existing_bars_found",
                        count=len(existing_bar_timestamps),
                    )

            # Rate limiting
            time.sleep(rate_limit_delay)

            # Fetch price history from CLOB API
            # Check if date range is too long and split if needed
            date_range_days = (end_date - start_date).days
            max_safe_days = 7  # API rejects >7 days for most markets - start conservative

            if date_range_days > max_safe_days:
                # Use date splitting for long ranges
                logger.info(
                    "using_date_splitting",
                    market_id=market_id,
                    outcome_id=outcome_id,
                    date_range_days=date_range_days,
                )
                return self.backfill_ohlcv_with_date_splitting(
                    market_id=market_id,
                    outcome_id=outcome_id,
                    timeframe=timeframe,
                    start_date=start_date,
                    end_date=end_date,
                    max_date_range_days=max_safe_days,
                    rate_limit_delay=rate_limit_delay,
                    skip_existing=skip_existing,
                    db_outcome_id=db_outcome_id,
                )

            start_ts = int(start_date.timestamp())
            end_ts = int(end_date.timestamp())

            try:
                history = self.clob_client.get_price_history(
                    token_id=outcome_id,
                    market_id=market_id,
                    start_ts=start_ts,
                    end_ts=end_ts,
                    interval=interval,
                )
            except Exception as e:
                error_str = str(e)
                # Check if error is due to date range being too long
                if "interval is too long" in error_str.lower() or "too long" in error_str.lower():
                    # Try with date splitting
                    logger.warning(
                        "api_rejected_date_range",
                        market_id=market_id,
                        outcome_id=outcome_id,
                        date_range_days=date_range_days,
                        retrying_with_splitting=True,
                    )
                    return self.backfill_ohlcv_with_date_splitting(
                        market_id=market_id,
                        outcome_id=outcome_id,  # CLOB token ID for API
                        timeframe=timeframe,
                        start_date=start_date,
                        end_date=end_date,
                        max_date_range_days=7,  # Start with 7 days
                        rate_limit_delay=rate_limit_delay,
                        skip_existing=skip_existing,
                        db_outcome_id=db_outcome_id,  # Database outcome.id for records
                    )

                logger.error(
                    "price_history_fetch_failed",
                    market_id=market_id,
                    outcome_id=outcome_id,
                    error=error_str,
                    exc_info=True,
                )
                return 0

            if not history:
                # Empty responses are common and expected for many markets:
                # - New markets without trading activity yet
                # - Markets with minimal liquidity
                # - Older resolved markets (data may be archived)
                # - Markets that simply don't have historical data available
                logger.warning(
                    "no_price_history",
                    market_id=market_id,
                    outcome_id=outcome_id,
                    interval=interval,
                    message="Empty response is normal for many markets - see docs/API_HISTORICAL_DATA.md",
                )
                return 0

            # Convert to OHLCV bars
            # API returns entries with 't' (timestamp) and 'p' (price) keys
            bars = []
            for entry in history:
                # API uses 't' for timestamp and 'p' for price (per official docs)
                ts_value = entry.get("t") or entry.get("timestamp", 0)
                price_value = entry.get("p") or entry.get("price", 0)
                
                timestamp = datetime.fromtimestamp(ts_value)
                price = Decimal(str(price_value))

                # Skip if already exists
                if timestamp in existing_bar_timestamps:
                    continue

                # For single price points, use same price for OHLC
                # In practice, API may return aggregated OHLC data
                # Use db_outcome_id if provided (database outcome.id), otherwise look it up
                if db_outcome_id:
                    bar_outcome_id = db_outcome_id
                else:
                    # Look up outcome.id from database using CLOB token_id
                    with self.database.session() as session:
                        from polytrader.data.storage import OutcomeRepository
                        outcome_repo = OutcomeRepository(session)
                        # Query by clob_token_id and market_id
                        from sqlalchemy import text
                        query = text("""
                            SELECT id FROM outcomes
                            WHERE clob_token_id = :token_id
                            AND market_id = :market_id
                            LIMIT 1
                        """)
                        result = session.execute(
                            query,
                            {"token_id": outcome_id, "market_id": market_id}
                        ).fetchone()
                        if result:
                            bar_outcome_id = result[0]
                        else:
                            logger.warning(
                                "outcome_not_found_by_token_id",
                                market_id=market_id,
                                clob_token_id=outcome_id,
                            )
                            continue  # Skip this bar if outcome not found
                
                bar = OHLCVBar(
                    market_id=market_id,
                    outcome_id=bar_outcome_id,
                    timestamp=timestamp,
                    timeframe=timeframe,
                    open=price,
                    high=price,
                    low=price,
                    close=price,
                    volume=Decimal("0"),  # Volume not available from price history
                )
                bars.append(bar)

            # Bulk upsert bars (prevents duplicates)
            if bars:
                with self.database.session() as session:
                    bar_repo = OHLCVBarRepository(session)
                    bar_repo.bulk_create_or_update(bars)
                    session.commit()

                logger.info(
                    "backfill_ohlcv_from_api_completed",
                    market_id=market_id,
                    outcome_id=outcome_id,
                    count=len(bars),
                )
                return len(bars)
            else:
                logger.info(
                    "no_new_bars_to_insert",
                    market_id=market_id,
                    outcome_id=outcome_id,
                )
                return 0

        except Exception as e:
            logger.error(
                "backfill_ohlcv_from_api_failed",
                market_id=market_id,
                outcome_id=outcome_id,
                error=str(e),
                exc_info=True,
            )
            return 0

    def backfill_market_all_outcomes(
        self,
        market_id: str,
        timeframe: Timeframe,
        start_date: datetime,
        end_date: datetime,
        rate_limit_delay: float = 0.5,
    ) -> dict[str, int]:
        """Backfill OHLCV bars for all outcomes of a market.

        Args:
            market_id: Market ID.
            timeframe: Bar timeframe.
            start_date: Start date for backfill.
            end_date: End date for backfill.
            rate_limit_delay: Delay between API calls (seconds).

        Returns:
            Dictionary mapping outcome_id to number of bars backfilled.
        """
        logger.info(
            "backfill_market_all_outcomes_started",
            market_id=market_id,
            timeframe=timeframe.value,
        )

        results: dict[str, int] = {}

        try:
            # Get all outcomes for this market and extract data within session
            outcome_data: list[tuple[str, str]] = []  # (outcome_id, clob_token_id)
            
            with self.database.session() as session:
                outcome_repo = OutcomeRepository(session)
                outcomes = outcome_repo.get_by_market(market_id)

                if not outcomes:
                    logger.warning("no_outcomes_found", market_id=market_id)
                    return results

                logger.info("outcomes_found", market_id=market_id, count=len(outcomes))

                # Extract outcome data while in session
                for outcome in outcomes:
                    if outcome.clob_token_id:
                        outcome_data.append((outcome.id, outcome.clob_token_id))
                    else:
                        logger.warning(
                            "outcome_missing_clob_token",
                            market_id=market_id,
                            outcome_id=outcome.id,
                        )

            # Backfill each outcome (outside session to avoid detached instance errors)
            for outcome_id, clob_token_id in outcome_data:
                try:
                    count = self.backfill_ohlcv_from_api(
                        market_id=market_id,
                        outcome_id=clob_token_id,  # CLOB token ID for API call
                        timeframe=timeframe,
                        start_date=start_date,
                        end_date=end_date,
                        rate_limit_delay=rate_limit_delay,
                        db_outcome_id=outcome_id,  # Database outcome.id for records
                    )
                    results[outcome_id] = count

                except Exception as e:
                    logger.error(
                        "outcome_backfill_failed",
                        market_id=market_id,
                        outcome_id=outcome_id,
                        error=str(e),
                        exc_info=True,
                    )
                    results[outcome_id] = 0

                # Rate limiting between outcomes
                time.sleep(rate_limit_delay)

            total_bars = sum(results.values())
            logger.info(
                "backfill_market_all_outcomes_completed",
                market_id=market_id,
                total_bars=total_bars,
                outcome_counts=results,
            )

        except Exception as e:
            logger.error(
                "backfill_market_all_outcomes_failed",
                market_id=market_id,
                error=str(e),
                exc_info=True,
            )

        return results

    def backfill_multi_timeframe(
        self,
        market_id: str,
        start_date: datetime,
        end_date: datetime,
        timeframes: list[Timeframe],
        rate_limit_delay: float = 0.5,
        skip_existing: bool = True,
    ) -> dict[str, dict[str, int]]:
        """Backfill multiple timeframes for all outcomes of a market.

        Backfills in order: 1d → 1h → 5m → 1m to prevent redundant API calls.
        Uses coarser timeframe data to identify active periods for finer timeframes.

        Args:
            market_id: Market ID.
            start_date: Start date for backfill.
            end_date: End date for backfill.
            timeframes: List of timeframes to backfill (in order from coarse to fine).
            rate_limit_delay: Delay between API calls (seconds).
            skip_existing: Skip bars that already exist in database.

        Returns:
            Dictionary mapping timeframe value to outcome results.
        """
        logger.info(
            "backfill_multi_timeframe_started",
            market_id=market_id,
            timeframes=[tf.value for tf in timeframes],
            start_date=start_date.isoformat(),
            end_date=end_date.isoformat(),
        )

        # Sort timeframes from coarse to fine (1d → 1h → 5m → 1m)
        timeframe_order = {
            Timeframe.DAY_1: 1,
            Timeframe.HOUR_1: 2,
            Timeframe.MINUTE_30: 3,
            Timeframe.MINUTE_15: 4,
            Timeframe.MINUTE_5: 5,
            Timeframe.MINUTE_1: 6,
        }

        sorted_timeframes = sorted(
            timeframes,
            key=lambda tf: timeframe_order.get(tf, 99),
        )

        results: dict[str, dict[str, int]] = {}

        # Backfill each timeframe
        for timeframe in sorted_timeframes:
            try:
                outcome_results = self.backfill_market_all_outcomes(
                    market_id=market_id,
                    timeframe=timeframe,
                    start_date=start_date,
                    end_date=end_date,
                    rate_limit_delay=rate_limit_delay,
                )

                results[timeframe.value] = outcome_results

                logger.info(
                    "timeframe_backfill_completed",
                    market_id=market_id,
                    timeframe=timeframe.value,
                    total_bars=sum(outcome_results.values()),
                )

            except Exception as e:
                logger.error(
                    "timeframe_backfill_failed",
                    market_id=market_id,
                    timeframe=timeframe.value,
                    error=str(e),
                    exc_info=True,
                )
                results[timeframe.value] = {}

            # Rate limiting between timeframes
            time.sleep(rate_limit_delay)

        return results

    def backfill_ohlcv_with_date_splitting(
        self,
        market_id: str,
        outcome_id: str,
        timeframe: Timeframe,
        start_date: datetime,
        end_date: datetime,
        max_date_range_days: int = 7,
        rate_limit_delay: float = 0.5,
        skip_existing: bool = True,
        db_outcome_id: Optional[str] = None,
    ) -> int:
        """Backfill OHLCV bars with automatic date range splitting.

        If API rejects date range as too long, automatically splits into smaller chunks.

        Args:
            market_id: Market ID.
            outcome_id: Outcome ID (CLOB token ID).
            timeframe: Bar timeframe.
            start_date: Start date for backfill.
            end_date: End date for backfill.
            max_date_range_days: Maximum days per API call (adjusts if API rejects).
            rate_limit_delay: Delay between API calls (seconds).
            skip_existing: Skip bars that already exist in database.
            db_outcome_id: Database outcome.id (if different from token_id).

        Returns:
            Total number of bars backfilled.
        """
        logger.info(
            "backfill_with_date_splitting_started",
            market_id=market_id,
            outcome_id=outcome_id,
            timeframe=timeframe.value,
            start_date=start_date.isoformat(),
            end_date=end_date.isoformat(),
            max_days=max_date_range_days,
        )

        total_bars = 0
        current_start = start_date
        chunk_size_days = max_date_range_days

        while current_start < end_date:
            # Calculate chunk end date
            chunk_end = min(current_start + timedelta(days=chunk_size_days), end_date)

            try:
                logger.debug(
                    "backfilling_chunk",
                    market_id=market_id,
                    outcome_id=outcome_id,
                    start_date=current_start.isoformat(),
                    end_date=chunk_end.isoformat(),
                    days=(chunk_end - current_start).days,
                )

                chunk_bars = self.backfill_ohlcv_from_api(
                    market_id=market_id,
                    outcome_id=outcome_id,  # CLOB token ID for API
                    timeframe=timeframe,
                    start_date=current_start,
                    end_date=chunk_end,
                    rate_limit_delay=rate_limit_delay,
                    skip_existing=skip_existing,
                    db_outcome_id=db_outcome_id,  # Database outcome.id for records
                )

                total_bars += chunk_bars

                # Move to next chunk
                current_start = chunk_end + timedelta(seconds=1)

                # Rate limiting between chunks
                time.sleep(rate_limit_delay)

            except Exception as e:
                error_str = str(e)

                # Check if error is due to date range being too long
                if "interval is too long" in error_str.lower() or "too long" in error_str.lower():
                    if chunk_size_days > 1:
                        # Reduce chunk size and retry
                        chunk_size_days = max(1, chunk_size_days // 2)
                        logger.warning(
                            "date_range_too_long",
                            market_id=market_id,
                            outcome_id=outcome_id,
                            new_chunk_size_days=chunk_size_days,
                            error=error_str[:100],
                        )
                        continue
                    else:
                        # Chunk is already 1 day, skip it
                        logger.error(
                            "chunk_too_long_even_at_1day",
                            market_id=market_id,
                            outcome_id=outcome_id,
                            start_date=current_start.isoformat(),
                            end_date=chunk_end.isoformat(),
                            error=error_str[:100],
                        )
                        # Skip this chunk and move to next
                        current_start = chunk_end + timedelta(seconds=1)
                        chunk_size_days = max_date_range_days  # Reset for next chunk
                        continue
                else:
                    # Other error - log and skip this chunk
                    logger.error(
                        "chunk_backfill_failed",
                        market_id=market_id,
                        outcome_id=outcome_id,
                        start_date=current_start.isoformat(),
                        end_date=chunk_end.isoformat(),
                        error=error_str[:100],
                        exc_info=True,
                    )
                    # Skip this chunk and move to next
                    current_start = chunk_end + timedelta(seconds=1)
                    chunk_size_days = max_date_range_days  # Reset for next chunk
                    continue

        logger.info(
            "backfill_with_date_splitting_completed",
            market_id=market_id,
            outcome_id=outcome_id,
            timeframe=timeframe.value,
            total_bars=total_bars,
        )

        return total_bars

    def backfill_ohlcv_bars(
        self,
        market_id: str,
        outcome_id: str,
        timeframe: Timeframe,
        start_date: datetime,
        end_date: datetime,
    ) -> int:
        """Backfill OHLCV bars for a time range.

        Note: This reconstructs bars from orderbook snapshots or trade data.
        For better results, use historical data API if available.

        Args:
            market_id: Market ID.
            outcome_id: Outcome ID.
            timeframe: Bar timeframe.
            start_date: Start date for backfill.
            end_date: End date for backfill.

        Returns:
            Number of bars backfilled.
        """
        logger.info(
            "backfill_ohlcv_started",
            market_id=market_id,
            outcome_id=outcome_id,
            timeframe=timeframe.value,
            start_date=start_date.isoformat(),
            end_date=end_date.isoformat(),
        )

        with self.database.session() as session:
            snapshot_repo = OrderbookSnapshotRepository(session)
            bar_repo = OHLCVBarRepository(session)

            # Get orderbook snapshots in time range
            snapshots = snapshot_repo.get_recent(
                market_id=market_id,
                outcome_id=outcome_id,
                since=start_date,
                limit=1000,  # Reduced from 100000 - use pagination for historical data
            )

            if not snapshots:
                logger.warning("no_snapshots_for_backfill", market_id=market_id, outcome_id=outcome_id)
                return 0

            # Group snapshots by timeframe and create bars
            bars = self._create_bars_from_snapshots(snapshots, market_id, outcome_id, timeframe)

            # Bulk upsert bars (prevents duplicates)
            if bars:
                bar_repo.bulk_create_or_update(bars)
                logger.info("backfill_ohlcv_completed", count=len(bars))
                return len(bars)

        return 0

    def _create_bars_from_snapshots(
        self,
        snapshots: list,
        market_id: str,
        outcome_id: str,
        timeframe: Timeframe,
    ) -> list[OHLCVBar]:
        """Create OHLCV bars from orderbook snapshots.

        Args:
            snapshots: List of orderbook snapshot models.
            market_id: Market ID.
            outcome_id: Outcome ID.
            timeframe: Target timeframe.

        Returns:
            List of OHLCV bars.
        """
        if not snapshots:
            return []

        # Group snapshots by time bucket
        # This is simplified - real implementation would properly bucket by timeframe
        bars = []
        current_bar_start = None
        current_bar_snapshots = []

        timeframe_delta = self._get_timeframe_delta(timeframe)

        for snapshot in sorted(snapshots, key=lambda s: s.timestamp):
            snapshot_time = snapshot.timestamp

            if current_bar_start is None:
                current_bar_start = snapshot_time
                current_bar_snapshots = [snapshot]
            elif snapshot_time >= current_bar_start + timeframe_delta:
                # Create bar from accumulated snapshots
                if current_bar_snapshots:
                    bar = self._create_bar_from_snapshots(
                        current_bar_snapshots,
                        market_id,
                        outcome_id,
                        timeframe,
                        current_bar_start,
                    )
                    if bar:
                        bars.append(bar)

                # Start new bar
                current_bar_start = snapshot_time
                current_bar_snapshots = [snapshot]
            else:
                current_bar_snapshots.append(snapshot)

        # Create final bar
        if current_bar_snapshots:
            bar = self._create_bar_from_snapshots(
                current_bar_snapshots,
                market_id,
                outcome_id,
                timeframe,
                current_bar_start,
            )
            if bar:
                bars.append(bar)

        return bars

    def _get_timeframe_delta(self, timeframe: Timeframe) -> timedelta:
        """Get timedelta for timeframe.

        Args:
            timeframe: Timeframe enum.

        Returns:
            Timedelta for the timeframe.
        """
        timeframe_map = {
            Timeframe.MINUTE_1: timedelta(minutes=1),
            Timeframe.MINUTE_5: timedelta(minutes=5),
            Timeframe.MINUTE_15: timedelta(minutes=15),
            Timeframe.MINUTE_30: timedelta(minutes=30),
            Timeframe.HOUR_1: timedelta(hours=1),
            Timeframe.HOUR_4: timedelta(hours=4),
            Timeframe.DAY_1: timedelta(days=1),
        }
        return timeframe_map.get(timeframe, timedelta(hours=1))

    def _create_bar_from_snapshots(
        self,
        snapshots: list,
        market_id: str,
        outcome_id: str,
        timeframe: Timeframe,
        bar_start: datetime,
    ) -> Optional[OHLCVBar]:
        """Create OHLCV bar from snapshots.

        Args:
            snapshots: List of snapshots for this bar.
            market_id: Market ID.
            outcome_id: Outcome ID.
            timeframe: Bar timeframe.
            bar_start: Bar start timestamp.

        Returns:
            OHLCV bar or None if insufficient data.
        """
        if not snapshots:
            return None

        prices = [float(s.midpoint) if s.midpoint else 0 for s in snapshots if s.midpoint]
        if not prices:
            return None

        open_price = Decimal(str(prices[0]))
        close_price = Decimal(str(prices[-1]))
        high_price = Decimal(str(max(prices)))
        low_price = Decimal(str(min(prices)))
        volume = Decimal("0")  # Volume not available from orderbook snapshots

        return OHLCVBar(
            market_id=market_id,
            outcome_id=outcome_id,
            timestamp=bar_start,
            timeframe=timeframe,
            open=open_price,
            high=high_price,
            low=low_price,
            close=close_price,
            volume=volume,
        )

    def backfill_from_trades(
        self,
        market_id: str,
        outcome_id: str,
        timeframe: Timeframe,
        start_date: datetime,
        end_date: datetime,
        rate_limit_delay: float = 0.5,
    ) -> int:
        """Backfill OHLCV bars from trades API.

        Falls back to trades API when /prices-history is unavailable.
        Fetches trades and builds OHLCV bars using OHLCVBuilder.

        Args:
            market_id: Market ID.
            outcome_id: Outcome ID (CLOB token ID).
            timeframe: Bar timeframe.
            start_date: Start date for backfill.
            end_date: End date for backfill.
            rate_limit_delay: Delay between API calls (seconds).

        Returns:
            Number of bars backfilled.
        """
        logger.info(
            "backfill_from_trades_started",
            market_id=market_id,
            outcome_id=outcome_id,
            timeframe=timeframe.value,
            start_date=start_date.isoformat(),
            end_date=end_date.isoformat(),
        )

        try:
            # Get database outcome ID from token ID
            db_outcome_id = self.identifier_mapper.map_token_to_outcome(outcome_id)
            if not db_outcome_id:
                db_outcome_id = outcome_id

            # CRITICAL FIX: Map market_id to conditionId if market_id is numeric
            # OHLCV bars use conditionId, but market_id might be numeric from Gamma API
            # We need to find the conditionId for this market
            condition_id_for_market = None
            if market_id and not market_id.startswith("0x"):
                # Market ID is numeric, need to find conditionId
                with self.database.session() as session:
                    from polytrader.data.storage.models import MarketModel
                    market = session.query(MarketModel).filter(
                        MarketModel.id == market_id
                    ).first()
                    if market:
                        # Check if market has condition_id column
                        try:
                            condition_id_for_market = getattr(market, 'condition_id', None)
                        except AttributeError:
                            # Column doesn't exist yet, try to get from Gamma API
                            try:
                                market_data = self.gamma_client.get_market(market_id)
                                condition_id_for_market = market_data.get("conditionId")
                            except (httpx.HTTPError, KeyError, ValueError) as e:
                                logger.debug(
                                    "gamma_api_condition_id_fetch_failed",
                                    market_id=market_id,
                                    error=str(e)
                                )
            
            # Use conditionId if we found it, otherwise use market_id as-is
            effective_condition_id = condition_id_for_market or market_id

            # Fetch trades from Data API
            trades = []
            offset = 0
            max_trades = 50000  # Reasonable limit

            while len(trades) < max_trades:
                batch = self.data_client.get_trades(limit=1000, offset=offset)
                if not batch:
                    break

                # Filter trades for this specific token only.
                # Previously used OR (conditionId match OR asset match) which
                # incorrectly included BOTH YES and NO token trades, mixing
                # prices and corrupting OHLCV bar data.
                for trade in batch:
                    trade_asset = trade.get("asset") or trade.get("token_id")

                    # Match only trades for the specific token (outcome_id)
                    if trade_asset == outcome_id:
                        # Convert timestamp
                        ts = trade.get("timestamp")
                        if isinstance(ts, (int, float)):
                            trade_dt = datetime.fromtimestamp(ts if ts < 4102444800 else ts // 1000)
                            if start_date <= trade_dt <= end_date:
                                trades.append({
                                    "timestamp": ts if ts < 4102444800 else ts // 1000,
                                    "price": float(trade.get("price", 0)),
                                    "size": float(trade.get("size", 0)),
                                })

                if len(batch) < 1000:
                    break

                offset += len(batch)
                time.sleep(rate_limit_delay)

            if not trades:
                logger.info("no_trades_found", market_id=market_id, outcome_id=outcome_id)
                return 0

            # Build OHLCV from trades
            bars = self.ohlcv_builder.build_from_trades(
                trades=trades,
                market_id=market_id,
                outcome_id=db_outcome_id,
                timeframe=timeframe,
                start_date=start_date,
                end_date=end_date,
            )

            # Save to database
            if bars:
                with self.database.session() as session:
                    bar_repo = OHLCVBarRepository(session)
                    bar_repo.bulk_create_or_update(bars)
                    session.commit()

                logger.info(
                    "backfill_from_trades_completed",
                    market_id=market_id,
                    outcome_id=outcome_id,
                    trades=len(trades),
                    bars=len(bars),
                )

            return len(bars)

        except Exception as e:
            logger.error(
                "backfill_from_trades_failed",
                market_id=market_id,
                outcome_id=outcome_id,
                error=str(e),
                exc_info=True,
            )
            return 0

    def close(self) -> None:
        """Close API client connections."""
        self.gamma_client.close()
        self.clob_client.close()
        if hasattr(self, 'data_client'):
            self.data_client.close()
