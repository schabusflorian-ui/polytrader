"""
Data API client for Polymarket user-specific data.

The Data API provides positions, trade history, and portfolio information.
"""

from __future__ import annotations

from typing import Any, Optional

import httpx

from polytrader.core.cache import get_cache
from polytrader.core.circuit_breaker import get_circuit_breaker, CircuitBreakerConfig, CircuitBreakerOpenError
from polytrader.core.config import get_settings
from polytrader.core.exceptions import BrokerConnectionError, DataError, DataNotFoundError
from polytrader.core.logging import get_logger, log_external_api_call
from polytrader.core.rate_limiter import get_rate_limiter

logger = get_logger(__name__)

# Browser-like User-Agent to avoid Cloudflare bot detection
# Using realistic Chrome on Windows User-Agent
BROWSER_USER_AGENT = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"


class DataClient:
    """Client for Polymarket Data API (user data)."""

    BASE_URL = "https://data-api.polymarket.com"

    def __init__(self, base_url: Optional[str] = None, timeout: int = 30) -> None:
        """Initialize Data API client.

        Args:
            base_url: Override base URL (defaults to production).
            timeout: Request timeout in seconds.
        """
        self.base_url = base_url or self.BASE_URL
        self.timeout = timeout
        self.settings = get_settings()
        # Data API may require different authentication - try with builder credentials
        headers = {"User-Agent": BROWSER_USER_AGENT}
        if self.settings.broker_api_key:
            headers["Authorization"] = f"Bearer {self.settings.broker_api_key}"
        # Enable HTTP/2 to appear more browser-like
        self.client = httpx.Client(
            timeout=timeout,
            headers=headers,
            http2=True,
        )
        self.cache = get_cache()
        # Use shared rate limiter to coordinate across all DataClient instances
        self.rate_limiter = get_rate_limiter("data_api", rate=10.0, capacity=20)
        
        # Initialize circuit breaker for Data API
        self.circuit_breaker = get_circuit_breaker(
            "data_api",
            config=CircuitBreakerConfig(
                failure_threshold=10,
                timeout_seconds=60,
                expected_exception=(BrokerConnectionError, DataError),
            ),
        )

    def _call_with_circuit_breaker(self, func, *args, **kwargs):
        """Call function with circuit breaker protection.
        
        Args:
            func: Function to call.
            *args: Function arguments.
            **kwargs: Function keyword arguments.
            
        Returns:
            Function result.
            
        Raises:
            CircuitBreakerOpenError: If circuit breaker is open.
        """
        try:
            return self.circuit_breaker.call(func, *args, **kwargs)
        except CircuitBreakerOpenError:
            logger.warning(
                "data_api_circuit_breaker_open",
                message="Data API circuit breaker is open",
            )
            raise

    def get_positions(self, user: Optional[str] = None) -> list[dict[str, Any]]:
        """Fetch user positions.

        Args:
            user: User identifier (Polymarket username or address). If None, uses default from settings.

        Returns:
            List of position dictionaries.

        Raises:
            DataError: If API request fails.
            CircuitBreakerOpenError: If circuit breaker is open.
        """
        return self._call_with_circuit_breaker(self._get_positions_impl, user)
    
    def get_user_positions(
        self,
        user: str,
        market: Optional[list[str]] = None,
        event_id: Optional[list[int]] = None,
        size_threshold: float = 1,
        redeemable: bool = False,
        mergeable: bool = False,
        limit: int = 500,
        offset: int = 0,
        sort_by: str = "CASHPNL",
        sort_direction: str = "DESC",
        title: Optional[str] = None,
    ) -> list[dict[str, Any]]:
        """Fetch user positions with comprehensive filtering options.
        
        This method provides access to the full Polymarket Data API /positions endpoint
        with all available query parameters for whale tracking and trader profiling.

        Args:
            user: User wallet address (required, 0x-prefixed, 40 hex chars).
            market: Comma-separated list of condition IDs (mutually exclusive with event_id).
            event_id: Comma-separated list of event IDs (mutually exclusive with market).
            size_threshold: Minimum position size to include (default: 1).
            redeemable: Filter for redeemable positions only (default: False).
            mergeable: Filter for mergeable positions only (default: False).
            limit: Maximum number of results (0-500, default: 500).
            offset: Pagination offset (0-10000, default: 0).
            sort_by: Sort field - CURRENT, INITIAL, TOKENS, CASHPNL, PERCENTPNL, TITLE, 
                     RESOLVING, PRICE, AVGPRICE (default: CASHPNL).
            sort_direction: Sort direction - ASC or DESC (default: DESC).
            title: Filter by market title (max 100 chars).

        Returns:
            List of position dictionaries with fields:
                - proxyWallet: User wallet address
                - asset: Token ID
                - conditionId: Market condition ID
                - size: Current position size
                - avgPrice: Average entry price
                - initialValue: Initial investment
                - currentValue: Current position value
                - cashPnl: Cash profit/loss
                - percentPnl: Percentage profit/loss
                - totalBought: Total tokens bought
                - realizedPnl: Realized profit/loss
                - percentRealizedPnl: Percentage realized P&L
                - curPrice: Current market price
                - redeemable: Whether position is redeemable
                - mergeable: Whether position is mergeable
                - title: Market title
                - slug: Market slug
                - icon: Market icon URL
                - eventSlug: Event slug
                - outcome: Outcome name
                - outcomeIndex: Outcome index
                - oppositeOutcome: Opposite outcome name
                - oppositeAsset: Opposite asset ID
                - endDate: Market end date
                - negativeRisk: Whether negative risk position

        Raises:
            DataError: If API request fails.
            CircuitBreakerOpenError: If circuit breaker is open.
            
        Example:
            >>> client = DataClient()
            >>> positions = client.get_user_positions(
            ...     user="0x1234...",
            ...     sort_by="CASHPNL",
            ...     limit=100
            ... )
            >>> for pos in positions:
            ...     print(f"{pos['title']}: ${pos['cashPnl']:.2f}")
        """
        return self._call_with_circuit_breaker(
            self._get_user_positions_impl,
            user,
            market,
            event_id,
            size_threshold,
            redeemable,
            mergeable,
            limit,
            offset,
            sort_by,
            sort_direction,
            title,
        )

    def _get_positions_impl(self, user: Optional[str] = None) -> list[dict[str, Any]]:
        """Internal implementation of get_positions."""
        # Rate limit before API call
        self.rate_limiter.acquire(tokens=1, blocking=True)

        # Use provided user or default from settings
        user_param = user or getattr(self.settings, "polymarket_username", None)
        if not user_param:
            raise DataError("User parameter is required for Data API calls")

        # Extract address from username if it contains a dash (format: address-timestamp)
        # The Data API expects just the address, not the full username
        if "-" in user_param:
            user_address = user_param.split("-")[0]
        else:
            user_address = user_param

        params = {"user": user_address}

        try:
            response = self.client.get(f"{self.base_url}/positions", params=params)

            log_external_api_call(
                logger,
                method="GET",
                url=f"{self.base_url}/positions",
                status_code=response.status_code,
            )

            if response.status_code == 200:
                data = response.json()
                return data if isinstance(data, list) else data.get("data", [])
            else:
                raise DataError(f"Failed to fetch positions: {response.status_code} - {response.text}")

        except httpx.RequestError as e:
            logger.error("api_request_failed", endpoint="/positions", error=str(e))
            raise BrokerConnectionError(f"Failed to connect to Data API: {e}") from e
    
    def _get_user_positions_impl(
        self,
        user: str,
        market: Optional[list[str]],
        event_id: Optional[list[int]],
        size_threshold: float,
        redeemable: bool,
        mergeable: bool,
        limit: int,
        offset: int,
        sort_by: str,
        sort_direction: str,
        title: Optional[str],
    ) -> list[dict[str, Any]]:
        """Internal implementation of get_user_positions."""
        # Rate limit before API call
        self.rate_limiter.acquire(tokens=1, blocking=True)

        # Validate user address format
        if not user or not user.startswith("0x") or len(user) != 42:
            raise DataError(f"Invalid user address format: {user}. Expected 0x-prefixed 40 hex chars.")
        
        # Validate mutually exclusive parameters
        if market and event_id:
            raise DataError("Parameters 'market' and 'event_id' are mutually exclusive")
        
        # Validate limit and offset ranges
        if not 0 <= limit <= 500:
            raise DataError(f"limit must be between 0 and 500, got {limit}")
        if not 0 <= offset <= 10000:
            raise DataError(f"offset must be between 0 and 10000, got {offset}")
        
        # Build query parameters
        params: dict[str, Any] = {
            "user": user,
            "sizeThreshold": size_threshold,
            "redeemable": str(redeemable).lower(),
            "mergeable": str(mergeable).lower(),
            "limit": limit,
            "offset": offset,
            "sortBy": sort_by,
            "sortDirection": sort_direction,
        }
        
        # Add optional parameters
        if market:
            params["market"] = ",".join(market)
        if event_id:
            params["eventId"] = ",".join(str(eid) for eid in event_id)
        if title:
            params["title"] = title[:100]  # Max 100 chars
        
        try:
            response = self.client.get(f"{self.base_url}/positions", params=params)

            log_external_api_call(
                logger,
                method="GET",
                url=f"{self.base_url}/positions",
                status_code=response.status_code,
                user=user[:10] + "...",  # Log partial address for privacy
                limit=limit,
                sort_by=sort_by,
            )

            if response.status_code == 200:
                data = response.json()
                return data if isinstance(data, list) else data.get("data", [])
            elif response.status_code == 404:
                # No positions found - return empty list rather than error
                logger.info("no_positions_found", user=user[:10] + "...")
                return []
            else:
                raise DataError(f"Failed to fetch user positions: {response.status_code} - {response.text}")

        except httpx.RequestError as e:
            logger.error("api_request_failed", endpoint="/positions", user=user[:10] + "...", error=str(e))
            raise BrokerConnectionError(f"Failed to connect to Data API: {e}") from e

    def get_trades(
        self,
        market_id: Optional[str] = None,
        limit: int = 100,
        offset: int = 0,
    ) -> list[dict[str, Any]]:
        """Fetch user trade history.

        Args:
            market_id: Filter by market ID (optional).
            limit: Maximum number of results.
            offset: Pagination offset.

        Returns:
            List of trade dictionaries.

        Raises:
            DataError: If API request fails.
        """
        # Rate limit before API call
        self.rate_limiter.acquire(tokens=1, blocking=True)

        params: dict[str, Any] = {
            "limit": limit,
            "offset": offset,
        }

        if market_id:
            params["market"] = market_id

        try:
            response = self.client.get(f"{self.base_url}/trades", params=params)

            log_external_api_call(
                logger,
                method="GET",
                url=f"{self.base_url}/trades",
                status_code=response.status_code,
                **params,
            )

            if response.status_code == 200:
                data = response.json()
                return data if isinstance(data, list) else data.get("data", [])
            else:
                raise DataError(f"Failed to fetch trades: {response.status_code} - {response.text}")

        except httpx.RequestError as e:
            logger.error("api_request_failed", endpoint="/trades", error=str(e))
            raise BrokerConnectionError(f"Failed to connect to Data API: {e}") from e

    def get_portfolio(self) -> dict[str, Any]:
        """Fetch portfolio summary.

        Returns:
            Portfolio dictionary with P&L, positions, etc.

        Raises:
            DataError: If API request fails.
        """
        # Rate limit before API call
        self.rate_limiter.acquire(tokens=1, blocking=True)

        try:
            response = self.client.get(f"{self.base_url}/portfolio")

            log_external_api_call(
                logger,
                method="GET",
                url=f"{self.base_url}/portfolio",
                status_code=response.status_code,
            )

            if response.status_code == 200:
                return response.json()
            else:
                raise DataError(f"Failed to fetch portfolio: {response.status_code} - {response.text}")

        except httpx.RequestError as e:
            logger.error("api_request_failed", endpoint="/portfolio", error=str(e))
            raise BrokerConnectionError(f"Failed to connect to Data API: {e}") from e

    def get_activity(self, limit: int = 100, offset: int = 0) -> list[dict[str, Any]]:
        """Fetch user activity history.

        Args:
            limit: Maximum number of results.
            offset: Pagination offset.

        Returns:
            List of activity dictionaries.

        Raises:
            DataError: If API request fails.
        """
        # Rate limit before API call
        self.rate_limiter.acquire(tokens=1, blocking=True)

        params = {
            "limit": limit,
            "offset": offset,
        }

        try:
            response = self.client.get(f"{self.base_url}/activity", params=params)

            log_external_api_call(
                logger,
                method="GET",
                url=f"{self.base_url}/activity",
                status_code=response.status_code,
                **params,
            )

            if response.status_code == 200:
                data = response.json()
                return data if isinstance(data, list) else data.get("data", [])
            else:
                raise DataError(f"Failed to fetch activity: {response.status_code} - {response.text}")

        except httpx.RequestError as e:
            logger.error("api_request_failed", endpoint="/activity", error=str(e))
            raise BrokerConnectionError(f"Failed to connect to Data API: {e}") from e

    def get_leaderboard(
        self,
        period: str = "30d",
        sort_by: str = "profit",
        limit: int = 100,
    ) -> list[dict[str, Any]]:
        """Fetch leaderboard data from Polymarket.

        Uses the /leaderboard endpoint to get top performers by period.

        Args:
            period: Time period - "7d", "30d", "all" (default: "30d")
            sort_by: Sort metric - "profit", "volume", "roi" (default: "profit")
            limit: Maximum number of results (default: 100)

        Returns:
            List of leaderboard entries with trader info.
            Each entry contains: address, username, profit, volume, roi, trades, rank

        Raises:
            DataError: If API request fails.
            CircuitBreakerOpenError: If circuit breaker is open.
        """
        return self._call_with_circuit_breaker(
            self._get_leaderboard_impl, period, sort_by, limit
        )

    def _get_leaderboard_impl(
        self,
        period: str,
        sort_by: str,
        limit: int,
    ) -> list[dict[str, Any]]:
        """Internal implementation of get_leaderboard."""
        # Rate limit before API call
        self.rate_limiter.acquire(tokens=1, blocking=True)

        # Map period to API format
        period_map = {
            "7d": "weekly",
            "30d": "monthly",
            "all": "overall"
        }
        api_period = period_map.get(period, "monthly")

        # Map sort_by to API format
        sort_map = {
            "profit": "profit",
            "volume": "volume",
            "roi": "roi"
        }
        api_sort = sort_map.get(sort_by, "profit")

        # Build the URL path matching Polymarket's leaderboard structure
        # Based on: polymarket.com/leaderboard/overall/all/profit
        url = f"{self.base_url}/leaderboard"
        params = {
            "period": api_period,
            "sortBy": api_sort,
            "limit": limit,
        }

        try:
            response = self.client.get(url, params=params)

            log_external_api_call(
                logger,
                method="GET",
                url=url,
                status_code=response.status_code,
                period=period,
                sort_by=sort_by,
            )

            if response.status_code == 200:
                data = response.json()
                entries = data if isinstance(data, list) else data.get("data", data.get("leaderboard", []))

                # Normalize the response format
                normalized = []
                for i, entry in enumerate(entries):
                    normalized.append({
                        "rank": i + 1,
                        "address": entry.get("address") or entry.get("wallet") or entry.get("user"),
                        "username": entry.get("username") or entry.get("name") or entry.get("displayName"),
                        "profit": float(entry.get("profit", 0) or entry.get("pnl", 0) or 0),
                        "volume": float(entry.get("volume", 0) or entry.get("totalVolume", 0) or 0),
                        "roi": float(entry.get("roi", 0) or entry.get("percentPnl", 0) or 0),
                        "trades": int(entry.get("trades", 0) or entry.get("numTrades", 0) or 0),
                        "win_rate": float(entry.get("winRate", 0) or entry.get("win_rate", 0) or 0),
                    })

                logger.info(
                    "leaderboard_fetched",
                    period=period,
                    count=len(normalized),
                    top_profit=normalized[0]["profit"] if normalized else 0,
                )

                return normalized

            elif response.status_code == 404:
                # Leaderboard endpoint may not exist - try alternative
                logger.warning(
                    "leaderboard_endpoint_not_found",
                    message="Leaderboard API not available, returning empty list"
                )
                return []
            else:
                raise DataError(f"Failed to fetch leaderboard: {response.status_code} - {response.text}")

        except httpx.RequestError as e:
            logger.error("api_request_failed", endpoint="/leaderboard", error=str(e))
            raise BrokerConnectionError(f"Failed to connect to Data API: {e}") from e

    def close(self) -> None:
        """Close HTTP client connection."""
        self.client.close()

    def __enter__(self) -> "DataClient":
        """Context manager entry."""
        return self

    def __exit__(self, exc_type, exc_val, exc_tb) -> None:
        """Context manager exit."""
        self.close()
