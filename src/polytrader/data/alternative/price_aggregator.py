"""
Cross-Platform Price Aggregator.

Aggregates prices from multiple prediction market platforms (Polymarket, Kalshi)
and provides unified price feeds for arbitrage detection.
"""

from __future__ import annotations

import asyncio
from dataclasses import dataclass
from datetime import datetime, timezone
from decimal import Decimal
from typing import Callable, Optional

from polytrader.core.logging import get_logger
from polytrader.data.alternative.cross_platform_matcher import PlatformMatch
from polytrader.data.alternative.kalshi_client import KalshiClient
from polytrader.data.polymarket.clob_client import CLOBClient

logger = get_logger(__name__)


@dataclass
class CrossPlatformPrice:
    """Unified price representation across platforms."""
    
    market_match_id: str
    polymarket_market_id: str
    platform_market_id: str
    platform: str
    timestamp: datetime
    
    # Polymarket prices
    polymarket_bid: Decimal
    polymarket_ask: Decimal
    polymarket_mid: Decimal
    polymarket_spread: Decimal
    polymarket_volume_24h: Decimal
    
    # Platform prices (Kalshi, etc.)
    platform_bid: Decimal
    platform_ask: Decimal
    platform_mid: Decimal
    platform_spread: Decimal
    platform_volume_24h: Decimal
    
    # Differentials
    price_differential: Decimal  # platform_mid - polymarket_mid
    spread_difference: Decimal  # platform_spread - polymarket_spread
    
    def __post_init__(self):
        """Validate price data."""
        if self.polymarket_mid < 0 or self.polymarket_mid > 1:
            logger.warning("invalid_polymarket_price", 
                         market_id=self.polymarket_market_id,
                         price=float(self.polymarket_mid))
        
        if self.platform_mid < 0 or self.platform_mid > 1:
            logger.warning("invalid_platform_price",
                         platform=self.platform,
                         market_id=self.platform_market_id,
                         price=float(self.platform_mid))


class PriceAggregator:
    """
    Aggregate prices from multiple platforms.
    
    Fetches prices from Polymarket and other platforms, calculates
    differentials, and provides streaming updates.
    """
    
    def __init__(
        self,
        polymarket_client: CLOBClient,
        kalshi_client: KalshiClient,
    ):
        """
        Initialize price aggregator.
        
        Args:
            polymarket_client: Polymarket CLOB client
            kalshi_client: Kalshi API client
        """
        self.poly = polymarket_client
        self.kalshi = kalshi_client
        self._price_cache = {}  # market_match_id -> CrossPlatformPrice
        self._streaming_tasks = []  # Active streaming tasks
        
        logger.info("price_aggregator_initialized")
    
    async def get_prices(
        self,
        market_match: PlatformMatch,
        outcome_id: Optional[str] = None,
    ) -> Optional[CrossPlatformPrice]:
        """
        Get current prices for matched markets.
        
        Args:
            market_match: Platform match containing market IDs
            outcome_id: Specific Polymarket outcome ID (if applicable)
        
        Returns:
            CrossPlatformPrice or None if prices unavailable
        """
        try:
            # Handle both dict and object market_match
            if isinstance(market_match, dict):
                pm_market_id = market_match['polymarket_market_id']
                platform = market_match['platform']
                platform_ticker = market_match.get('platform_ticker')
                platform_market_id = market_match['platform_market_id']
                match_id = market_match['id']
            else:
                pm_market_id = market_match.polymarket_market_id
                platform = market_match.platform
                platform_ticker = market_match.platform_ticker
                platform_market_id = market_match.platform_market_id
                match_id = market_match.id
            
            # Fetch Polymarket prices
            poly_orderbook = await self._get_polymarket_orderbook(
                pm_market_id,
                outcome_id
            )
            
            if not poly_orderbook:
                logger.warning("polymarket_orderbook_unavailable",
                             market_id=pm_market_id)
                return None
            
            # Fetch platform prices
            if platform == "kalshi":
                platform_prices = await self._get_kalshi_prices(
                    platform_ticker or platform_market_id
                )
            else:
                logger.warning("unsupported_platform", platform=platform)
                return None
            
            if not platform_prices:
                logger.warning("platform_prices_unavailable",
                             platform=platform,
                             market_id=platform_market_id)
                return None
            
            # Calculate differentials
            poly_mid = (poly_orderbook['bid'] + poly_orderbook['ask']) / 2
            platform_mid = (platform_prices['bid'] + platform_prices['ask']) / 2
            
            price_differential = platform_mid - poly_mid
            spread_difference = platform_prices['spread'] - poly_orderbook['spread']
            
            price = CrossPlatformPrice(
                market_match_id=str(match_id),  # Use the actual UUID from cross_platform_markets
                polymarket_market_id=pm_market_id,
                platform_market_id=platform_market_id,
                platform=platform,
                timestamp=datetime.now(timezone.utc),
                
                polymarket_bid=poly_orderbook['bid'],
                polymarket_ask=poly_orderbook['ask'],
                polymarket_mid=poly_mid,
                polymarket_spread=poly_orderbook['spread'],
                polymarket_volume_24h=poly_orderbook.get('volume_24h', Decimal(0)),
                
                platform_bid=platform_prices['bid'],
                platform_ask=platform_prices['ask'],
                platform_mid=platform_mid,
                platform_spread=platform_prices['spread'],
                platform_volume_24h=platform_prices.get('volume_24h', Decimal(0)),
                
                price_differential=price_differential,
                spread_difference=spread_difference,
            )
            
            # Cache the price
            self._price_cache[price.market_match_id] = price
            
            logger.debug("prices_aggregated",
                        market_match_id=price.market_match_id,
                        poly_mid=float(poly_mid),
                        platform_mid=float(platform_mid),
                        differential=float(price_differential))
            
            return price
            
        except Exception as e:
            logger.error("price_aggregation_failed",
                        market_match=market_match,
                        error=str(e),
                        exc_info=True)
            return None
    
    async def _get_polymarket_orderbook(
        self,
        market_id: str,
        outcome_id: Optional[str] = None,
    ) -> Optional[dict]:
        """
        Get Polymarket orderbook data.
        
        Args:
            market_id: Polymarket market ID
            outcome_id: Specific outcome ID
        
        Returns:
            Dictionary with bid, ask, spread, volume_24h
        """
        try:
            # Skip if no outcome_id provided (required for binary markets)
            if not outcome_id:
                logger.warning("outcome_id_required", market_id=market_id)
                return None
            
            # Get orderbook from CLOB using outcome's token ID (synchronous call)
            try:
                orderbook = self.poly.get_orderbook(market_id, outcome_id)
            except Exception as e:
                logger.error("polymarket_orderbook_error", market_id=market_id, error=str(e))
                return None
            
            if not orderbook or not orderbook.bids or not orderbook.asks:
                return None
            
            # Get best bid and ask from OrderbookSnapshot
            best_bid = Decimal(str(orderbook.bids[0].price)) if orderbook.bids else Decimal(0)
            best_ask = Decimal(str(orderbook.asks[0].price)) if orderbook.asks else Decimal(1)
            spread = best_ask - best_bid
            
            # Volume from orderbook if available
            volume_24h = Decimal(0)  # TODO: Get from market data API
            
            return {
                'bid': best_bid,
                'ask': best_ask,
                'spread': spread,
                'volume_24h': volume_24h,
            }
            
        except Exception as e:
            logger.error("polymarket_orderbook_error",
                        market_id=market_id,
                        error=str(e))
            return None
    
    async def _get_kalshi_prices(self, ticker: str) -> Optional[dict]:
        """
        Get Kalshi market prices.
        
        Args:
            ticker: Kalshi market ticker
        
        Returns:
            Dictionary with bid, ask, spread, volume_24h
        """
        try:
            # Get prices from Kalshi
            prices = await self.kalshi.get_market_prices(ticker)
            
            if not prices:
                return None
            
            # Kalshi returns yes/no prices - use yes prices for comparison
            yes_bid = prices.get('yes_bid', Decimal(0))
            yes_ask = prices.get('yes_ask', Decimal(1))
            
            if yes_bid is None or yes_ask is None:
                return None
            
            spread = yes_ask - yes_bid
            
            # Get market details for volume
            market = await self.kalshi.get_market(ticker)
            volume_24h = Decimal(0)
            if market and 'volume_24h' in market:
                volume_24h = Decimal(str(market['volume_24h']))
            
            return {
                'bid': yes_bid,
                'ask': yes_ask,
                'spread': spread,
                'volume_24h': volume_24h,
            }
            
        except Exception as e:
            logger.error("kalshi_prices_error",
                        ticker=ticker,
                        error=str(e))
            return None
    
    async def stream_prices(
        self,
        matches: list[PlatformMatch],
        callback: Callable[[CrossPlatformPrice], None],
        interval_seconds: int = 10,
        outcome_ids: Optional[dict[str, str]] = None,
    ):
        """
        Continuously stream price updates for matched markets.
        
        Args:
            matches: List of platform matches to monitor
            callback: Function to call with updated prices
            interval_seconds: Polling interval
            outcome_ids: Optional dict of market_id -> outcome_id
        """
        logger.info("price_streaming_started",
                   markets=len(matches),
                   interval=interval_seconds)
        
        try:
            while True:
                for match in matches:
                    try:
                        # Get outcome ID if provided
                        outcome_id = None
                        if outcome_ids:
                            outcome_id = outcome_ids.get(match.polymarket_market_id)
                        
                        # Get prices
                        price = await self.get_prices(match, outcome_id)
                        
                        if price:
                            # Call callback with updated price
                            callback(price)
                    
                    except Exception as e:
                        logger.warning("price_stream_update_failed",
                                     match=match.polymarket_market_id,
                                     error=str(e))
                        continue
                
                # Wait before next update
                await asyncio.sleep(interval_seconds)
                
        except asyncio.CancelledError:
            logger.info("price_streaming_cancelled")
            raise
        except Exception as e:
            logger.error("price_streaming_error", error=str(e), exc_info=True)
    
    async def stream_prices_for_matches(
        self,
        matches: list[PlatformMatch],
        callback: Callable[[CrossPlatformPrice], None],
        interval_seconds: int = 10,
    ) -> asyncio.Task:
        """
        Start streaming prices in background task.
        
        Args:
            matches: List of platform matches
            callback: Callback function
            interval_seconds: Polling interval
        
        Returns:
            Asyncio task for streaming
        """
        task = asyncio.create_task(
            self.stream_prices(matches, callback, interval_seconds)
        )
        self._streaming_tasks.append(task)
        
        logger.info("price_streaming_task_created",
                   task_id=id(task),
                   markets=len(matches))
        
        return task
    
    async def stop_all_streams(self):
        """Stop all active streaming tasks."""
        logger.info("stopping_all_price_streams", count=len(self._streaming_tasks))
        
        for task in self._streaming_tasks:
            if not task.done():
                task.cancel()
        
        # Wait for all tasks to complete
        if self._streaming_tasks:
            await asyncio.gather(*self._streaming_tasks, return_exceptions=True)
        
        self._streaming_tasks.clear()
        logger.info("all_price_streams_stopped")
    
    def get_cached_price(self, market_match_id: str) -> Optional[CrossPlatformPrice]:
        """Get cached price for a market match."""
        return self._price_cache.get(market_match_id)
    
    def clear_cache(self):
        """Clear price cache."""
        self._price_cache.clear()
        logger.info("price_cache_cleared")
