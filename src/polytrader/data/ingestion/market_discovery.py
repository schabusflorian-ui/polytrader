"""
Market discovery service.

Discovers and syncs markets from Gamma API to database.
"""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import Optional

from sqlalchemy import text

from polytrader.core.logging import get_logger
from polytrader.data.polymarket import GammaClient
from polytrader.data.storage import Database, MarketRepository, OutcomeRepository, get_database

logger = get_logger(__name__)


class MarketDiscoveryService:
    """Service for discovering and syncing markets from Gamma API."""

    def __init__(self, database: Optional[Database] = None, gamma_client: Optional[GammaClient] = None) -> None:
        """Initialize market discovery service.

        Args:
            database: Database instance (uses global if None).
            gamma_client: Gamma API client (creates new if None).
        """
        self.database = database or get_database()
        self.gamma_client = gamma_client or GammaClient()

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

        Returns:
            Number of markets discovered and synced.
        """
        # DEBUG: Print immediately on method entry
        from datetime import datetime as dt
        import sys
        import traceback
        print(f"[{dt.utcnow().strftime('%H:%M:%S')}] DISCOVER_MARKETS: Method entered!", flush=True)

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
        print(f"[{dt.utcnow().strftime('%H:%M:%S')}] DISCOVER_MARKETS: Logged market_discovery_started", flush=True)
        print("=" * 80, flush=True)
        print("DISCOVER_MARKETS: *** LINE 230 REACHED ***", flush=True)
        print("=" * 80, flush=True)
        sys.stdout.flush()

        print("DISCOVER_MARKETS: About to enter try block (line 230)", flush=True)
        print(f"[{dt.utcnow().strftime('%H:%M:%S')}] DISCOVER_MARKETS: Entering try block", flush=True)
        try:
            # Smart prioritization: identify date ranges and markets needing condition_id
            print(f"[{dt.utcnow().strftime('%H:%M:%S')}] DISCOVER_MARKETS: Creating empty lists", flush=True)
            priority_ranges: list[tuple[datetime, datetime]] = []
            markets_needing_condition_id: set[str] = set()
            print(f"[{dt.utcnow().strftime('%H:%M:%S')}] DISCOVER_MARKETS: Empty lists created", flush=True)

            print(f"[{dt.utcnow().strftime('%H:%M:%S')}] DISCOVER_MARKETS: About to log step_1_starting", flush=True)
            logger.info("discovery_step_1_starting", step="identify_date_range_gaps")
            print(f"[{dt.utcnow().strftime('%H:%M:%S')}] DISCOVER_MARKETS: Logged step_1_starting", flush=True)
            print(f"[{dt.utcnow().strftime('%H:%M:%S')}] DISCOVER_MARKETS: Checking prioritize_date_ranges={prioritize_date_ranges}", flush=True)
            if prioritize_date_ranges:
                print(f"[{dt.utcnow().strftime('%H:%M:%S')}] DISCOVER_MARKETS: Calling _identify_date_range_gaps()...", flush=True)
                priority_ranges = self._identify_date_range_gaps(status)
                print(f"[{dt.utcnow().strftime('%H:%M:%S')}] DISCOVER_MARKETS: _identify_date_range_gaps() returned {len(priority_ranges)} ranges", flush=True)
                logger.info(
                    "date_range_prioritization",
                    priority_ranges_count=len(priority_ranges)
                )
            print(f"[{dt.utcnow().strftime('%H:%M:%S')}] DISCOVER_MARKETS: About to log step_1_complete", flush=True)
            logger.info("discovery_step_1_complete", step="identify_date_range_gaps")
            print(f"[{dt.utcnow().strftime('%H:%M:%S')}] DISCOVER_MARKETS: Logged step_1_complete", flush=True)

            print(f"[{dt.utcnow().strftime('%H:%M:%S')}] DISCOVER_MARKETS: About to log step_2_starting", flush=True)
            logger.info("discovery_step_2_starting", step="get_markets_missing_condition_id")
            print(f"[{dt.utcnow().strftime('%H:%M:%S')}] DISCOVER_MARKETS: Logged step_2_starting, checking prioritize_missing_condition_id={prioritize_missing_condition_id}", flush=True)
            if prioritize_missing_condition_id:
                print(f"[{dt.utcnow().strftime('%H:%M:%S')}] DISCOVER_MARKETS: Calling _get_markets_missing_condition_id(limit=5000)...", flush=True)
                markets_needing_condition_id = self._get_markets_missing_condition_id(status, limit=5000)
                print(f"[{dt.utcnow().strftime('%H:%M:%S')}] DISCOVER_MARKETS: _get_markets_missing_condition_id() returned {len(markets_needing_condition_id)} markets", flush=True)
                logger.info(
                    "condition_id_prioritization",
                    markets_needing_condition_id_count=len(markets_needing_condition_id)
                )
            print(f"[{dt.utcnow().strftime('%H:%M:%S')}] DISCOVER_MARKETS: About to log step_2_complete", flush=True)
            logger.info("discovery_step_2_complete", step="get_markets_missing_condition_id")
            print(f"[{dt.utcnow().strftime('%H:%M:%S')}] DISCOVER_MARKETS: Logged step_2_complete", flush=True)

            # Optimize incremental check: use paginated query to avoid timeout
            print(f"[{dt.utcnow().strftime('%H:%M:%S')}] DISCOVER_MARKETS: About to log step_3_starting (line 277)", flush=True)
            logger.info("discovery_step_3_starting", step="query_existing_markets")
            print(f"[{dt.utcnow().strftime('%H:%M:%S')}] DISCOVER_MARKETS: Logged step_3_starting", flush=True)
            existing_market_ids: set[str] = set()
            existing_market_slugs: set[str] = set()
            if incremental:
                with self.database.session() as session:
                    from sqlalchemy import text

                    # Paginate query to avoid loading entire result set at once
                    batch_size = 5000
                    batch_offset = 0
                    total_fetched = 0

                    logger.info("paginated_query_starting", batch_size=batch_size)

                    while True:
                        # Fetch one batch with LIMIT/OFFSET
                        result = session.execute(
                            text("SELECT id, slug FROM markets WHERE status = :status LIMIT :limit OFFSET :offset"),
                            {"status": status, "limit": batch_size, "offset": batch_offset}
                        )

                        batch_rows = result.fetchall()
                        if not batch_rows:
                            break  # No more rows

                        # Add to sets
                        for row in batch_rows:
                            existing_market_ids.add(row[0])
                            if row[1]:  # slug might be None
                                existing_market_slugs.add(row[1])

                        total_fetched += len(batch_rows)
                        batch_offset += batch_size

                        logger.debug("paginated_query_batch", batch=batch_offset//batch_size, rows=len(batch_rows), total=total_fetched)

                        # If we got fewer rows than batch_size, we're done
                        if len(batch_rows) < batch_size:
                            break

                    logger.info("paginated_query_complete", total_markets=len(existing_market_ids), batches=(batch_offset//batch_size))

            print(f"[{dt.utcnow().strftime('%H:%M:%S')}] DISCOVER_MARKETS: About to log step_3_complete", flush=True)
            logger.info("discovery_step_3_complete", step="query_existing_markets", count=len(existing_market_ids))
            print(f"[{dt.utcnow().strftime('%H:%M:%S')}] DISCOVER_MARKETS: Logged step_3_complete", flush=True)

            print(f"[{dt.utcnow().strftime('%H:%M:%S')}] DISCOVER_MARKETS: About to start step 4 (Gamma API)", flush=True)
            synced_count = 0
            skipped_count = 0
            current_offset = offset
            batch_size = limit
            max_markets_target = max_markets if max_markets is not None else float('inf')
            
            # Pagination loop: continue until we reach max_markets or API returns empty
            print(f"[{dt.utcnow().strftime('%H:%M:%S')}] DISCOVER_MARKETS: Entering while loop for Gamma API", flush=True)
            while synced_count < max_markets_target:
                # Fetch batch from Gamma API
                # Use get_active_markets for open markets (correct endpoint)
                print(f"[{dt.utcnow().strftime('%H:%M:%S')}] DISCOVER_MARKETS: About to call Gamma API (offset={current_offset})", flush=True)
                logger.info("discovery_step_4_starting", step="fetch_from_gamma_api", status=status, offset=current_offset)
                print(f"[{dt.utcnow().strftime('%H:%M:%S')}] DISCOVER_MARKETS: Calling get_active_markets...", flush=True)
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
                    market_repo = MarketRepository(session)
                    outcome_repo = OutcomeRepository(session)
                    batch_synced = 0
                    batch_skipped = 0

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

                                # Get or create market in database, updating volume/liquidity if it exists
                                db_market = None
                                try:
                                    existing = market_repo.get(market.id)
                                    if existing:
                                        # Market exists - update it to refresh volume/liquidity/status
                                        db_market = market_repo.update(market)
                                    else:
                                        # New market - create it
                                        db_market = market_repo.create(market)
                                except Exception as create_error:
                                    # Handle unique constraint violations (slug conflicts, etc.)
                                    session.rollback()
                                    
                                    # Try to find existing market by slug or ID
                                    if "UniqueViolation" in str(create_error) or "duplicate key" in str(create_error).lower():
                                        # Market might exist with different ID but same slug
                                        # Try to get by slug and update condition_id if found
                                        if market.slug:
                                            db_market = market_repo.get_by_slug(market.slug)
                                            if db_market:
                                                # Update condition_id if missing
                                                if not db_market.condition_id and market.condition_id:
                                                    db_market.condition_id = market.condition_id
                                                    session.commit()
                                                batch_skipped += 1
                                                continue
                                    
                                    # If we can't handle it, log and skip
                                    logger.warning(
                                        "market_create_failed",
                                        market_id=market_id,
                                        error=str(create_error),
                                    )
                                    continue

                                # Ensure we have a valid market before proceeding
                                if not db_market:
                                    logger.warning("market_not_created", market_id=market_id)
                                    continue

                                # Commit market first to ensure it exists before creating outcomes
                                try:
                                    session.commit()
                                except Exception as commit_error:
                                    session.rollback()
                                    error_str = str(commit_error).lower()
                                    # UniqueViolation is expected during re-discovery cycles
                                    if "uniqueviolation" in error_str or "duplicate key" in error_str:
                                        logger.debug(
                                            "market_commit_duplicate",
                                            market_id=market.id,
                                        )
                                    else:
                                        logger.warning(
                                            "market_commit_failed",
                                            market_id=market.id,
                                            error=str(commit_error),
                                        )
                                    continue

                                # If market already existed, count as skipped (but condition_id was updated if needed)
                                if market_exists:
                                    batch_skipped += 1
                                    continue

                                # Fetch and sync outcomes (only for newly synced markets)
                                try:
                                    outcomes_data = self.gamma_client.get_market_outcomes(market.id)

                                    for outcome_data in outcomes_data:
                                        try:
                                            outcome = self.gamma_client.parse_outcome(outcome_data, market.id)
                                            outcome_repo.get_or_create(outcome)
                                        except Exception as outcome_create_error:
                                            # Log individual outcome failures but continue
                                            logger.warning(
                                                "outcome_create_failed",
                                                market_id=market.id,
                                                outcome_data=outcome_data.get("id", "unknown"),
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
                                        logger.debug(
                                            "outcome_sync_failed",
                                            market_id=market.id,
                                            error=str(outcome_error),
                                            message="Outcome already exists (idempotent)",
                                        )
                                    else:
                                        logger.warning(
                                            "outcome_sync_failed",
                                            market_id=market.id,
                                            error=str(outcome_error),
                                        )

                                batch_synced += 1
                                
                                # Add to existing set to avoid re-processing in same run
                                if incremental:
                                    existing_market_ids.add(market_id)
                                
                                logger.debug("market_synced", market_id=market.id, question=market.question)

                            except Exception as e:
                                # Rollback on any error to keep session clean
                                session.rollback()
                                logger.error(
                                    "market_sync_failed",
                                    market_id=market_id,
                                    error=str(e),
                                    exc_info=True,
                                )
                                continue
                    
                    # Markets are already committed individually above, just update counts
                    synced_count += batch_synced
                    skipped_count += batch_skipped
                    
                    # Progress logging every 100 markets
                    if synced_count % 100 == 0:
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

                # Update or create market
                db_market = market_repo.get(market.id)
                if db_market:
                    market_repo.update(market)
                else:
                    market_repo.create(market)

                # Sync outcomes
                for outcome_data in outcomes_data:
                    outcome = self.gamma_client.parse_outcome(outcome_data, market_id)
                    db_outcome = outcome_repo.get(outcome.id)
                    if not db_outcome:
                        outcome_repo.create(outcome)
                    else:
                        # Update price if changed
                        if db_outcome.price != outcome.price:
                            outcome_repo.update_price(outcome.id, outcome.price)

            logger.info("market_sync_completed", market_id=market_id)
            return True

        except Exception as e:
            logger.error("market_sync_failed", market_id=market_id, error=str(e), exc_info=True)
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
            logger.error("price_update_failed", market_id=market_id, error=str(e), exc_info=True)
            return False

    def close(self) -> None:
        """Close API client connections."""
        self.gamma_client.close()
