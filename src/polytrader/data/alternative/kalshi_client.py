"""
Kalshi API Client for Cross-Platform Data.

Fetches market data from Kalshi prediction markets with caching,
WebSocket support, and rate limiting.
"""

from __future__ import annotations

import asyncio
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from typing import Any, Callable, Optional
from collections import deque
import time

from polytrader.core.logging import get_logger

logger = get_logger(__name__)


class RateLimiter:
    """Rate limiter for API requests."""
    
    def __init__(self, max_requests: int = 200, period_seconds: int = 60):
        """
        Initialize rate limiter.
        
        Args:
            max_requests: Maximum requests allowed in period
            period_seconds: Time period in seconds
        """
        self.max_requests = max_requests
        self.period_seconds = period_seconds
        self.requests = deque()
    
    async def acquire(self):
        """Acquire permission to make a request, waiting if necessary."""
        now = time.time()
        
        # Remove old requests outside the window
        while self.requests and self.requests[0] < now - self.period_seconds:
            self.requests.popleft()
        
        # Wait if at limit
        if len(self.requests) >= self.max_requests:
            sleep_time = self.period_seconds - (now - self.requests[0])
            if sleep_time > 0:
                logger.debug("rate_limit_waiting", sleep_seconds=sleep_time)
                await asyncio.sleep(sleep_time)
                return await self.acquire()
        
        self.requests.append(now)


class KalshiClient:
    """
    Client for Kalshi API with caching and WebSocket support.
    
    API Docs: https://trading-api.kalshi.com/trade-api/v2/
    No authentication required for public market data.
    Rate limit: 200 requests/minute
    """
    
    BASE_URL = "https://trading-api.kalshi.com/trade-api/v2"
    WS_URL = "wss://trading-api.kalshi.com/trade-api/ws/v2"
    
    def __init__(
        self,
        cache_ttl_seconds: int = 60,
        max_retries: int = 3,
        rate_limit_requests: int = 200,
    ):
        """
        Initialize Kalshi client.
        
        Args:
            cache_ttl_seconds: Cache TTL in seconds
            max_retries: Maximum retry attempts
            rate_limit_requests: Max requests per minute
        """
        self._session = None
        self._ws = None
        self._cache = {}  # ticker -> (data, timestamp)
        self._cache_ttl = timedelta(seconds=cache_ttl_seconds)
        self._max_retries = max_retries
        self._rate_limiter = RateLimiter(max_requests=rate_limit_requests)
        logger.info("kalshi_client_initialized", 
                   cache_ttl=cache_ttl_seconds,
                   max_retries=max_retries)
    
    def _get_cached(self, key: str) -> Optional[Any]:
        """Get cached value if not expired."""
        if key in self._cache:
            data, timestamp = self._cache[key]
            if datetime.now(timezone.utc) - timestamp < self._cache_ttl:
                logger.debug("cache_hit", key=key)
                return data
            else:
                del self._cache[key]
        return None
    
    def _set_cache(self, key: str, value: Any):
        """Set cached value."""
        self._cache[key] = (value, datetime.now(timezone.utc))
    
    async def _request_with_retry(
        self,
        method: str,
        url: str,
        **kwargs
    ) -> Optional[dict]:
        """Make HTTP request with exponential backoff retry."""
        import aiohttp
        
        if self._session is None:
            self._session = aiohttp.ClientSession()
        
        for attempt in range(self._max_retries):
            try:
                await self._rate_limiter.acquire()
                
                async with self._session.request(method, url, **kwargs) as response:
                    if response.status == 200:
                        return await response.json()
                    elif response.status == 429:  # Rate limit
                        wait_time = 2 ** attempt
                        logger.warning("rate_limited", wait_seconds=wait_time)
                        await asyncio.sleep(wait_time)
                        continue
                    elif response.status >= 500:  # Server error
                        wait_time = 2 ** attempt
                        logger.warning("server_error", status=response.status, 
                                     wait_seconds=wait_time)
                        await asyncio.sleep(wait_time)
                        continue
                    else:
                        logger.error("request_error", status=response.status)
                        return None
            except aiohttp.ClientError as e:
                wait_time = 2 ** attempt
                logger.warning("client_error", error=str(e), 
                             attempt=attempt + 1,
                             wait_seconds=wait_time)
                if attempt < self._max_retries - 1:
                    await asyncio.sleep(wait_time)
                continue
            except Exception as e:
                logger.error("unexpected_error", error=str(e))
                return None
        
        logger.error("max_retries_exceeded", url=url)
        return None
    
    async def get_markets(
        self,
        status: str = "open",
        limit: int = 100,
        use_cache: bool = True,
    ) -> list[dict]:
        """
        Get list of markets with caching.
        
        Args:
            status: Market status ('open', 'closed', 'settled')
            limit: Maximum results
            use_cache: Whether to use cached results
        
        Returns:
            List of market dictionaries
        """
        cache_key = f"markets_{status}_{limit}"
        
        if use_cache:
            cached = self._get_cached(cache_key)
            if cached is not None:
                return cached
        
        try:
            import aiohttp
        except ImportError:
            logger.error("aiohttp_not_installed")
            return []
        
        url = f"{self.BASE_URL}/markets"
        params = {
            'status': status,
            'limit': limit,
        }
        
        data = await self._request_with_retry('GET', url, params=params)
        if data:
            markets = data.get('markets', [])
            self._set_cache(cache_key, markets)
            logger.info("kalshi_markets_fetched", count=len(markets))
            return markets
        
        return []
    
    async def get_market(
        self,
        ticker: str,
        use_cache: bool = True,
    ) -> Optional[dict]:
        """
        Get market details by ticker with caching.
        
        Args:
            ticker: Market ticker
            use_cache: Whether to use cached results
        
        Returns:
            Market dictionary or None
        """
        cache_key = f"market_{ticker}"
        
        if use_cache:
            cached = self._get_cached(cache_key)
            if cached is not None:
                return cached
        
        url = f"{self.BASE_URL}/markets/{ticker}"
        data = await self._request_with_retry('GET', url)
        
        if data:
            market = data.get('market')
            if market:
                self._set_cache(cache_key, market)
            return market
        
        logger.warning("kalshi_market_not_found", ticker=ticker)
        return None
    
    async def get_market_prices(self, ticker: str) -> Optional[dict]:
        """
        Get current yes/no prices for a market.
        
        Args:
            ticker: Market ticker
        
        Returns:
            Dictionary with 'yes_bid', 'yes_ask', 'no_bid', 'no_ask' or None
        """
        orderbook = await self.get_orderbook(ticker)
        if not orderbook:
            return None
        
        # Extract best bid/ask for yes and no
        yes_orders = orderbook.get('yes', [])
        no_orders = orderbook.get('no', [])
        
        prices = {
            'yes_bid': None,
            'yes_ask': None,
            'no_bid': None,
            'no_ask': None,
        }
        
        # Find best yes bid and ask
        if yes_orders:
            for order in yes_orders:
                if order.get('type') == 'buy' and prices['yes_bid'] is None:
                    prices['yes_bid'] = Decimal(str(order.get('price', 0)))
                if order.get('type') == 'sell' and prices['yes_ask'] is None:
                    prices['yes_ask'] = Decimal(str(order.get('price', 0)))
        
        # Find best no bid and ask
        if no_orders:
            for order in no_orders:
                if order.get('type') == 'buy' and prices['no_bid'] is None:
                    prices['no_bid'] = Decimal(str(order.get('price', 0)))
                if order.get('type') == 'sell' and prices['no_ask'] is None:
                    prices['no_ask'] = Decimal(str(order.get('price', 0)))
        
        return prices
    
    async def get_orderbook(
        self,
        ticker: str,
        use_cache: bool = False,  # Don't cache orderbooks by default
    ) -> Optional[dict]:
        """
        Get orderbook for a market.
        
        Args:
            ticker: Market ticker
            use_cache: Whether to use cached results (default False for real-time)
        
        Returns:
            Orderbook dictionary or None
        """
        cache_key = f"orderbook_{ticker}"
        
        if use_cache:
            cached = self._get_cached(cache_key)
            if cached is not None:
                return cached
        
        url = f"{self.BASE_URL}/markets/{ticker}/orderbook"
        data = await self._request_with_retry('GET', url)
        
        if data:
            orderbook = data.get('orderbook')
            if orderbook and use_cache:
                self._set_cache(cache_key, orderbook)
            return orderbook
        
        return None
    
    async def get_market_by_event_ticker(
        self,
        event_ticker: str
    ) -> list[dict]:
        """
        Get all markets for an event.
        
        Args:
            event_ticker: Event ticker
        
        Returns:
            List of market dictionaries
        """
        url = f"{self.BASE_URL}/events/{event_ticker}/markets"
        data = await self._request_with_retry('GET', url)
        
        if data:
            markets = data.get('markets', [])
            logger.info("kalshi_event_markets_fetched", 
                       event_ticker=event_ticker,
                       count=len(markets))
            return markets
        
        return []
    
    async def stream_prices(
        self,
        tickers: list[str],
        callback: Callable[[str, dict], None],
        interval_seconds: int = 10,
    ):
        """
        Stream real-time price updates via polling.
        
        Note: Kalshi doesn't have public WebSocket API, so we poll.
        
        Args:
            tickers: List of market tickers to monitor
            callback: Function to call with (ticker, prices) on update
            interval_seconds: Polling interval
        """
        logger.info("price_streaming_started", 
                   tickers=len(tickers),
                   interval=interval_seconds)
        
        try:
            while True:
                for ticker in tickers:
                    prices = await self.get_market_prices(ticker)
                    if prices:
                        callback(ticker, prices)
                
                await asyncio.sleep(interval_seconds)
        except asyncio.CancelledError:
            logger.info("price_streaming_cancelled")
        except Exception as e:
            logger.error("price_streaming_error", error=str(e))
    
    async def get_market_history(
        self,
        ticker: str,
        start_time: Optional[datetime] = None,
        end_time: Optional[datetime] = None,
        limit: int = 500,
    ) -> list[dict]:
        """
        Get historical trade data for a market.
        
        Args:
            ticker: Market ticker
            start_time: Start of time range (UTC)
            end_time: End of time range (UTC)
            limit: Maximum number of trades
        
        Returns:
            List of trade dictionaries with timestamp, price, size
        """
        url = f"{self.BASE_URL}/markets/{ticker}/trades"
        params = {'limit': limit}
        
        if start_time:
            params['min_ts'] = int(start_time.timestamp())
        if end_time:
            params['max_ts'] = int(end_time.timestamp())
        
        data = await self._request_with_retry('GET', url, params=params)
        
        if data:
            trades = data.get('trades', [])
            logger.info("kalshi_history_fetched", 
                       ticker=ticker,
                       trades=len(trades))
            return trades
        
        return []
    
    async def get_market_candlesticks(
        self,
        ticker: str,
        start_time: Optional[datetime] = None,
        end_time: Optional[datetime] = None,
        period_interval: int = 1,  # minutes
    ) -> list[dict]:
        """
        Get historical OHLCV candlestick data for a market.
        
        Args:
            ticker: Market ticker
            start_time: Start of time range (UTC)
            end_time: End of time range (UTC)
            period_interval: Interval in minutes (1, 5, 15, 60, etc.)
        
        Returns:
            List of candlestick dictionaries with open, high, low, close, volume
        """
        url = f"{self.BASE_URL}/markets/candlesticks"
        params = {
            'ticker': ticker,
            'period_interval': period_interval,
        }
        
        if start_time:
            params['start_ts'] = int(start_time.timestamp())
        if end_time:
            params['end_ts'] = int(end_time.timestamp())
        
        data = await self._request_with_retry('GET', url, params=params)
        
        if data:
            candlesticks = data.get('candlesticks', [])
            logger.info("kalshi_candlesticks_fetched",
                       ticker=ticker,
                       candles=len(candlesticks),
                       interval=period_interval)
            return candlesticks
        
        return []
    
    async def get_series_history(
        self,
        series_ticker: str,
        start_time: Optional[datetime] = None,
        end_time: Optional[datetime] = None,
    ) -> dict[str, list[dict]]:
        """
        Get historical data for all markets in a series/event.
        
        Args:
            series_ticker: Series/event ticker
            start_time: Start of time range (UTC)
            end_time: End of time range (UTC)
        
        Returns:
            Dictionary mapping market ticker to list of historical data
        """
        markets = await self.get_market_by_event_ticker(series_ticker)
        
        history = {}
        for market in markets:
            ticker = market.get('ticker')
            if ticker:
                trades = await self.get_market_history(
                    ticker,
                    start_time=start_time,
                    end_time=end_time,
                )
                if trades:
                    history[ticker] = trades
        
        logger.info("kalshi_series_history_fetched",
                   series=series_ticker,
                   markets=len(history))
        return history
    
    async def close(self):
        """Close HTTP session and WebSocket."""
        if self._session:
            await self._session.close()
            self._session = None
        if self._ws:
            await self._ws.close()
            self._ws = None
        logger.info("kalshi_client_closed")