"""
Factor Calculation Service - Tiered Scheduled Factor Calculations

This service runs factor calculations on a tiered schedule:
- Tier 1: Top 100 markets by volume → Every 15 minutes  
- Tier 2: All active markets → Every hour
- Tier 3: Category aggregates → Every hour (top of hour)

Architecture: Independent microservice that can scale separately from trading loop.
"""

from __future__ import annotations

import asyncio
from datetime import datetime
from typing import List, Optional

from apscheduler.schedulers.asyncio import AsyncIOScheduler
from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import joinedload

from polytrader.analytics.factors.factor_calculator import FactorCalculator, MarketFactors
from polytrader.analytics.fresh_wallet_signal_converter import FreshWalletSignalConverter
from polytrader.core.logging import get_logger
from polytrader.data.storage import Database, get_database
from polytrader.data.storage.models import MarketModel

logger = get_logger(__name__)


class FactorCalculationService:
    """
    Tiered factor calculation service with independent scheduling.
    
    This service calculates market factors on different schedules based on market value,
    ensuring high-value markets stay current while managing compute resources efficiently.
    """
    
    def __init__(
        self,
        database: Optional[Database] = None,
        tier1_interval_minutes: int = 15,
        tier2_interval_minutes: int = 60,
        aggregate_interval_minutes: int = 60,
        tier1_market_count: int = 100,
    ):
        """Initialize factor calculation service.
        
        Args:
            database: Database instance (uses global if None)
            tier1_interval_minutes: Interval for top markets (default: 15 min)
            tier2_interval_minutes: Interval for all markets (default: 60 min)
            aggregate_interval_minutes: Interval for category aggregates (default: 60 min)
            tier1_market_count: Number of markets in tier 1 (default: 100)
        """
        self.database = database or get_database()
        self.scheduler = AsyncIOScheduler()
        self.tier1_interval = tier1_interval_minutes
        self.tier2_interval = tier2_interval_minutes
        self.aggregate_interval = aggregate_interval_minutes
        self.tier1_count = tier1_market_count
        self.is_running = False
        
        logger.info(
            "factor_calculation_service_initialized",
            tier1_interval=tier1_interval_minutes,
            tier2_interval=tier2_interval_minutes,
            tier1_count=tier1_market_count
        )
    
    async def start(self):
        """Start the factor calculation service with scheduled jobs."""
        if self.is_running:
            logger.warning("factor_calculation_service_already_running")
            return
        
        # Tier 1: Top markets (high-frequency)
        self.scheduler.add_job(
            self._calculate_tier1_markets,
            'interval',
            minutes=self.tier1_interval,
            id='factor_calc_tier1',
            replace_existing=True,
            next_run_time=datetime.now()  # Run immediately on start
        )
        
        # Tier 2: All markets (moderate frequency)
        self.scheduler.add_job(
            self._calculate_all_markets,
            'interval',
            minutes=self.tier2_interval,
            id='factor_calc_tier2',
            replace_existing=True
        )
        
        # Tier 3: Category aggregates (hourly)
        self.scheduler.add_job(
            self._aggregate_category_factors,
            'cron',
            minute=0,  # Top of every hour
            id='factor_aggregate',
            replace_existing=True
        )

        # Fresh wallet signal conversion (every 30 seconds)
        # Converts fresh_wallet_alerts to insider_trading_signals
        self.scheduler.add_job(
            self._convert_fresh_wallet_alerts,
            'interval',
            seconds=30,
            id='fresh_wallet_conversion',
            replace_existing=True
        )

        self.scheduler.start()
        self.is_running = True

        logger.info(
            "factor_calculation_service_started",
            jobs_scheduled=len(self.scheduler.get_jobs())
        )
    
    async def stop(self):
        """Stop the factor calculation service."""
        if not self.is_running:
            return
        
        self.scheduler.shutdown(wait=True)
        self.is_running = False
        logger.info("factor_calculation_service_stopped")
    
    async def _get_top_markets(
        self,
        session: AsyncSession,
        limit: int = 100
    ) -> List[tuple[MarketModel, str]]:
        """Get top N markets by 24h volume with their primary outcome.
        
        Returns:
            List of (market, outcome_id) tuples
        """
        query = (
            select(MarketModel)
            .where(MarketModel.status == 'open')
            .order_by(MarketModel.volume_24h.desc())
            .limit(limit)
            .options(joinedload(MarketModel.outcomes))
        )
        
        result = await session.execute(query)
        markets = result.unique().scalars().all()
        
        market_outcome_pairs = []
        for market in markets:
            if market.outcomes and len(market.outcomes) > 0:
                outcome_id = market.outcomes[0].id
                market_outcome_pairs.append((market, outcome_id))
        
        return market_outcome_pairs
    
    async def _get_all_active_markets(
        self,
        session: AsyncSession,
        min_liquidity: float = 100.0
    ) -> List[tuple[MarketModel, str]]:
        """Get all active markets above minimum liquidity.
        
        Returns:
            List of (market, outcome_id) tuples
        """
        query = (
            select(MarketModel)
            .where(
                MarketModel.status == 'open',
                MarketModel.liquidity >= min_liquidity
            )
            .options(joinedload(MarketModel.outcomes))
        )
        
        result = await session.execute(query)
        markets = result.unique().scalars().all()
        
        market_outcome_pairs = []
        for market in markets:
            if market.outcomes and len(market.outcomes) > 0:
                outcome_id = market.outcomes[0].id
                market_outcome_pairs.append((market, outcome_id))
        
        return market_outcome_pairs
    
    async def _calculate_tier1_markets(self):
        """Calculate factors for top 100 markets (Tier 1)."""
        start_time = datetime.utcnow()

        try:
            # First, get the list of markets using one session
            async with self.database.async_session() as session:
                market_pairs = await self._get_top_markets(session, self.tier1_count)

            logger.info(
                "tier1_calculation_started",
                market_count=len(market_pairs)
            )

            # Calculate factors for each market using SEPARATE sessions
            # This isolates errors - a failure in one market won't poison the session
            factors_dict = {}
            failed_count = 0
            for market, outcome_id in market_pairs:
                try:
                    # Use a fresh session for each market to isolate transaction errors
                    async with self.database.async_session() as market_session:
                        calc = FactorCalculator(market_session)
                        factors = await calc.calculate_factors(
                            market=market,
                            outcome_id=outcome_id,
                            include_phase2_factors=True
                        )
                        factors_dict[market.id] = factors
                except Exception as e:
                    failed_count += 1
                    logger.warning(
                        "tier1_factor_calculation_failed",
                        market_id=market.id,
                        error=str(e),
                        error_type=type(e).__name__
                    )
                    # If too many failures, abort early
                    if failed_count > len(market_pairs) * 0.5:
                        logger.error(
                            "tier1_calculation_aborted_too_many_failures",
                            failed=failed_count,
                            total=len(market_pairs)
                        )
                        break

            # Calculate percentile rankings (in memory, no DB needed)
            calc_for_ranking = FactorCalculator(None)  # No session needed for ranking
            factors_dict = calc_for_ranking._calculate_percentile_rankings(factors_dict)

            # Store results using a fresh session
            if factors_dict:
                async with self.database.async_session() as store_session:
                    store_calc = FactorCalculator(store_session)
                    await store_calc.store_factors(factors_dict, start_time)

            duration = (datetime.utcnow() - start_time).total_seconds()

            logger.info(
                "tier1_calculation_completed",
                market_count=len(market_pairs),
                factors_calculated=len(factors_dict),
                failed_count=failed_count,
                duration_seconds=duration
            )

        except Exception as e:
            logger.error(
                "tier1_calculation_error",
                error=str(e),
                exc_info=True
            )
    
    async def _calculate_all_markets(self):
        """Calculate factors for all active markets (Tier 2)."""
        start_time = datetime.utcnow()

        try:
            # First, get the list of markets using one session
            async with self.database.async_session() as session:
                market_pairs = await self._get_all_active_markets(session, min_liquidity=100.0)

            logger.info(
                "tier2_calculation_started",
                market_count=len(market_pairs)
            )

            # Calculate factors for each market using SEPARATE sessions
            # This isolates errors - a failure in one market won't poison the session
            factors_dict = {}
            failed_count = 0
            for market, outcome_id in market_pairs:
                try:
                    # Use a fresh session for each market to isolate transaction errors
                    async with self.database.async_session() as market_session:
                        calc = FactorCalculator(market_session)
                        factors = await calc.calculate_factors(
                            market=market,
                            outcome_id=outcome_id,
                            include_phase2_factors=True
                        )
                        factors_dict[market.id] = factors
                except Exception as e:
                    failed_count += 1
                    logger.warning(
                        "tier2_factor_calculation_failed",
                        market_id=market.id,
                        error=str(e),
                        error_type=type(e).__name__
                    )
                    # If too many failures, abort early
                    if failed_count > len(market_pairs) * 0.5:
                        logger.error(
                            "tier2_calculation_aborted_too_many_failures",
                            failed=failed_count,
                            total=len(market_pairs)
                        )
                        break

            # Calculate percentile rankings (in memory, no DB needed)
            calc_for_ranking = FactorCalculator(None)  # No session needed for ranking
            factors_dict = calc_for_ranking._calculate_percentile_rankings(factors_dict)

            # Store results using a fresh session
            if factors_dict:
                async with self.database.async_session() as store_session:
                    store_calc = FactorCalculator(store_session)
                    await store_calc.store_factors(factors_dict, start_time)
                
                duration = (datetime.utcnow() - start_time).total_seconds()
                
                logger.info(
                    "tier2_calculation_completed",
                    market_count=len(market_pairs),
                    factors_calculated=len(factors_dict),
                    duration_seconds=duration
                )
                
        except Exception as e:
            logger.error(
                "tier2_calculation_error",
                error=str(e),
                exc_info=True
            )
    
    async def _aggregate_category_factors(self):
        """Aggregate factors at category level (Tier 3)."""
        start_time = datetime.utcnow()
        
        try:
            async with self.database.async_session() as session:
                # Calculate category aggregates from recent factor scores
                query = text("""
                    WITH recent_factors AS (
                        SELECT 
                            m.category,
                            mfs.liquidity_factor,
                            mfs.momentum_factor,
                            mfs.volatility_factor,
                            mfs.smart_money_factor,
                            mfs.whale_activity_factor,
                            mfs.quality_factor,
                            mfs.composite_score
                        FROM market_factor_scores mfs
                        JOIN markets m ON mfs.market_id = m.id
                        WHERE mfs.created_at > NOW() - INTERVAL '2 hours'
                          AND m.category IS NOT NULL
                    )
                    SELECT 
                        category,
                        COUNT(*) as market_count,
                        AVG(liquidity_factor) as avg_liquidity,
                        AVG(momentum_factor) as avg_momentum,
                        AVG(volatility_factor) as avg_volatility,
                        AVG(smart_money_factor) as avg_smart_money,
                        AVG(whale_activity_factor) as avg_whale_activity,
                        AVG(quality_factor) as avg_quality,
                        AVG(composite_score) as avg_composite
                    FROM recent_factors
                    GROUP BY category
                    HAVING COUNT(*) >= 5  -- At least 5 markets per category
                """)
                
                result = await session.execute(query)
                categories = result.fetchall()
                
                logger.info(
                    "category_aggregation_completed",
                    category_count=len(categories),
                    categories=[c.category for c in categories]
                )
                
                # Store category aggregates (optional table: category_factor_aggregates)
                # For now, just log the results
                for cat in categories:
                    logger.debug(
                        "category_factors",
                        category=cat.category,
                        market_count=cat.market_count,
                        avg_composite=float(cat.avg_composite) if cat.avg_composite else None,
                        avg_smart_money=float(cat.avg_smart_money) if cat.avg_smart_money else None
                    )
                
        except Exception as e:
            logger.error(
                "category_aggregation_error",
                error=str(e),
                exc_info=True
            )

    async def _convert_fresh_wallet_alerts(self):
        """Convert pending fresh wallet alerts to trading signals.

        This bridges the gap between the real-time fresh wallet detection
        and the trading strategy layer. Runs every 30 seconds.
        """
        try:
            async with self.database.async_session() as session:
                converter = FreshWalletSignalConverter(session)
                signals_created = await converter.convert_pending_alerts()

                if signals_created > 0:
                    logger.info(
                        "fresh_wallet_alerts_converted",
                        signals_created=signals_created
                    )

        except Exception as e:
            logger.error(
                "fresh_wallet_conversion_error",
                error=str(e),
                exc_info=True
            )

    async def calculate_now(self, tier: str = "tier1"):
        """Manually trigger factor calculation.
        
        Args:
            tier: Which tier to calculate ("tier1", "tier2", or "aggregate")
        """
        if tier == "tier1":
            await self._calculate_tier1_markets()
        elif tier == "tier2":
            await self._calculate_all_markets()
        elif tier == "aggregate":
            await self._aggregate_category_factors()
        else:
            raise ValueError(f"Invalid tier: {tier}")
    
    def get_status(self) -> dict:
        """Get service status and statistics.
        
        Returns:
            Dictionary with service status
        """
        jobs = self.scheduler.get_jobs() if self.is_running else []
        
        return {
            "running": self.is_running,
            "jobs_scheduled": len(jobs),
            "tier1_interval_minutes": self.tier1_interval,
            "tier2_interval_minutes": self.tier2_interval,
            "tier1_market_count": self.tier1_count,
            "next_runs": {
                job.id: job.next_run_time.isoformat() if job.next_run_time else None
                for job in jobs
            }
        }


# Standalone entry point for running as separate service
async def main():
    """Run factor calculation service as standalone process."""
    service = FactorCalculationService()
    
    logger.info("starting_factor_calculation_service")
    
    try:
        await service.start()
        
        # Keep running until interrupted
        while True:
            await asyncio.sleep(60)
            status = service.get_status()
            logger.debug("service_status", **status)
            
    except KeyboardInterrupt:
        logger.info("shutdown_requested")
    finally:
        await service.stop()
        logger.info("service_shutdown_complete")


if __name__ == "__main__":
    asyncio.run(main())
