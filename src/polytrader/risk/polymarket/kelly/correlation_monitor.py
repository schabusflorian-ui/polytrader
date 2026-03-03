"""
Background correlation monitoring service.

Periodically recomputes correlations between active markets to keep
correlation estimates fresh for Kelly bet sizing.
"""

from __future__ import annotations

import asyncio
from datetime import datetime, timedelta, timezone
from typing import Optional

from polytrader.core.logging import get_logger
from polytrader.core.models_polymarket import Market
from polytrader.data.storage import Database, MarketRepository, get_database
from polytrader.observability import record_correlation_monitor_skip
from polytrader.risk.polymarket.kelly.config import KellyConfig
from polytrader.risk.polymarket.kelly.correlation_estimator import CorrelationEstimator
from polytrader.risk.polymarket.kelly.models import CorrelationMatrix

logger = get_logger(__name__)


class CorrelationMonitorService:
    """Background service that maintains up-to-date correlation matrix.
    
    Runs in the background and periodically:
    1. Fetches all active markets
    2. Computes price-based correlations
    3. Updates correlation cache
    4. Logs statistics
    
    Used by Kelly engine to get fresh correlations without blocking trades.
    """

    def __init__(
        self,
        config: KellyConfig,
        database: Optional[Database] = None,
        update_interval_seconds: Optional[int] = None,
    ):
        """Initialize correlation monitor service.

        Args:
            config: Kelly configuration.
            database: Database instance (uses global if None).
            update_interval_seconds: Override for update interval.
        """
        self.config = config
        self._database = database  # Store without initializing
        self._correlation_estimator: Optional[CorrelationEstimator] = None
        self.update_interval = (
            update_interval_seconds
            or config.correlation_update_interval_seconds
        )

        # Cached correlation matrix
        self._correlation_cache: Optional[CorrelationMatrix] = None
        self._last_update: Optional[datetime] = None
        self._is_running = False
        self._task: Optional[asyncio.Task] = None

    @property
    def database(self) -> Database:
        """Get database instance (lazy initialization)."""
        if self._database is None:
            from polytrader.data.storage import get_database
            self._database = get_database()
        return self._database

    @property
    def correlation_estimator(self) -> CorrelationEstimator:
        """Get correlation estimator (lazy initialization)."""
        if self._correlation_estimator is None:
            self._correlation_estimator = CorrelationEstimator(self.config, database=self.database)
        return self._correlation_estimator

    async def start(self) -> None:
        """Start the background correlation monitor.
        
        This runs indefinitely until stopped.
        """
        if self._is_running:
            logger.warning("correlation_monitor_already_running")
            return
        
        self._is_running = True
        logger.info(
            "correlation_monitor_starting",
            update_interval_seconds=self.update_interval,
        )
        
        try:
            while self._is_running:
                try:
                    await self._update_correlations()
                except Exception as e:
                    logger.error(
                        "correlation_update_failed",
                        error=str(e),
                        error_type=type(e).__name__,
                    )
                
                # Sleep until next update
                await asyncio.sleep(self.update_interval)
        finally:
            self._is_running = False
            logger.info("correlation_monitor_stopped")

    def stop(self) -> None:
        """Stop the background correlation monitor."""
        self._is_running = False
        if self._task and not self._task.done():
            self._task.cancel()
        logger.info("correlation_monitor_stopping")

    async def _update_correlations(self) -> None:
        """Update correlation matrix from current active markets.

        Uses batch price loading and in-memory computation to handle
        large market counts (900+) efficiently. Bypasses the DB correlation
        cache to avoid the ID mismatch between market IDs and position IDs.
        """
        start_time = datetime.now(timezone.utc)

        try:
            # Get active markets
            active_markets = await self._get_active_markets()

            if len(active_markets) < 2:
                logger.debug(
                    "insufficient_markets_for_correlation",
                    market_count=len(active_markets),
                )
                return

            market_ids = [market.id for market in active_markets]
            markets_dict = {market.id: market for market in active_markets}

            # Batch-load all OHLCV prices in a single DB query
            with self.database.session() as session:
                from polytrader.data.storage import OHLCVBarRepository

                repo = OHLCVBarRepository(session)
                prices_by_market = repo.get_recent_prices_for_markets(
                    market_ids=market_ids,
                    hours=self.config.correlation_lookback_hours,
                    timeframe="5m",
                )

            # Filter to markets that actually have price data
            market_ids_with_data = [
                mid for mid in market_ids if prices_by_market.get(mid)
            ]

            if len(market_ids_with_data) < 2:
                logger.info(
                    "insufficient_price_data_for_correlation",
                    total_markets=len(market_ids),
                    markets_with_data=len(market_ids_with_data),
                )
                return

            # Compute correlation matrix using preloaded prices
            # This bypasses the DB cache path entirely (avoids ID mismatch)
            correlation_matrix = self.correlation_estimator.estimate_correlation_matrix_from_prices(
                bet_ids=market_ids_with_data,
                prices_by_market=prices_by_market,
                markets=markets_dict,
            )

            # Update cache
            self._correlation_cache = correlation_matrix
            self._last_update = datetime.now(timezone.utc)

            duration = (datetime.now(timezone.utc) - start_time).total_seconds()

            # Calculate statistics
            if correlation_matrix.matrix.size > 0:
                mean_corr = float(correlation_matrix.matrix[
                    ~np.eye(correlation_matrix.matrix.shape[0], dtype=bool)
                ].mean())

                high_corr_pairs = self._count_high_correlation_pairs(
                    correlation_matrix
                )
            else:
                mean_corr = 0.0
                high_corr_pairs = 0

            logger.info(
                "correlations_updated",
                num_markets=len(market_ids_with_data),
                num_markets_total=len(market_ids),
                num_pairs=len(market_ids_with_data) * (len(market_ids_with_data) - 1) // 2,
                mean_correlation=f"{mean_corr:.3f}",
                high_correlation_pairs=high_corr_pairs,
                duration_seconds=f"{duration:.2f}",
            )

        except Exception as e:
            logger.error(
                "correlation_update_error",
                error=str(e),
                error_type=type(e).__name__,
            )
            raise

    async def _get_active_markets(self) -> list[Market]:
        """Fetch all active (open) markets from database.
        
        Returns:
            List of active markets with sufficient liquidity.
        """
        with self.database.session() as session:
            repo = MarketRepository(session)
            
            # Get all open markets
            markets_models = repo.list_open(limit=1000)
            
            # Convert to Market objects (skip rows where id is condition_id — DB may not yet be canonicalized)
            markets = []
            skipped_condition_id = 0
            for m in markets_models:
                if m.id and str(m.id).strip().lower().startswith("0x"):
                    skipped_condition_id += 1
                    continue
                try:
                    from polytrader.core.models_polymarket import MarketStatus, MarketType
                    
                    market = Market(
                        id=m.id,
                        slug=m.slug,
                        question=m.question,
                        description=m.description,
                        category=m.category,
                        status=MarketStatus(m.status) if m.status else MarketStatus.OPEN,
                        market_type=MarketType(m.market_type) if m.market_type else MarketType.BINARY,
                        start_date=m.start_date,
                        end_date=m.end_date,
                        resolution_date=m.resolution_date,
                        resolved_outcome_id=m.resolved_outcome_id,
                        volume_total=m.volume_total,
                        volume_24h=m.volume_24h,
                        liquidity=m.liquidity,
                        created_at=m.created_at,
                        updated_at=m.updated_at,
                    )
                    
                    # Filter out very low liquidity markets
                    if market.liquidity and float(market.liquidity) > 100:
                        markets.append(market)
                    elif market.volume_24h and float(market.volume_24h) > 100:
                        markets.append(market)
                        
                except Exception as e:
                    logger.warning(
                        "market_conversion_failed",
                        market_id=m.id,
                        error=str(e),
                    )
                    continue
            
            if skipped_condition_id:
                logger.debug(
                    "correlation_skipped_condition_id_markets",
                    skipped=skipped_condition_id,
                    note="Use numeric Polymarket id; run canonicalization to fix DB.",
                )
                record_correlation_monitor_skip("condition_id_markets", count=skipped_condition_id)
            return markets

    def _count_high_correlation_pairs(
        self, correlation_matrix: CorrelationMatrix
    ) -> int:
        """Count pairs with high correlation.
        
        Args:
            correlation_matrix: Correlation matrix.
        
        Returns:
            Number of pairs above high correlation threshold.
        """
        import numpy as np
        
        threshold = self.config.high_correlation_threshold
        matrix = correlation_matrix.matrix
        
        if matrix.size == 0:
            return 0
        
        # Count upper triangle only (avoid double counting)
        high_corr = 0
        n = matrix.shape[0]
        for i in range(n):
            for j in range(i + 1, n):
                if abs(matrix[i, j]) >= threshold:
                    high_corr += 1
        
        return high_corr

    def get_cached_correlations(self) -> Optional[CorrelationMatrix]:
        """Get latest correlation matrix from cache.
        
        Returns:
            Correlation matrix or None if not yet computed.
        """
        return self._correlation_cache

    def get_last_update_time(self) -> Optional[datetime]:
        """Get timestamp of last correlation update.
        
        Returns:
            Last update time or None if never updated.
        """
        return self._last_update

    def is_cache_stale(self, max_age_seconds: Optional[int] = None) -> bool:
        """Check if correlation cache is stale.
        
        Args:
            max_age_seconds: Maximum age in seconds (uses config if None).
        
        Returns:
            True if cache is stale or never updated.
        """
        if self._last_update is None:
            return True
        
        if max_age_seconds is None:
            max_age_seconds = self.config.correlation_cache_ttl_seconds * 2
        
        age = (datetime.now(timezone.utc) - self._last_update).total_seconds()
        return age > max_age_seconds

    async def force_refresh(self) -> None:
        """Force immediate correlation refresh.
        
        Useful for testing or when fresh correlations are needed immediately.
        """
        logger.info("correlation_refresh_forced")
        await self._update_correlations()


# Import numpy here to avoid circular imports
import numpy as np
