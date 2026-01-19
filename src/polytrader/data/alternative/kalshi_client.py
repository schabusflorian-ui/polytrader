"""
Kalshi API Client for Cross-Platform Data.

Fetches market data from Kalshi prediction markets.
"""

from __future__ import annotations

from datetime import datetime
from typing import Optional

from polytrader.core.logging import get_logger

logger = get_logger(__name__)


class KalshiClient:
    """
    Client for Kalshi API.
    
    API Docs: https://trading-api.kalshi.com/trade-api/v2/
    No authentication required for public market data.
    """
    
    BASE_URL = "https://trading-api.kalshi.com/trade-api/v2"
    
    def __init__(self):
        """Initialize Kalshi client."""
        self._session = None
        logger.info("kalshi_client_initialized")
    
    async def get_markets(
        self,
        status: str = "open",
        limit: int = 100,
    ) -> list[dict]:
        """
        Get list of markets.
        
        Args:
            status: Market status ('open', 'closed', 'settled')
            limit: Maximum results
        
        Returns:
            List of market dictionaries
        """
        try:
            import aiohttp
            
            if self._session is None:
                self._session = aiohttp.ClientSession()
            
            url = f"{self.BASE_URL}/markets"
            params = {
                'status': status,
                'limit': limit,
            }
            
            async with self._session.get(url, params=params) as response:
                if response.status == 200:
                    data = await response.json()
                    markets = data.get('markets', [])
                    logger.info("kalshi_markets_fetched", count=len(markets))
                    return markets
                else:
                    logger.error("kalshi_markets_error", status=response.status)
                    return []
                    
        except ImportError:
            logger.error("aiohttp_not_installed")
            return []
        except Exception as e:
            logger.error("kalshi_request_failed", error=str(e))
            return []
    
    async def get_market(self, ticker: str) -> Optional[dict]:
        """
        Get market details by ticker.
        
        Args:
            ticker: Market ticker
        
        Returns:
            Market dictionary or None
        """
        try:
            import aiohttp
            
            if self._session is None:
                self._session = aiohttp.ClientSession()
            
            url = f"{self.BASE_URL}/markets/{ticker}"
            
            async with self._session.get(url) as response:
                if response.status == 200:
                    data = await response.json()
                    return data.get('market')
                else:
                    logger.warning("kalshi_market_not_found", ticker=ticker)
                    return None
                    
        except Exception as e:
            logger.error("kalshi_market_failed", ticker=ticker, error=str(e))
            return None
    
    async def get_orderbook(self, ticker: str) -> Optional[dict]:
        """
        Get orderbook for a market.
        
        Args:
            ticker: Market ticker
        
        Returns:
            Orderbook dictionary or None
        """
        try:
            import aiohttp
            
            if self._session is None:
                self._session = aiohttp.ClientSession()
            
            url = f"{self.BASE_URL}/markets/{ticker}/orderbook"
            
            async with self._session.get(url) as response:
                if response.status == 200:
                    data = await response.json()
                    return data.get('orderbook')
                else:
                    return None
                    
        except Exception as e:
            logger.error("kalshi_orderbook_failed", ticker=ticker, error=str(e))
            return None
    
    async def close(self):
        """Close HTTP session."""
        if self._session:
            await self._session.close()
            self._session = None
