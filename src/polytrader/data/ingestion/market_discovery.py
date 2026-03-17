"""
Market discovery service.

Discovers and syncs markets from Gamma API to database.
"""

from __future__ import annotations

import json
import threading
from datetime import datetime, timedelta
from typing import Any, Optional

from sqlalchemy.exc import IntegrityError
from sqlalchemy import text

from polytrader.core.logging import get_logger, sampled_debug, sampled_error, sampled_warning
from polytrader.data.polymarket import GammaClient
from polytrader.data.storage import Database, MarketRepository, OutcomeRepository, get_database

logger = get_logger(__name__)


def _truncate_error_message(error_msg: str, max_length: int = 500) -> str:
    """Truncate long error messages to prevent log bloat.

    Args:
        error_msg: The error message to truncate.
        max_length: Maximum length to allow (default 500 chars).

    Returns:
        Truncated error message with indicator if truncated.
    """
    if len(error_msg) <= max_length:
        return error_msg

    # For HTML responses, extract just the title and first line
    if "<!DOCTYPE html>" in error_msg or "<html" in error_msg:
        # Extract Cloudflare error type if present
        if "Cloudflare" in error_msg:
            if "Sorry, you have been blocked" in error_msg:
                return "Cloudflare blocked request (bot detection)"
            elif "Attention Required" in error_msg:
                return "Cloudflare attention required (challenge page)"
            else:
                return "Cloudflare error (HTML response)"
        else:
            return "HTML error response (truncated)"

    # For other long messages, truncate with ellipsis
    return error_msg[:max_length] + f"... (truncated, full length: {len(error_msg)} chars)"


class MarketDiscoveryService:
    """Service for discovering and syncing markets from Gamma API."""

    # Class-level cache shared across instances (persists across runs in same process)
    # NOTE: Limited to 100K entries to prevent unbounded memory growth
    _market_id_cache: set[str] = set()
    _market_slug_cache: set[str] = set()
    _cache_initialized: bool = False
    _cache_lock: threading.Lock = threading.Lock()
    _cache_max_size: int = 100000  # Max entries to prevent memory issues

    def __init__(self, database: Optional[Database] = None, gamma_client: Optional[GammaClient] = None) -> None:
        """Initialize market discovery service.

        Args:
            database: Database instance (uses global if None).
            gamma_client: Gamma API client (creates new if None).
        """
        self.database = database or get_database()
        self.gamma_client = gamma_client or GammaClient()

    def _load_market_cache_keyset(self, status: str) -> tuple[set[str], set[str]]:
        """Load existing market IDs using efficient keyset pagination.

        Uses cursor-based pagination (WHERE id > last_id) instead of OFFSET
        for O(n) performance instead of O(n²).

        Args:
            status: Market status filter.

        Returns:
            Tuple of (market_ids set, market_slugs set).
        """
        market_ids: set[str] = set()
        market_slugs: set[str] = set()

        with self.database.session() as session:
            batch_size = 5000
            last_id = ""
            total_fetched = 0
            batch_count = 0

            logger.info("keyset_pagination_starting", batch_size=batch_size, status=status)

            while True:
                # Keyset pagination: much faster than OFFSET
                result = session.execute(
                    text("""
                        SELECT id, slug FROM markets
                        WHERE status = :status AND id > :last_id
                        ORDER BY id
                        LIMIT :limit
                    """),
                    {"status": status, "limit": batch_size, "last_id": last_id}
                )

                rows = result.fetchall()
                if not rows:
                    break

                for row in rows:
                    market_ids.add(row[0])
                    if row[1]:  # slug might be None
                        market_slugs.add(row[1])

                last_id = rows[-1][0]  # Use last ID as cursor for next batch
                total_fetched += len(rows)
                batch_count += 1

                logger.debug(
                    "keyset_pagination_batch",
                    batch=batch_count,
                    rows=len(rows),
                    total=total_fetched,
                    last_id=last_id[:20] if last_id else None,
                )

                if len(rows) < batch_size:
                    break  # Last batch

            logger.info(
                "keyset_pagination_complete",
                total_markets=len(market_ids),
                batches=batch_count,
            )

        return market_ids, market_slugs

    def _get_cached_market_ids(self, status: str) -> tuple[set[str], set[str]]:
        """Get existing market IDs from cache, initializing if needed.

        Thread-safe cache access with lazy initialization.

        Args:
            status: Market status filter.

        Returns:
            Tuple of (market_ids set, market_slugs set).
        """
        with MarketDiscoveryService._cache_lock:
            if not MarketDiscoveryService._cache_initialized:
                logger.info("market_cache_cold_start", status=status)
                ids, slugs = self._load_market_cache_keyset(status)
                MarketDiscoveryService._market_id_cache = ids
                MarketDiscoveryService._market_slug_cache = slugs
                MarketDiscoveryService._cache_initialized = True
                logger.info(
                    "market_cache_initialized",
                    market_count=len(ids),
                    slug_count=len(slugs),
                )
            return (
                MarketDiscoveryService._market_id_cache.copy(),
                MarketDiscoveryService._market_slug_cache.copy(),
            )

    def _add_to_cache(self, market_id: str, slug: Optional[str] = None) -> None:
        """Add a market to the cache after successful insert.

        Args:
            market_id: Market ID to add.
            slug: Market slug to add (optional).
        """
        with MarketDiscoveryService._cache_lock:
            # Skip if cache is at max size to prevent unbounded memory growth
            if len(MarketDiscoveryService._market_id_cache) >= MarketDiscoveryService._cache_max_size:
                return
            MarketDiscoveryService._market_id_cache.add(market_id)
            if slug:
                MarketDiscoveryService._market_slug_cache.add(slug)

    def _extract_outcomes_from_market_data(self, market_data: dict[str, Any]) -> list[dict[str, Any]]:
        """Extract outcomes from market API response (already embedded).

        The Gamma API returns outcomes embedded in market data, so we don't
        need to make separate API calls for each market.

        Args:
            market_data: Market data from API response.

        Returns:
            List of outcome dictionaries.
        """
        outcomes_raw = market_data.get("outcomes", [])
        clob_token_ids_raw = market_data.get("clobTokenIds", [])
        outcome_prices_raw = market_data.get("outcomePrices", [])

        # Parse JSON strings if needed (API sometimes returns strings)
        if isinstance(outcomes_raw, str):
            try:
                outcomes = json.loads(outcomes_raw)
            except json.JSONDecodeError:
                logger.debug("failed_to_parse_outcomes_json", market_id=market_data.get("id"))
                outcomes = []
        elif isinstance(outcomes_raw, list):
            outcomes = outcomes_raw
        else:
            outcomes = []

        if isinstance(clob_token_ids_raw, str):
            try:
                clob_token_ids = json.loads(clob_token_ids_raw)
            except json.JSONDecodeError:
                clob_token_ids = []
        elif isinstance(clob_token_ids_raw, list):
            clob_token_ids = clob_token_ids_raw
        else:
            clob_token_ids = []

        if isinstance(outcome_prices_raw, str):
            try:
                outcome_prices = json.loads(outcome_prices_raw)
            except json.JSONDecodeError:
                outcome_prices = []
        elif isinstance(outcome_prices_raw, list):
            outcome_prices = outcome_prices_raw
        else:
            outcome_prices = []

        # Build outcome dicts
        # Use clobTokenId as the outcome 'id' since it's the unique identifier
        result = []
        for i, outcome_name in enumerate(outcomes):
            clob_token_id = clob_token_ids[i] if i < len(clob_token_ids) else None
            result.append({
                "id": clob_token_id,  # Use clobTokenId as outcome id
                "name": outcome_name,
                "clobTokenId": clob_token_id,
                "price": outcome_prices[i] if i < len(outcome_prices) else None,
            })
        return result

    def _identify_date_range_gaps(self, status: str) -> list[tuple[datetime, datetime]]:
        """Identify date ranges with low market coverage or high missing condition_id percentage.
        
        Prioritizes recent dates (2024-2025) and years with high missing condition_id %.
        
        Args:
            status: Market status to analyze.
            
        Returns:
            List of (start_date, end_date) tuples for ranges to prioritize.
        """
        priority_ranges = []
        
        with self.database.session() as session:
            # Query for years with high missing condition_id percentage
            query = text("""
                SELECT 
                    EXTRACT(YEAR FROM start_date) as year,
                    COUNT(*) as total,
                    COUNT(CASE WHEN condition_id IS NULL THEN 1 END) as missing_condition_id
                FROM markets
                WHERE status = :status
                AND start_date IS NOT NULL
                GROUP BY EXTRACT(YEAR FROM start_date)
                HAVING COUNT(*) > 0
                ORDER BY 
                    CASE 
                        WHEN EXTRACT(YEAR FROM start_date) >= 2024 THEN 0
                        ELSE 1
                    END,
                    (COUNT(CASE WHEN condition_id IS NULL THEN 1 END)::float / COUNT(*)::float) DESC,
                    EXTRACT(YEAR FROM start_date) DESC
                LIMIT 5
            """)
            
            result = session.execute(query, {"status": status}).fetchall()
            
            from datetime import timezone
            
            for year, total, missing in result:
                if total > 0:
                    missing_pct = (missing / total) * 100
                    # Prioritize years with >50% missing condition_id or recent years (2024+)
                    if missing_pct > 50 or int(year) >= 2024:
                        # Use UTC timezone for consistency
                        start_date = datetime(int(year), 1, 1, tzinfo=timezone.utc)
                        end_date = datetime(int(year), 12, 31, 23, 59, 59, tzinfo=timezone.utc)
                        priority_ranges.append((start_date, end_date))
                        logger.info(
                            "date_range_prioritized",
                            year=int(year),
                            total=total,
                            missing_condition_id=missing,
                            missing_pct=f"{missing_pct:.1f}%"
                        )
        
        return priority_ranges

    def _get_markets_missing_condition_id(self, status: str, limit: int = 1000) -> set[str]:
        """Get market IDs that are missing condition_id.
        
        Args:
            status: Market status filter.
            limit: Maximum number of IDs to return.
            
        Returns:
            Set of market IDs missing condition_id.
        """
        with self.database.session() as session:
            query = text("""
                SELECT id
                FROM markets
                WHERE status = :status
                AND condition_id IS NULL
                AND id NOT LIKE '0x%'
                AND id ~ '^[0-9]+$'
                LIMIT :limit
            """)
            
            result = session.execute(query, {"status": status, "limit": limit})
            return {row[0] for row in result}

    def _should_prioritize_market(self, market_data: dict, priority_ranges: list[tuple[datetime, datetime]], markets_needing_condition_id: set[str]) -> bool:
        """Determine if a market should be prioritized based on date ranges and condition_id needs.
        
        Args:
            market_data: Market data from API.
            priority_ranges: List of (start_date, end_date) priority ranges.
            markets_needing_condition_id: Set of market IDs needing condition_id.
            
        Returns:
            True if market should be prioritized.
        """
        # Check if market ID needs condition_id
        market_id = market_data.get("id") or market_data.get("event_id")
        if market_id and market_id in markets_needing_condition_id:
            return True
        
        # Check if market falls in priority date ranges
        if not priority_ranges:
            return True  # No prioritization, process all
        
        # Extract start_date from market data (try multiple field names)
        start_date_str = (
            market_data.get("startDate") or 
            market_data.get("start_date") or
            market_data.get("startTime") or
            market_data.get("start_time")
        )
        if not start_date_str:
            return False  # Can't prioritize without date
        
        try:
            from datetime import timezone
            
            # Parse date (handle ISO format and various formats)
            if isinstance(start_date_str, str):
                # Handle ISO format with Z
                if start_date_str.endswith("Z"):
                    start_date_str = start_date_str[:-1] + "+00:00"
                elif "+" not in start_date_str and "Z" not in start_date_str:
                    # Assume UTC if no timezone
                    start_date_str = start_date_str + "+00:00"
                
                market_start = datetime.fromisoformat(start_date_str.replace("Z", "+00:00"))
            elif isinstance(start_date_str, datetime):
                market_start = start_date_str
                # Ensure timezone-aware
                if market_start.tzinfo is None:
                    market_start = market_start.replace(tzinfo=timezone.utc)
            else:
                return False
            
            # Ensure market_start is timezone-aware for comparison
            if market_start.tzinfo is None:
                market_start = market_start.replace(tzinfo=timezone.utc)
            
            # Check if market falls in any priority range
            for range_start, range_end in priority_ranges:
                # Ensure ranges are timezone-aware
                if range_start.tzinfo is None:
                    range_start = range_start.replace(tzinfo=timezone.utc)
                if range_end.tzinfo is None:
                    range_end = range_end.replace(tzinfo=timezone.utc)
                
                if range_start <= market_start <= range_end:
                    return True
        except (ValueError, AttributeError):
            # If date parsing fails, don't prioritize
            return False
        
        return False

    def discover_markets(
        self,
        status: str = "open",
        category: Optional[str] = None,
        limit: int = 100,
        incremental: bool = True,
        max_markets: Optional[int] = None,
        offset: int = 0,
        prioritize_date_ranges: bool = True,
        prioritize_missing_condition_id: bool = True,
        lock_timeout_ms: Optional[int] = None,
    ) -> int:
        """Discover markets from Gamma API and sync to database.

        Args:
            status: Market status filter ('open', 'closed', 'resolved').
            category: Category filter (optional).
            limit: Number of markets per API call (batch size).
            incremental: If True, skip markets that already exist.
            max_markets: Maximum total markets to discover (None = unlimited).
            offset: Starting offset for pagination.
            prioritize_date_ranges: If True, prioritize markets in date ranges with low coverage.
            prioritize_missing_condition_id: If True, prioritize markets missing condition_id.
            lock_timeout_ms: Per-session lock timeout in milliseconds. When set,
                overrides the connection-level default for this discovery run.
                Use a short timeout (e.g. 500ms) for the trading loop so that
                rows locked by data-collection are skipped instead of blocking.

        Returns:
            Number of markets discovered and synced.
        """
        logger.info(
            "market_discovery_started",
            status=status,
            category=category,
            limit=limit,
            incremental=incremental,
            max_markets=max_markets,
            offset=offset,
            prioritize_date_ranges=prioritize_date_ranges,
            prioritize_missing_condition_id=prioritize_missing_condition_id,
        )

        try:
            # Smart prioritization: identify date ranges and markets needing condition_id
            priority_ranges: list[tuple[datetime, datetime]] = []
            markets_needing_condition_id: set[str] = set()

            logger.info("discovery_step_1_starting", step="identify_date_range_gaps")
            if prioritize_date_ranges:
                priority_ranges = self._identify_date_range_gaps(status)
                logger.info(
                    "date_range_prioritization",
                    priority_ranges_count=len(priority_ranges)
                )
            logger.info("discovery_step_1_complete", step="identify_date_range_gaps")

            logger.info("discovery_step_2_starting", step="get_markets_missing_condition_id")
            if prioritize_missing_condition_id:
                markets_needing_condition_id = self._get_markets_missing_condition_id(status, limit=5000)
                logger.info(
                    "condition_id_prioritization",
                    markets_needing_condition_id_count=len(markets_needing_condition_id)
                )
            logger.info("discovery_step_2_complete", step="get_markets_missing_condition_id")

            # STEP 3: Get existing market IDs from cache (fast path)
            # Uses in-memory cache with keyset pagination for initialization
            logger.info("discovery_step_3_starting", step="query_existing_markets")
            existing_market_ids: set[str] = set()
            existing_market_slugs: set[str] = set()
            if incremental:
                existing_market_ids, existing_market_slugs = self._get_cached_market_ids(status)

            logger.info("discovery_step_3_complete", step="query_existing_markets", count=len(existing_market_ids))

            synced_count = 0
            skipped_count = 0
            current_offset = offset
            batch_size = limit
            max_markets_target = max_markets if max_markets is not None else float('inf')

            # Pagination loop: continue until we reach max_markets or API returns empty
            while synced_count < max_markets_target:
                # Fetch batch from Gamma API
                # Use get_active_markets for open markets (correct endpoint)
                logger.info("discovery_step_4_starting", step="fetch_from_gamma_api", status=status, offset=current_offset)
                if status == "open":
                    markets_data = self.gamma_client.get_active_markets(
                        limit=batch_size,
                        offset=current_offset,
                    )
                else:
                    markets_data = self.gamma_client.get_markets(
                        status=status,
                        category=category,
                        limit=batch_size,
                        offset=current_offset,
                    )
                logger.info("discovery_step_4_complete", step="fetch_from_gamma_api", markets_fetched=len(markets_data) if markets_data else 0)

                if not markets_data:
                    logger.info("no_more_markets_from_api", offset=current_offset)
                    break

                # Process batch
                with self.database.session() as session:
                    # Override lock timeout for this session if requested
                    # (e.g. trading loop uses 500ms to fast-fail instead of
                    # blocking 10s and cascading into pool exhaustion).
                    if lock_timeout_ms is not None:
                        session.execute(text(f"SET LOCAL lock_timeout = '{lock_timeout_ms}'"))

                    market_repo = MarketRepository(session)
                    outcome_repo = OutcomeRepository(session)
                    batch_synced = 0
                    batch_skipped = 0

                    # Phase 2: Batch canonicalization integration
                    # Accumulate markets to process, then batch upsert
                    markets_to_process: list[tuple[Any, dict, str, bool]] = []  # (market, market_data, market_id, market_exists)

                    for event_data in markets_data:
                        # Gamma API returns events, which contain markets
                        # Extract markets from event
                        event_markets = event_data.get("markets", [])
                        if not event_markets:
                            # If no markets in event, try treating the event itself as a market
                            event_markets = [event_data]

                        for market_data in event_markets:
                            market_id = market_data.get("id") or market_data.get("event_id")
                            if not market_id:
                                continue

                            # Smart filtering: prioritize markets we need
                            if prioritize_date_ranges or prioritize_missing_condition_id:
                                if not self._should_prioritize_market(
                                    market_data,
                                    priority_ranges,
                                    markets_needing_condition_id
                                ):
                                    # Skip non-priority markets if we have many to process
                                    if synced_count + skipped_count > 1000:
                                        continue

                            # Enhanced incremental check: check by both ID and slug
                            market_exists = False
                            if incremental:
                                market_exists = (
                                    market_id in existing_market_ids or
                                    market_data.get("slug") in existing_market_slugs
                                )

                            try:
                                # Parse market from API response
                                market = self.gamma_client.parse_market(market_data)

                                # Collect for batch processing
                                markets_to_process.append((market, market_data, market_id, market_exists))

                            except Exception as parse_error:
                                # Rollback on any error to keep session clean
                                session.rollback()
                                sampled_error(
                                    logger,
                                    "market_parse_failed",
                                    market_id=market_id,
                                    error=_truncate_error_message(str(parse_error)),
                                )
                                continue

                    # Batch upsert all markets with canonicalization
                    if markets_to_process:
                        try:
                            # Extract Market objects for batch upsert
                            markets_only = [m[0] for m in markets_to_process]

                            # Batch upsert with canonicalization
                            db_markets = market_repo.upsert_batch(markets_only, batch_canonicalize=True)
                            session.commit()

                            logger.info(
                                "batch_upsert_complete",
                                markets_upserted=len(db_markets),
                                offset=current_offset
                            )

                            # Process outcomes for each upserted market
                            for (market, market_data, market_id, market_exists), db_market in zip(markets_to_process, db_markets):
                                # If market already existed, count as skipped for market creation
                                # but still refresh outcome prices (otherwise outcome.price freezes
                                # at initial discovery value and causes stale position prices)
                                if market_exists:
                                    batch_skipped += 1

                                # Extract and sync outcomes from the bulk API response
                                # (No separate API call needed - outcomes are embedded in market data)
                                try:
                                    outcomes_data = self._extract_outcomes_from_market_data(market_data)

                                    for outcome_data in outcomes_data:
                                        try:
                                            outcome = self.gamma_client.parse_outcome(outcome_data, db_market.id)
                                            outcome_repo.upsert(outcome)
                                        except Exception as outcome_create_error:
                                            # Log individual outcome failures but continue
                                            sampled_warning(
                                                logger,
                                                "outcome_create_failed",
                                                market_id=db_market.id,
                                                outcome_data=outcome_data.get("name", "unknown"),
                                                error=str(outcome_create_error),
                                            )
                                            continue

                                    # Commit outcomes after all are created
                                    session.commit()
                                except Exception as outcome_error:
                                    # Log but don't fail the whole market sync
                                    session.rollback()
                                    err_str = str(outcome_error).lower()
                                    if "uniqueviolation" in err_str or "duplicate key" in err_str:
                                        sampled_debug(
                                            logger,
                                            "outcome_sync_failed",
                                            market_id=db_market.id,
                                            error=str(outcome_error),
                                            message="Outcome already exists (idempotent)",
                                        )
                                    else:
                                        sampled_warning(
                                            logger,
                                            "outcome_sync_failed",
                                            market_id=db_market.id,
                                            error=str(outcome_error),
                                        )

                                batch_synced += 1

                                # Add to cache and local set to avoid re-processing
                                if incremental:
                                    existing_market_ids.add(market_id)
                                    self._add_to_cache(market_id, market_data.get("slug"))


                        except Exception as batch_error:
                            # Batch upsert failed - fall back to individual processing
                            session.rollback()
                            logger.error(
                                "batch_upsert_failed",
                                batch_size=len(markets_to_process),
                                error=_truncate_error_message(str(batch_error)),
                                message="Falling back to individual upserts"
                            )

                            # Fallback: process markets individually
                            for market, market_data, market_id, market_exists in markets_to_process:
                                try:
                                    # Upsert market - handles ID/slug conflicts and always updates data
                                    try:
                                        db_market = market_repo.upsert(market)
                                        session.commit()
                                    except Exception as upsert_error:
                                        session.rollback()
                                        # UniqueViolation / IntegrityError: row may exist from concurrent insert; treat as success if found
                                        is_integrity = isinstance(upsert_error, IntegrityError) or (
                                            getattr(upsert_error, "__cause__") is not None
                                            and isinstance(upsert_error.__cause__, IntegrityError)
                                        )
                                        if is_integrity:
                                            db_market = market_repo.get(market.id)
                                            if db_market is not None:
                                                batch_skipped += 1
                                                continue
                                        sampled_warning(
                                            logger,
                                            "market_upsert_failed",
                                            market_id=market_id,
                                            error=str(upsert_error),
                                        )
                                        continue

                                    # If market already existed, count as skipped for market creation
                                    # but still refresh outcome prices (otherwise outcome.price freezes
                                    # at initial discovery value and causes stale position prices)
                                    if market_exists:
                                        batch_skipped += 1

                                    # Extract and sync outcomes from the bulk API response
                                    try:
                                        outcomes_data = self._extract_outcomes_from_market_data(market_data)

                                        for outcome_data in outcomes_data:
                                            try:
                                                outcome = self.gamma_client.parse_outcome(outcome_data, market.id)
                                                outcome_repo.upsert(outcome)
                                            except Exception as outcome_create_error:
                                                sampled_warning(
                                                    logger,
                                                    "outcome_create_failed",
                                                    market_id=market.id,
                                                    outcome_data=outcome_data.get("name", "unknown"),
                                                    error=str(outcome_create_error),
                                                )
                                                continue

                                        session.commit()
                                    except Exception as outcome_error:
                                        session.rollback()
                                        err_str = str(outcome_error).lower()
                                        if "uniqueviolation" in err_str or "duplicate key" in err_str:
                                            sampled_debug(
                                                logger,
                                                "outcome_sync_failed",
                                                market_id=market.id,
                                                error=str(outcome_error),
                                                message="Outcome already exists (idempotent)",
                                            )
                                        else:
                                            sampled_warning(
                                                logger,
                                                "outcome_sync_failed",
                                                market_id=market.id,
                                                error=str(outcome_error),
                                            )

                                    batch_synced += 1

                                    # Add to cache and local set to avoid re-processing
                                    if incremental:
                                        existing_market_ids.add(market_id)
                                        self._add_to_cache(market_id, market_data.get("slug"))


                                except Exception as e:
                                    session.rollback()
                                    sampled_error(
                                        logger,
                                        "market_sync_failed",
                                        market_id=market_id,
                                        error=_truncate_error_message(str(e)),
                                    )
                                    continue
                    
                    # Markets are already committed individually above, just update counts
                    synced_count += batch_synced
                    skipped_count += batch_skipped
                    
                    # Progress logging every 500 markets
                    if synced_count % 500 == 0:
                        logger.info(
                            "discovery_progress",
                            synced=synced_count,
                            skipped=skipped_count,
                            offset=current_offset,
                            max_markets=max_markets,
                        )

                # Check if we've reached target
                if synced_count >= max_markets_target:
                    break
                
                # Move to next batch
                current_offset += batch_size

            logger.info(
                "market_discovery_completed",
                synced_count=synced_count,
                skipped_count=skipped_count,
                total_fetched=current_offset - offset,
            )
            return synced_count

        except Exception as e:
            logger.error("market_discovery_failed", error=str(e), exc_info=True)
            raise

    def sync_market(self, market_id: str) -> bool:
        """Sync a specific market by ID.

        Args:
            market_id: Market ID to sync.

        Returns:
            True if market was synced successfully.
        """
        logger.info("market_sync_started", market_id=market_id)

        try:
            # Fetch market details
            market_data = self.gamma_client.get_market(market_id)
            market = self.gamma_client.parse_market(market_data)

            # Fetch outcomes
            outcomes_data = self.gamma_client.get_market_outcomes(market_id)

            with self.database.session() as session:
                market_repo = MarketRepository(session)
                outcome_repo = OutcomeRepository(session)

                # Upsert market (reconciles by slug if same slug exists with different id)
                db_market = market_repo.upsert(market)

                # Sync outcomes using canonical market id (in case slug reconciliation changed id)
                for outcome_data in outcomes_data:
                    outcome = self.gamma_client.parse_outcome(outcome_data, db_market.id)
                    outcome_repo.upsert(outcome)
                session.commit()

            logger.info("market_sync_completed", market_id=market_id)
            return True

        except Exception as e:
            logger.error(
                "market_sync_failed",
                market_id=market_id,
                error=_truncate_error_message(str(e)),
                exc_info=False  # Disable traceback to reduce log volume
            )
            return False

    def update_market_prices(self, market_id: str) -> bool:
        """Update outcome prices for a market.

        Args:
            market_id: Market ID.

        Returns:
            True if prices were updated successfully.
        """
        logger.debug("updating_market_prices", market_id=market_id)

        try:
            outcomes_data = self.gamma_client.get_market_outcomes(market_id)

            with self.database.session() as session:
                outcome_repo = OutcomeRepository(session)

                for outcome_data in outcomes_data:
                    outcome = self.gamma_client.parse_outcome(outcome_data, market_id)
                    outcome_repo.update_price(outcome.id, outcome.price)

            logger.debug("market_prices_updated", market_id=market_id)
            return True

        except Exception as e:
            sampled_error(logger, "price_update_failed", market_id=market_id, error=str(e))
            return False

    def close(self) -> None:
        """Close API client connections."""
        self.gamma_client.close()
