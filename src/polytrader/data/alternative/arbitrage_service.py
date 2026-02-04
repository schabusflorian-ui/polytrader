"""
Cross-Platform Arbitrage Service.

Orchestrates the entire arbitrage detection pipeline from market matching
to signal generation.
"""

from __future__ import annotations

import asyncio
from datetime import datetime
from typing import Optional

from polytrader.core.logging import get_logger
from polytrader.data.alternative.arbitrage_detector import ArbitrageDetector, ArbitrageOpportunity
from polytrader.data.alternative.cross_platform_matcher import EnhancedCrossPlatformMatcher, PlatformMatchCandidate
from polytrader.data.alternative.kalshi_client import KalshiClient
from polytrader.data.alternative.price_aggregator import CrossPlatformPrice, PriceAggregator
from polytrader.data.polymarket.clob_client import CLOBClient
from polytrader.data.storage import get_database
from polytrader.signals.polymarket.arbitrage_signal import ArbitrageSignalGenerator
from sqlalchemy import text

logger = get_logger(__name__)


class CrossPlatformArbitrageService:
    """
    Orchestrates cross-platform arbitrage detection and signal generation.
    
    Integrates:
    - Market matching (Polymarket <-> Kalshi)
    - Real-time price aggregation
    - Arbitrage detection with cost analysis
    - Signal generation for trading system
    """
    
    def __init__(
        self,
        polymarket_client: Optional[CLOBClient] = None,
        kalshi_client: Optional[KalshiClient] = None,
        min_net_profit: float = 0.03,  # 3% minimum
        update_interval_seconds: int = 60,
    ):
        """
        Initialize arbitrage service.
        
        Args:
            polymarket_client: Polymarket CLOB client
            kalshi_client: Kalshi API client
            min_net_profit: Minimum net profit threshold
            update_interval_seconds: How often to check for opportunities
        """
        # Initialize clients
        self.poly_client = polymarket_client or CLOBClient()
        self.kalshi_client = kalshi_client or KalshiClient()
        
        # Initialize components
        self.matcher = EnhancedCrossPlatformMatcher()
        self.price_aggregator = PriceAggregator(
            self.poly_client,
            self.kalshi_client
        )
        self.arbitrage_detector = ArbitrageDetector(
            min_net_profit_pct=min_net_profit
        )
        self.signal_generator = ArbitrageSignalGenerator(
            min_net_profit=min_net_profit
        )
        
        # State
        self.database = get_database()
        self.update_interval = update_interval_seconds
        self._running = False
        self._detection_task = None
        
        logger.info("arbitrage_service_initialized",
                   min_profit=min_net_profit,
                   update_interval=update_interval_seconds)
    
    async def start(self):
        """Start the arbitrage detection service."""
        if self._running:
            logger.warning("arbitrage_service_already_running")
            return
        
        self._running = True
        self._detection_task = asyncio.create_task(self._detection_loop())
        
        logger.info("arbitrage_service_started")
    
    async def stop(self):
        """Stop the arbitrage detection service."""
        if not self._running:
            return
        
        self._running = False
        
        if self._detection_task:
            self._detection_task.cancel()
            try:
                await self._detection_task
            except asyncio.CancelledError:
                pass
        
        # Stop price streaming
        await self.price_aggregator.stop_all_streams()
        
        # Close clients
        await self.kalshi_client.close()
        
        logger.info("arbitrage_service_stopped")
    
    async def _detection_loop(self):
        """Main detection loop."""
        logger.info("arbitrage_detection_loop_started")
        
        try:
            while self._running:
                try:
                    # Run detection cycle
                    await self._detection_cycle()
                    
                    # Wait before next cycle
                    await asyncio.sleep(self.update_interval)
                    
                except asyncio.CancelledError:
                    break
                except Exception as e:
                    logger.error("detection_cycle_error",
                               error=str(e),
                               exc_info=True)
                    # Continue after error
                    await asyncio.sleep(self.update_interval)
        
        finally:
            logger.info("arbitrage_detection_loop_stopped")
    
    async def _detection_cycle(self):
        """Single detection cycle."""
        logger.debug("starting_detection_cycle")
        
        # 1. Get verified market matches
        matches = await self._get_verified_matches()
        logger.debug("verified_matches_loaded", count=len(matches))
        
        if not matches:
            logger.debug("no_verified_matches")
            return
        
        # 2. Get current prices for all matches
        prices = []
        for match in matches:
            try:
                price = await self.price_aggregator.get_prices(match)
                if price:
                    prices.append(price)
                    # Store price in database
                    await self._store_price(price)
            except Exception as e:
                logger.warning("price_fetch_failed",
                             market_id=match.polymarket_market_id,
                             error=str(e))
                continue
        
        logger.debug("prices_fetched", count=len(prices))
        
        if not prices:
            logger.debug("no_prices_available")
            return
        
        # 3. Detect arbitrage opportunities
        opportunities = await self.arbitrage_detector.detect_opportunities(prices)
        logger.info("opportunities_detected",
                   total_prices=len(prices),
                   opportunities=len(opportunities))
        
        if not opportunities:
            return
        
        # 4. Store opportunities in database
        for opp in opportunities:
            try:
                await self._store_opportunity(opp)
            except Exception as e:
                logger.error("opportunity_storage_failed",
                           opportunity_id=opp.opportunity_id,
                           error=str(e))
        
        # 5. Generate signals from opportunities
        signals = await self.signal_generator.generate_signals(opportunities)
        logger.info("signals_generated", count=len(signals))
        
        # 6. Publish signals to event bus or signal system
        if signals:
            await self._publish_signals(signals)
        
        # 7. Log summary
        summary = self.signal_generator.get_signal_summary(signals)
        logger.info("detection_cycle_complete",
                   matches=len(matches),
                   prices=len(prices),
                   opportunities=len(opportunities),
                   signals=len(signals),
                   summary=summary)
    
    async def _get_verified_matches(self) -> list:
        """Get verified active market matches from database."""
        async with self.database.async_session() as session:
            query = text("""
                SELECT 
                    id,
                    polymarket_market_id,
                    platform,
                    platform_market_id,
                    platform_ticker,
                    ensemble_score
                FROM cross_platform_markets
                WHERE verification_status = 'verified'
                  AND is_active = true
                  AND platform = 'kalshi'  -- Currently only support Kalshi
                ORDER BY ensemble_score DESC
                LIMIT 100
            """)
            
            result = await session.execute(query)
            rows = result.fetchall()
            
            # Convert to PlatformMatch-like objects
            # Note: Using a simple class would be cleaner, but we'll use dicts for now
            from polytrader.data.alternative.cross_platform_matcher import PlatformMatch
            
            matches = [
                PlatformMatch(
                    polymarket_market_id=row.polymarket_market_id,
                    platform=row.platform,
                    platform_market_id=row.platform_market_id,
                    platform_ticker=row.platform_ticker,
                    similarity_score=float(row.ensemble_score) if row.ensemble_score else 0.0,
                    match_method="verified",
                )
                for row in rows
            ]
            
            return matches
    
    async def _store_price(self, price: CrossPlatformPrice):
        """Store price snapshot in database."""
        async with self.database.async_session() as session:
            # Find cross_platform_market_id
            query = text("""
                SELECT id FROM cross_platform_markets
                WHERE polymarket_market_id = :poly_id
                  AND platform_market_id = :platform_id
                  AND is_active = true
                LIMIT 1
            """)
            
            result = await session.execute(query, {
                "poly_id": price.polymarket_market_id,
                "platform_id": price.platform_market_id,
            })
            row = result.fetchone()
            
            if not row:
                logger.warning("no_match_found_for_price",
                             poly_id=price.polymarket_market_id,
                             platform_id=price.platform_market_id)
                return
            
            match_id = row.id
            
            # Insert price
            insert = text("""
                INSERT INTO cross_platform_prices (
                    cross_platform_market_id,
                    timestamp,
                    poly_bid, poly_ask, poly_mid, poly_spread, poly_volume_24h,
                    platform_bid, platform_ask, platform_mid, platform_spread, platform_volume_24h,
                    price_differential,
                    spread_differential
                ) VALUES (
                    :match_id,
                    :timestamp,
                    :poly_bid, :poly_ask, :poly_mid, :poly_spread, :poly_volume,
                    :plat_bid, :plat_ask, :plat_mid, :plat_spread, :plat_volume,
                    :price_diff,
                    :spread_diff
                )
            """)
            
            await session.execute(insert, {
                "match_id": match_id,
                "timestamp": price.timestamp,
                "poly_bid": float(price.polymarket_bid),
                "poly_ask": float(price.polymarket_ask),
                "poly_mid": float(price.polymarket_mid),
                "poly_spread": float(price.polymarket_spread),
                "poly_volume": float(price.polymarket_volume_24h),
                "plat_bid": float(price.platform_bid),
                "plat_ask": float(price.platform_ask),
                "plat_mid": float(price.platform_mid),
                "plat_spread": float(price.platform_spread),
                "plat_volume": float(price.platform_volume_24h),
                "price_diff": float(price.price_differential),
                "spread_diff": float(price.spread_difference),
            })
            
            await session.commit()
    
    async def _store_opportunity(self, opp: ArbitrageOpportunity):
        """Store arbitrage opportunity in database."""
        async with self.database.async_session() as session:
            insert = text("""
                INSERT INTO arbitrage_opportunities (
                    opportunity_id, market_match_id, detected_at, expires_at,
                    polymarket_market_id, platform, platform_market_id, platform_ticker,
                    polymarket_price, platform_price, price_differential, arbitrage_direction,
                    gross_profit_pct, net_profit_pct, roi_annualized,
                    min_profitable_size, max_recommended_size, optimal_size,
                    cost_breakdown,
                    polymarket_fee, platform_fee, estimated_slippage_poly, estimated_slippage_platform,
                    gas_cost_estimate, total_costs,
                    execution_risk, resolution_risk, capital_lock_days, liquidity_score,
                    status, confidence
                ) VALUES (
                    :opp_id, :match_id, :detected_at, :expires_at,
                    :poly_id, :platform, :plat_id, :ticker,
                    :poly_price, :plat_price, :price_diff, :direction,
                    :gross_profit, :net_profit, :roi,
                    :min_size, :max_size, :optimal_size,
                    :costs,
                    :poly_fee, :plat_fee, :slip_poly, :slip_plat,
                    :gas, :total_costs,
                    :exec_risk, :res_risk, :lock_days, :liquidity,
                    :status, :confidence
                )
                ON CONFLICT (opportunity_id) DO UPDATE SET
                    updated_at = NOW()
            """)
            
            await session.execute(insert, {
                "opp_id": opp.opportunity_id,
                "match_id": opp.market_match_id,
                "detected_at": opp.detected_at,
                "expires_at": opp.expires_at,
                "poly_id": opp.polymarket_market_id,
                "platform": opp.platform,
                "plat_id": opp.platform_market_id,
                "ticker": opp.platform_ticker,
                "poly_price": float(opp.polymarket_price),
                "plat_price": float(opp.platform_price),
                "price_diff": float(opp.price_differential),
                "direction": opp.arbitrage_direction,
                "gross_profit": opp.gross_profit_pct,
                "net_profit": opp.net_profit_pct,
                "roi": opp.roi_annualized,
                "min_size": float(opp.min_profitable_size_usd),
                "max_size": float(opp.max_recommended_size_usd),
                "optimal_size": float(opp.optimal_size_usd),
                "costs": {
                    "polymarket_fee": float(opp.polymarket_fee),
                    "platform_fee": float(opp.platform_fee),
                    "slippage_poly": float(opp.estimated_slippage_poly),
                    "slippage_platform": float(opp.estimated_slippage_platform),
                    "gas": float(opp.gas_cost_estimate),
                    "total": float(opp.total_costs),
                },
                "poly_fee": float(opp.polymarket_fee),
                "plat_fee": float(opp.platform_fee),
                "slip_poly": float(opp.estimated_slippage_poly),
                "slip_plat": float(opp.estimated_slippage_platform),
                "gas": float(opp.gas_cost_estimate),
                "total_costs": float(opp.total_costs),
                "exec_risk": opp.execution_risk,
                "res_risk": opp.resolution_risk,
                "lock_days": opp.capital_lock_days,
                "liquidity": opp.liquidity_score,
                "status": opp.status,
                "confidence": opp.confidence,
            })
            
            await session.commit()
    
    async def _publish_signals(self, signals: list[dict]):
        """Publish signals to event bus or signal system."""
        # This would integrate with the existing event bus or signal registry
        # For now, just log
        for signal in signals:
            logger.info("arbitrage_signal_published",
                       signal_id=signal["signal_id"],
                       market_id=signal["market_id"],
                       direction=signal["direction"],
                       expected_edge=signal["expected_edge"],
                       confidence=signal["confidence"])
        
        # TODO: Integrate with EventBus
        # from polytrader.orchestration.events import EventType
        # await self.event_bus.publish(
        #     EventType.OPPORTUNITY_DETECTED,
        #     data=signal,
        #     source="arbitrage_service"
        # )
    
    async def detect_opportunities_now(self) -> list[ArbitrageOpportunity]:
        """
        Run immediate detection cycle and return opportunities.
        
        Returns:
            List of detected opportunities
        """
        # Get matches
        matches = await self._get_verified_matches()
        
        if not matches:
            return []
        
        # Get prices
        prices = []
        for match in matches:
            price = await self.price_aggregator.get_prices(match)
            if price:
                prices.append(price)
        
        # Detect opportunities
        opportunities = await self.arbitrage_detector.detect_opportunities(prices)
        
        return opportunities
