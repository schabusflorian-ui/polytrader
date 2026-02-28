"""
Cross-Platform Data Collector

Continuously collects price differentials and market data for:
1. Historical analysis
2. ML model training
3. Convergence probability estimation
4. Strategy optimization
"""

from __future__ import annotations

import asyncio
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from typing import Dict, List, Optional
import json

from sqlalchemy import text

from polytrader.core.logging import get_logger, setup_logging
from polytrader.data.storage import get_database
from polytrader.data.alternative.kalshi_client import KalshiClient
from polytrader.data.alternative.price_aggregator import PriceAggregator

# CRITICAL: Initialize logging when run as __main__
# This enables Railway log filtering (drops INFO/DEBUG to prevent rate limiting)
# Safe to call multiple times; structlog just reconfigures
setup_logging()

logger = get_logger(__name__)


class CrossPlatformDataCollector:
    """
    Collects and stores cross-platform price data for analysis.
    
    Runs continuously to build historical dataset for:
    - Price differential patterns
    - Convergence behavior
    - Optimal strategy selection
    - ML model training
    """
    
    def __init__(
        self,
        collection_interval: int = 60,  # seconds
        min_markets: int = 10,
        store_all_data: bool = True,
    ):
        self.collection_interval = collection_interval
        self.min_markets = min_markets
        self.store_all_data = store_all_data
        
        self.kalshi_client = KalshiClient()
        # Initialize price aggregator with clients
        # Note: PriceAggregator expects specific clients - check implementation
        from polytrader.data.polymarket.clob_client import CLOBClient
        polymarket_client = CLOBClient()
        self.price_aggregator = PriceAggregator(polymarket_client=polymarket_client, kalshi_client=self.kalshi_client)
        self.db = get_database()
        
        self.running = False
        self.collections_count = 0
        self.opportunities_detected = 0
        
        logger.info(
            "cross_platform_data_collector_initialized",
            interval=collection_interval,
            min_markets=min_markets,
        )
    
    async def start(self):
        """Start continuous data collection."""
        self.running = True
        logger.info("data_collection_started")
        
        try:
            while self.running:
                await self._collect_cycle()
                await asyncio.sleep(self.collection_interval)
        except Exception as e:
            logger.error("data_collection_error", error=str(e), exc_info=True)
            raise
        finally:
            logger.info(
                "data_collection_stopped",
                total_collections=self.collections_count,
                opportunities_detected=self.opportunities_detected,
            )
    
    async def stop(self):
        """Stop data collection."""
        self.running = False
        logger.info("data_collection_stop_requested")
    
    async def _collect_cycle(self):
        """Run one collection cycle."""
        cycle_start = datetime.now(timezone.utc)
        
        try:
            # Get verified matches to monitor
            matches = await self._get_verified_matches()
            
            if len(matches) < self.min_markets:
                logger.warning(
                    "insufficient_verified_matches",
                    count=len(matches),
                    minimum=self.min_markets,
                )
                return
            
            # Collect prices for all matches
            collected = 0
            opportunities = 0
            errors = 0
            
            for match in matches:
                try:
                    # Get first outcome for this market (for binary markets)
                    outcome_id = await self._get_first_outcome_id(match['polymarket_market_id'])
                    
                    # Fetch prices
                    price_data = await self.price_aggregator.get_prices(match, outcome_id)
                    
                    # Skip if prices unavailable
                    if price_data is None:
                        logger.debug("prices_unavailable", 
                                   market=match.get('id'),
                                   reason="orderbook_or_platform_prices_unavailable")
                        continue
                    
                    # Store price data
                    await self._store_price_data(price_data)
                    collected += 1
                    
                    # Check for opportunity
                    if abs(float(price_data.price_differential)) >= 0.12:
                        await self._log_opportunity(price_data, match)
                        opportunities += 1
                    
                except Exception as e:
                    logger.error(
                        "price_collection_error",
                        market=match.get('id'),
                        error=str(e),
                    )
                    errors += 1
            
            # Update counters
            self.collections_count += 1
            self.opportunities_detected += opportunities
            
            # Log cycle summary
            cycle_duration = (datetime.now(timezone.utc) - cycle_start).total_seconds()
            
            logger.info(
                "collection_cycle_complete",
                cycle=self.collections_count,
                markets_checked=len(matches),
                prices_collected=collected,
                opportunities=opportunities,
                errors=errors,
                duration_seconds=cycle_duration,
            )
            
        except Exception as e:
            logger.error("collection_cycle_error", error=str(e), exc_info=True)
    
    async def _get_verified_matches(self) -> List[Dict]:
        """Get list of verified market matches to monitor."""
        async with self.db.async_session() as session:
            result = await session.execute(text("""
                SELECT 
                    id,
                    polymarket_market_id,
                    platform,
                    platform_market_id,
                    platform_ticker,
                    ensemble_score,
                    verification_status
                FROM cross_platform_markets
                WHERE verification_status = 'verified'
                    AND is_active = true
                ORDER BY ensemble_score DESC
            """))
            
            matches = []
            for row in result:
                matches.append({
                    'id': row[0],
                    'polymarket_market_id': row[1],
                    'platform': row[2],
                    'platform_market_id': row[3],
                    'platform_ticker': row[4],
                    'ensemble_score': row[5],
                    'verification_status': row[6],
                })
            
            return matches
    
    async def _get_first_outcome_id(self, market_id: str) -> Optional[str]:
        """Get the first outcome ID for a Polymarket market."""
        async with self.db.async_session() as session:
            result = await session.execute(text("""
                SELECT clob_token_id
                FROM outcomes
                WHERE market_id = :market_id
                ORDER BY id
                LIMIT 1
            """), {'market_id': market_id})
            
            row = result.first()
            return row[0] if row else None
    
    async def _store_price_data(self, price_data):
        """Store price data in database."""
        async with self.db.async_session() as session:
            await session.execute(text("""
                INSERT INTO cross_platform_prices (
                    cross_platform_market_id,
                    timestamp,
                    poly_bid,
                    poly_ask,
                    poly_mid,
                    poly_spread,
                    poly_volume_24h,
                    platform_bid,
                    platform_ask,
                    platform_mid,
                    platform_spread,
                    platform_volume_24h,
                    price_differential,
                    spread_differential
                ) VALUES (
                    :market_id, :timestamp, :poly_bid, :poly_ask, :poly_mid, :poly_spread, :poly_vol,
                    :plat_bid, :plat_ask, :plat_mid, :plat_spread, :plat_vol, :diff, :spread_diff
                )
            """), {
                'market_id': price_data.market_match_id,
                'timestamp': price_data.timestamp,
                'poly_bid': price_data.polymarket_bid,
                'poly_ask': price_data.polymarket_ask,
                'poly_mid': price_data.polymarket_mid,
                'poly_spread': price_data.polymarket_spread,
                'poly_vol': price_data.polymarket_volume_24h,
                'plat_bid': price_data.platform_bid,
                'plat_ask': price_data.platform_ask,
                'plat_mid': price_data.platform_mid,
                'plat_spread': price_data.platform_spread,
                'plat_vol': price_data.platform_volume_24h,
                'diff': price_data.price_differential,
                'spread_diff': price_data.spread_difference,
            })
            
            await session.commit()
    
    async def _log_opportunity(self, price_data, match):
        """Log detected opportunity for analysis."""
        differential = float(price_data.price_differential)
        
        # Determine strategy
        if abs(differential) >= 0.25:
            strategy = "signal_only"
        elif abs(differential) >= 0.15:
            strategy = "hybrid"
        elif abs(differential) >= 0.12:
            strategy = "true_arbitrage"
        else:
            strategy = "skip"
        
        logger.info(
            "opportunity_detected",
            market=match['platform_ticker'],
            polymarket_price=float(price_data.polymarket_mid),
            kalshi_price=float(price_data.platform_mid),
            differential=differential,
            strategy=strategy,
            volume_24h=float(price_data.polymarket_volume_24h),
        )
        
        # Store opportunity snapshot
        if self.store_all_data:
            await self._store_opportunity_snapshot(price_data, match, strategy)
    
    async def _store_opportunity_snapshot(self, price_data, match, strategy):
        """Store opportunity snapshot for later analysis."""
        async with self.db.async_session() as session:
            await session.execute(text("""
                INSERT INTO opportunity_snapshots (
                    market_match_id,
                    timestamp,
                    strategy_type,
                    polymarket_price,
                    kalshi_price,
                    price_differential,
                    poly_volume_24h,
                    kalshi_volume_24h,
                    poly_spread,
                    kalshi_spread,
                    metadata
                ) VALUES (
                    :market_match_id, :timestamp, :strategy, :poly_mid, :platform_mid,
                    :diff, :poly_vol, :platform_vol, :poly_spread, :platform_spread, :metadata
                )
                ON CONFLICT DO NOTHING
            """), {
                'market_match_id': price_data.market_match_id,
                'timestamp': price_data.timestamp,
                'strategy': strategy,
                'poly_mid': price_data.polymarket_mid,
                'platform_mid': price_data.platform_mid,
                'diff': price_data.price_differential,
                'poly_vol': price_data.polymarket_volume_24h,
                'platform_vol': price_data.platform_volume_24h,
                'poly_spread': price_data.polymarket_spread,
                'platform_spread': price_data.platform_spread,
                'metadata': json.dumps({
                    'market_ticker': match['platform_ticker'],
                    'ensemble_score': match['ensemble_score'],
                }),
            })
            
            await session.commit()
    
    async def get_collection_stats(self) -> Dict:
        """Get collection statistics."""
        async with self.db.async_session() as session:
            # Total prices collected
            result = await session.execute(
                text("SELECT COUNT(*) FROM cross_platform_prices")
            )
            total_prices = result.scalar()
            
            # Prices in last 24h
            result = await session.execute(text("""
                SELECT COUNT(*) FROM cross_platform_prices
                WHERE timestamp > NOW() - INTERVAL '24 hours'
            """))
            prices_24h = result.scalar()
            
            # Opportunities detected
            result = await session.execute(text("""
                SELECT COUNT(*) FROM cross_platform_prices
                WHERE ABS(price_differential) >= 0.12
                    AND timestamp > NOW() - INTERVAL '24 hours'
            """))
            opportunities_24h = result.scalar()
            
            # Average differential
            result = await session.execute(text("""
                SELECT AVG(ABS(price_differential)) FROM cross_platform_prices
                WHERE timestamp > NOW() - INTERVAL '24 hours'
            """))
            avg_differential = result.scalar() or 0
            
            # Markets monitored
            result = await session.execute(text("""
                SELECT COUNT(DISTINCT cross_platform_market_id)
                FROM cross_platform_prices
                WHERE timestamp > NOW() - INTERVAL '24 hours'
            """))
            markets_monitored = result.scalar()
            
            return {
                'total_prices_collected': total_prices,
                'prices_last_24h': prices_24h,
                'opportunities_last_24h': opportunities_24h,
                'avg_differential_24h': float(avg_differential),
                'markets_monitored': markets_monitored,
                'collection_cycles': self.collections_count,
                'opportunities_detected': self.opportunities_detected,
                'running': self.running,
            }


class HistoricalDataAnalyzer:
    """Analyze collected historical data."""
    
    def __init__(self):
        self.db = get_database()
    
    async def calculate_convergence_probability(
        self,
        min_differential: float = 0.15,
        lookback_days: int = 30,
    ) -> float:
        """
        Calculate historical convergence probability.
        
        For signal-only trades, determines what % of large differentials
        eventually converged.
        """
        async with self.db.async_session() as session:
            # Find all instances of large differentials
            result = await session.execute(text("""
                WITH large_diffs AS (
                    SELECT 
                        cross_platform_market_id,
                        timestamp,
                        poly_mid,
                        platform_mid,
                        price_differential,
                        LEAD(poly_mid) OVER (
                            PARTITION BY cross_platform_market_id 
                            ORDER BY timestamp
                        ) as next_poly_mid
                    FROM cross_platform_prices
                    WHERE timestamp > NOW() - (:lookback_days || ' days')::INTERVAL
                        AND ABS(price_differential) >= :min_differential
                )
                SELECT 
                    COUNT(*) as total,
                    COUNT(*) FILTER (
                        WHERE ABS(next_poly_mid - platform_mid) < ABS(poly_mid - platform_mid)
                    ) as converged
                FROM large_diffs
                WHERE next_poly_mid IS NOT NULL
            """), {'lookback_days': lookback_days, 'min_differential': min_differential})
            
            row = result.fetchone()
            
            if row and row[0] > 0:
                convergence_prob = row[1] / row[0]
                logger.info(
                    "convergence_probability_calculated",
                    probability=convergence_prob,
                    total_samples=row[0],
                    converged_samples=row[1],
                    lookback_days=lookback_days,
                )
                return convergence_prob
            
            return 0.65  # Default
    
    async def get_opportunity_distribution(
        self,
        lookback_days: int = 7,
    ) -> Dict[str, int]:
        """Get distribution of opportunities by strategy type."""
        async with self.db.async_session() as session:
            result = await session.execute(text("""
                SELECT 
                    CASE 
                        WHEN ABS(price_differential) >= 0.25 THEN 'signal_only'
                        WHEN ABS(price_differential) >= 0.15 THEN 'hybrid'
                        WHEN ABS(price_differential) >= 0.12 THEN 'true_arbitrage'
                        ELSE 'skip'
                    END as strategy_type,
                    COUNT(*) as count
                FROM cross_platform_prices
                WHERE timestamp > NOW() - (:lookback_days || ' days')::INTERVAL
                GROUP BY strategy_type
            """), {'lookback_days': lookback_days})
            
            distribution = {}
            for row in result:
                distribution[row[0]] = row[1]
            
            return distribution
    
    async def get_best_markets(
        self,
        lookback_days: int = 7,
        limit: int = 10,
    ) -> List[Dict]:
        """Identify markets with most frequent opportunities."""
        async with self.db.async_session() as session:
            result = await session.execute(text("""
                SELECT 
                    cpm.platform_ticker,
                    COUNT(*) as opportunity_count,
                    AVG(ABS(cpp.price_differential)) as avg_differential,
                    MAX(ABS(cpp.price_differential)) as max_differential
                FROM cross_platform_prices cpp
                JOIN cross_platform_markets cpm ON cpp.cross_platform_market_id = cpm.id
                WHERE cpp.timestamp > NOW() - (:lookback_days || ' days')::INTERVAL
                    AND ABS(cpp.price_differential) >= 0.12
                GROUP BY cpm.platform_ticker
                ORDER BY opportunity_count DESC
                LIMIT :limit
            """), {'lookback_days': lookback_days, 'limit': limit})
            
            markets = []
            for row in result:
                markets.append({
                    'ticker': row[0],
                    'opportunity_count': row[1],
                    'avg_differential': float(row[2]),
                    'max_differential': float(row[3]),
                })
            
            return markets


# Convenience function to start data collection
async def start_data_collection(interval: int = 60):
    """Start background data collection."""
    collector = CrossPlatformDataCollector(collection_interval=interval)
    await collector.start()


if __name__ == "__main__":
    # Run data collection
    import sys
    
    interval = int(sys.argv[1]) if len(sys.argv) > 1 else 60
    
    print(f"Starting cross-platform data collection (interval: {interval}s)")
    print("Press Ctrl+C to stop")
    
    asyncio.run(start_data_collection(interval))
