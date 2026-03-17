"""
CLOB API client for Polymarket trading operations.

The CLOB API provides order placement, cancellation, orderbook data, and price information.
"""

from __future__ import annotations

import asyncio
import hashlib
import hmac
import time
from typing import Any, Optional

import httpx

import polytrader
from polytrader.core.cache import get_cache
from polytrader.core.circuit_breaker import get_circuit_breaker, CircuitBreakerConfig, CircuitBreakerOpenError
from polytrader.core.config import get_settings
from polytrader.core.exceptions import BrokerConnectionError, BrokerTimeoutError, DataError, DataNotFoundError, ExecutionError, OrderRejectedError
from polytrader.core.logging import get_logger, log_external_api_call
from polytrader.core.models import Order, OrderSide, OrderType
from polytrader.core.models_polymarket import OrderbookSnapshot
from polytrader.core.rate_limiter import get_rate_limiter
from polytrader.core.retry import retry_api_call

logger = get_logger(__name__)


# API Version Management
# Track expected API version to detect breaking changes
EXPECTED_API_VERSION = "v1"
CLIENT_VERSION = f"polytrader/{polytrader.__version__}"

# Browser-like User-Agent to avoid Cloudflare bot detection
# Using realistic Chrome on Windows User-Agent
BROWSER_USER_AGENT = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"


class CLOBClient:
    """Client for Polymarket CLOB API (trading and orderbook)."""

    BASE_URL = "https://clob.polymarket.com"

    # Operation-specific timeouts (in seconds)
    # Different operations have different latency characteristics
    TIMEOUTS = {
        "order_placement": 5.0,    # Orders should be fast
        "order_cancel": 5.0,       # Cancels should be fast
        "order_status": 10.0,      # Status checks can be slower
        "orderbook": 15.0,         # Orderbook data
        "price": 10.0,             # Price queries
        "default": 30.0,           # Fallback for other operations
    }

    def __init__(self, base_url: Optional[str] = None, timeout: int = 30) -> None:
        """Initialize CLOB API client.

        Args:
            base_url: Override base URL (defaults to production).
            timeout: Default request timeout in seconds (used as fallback).
        """
        self.base_url = base_url or self.BASE_URL
        self.timeout = timeout  # Kept for backwards compatibility
        self.settings = get_settings()

        # Configure connection pooling for optimal performance
        limits = httpx.Limits(
            max_connections=100,           # Total TCP connections
            max_keepalive_connections=20,  # Persistent keep-alive connections
            keepalive_expiry=60.0           # Keep-alive TTL in seconds
        )

        # Enable HTTP/2 to appear more browser-like
        self.client = httpx.Client(
            timeout=timeout,
            limits=limits,
            http2=True
        )

        # Async client for high-performance async operations
        # Use async methods (place_order_async, get_orderbook_async) for better latency
        self._async_client: Optional[httpx.AsyncClient] = None
        self._async_limits = limits

        self.cache = get_cache()
        # Use shared rate limiter to coordinate across all CLOBClient instances
        self.rate_limiter = get_rate_limiter("clob_api", rate=15.0, capacity=30)
        
        # Initialize circuit breaker for CLOB API
        # Reduced threshold from 10 to 3 to fail fast on API issues
        # Reduced timeout from 60s to 30s for faster recovery attempts
        self.circuit_breaker = get_circuit_breaker(
            "clob_api",
            config=CircuitBreakerConfig(
                failure_threshold=10,
                timeout_seconds=60,
                expected_exception=(BrokerConnectionError, BrokerTimeoutError, ExecutionError),
            ),
        )

        # Track API version from responses for compatibility monitoring
        self._last_api_version: Optional[str] = None
        self._version_warning_logged: bool = False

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
                "clob_api_circuit_breaker_open",
                message="CLOB API circuit breaker is open, falling back to paper trading",
            )
            # Could fallback to paper trading here if needed
            raise

    def _get_version_headers(self) -> dict[str, str]:
        """Get headers for API version management.

        Returns:
            Dictionary of version-related headers.
        """
        return {
            "Accept-Version": EXPECTED_API_VERSION,
            "X-Client-Version": CLIENT_VERSION,
            "User-Agent": BROWSER_USER_AGENT,
        }

    def _check_api_version(self, response: httpx.Response, endpoint: str) -> None:
        """Check API version from response headers and log warnings if changed.

        This helps detect API version changes that might break the client.
        Common version headers: X-API-Version, API-Version, X-Version

        Args:
            response: HTTP response object.
            endpoint: API endpoint for logging context.
        """
        # Check common version headers
        version_headers = ["X-API-Version", "API-Version", "X-Version", "Version"]
        api_version = None

        for header in version_headers:
            if header.lower() in (h.lower() for h in response.headers):
                # Case-insensitive header lookup
                for h, v in response.headers.items():
                    if h.lower() == header.lower():
                        api_version = v
                        break
                if api_version:
                    break

        if api_version:
            # Track version changes
            if self._last_api_version is None:
                self._last_api_version = api_version
                logger.info(
                    "api_version_detected",
                    api_version=api_version,
                    expected_version=EXPECTED_API_VERSION,
                    client_version=CLIENT_VERSION,
                )
            elif api_version != self._last_api_version and not self._version_warning_logged:
                logger.warning(
                    "api_version_changed",
                    previous_version=self._last_api_version,
                    new_version=api_version,
                    expected_version=EXPECTED_API_VERSION,
                    endpoint=endpoint,
                    message="API version changed - monitor for breaking changes",
                )
                self._last_api_version = api_version
                self._version_warning_logged = True

        # Check for deprecation warnings
        deprecation_header = response.headers.get("Deprecation") or response.headers.get("X-Deprecation")
        if deprecation_header:
            logger.warning(
                "api_deprecation_warning",
                deprecation=deprecation_header,
                sunset=response.headers.get("Sunset"),
                endpoint=endpoint,
                message="API endpoint may be deprecated soon",
            )

    def _get_auth_headers(self, method: str, path: str, body: Optional[str] = None) -> dict[str, str]:
        """Generate authentication headers for CLOB API.

        Args:
            method: HTTP method (GET, POST, DELETE).
            path: API path.
            body: Request body (if any).

        Returns:
            Dictionary of headers including authentication and version info.
        """
        timestamp = str(int(time.time() * 1000))
        message = f"{timestamp}{method}{path}"
        if body:
            message += body

        # Get API secret - handle SecretStr
        api_secret = self.settings.broker_api_secret
        if hasattr(api_secret, "get_secret_value"):
            api_secret = api_secret.get_secret_value()

        # Get API key - handle SecretStr
        api_key = self.settings.broker_api_key
        if hasattr(api_key, "get_secret_value"):
            api_key = api_key.get_secret_value()

        # Get passphrase - handle SecretStr
        passphrase = self.settings.broker_api_passphrase
        if hasattr(passphrase, "get_secret_value"):
            passphrase = passphrase.get_secret_value()

        # Create signature
        signature = hmac.new(
            api_secret.encode(),
            message.encode(),
            hashlib.sha256,
        ).hexdigest()

        # Combine auth headers with version headers
        headers = {
            "Authorization": f"Bearer {api_key}",
            "X-PolySignature": signature,
            "X-PolyTimestamp": timestamp,
            "X-PolyPassphrase": passphrase,
            "Content-Type": "application/json",
        }
        headers.update(self._get_version_headers())

        return headers

    def place_order(
        self,
        market_id: str,
        outcome_id: str,
        side: OrderSide,
        size: float,
        price: Optional[float] = None,
        order_type: OrderType = OrderType.LIMIT,
    ) -> dict[str, Any]:
        """Place an order on Polymarket.

        Args:
            market_id: Market ID.
            outcome_id: Outcome ID (CLOB token ID).
            side: Order side (BUY or SELL).
            size: Order size.
            price: Limit price (required for limit orders).
            order_type: Order type (MARKET or LIMIT).

        Returns:
            Order response dictionary.

        Raises:
            OrderRejectedError: If order is rejected.
            ExecutionError: If order placement fails.
            CircuitBreakerOpenError: If circuit breaker is open.
        """
        # Acquire rate limit token before placing order
        self.rate_limiter.acquire(tokens=1, blocking=True)
        return self._call_with_circuit_breaker(
            self._place_order_impl, market_id, outcome_id, side, size, price, order_type
        )

    @retry_api_call(max_attempts=3, min_wait=1.0, max_wait=10.0)
    def _place_order_impl(
        self,
        market_id: str,
        outcome_id: str,
        side: OrderSide,
        size: float,
        price: Optional[float] = None,
        order_type: OrderType = OrderType.LIMIT,
    ) -> dict[str, Any]:
        """Internal implementation of place_order (with retry logic)."""
        if order_type == OrderType.LIMIT and price is None:
            raise ExecutionError("Price is required for limit orders")

        path = "/order"
        body = {
            "market": market_id,
            "asset": outcome_id,
            "side": "BUY" if side == OrderSide.BUY else "SELL",
            "size": str(size),
        }

        if order_type == OrderType.LIMIT:
            body["price"] = str(price)

        import json as json_lib

        body_str = json_lib.dumps(body)

        try:
            headers = self._get_auth_headers("POST", path, body_str)
            # Use order placement timeout (faster than default)
            timeout = self.TIMEOUTS.get("order_placement", self.timeout)
            response = self.client.post(
                f"{self.base_url}{path}",
                json=body,
                headers=headers,
                timeout=timeout,
            )

            log_external_api_call(
                logger,
                method="POST",
                url=f"{self.base_url}{path}",
                status_code=response.status_code,
                market_id=market_id,
                outcome_id=outcome_id,
            )

            # Check API version for compatibility monitoring
            self._check_api_version(response, path)

            if response.status_code in (200, 201):
                return response.json()
            elif response.status_code == 400:
                error_msg = response.json().get("message", "Order rejected")
                raise OrderRejectedError(f"Order rejected: {error_msg}")
            elif response.status_code in (401, 403):
                # Auth errors should NOT be retried - they're permanent
                from polytrader.core.exceptions import AuthenticationError
                raise AuthenticationError(f"Authentication failed: {response.status_code} - {response.text}")
            else:
                raise ExecutionError(f"Failed to place order: {response.status_code} - {response.text}")

        except httpx.TimeoutException as e:
            logger.error("order_placement_timeout", endpoint=path, timeout=timeout, error=str(e))

            # CRITICAL: On timeout, the order may have been placed successfully
            # The broker may have received and processed the order, but the response
            # didn't make it back to us. We must check if the order exists before
            # assuming failure, to prevent "phantom orders" (orders on broker that
            # we don't know about) or duplicate orders on retry.
            try:
                logger.warning(
                    "checking_for_phantom_order_after_timeout",
                    market_id=market_id,
                    outcome_id=outcome_id,
                    side=side.name,
                    size=size,
                )

                # Query recent orders for this market to find potential phantom
                # Use a short timeout for this check
                recent_orders = self._get_recent_orders_for_market(
                    market_id=market_id,
                    limit=10,
                    timeout_seconds=5.0,
                )

                # Look for an order matching our request
                for order in recent_orders:
                    order_side = order.get("side", "").upper()
                    order_size = float(order.get("size", 0))
                    order_outcome = order.get("outcome_id", "") or order.get("outcomeId", "")
                    order_status = order.get("status", "").upper()

                    # Match by side, size, outcome, and recent status
                    if (
                        order_side == side.name.upper()
                        and abs(order_size - size) < 0.01  # Allow small float diff
                        and order_outcome == outcome_id
                        and order_status in ("OPEN", "FILLED", "PARTIALLY_FILLED")
                    ):
                        logger.warning(
                            "phantom_order_detected_after_timeout",
                            order_id=order.get("orderId") or order.get("id"),
                            market_id=market_id,
                            status=order_status,
                            message="Order was placed despite timeout - returning existing order",
                        )
                        return order

                # No matching order found - safe to report timeout
                logger.info(
                    "no_phantom_order_found",
                    market_id=market_id,
                    message="Order not found on broker - timeout was genuine failure",
                )

            except Exception as check_error:
                logger.error(
                    "phantom_order_check_failed",
                    error=str(check_error),
                    message="Could not verify order status after timeout - assuming failure",
                )

            raise BrokerTimeoutError(f"Order placement timed out after {timeout}s: {e}") from e
        except httpx.RequestError as e:
            logger.error("api_request_failed", endpoint=path, error=str(e))
            raise BrokerConnectionError(f"Failed to connect to CLOB API: {e}") from e

    def get_order(self, order_id: str) -> dict[str, Any]:
        """Get order status from broker.

        Args:
            order_id: Order ID to query.

        Returns:
            Order data dictionary with status, filled quantity, etc.

        Raises:
            DataError: If request fails.
            DataNotFoundError: If order not found.
            CircuitBreakerOpenError: If circuit breaker is open.
        """
        # Acquire rate limit token before querying order
        self.rate_limiter.acquire(tokens=1, blocking=True)
        return self._call_with_circuit_breaker(self._get_order_impl, order_id)

    @retry_api_call(max_attempts=3, min_wait=1.0, max_wait=10.0)
    def _get_order_impl(self, order_id: str) -> dict[str, Any]:
        """Internal implementation of get_order (with retry logic)."""
        from polytrader.core.exceptions import DataNotFoundError

        path = f"/order/{order_id}"

        try:
            headers = self._get_auth_headers("GET", path)
            response = self.client.get(
                f"{self.base_url}{path}",
                headers=headers,
            )

            log_external_api_call(
                logger,
                method="GET",
                url=f"{self.base_url}{path}",
                status_code=response.status_code,
                order_id=order_id,
            )

            # Check API version for compatibility monitoring
            self._check_api_version(response, path)

            if response.status_code == 200:
                return response.json()
            elif response.status_code == 404:
                raise DataNotFoundError(f"Order not found: {order_id}")
            else:
                raise DataError(f"Failed to get order: {response.status_code} - {response.text}")

        except httpx.RequestError as e:
            logger.error("api_request_failed", endpoint=path, error=str(e))
            raise BrokerConnectionError(f"Failed to connect to CLOB API: {e}") from e

    def _get_recent_orders_for_market(
        self,
        market_id: str,
        limit: int = 10,
        timeout_seconds: float = 5.0,
    ) -> list[dict[str, Any]]:
        """Get recent orders for a market with a custom timeout.

        Used for phantom order detection after timeout.

        Args:
            market_id: Market ID to query.
            limit: Maximum number of orders to return.
            timeout_seconds: Timeout for this specific request.

        Returns:
            List of order dictionaries.
        """
        path = "/orders"
        params: dict[str, Any] = {
            "market": market_id,
            "limit": limit,
        }

        try:
            headers = self._get_auth_headers("GET", path)
            response = self.client.get(
                f"{self.base_url}{path}",
                params=params,
                headers=headers,
                timeout=timeout_seconds,
            )

            if response.status_code == 200:
                return response.json()
            else:
                logger.warning(
                    "get_recent_orders_failed",
                    status_code=response.status_code,
                    market_id=market_id,
                )
                return []

        except Exception as e:
            logger.warning(
                "get_recent_orders_error",
                error=str(e),
                market_id=market_id,
            )
            return []

    def list_orders(
        self,
        status: Optional[str] = None,
        limit: int = 100,
        market_id: Optional[str] = None,
    ) -> list[dict[str, Any]]:
        """List orders, optionally filtered by status.

        Args:
            status: Filter by order status (e.g., "OPEN", "FILLED", "CANCELLED").
            limit: Maximum number of orders to return.
            market_id: Filter by market ID (optional).

        Returns:
            List of order dictionaries.

        Raises:
            DataError: If request fails.
            CircuitBreakerOpenError: If circuit breaker is open.
        """
        return self._call_with_circuit_breaker(self._list_orders_impl, status, limit, market_id)

    @retry_api_call(max_attempts=3, min_wait=1.0, max_wait=10.0)
    def _list_orders_impl(
        self,
        status: Optional[str] = None,
        limit: int = 100,
        market_id: Optional[str] = None,
    ) -> list[dict[str, Any]]:
        """Internal implementation of list_orders (with retry logic)."""
        path = "/orders"
        params: dict[str, Any] = {}
        if status:
            params["status"] = status
        if limit:
            params["limit"] = limit
        if market_id:
            params["market"] = market_id

        query_string = "&".join([f"{k}={v}" for k, v in params.items()])
        if query_string:
            path = f"{path}?{query_string}"

        try:
            headers = self._get_auth_headers("GET", path)
            response = self.client.get(
                f"{self.base_url}{path}",
                headers=headers,
            )

            log_external_api_call(
                logger,
                method="GET",
                url=f"{self.base_url}{path}",
                status_code=response.status_code,
            )

            # Check API version for compatibility monitoring
            self._check_api_version(response, path)

            if response.status_code == 200:
                data = response.json()
                return data if isinstance(data, list) else data.get("orders", [])
            else:
                raise DataError(f"Failed to list orders: {response.status_code} - {response.text}")

        except httpx.RequestError as e:
            logger.error("api_request_failed", endpoint=path, error=str(e))
            raise BrokerConnectionError(f"Failed to connect to CLOB API: {e}") from e

    def cancel_order(self, order_id: str) -> dict[str, Any]:
        """Cancel an order.

        Args:
            order_id: Order ID to cancel.

        Returns:
            Cancellation response dictionary.

        Raises:
            ExecutionError: If cancellation fails.
            CircuitBreakerOpenError: If circuit breaker is open.
        """
        # Acquire rate limit token before cancelling order
        self.rate_limiter.acquire(tokens=1, blocking=True)
        return self._call_with_circuit_breaker(self._cancel_order_impl, order_id)

    @retry_api_call(max_attempts=3, min_wait=1.0, max_wait=10.0)
    def _cancel_order_impl(self, order_id: str) -> dict[str, Any]:
        """Internal implementation of cancel_order (with retry logic)."""
        path = f"/order/{order_id}"

        try:
            headers = self._get_auth_headers("DELETE", path)
            # Use order cancel timeout (fast operation)
            timeout = self.TIMEOUTS.get("order_cancel", self.timeout)
            response = self.client.delete(
                f"{self.base_url}{path}",
                headers=headers,
                timeout=timeout,
            )

            log_external_api_call(
                logger,
                method="DELETE",
                url=f"{self.base_url}{path}",
                status_code=response.status_code,
                order_id=order_id,
            )

            # Check API version for compatibility monitoring
            self._check_api_version(response, path)

            if response.status_code == 200:
                return response.json()
            else:
                raise ExecutionError(f"Failed to cancel order: {response.status_code} - {response.text}")

        except httpx.TimeoutException as e:
            logger.error("order_cancel_timeout", endpoint=path, timeout=timeout, error=str(e))
            raise BrokerTimeoutError(f"Order cancel timed out after {timeout}s: {e}") from e
        except httpx.RequestError as e:
            logger.error("api_request_failed", endpoint=path, error=str(e))
            raise BrokerConnectionError(f"Failed to connect to CLOB API: {e}") from e

    def get_orderbook(self, market_id: str, outcome_id: str) -> Optional[OrderbookSnapshot]:
        """Get orderbook snapshot for a market outcome.

        Args:
            market_id: Market ID.
            outcome_id: Outcome ID (CLOB token ID).

        Returns:
            OrderbookSnapshot object, or None if no order book exists (404).
        """
        self.rate_limiter.acquire(tokens=1, blocking=True)
        return self._call_with_circuit_breaker(self._get_orderbook_impl, market_id, outcome_id)

    @retry_api_call(max_attempts=3, min_wait=1.0, max_wait=10.0)
    def _get_orderbook_impl(self, market_id: str, outcome_id: str) -> Optional[OrderbookSnapshot]:
        """Get orderbook for a market outcome. Returns None on 404 (no book)."""
        # CLOB API expects token_id (snake_case) per docs.polymarket.com/api-reference/orderbook/get-order-book-summary
        path = f"/book?token_id={outcome_id}"

        try:
            response = self.client.get(
                f"{self.base_url}{path}",
                headers=self._get_version_headers(),
            )

            log_external_api_call(
                logger,
                method="GET",
                url=f"{self.base_url}{path}",
                status_code=response.status_code,
            )

            # Check API version for compatibility monitoring
            self._check_api_version(response, path)

            if response.status_code == 200:
                data = response.json()
                return self._parse_orderbook(data, market_id, outcome_id)
            elif response.status_code == 404:
                logger.info(
                    "orderbook_not_found",
                    token_id=outcome_id[:24] + "..." if len(str(outcome_id)) > 24 else outcome_id,
                    market_id=market_id,
                )
                return None
            else:
                raise ExecutionError(f"Failed to get orderbook: {response.status_code} - {response.text}")

        except httpx.RequestError as e:
            logger.error("api_request_failed", endpoint=path, error=str(e))
            raise BrokerConnectionError(f"Failed to connect to CLOB API: {e}") from e

    def get_price(self, market_id: str, outcome_id: str) -> dict[str, Any]:
        """Get current price for a market outcome.

        Args:
            market_id: Market ID.
            outcome_id: Outcome ID (CLOB token ID).

        Returns:
            Price data dictionary.

        Raises:
            DataError: If request fails.
            CircuitBreakerOpenError: If circuit breaker is open.
        """
        return self._call_with_circuit_breaker(self._get_price_impl, market_id, outcome_id)

    @retry_api_call(max_attempts=3, min_wait=1.0, max_wait=10.0)
    def _get_price_impl(self, market_id: str, outcome_id: str) -> dict[str, Any]:
        """Get current price for a market outcome.

        Args:
            market_id: Market ID.
            outcome_id: Outcome ID (CLOB token ID).

        Returns:
            Price data dictionary.

        Raises:
            DataError: If request fails.
        """
        path = f"/price?market={market_id}&asset={outcome_id}"

        try:
            response = self.client.get(
                f"{self.base_url}{path}",
                headers=self._get_version_headers(),
            )

            log_external_api_call(
                logger,
                method="GET",
                url=f"{self.base_url}{path}",
                status_code=response.status_code,
            )

            # Check API version for compatibility monitoring
            self._check_api_version(response, path)

            if response.status_code == 200:
                return response.json()
            else:
                raise ExecutionError(f"Failed to get price: {response.status_code} - {response.text}")

        except httpx.RequestError as e:
            logger.error("api_request_failed", endpoint=path, error=str(e))
            raise BrokerConnectionError(f"Failed to connect to CLOB API: {e}") from e

    @retry_api_call(max_attempts=3, min_wait=1.0, max_wait=10.0)
    def get_midpoint(self, market_id: str, outcome_id: str) -> float:
        """Get midpoint price for a market outcome.

        Args:
            market_id: Market ID.
            outcome_id: Outcome ID (CLOB token ID).

        Returns:
            Midpoint price.

        Raises:
            DataError: If request fails.
        """
        path = f"/midpoint?market={market_id}&asset={outcome_id}"

        try:
            response = self.client.get(
                f"{self.base_url}{path}",
                headers=self._get_version_headers(),
            )

            log_external_api_call(
                logger,
                method="GET",
                url=f"{self.base_url}{path}",
                status_code=response.status_code,
            )

            # Check API version for compatibility monitoring
            self._check_api_version(response, path)

            if response.status_code == 200:
                data = response.json()
                return float(data.get("midpoint", 0))
            else:
                raise ExecutionError(f"Failed to get midpoint: {response.status_code} - {response.text}")

        except httpx.RequestError as e:
            logger.error("api_request_failed", endpoint=path, error=str(e))
            raise BrokerConnectionError(f"Failed to connect to CLOB API: {e}") from e

    def _parse_orderbook(self, data: dict[str, Any], market_id: str, outcome_id: str) -> OrderbookSnapshot:
        """Parse orderbook data into OrderbookSnapshot model.

        Args:
            data: Orderbook data from API.
            market_id: Market ID.
            outcome_id: Outcome ID.

        Returns:
            OrderbookSnapshot model.
        """
        from decimal import Decimal, InvalidOperation

        bids = data.get("bids", [])
        asks = data.get("asks", [])

        # Validate bid/ask entries - handles both formats:
        # - dict format: {"price": "0.5", "size": "100"} (current API)
        # - list format: ["0.5", "100"] or [0.5, 100] (legacy)
        def _parse_level(level) -> tuple[Optional[Decimal], Optional[Decimal]]:
            """Parse a price/size level, returning (None, None) on invalid data."""
            try:
                if isinstance(level, dict):
                    # Dict format: {"price": "...", "size": "..."}
                    price = level.get("price")
                    size = level.get("size")
                    if price is None or size is None:
                        return None, None
                    return Decimal(str(price)), Decimal(str(size))
                elif isinstance(level, (list, tuple)) and len(level) >= 2:
                    # List format: [price, size]
                    return Decimal(str(level[0])), Decimal(str(level[1]))
                else:
                    return None, None
            except (InvalidOperation, ValueError, TypeError):
                return None, None

        # Parse all levels, filtering out invalid entries
        parsed_bids = [
            {"price": p, "size": s}
            for b in bids
            for p, s in [_parse_level(b)]
            if p is not None
        ]
        parsed_asks = [
            {"price": p, "size": s}
            for a in asks
            for p, s in [_parse_level(a)]
            if p is not None
        ]

        # Sort bids descending (best/highest first), asks ascending (best/lowest first).
        # The CLOB API returns bids ascending and asks descending (worst-first),
        # which is the opposite of standard orderbook convention.
        parsed_bids.sort(key=lambda x: x["price"], reverse=True)
        parsed_asks.sort(key=lambda x: x["price"])

        best_bid_price = parsed_bids[0]["price"] if parsed_bids else None
        best_bid_size = parsed_bids[0]["size"] if parsed_bids else None
        best_ask_price = parsed_asks[0]["price"] if parsed_asks else None
        best_ask_size = parsed_asks[0]["size"] if parsed_asks else None

        midpoint = None
        spread = None

        if best_bid_price and best_ask_price:
            midpoint = (best_bid_price + best_ask_price) / Decimal("2")
            spread = best_ask_price - best_bid_price

        return OrderbookSnapshot(
            market_id=market_id,
            outcome_id=outcome_id,
            best_bid_price=best_bid_price,
            best_bid_size=best_bid_size,
            best_ask_price=best_ask_price,
            best_ask_size=best_ask_size,
            midpoint=midpoint,
            spread=spread,
            bids=[
                {"price": str(lvl["price"]), "size": str(lvl["size"])}
                for lvl in parsed_bids
            ],
            asks=[
                {"price": str(lvl["price"]), "size": str(lvl["size"])}
                for lvl in parsed_asks
            ],
        )

    @retry_api_call(max_attempts=3, min_wait=1.0, max_wait=10.0)
    def get_price_history(
        self,
        token_id: str,
        market_id: Optional[str] = None,
        start_ts: Optional[int] = None,
        end_ts: Optional[int] = None,
        interval: Optional[str] = "1h",
        fidelity: Optional[int] = None,
    ) -> list[dict[str, Any]]:
        """Get historical price data for a token.

        This endpoint is public and works even from geo-restricted regions.
        Perfect for building historical datasets and backtesting.

        **IMPORTANT — mutually exclusive parameters:**
        `interval` and `startTs`/`endTs` are mutually exclusive. When start_ts/end_ts
        are provided, interval is omitted from the request. When only interval is given,
        the API returns data for the most recent window of that duration.

        Only returns data for open/active markets. Resolved markets always return empty.

        Args:
            token_id: CLOB token ID (outcome identifier). Passed as the `market` param.
            market_id: DEPRECATED/UNUSED. Kept for backward compatibility.
            start_ts: Start timestamp in Unix seconds. Mutually exclusive with interval.
            end_ts: End timestamp in Unix seconds. Mutually exclusive with interval.
            interval: Time window ('1h', '6h', '1d', '1w', 'max').
                Only used when start_ts/end_ts are NOT provided.
            fidelity: Bar resolution in minutes (default: 1). Use 5 or 60 for large ranges
                to avoid empty responses from the resolution limit.

        Returns:
            List of price history entries: [{'t': unix_ts, 'p': float}, ...]

        Raises:
            DataError: If request fails.

        References:
            Official API Docs: https://docs.polymarket.com/developers/CLOB/timeseries
        """
        # `market` is the documented required parameter name for the CLOB token ID.
        # `interval` and startTs/endTs are mutually exclusive — omit interval when
        # a time range is specified, otherwise the range is silently ignored.
        params: dict[str, Any] = {"market": token_id}

        if start_ts is not None and end_ts is not None:
            params["startTs"] = start_ts
            params["endTs"] = end_ts
        elif interval:
            params["interval"] = interval

        if fidelity:
            params["fidelity"] = fidelity

        try:
            response = self.client.get(
                f"{self.base_url}/prices-history",
                params=params,
                headers=self._get_version_headers(),
            )

            log_external_api_call(
                logger,
                method="GET",
                url=f"{self.base_url}/prices-history",
                status_code=response.status_code,
                token_id=token_id,
                mode="range" if (start_ts is not None and end_ts is not None) else f"interval={interval}",
            )

            # Check API version for compatibility monitoring
            self._check_api_version(response, "/prices-history")

            if response.status_code == 200:
                data = response.json()
                # API returns {"history": [...]} or just a list
                if isinstance(data, dict):
                    return data.get("history", [])
                return data if isinstance(data, list) else []
            else:
                raise DataError(f"Failed to get price history: {response.status_code} - {response.text}")

        except httpx.RequestError as e:
            logger.error("api_request_failed", endpoint="/prices-history", error=str(e))
            raise BrokerConnectionError(f"Failed to connect to CLOB API: {e}") from e

    async def get_price_history_async(
        self,
        token_id: str,
        start_ts: Optional[int] = None,
        end_ts: Optional[int] = None,
        interval: Optional[str] = "1h",
        fidelity: Optional[int] = None,
    ) -> list[dict[str, Any]]:
        """Async wrapper for get_price_history via thread pool.

        Same parameters and return value as get_price_history().
        Uses asyncio.to_thread to avoid blocking the event loop.
        """
        return await asyncio.to_thread(
            self.get_price_history,
            token_id=token_id,
            start_ts=start_ts,
            end_ts=end_ts,
            interval=interval,
            fidelity=fidelity,
        )

    def get_market_trades(
        self,
        condition_id: Optional[str] = None,
        token_id: Optional[str] = None,
        limit: int = 100,
        offset: int = 0,
        status: Optional[str] = None,
    ) -> list[dict[str, Any]]:
        """Get historical trades for a market from CLOB API.

        Fetches historical trades that can be used to build OHLCV data.
        Per CLOB API documentation, trades can be filtered by condition ID or token ID.

        Args:
            condition_id: Market condition ID (optional, filters by market).
            token_id: CLOB token ID (optional, filters by specific outcome).
            limit: Maximum number of results (default: 100).
            offset: Pagination offset (default: 0).
            status: Trade status filter (CONFIRMED, MINED, MATCHED, etc.) (optional).

        Returns:
            List of trade dictionaries with fields:
            - market_order_id: Order ID
            - match_time: Timestamp of trade
            - bucket_index: Index for multi-transaction trades
            - price: Trade price
            - size: Trade size
            - side: BUY or SELL
            - status: Trade status
            - condition_id: Market condition ID
            - asset_id: Token ID

        Raises:
            DataError: If request fails.
            CircuitBreakerOpenError: If circuit breaker is open.

        References:
            Official API Docs: https://docs.polymarket.com/developers/CLOB/trades/trades
        """
        return self._call_with_circuit_breaker(
            self._get_market_trades_impl, condition_id, token_id, limit, offset, status
        )

    @retry_api_call(max_attempts=3, min_wait=1.0, max_wait=10.0)
    def _get_market_trades_impl(
        self,
        condition_id: Optional[str] = None,
        token_id: Optional[str] = None,
        limit: int = 100,
        offset: int = 0,
        status: Optional[str] = None,
    ) -> list[dict[str, Any]]:
        """Internal implementation of get_market_trades (with retry logic).
        
        Note: Per CLOB API docs, this endpoint requires L2 authentication.
        Endpoint: GET /data/trades
        """
        params: dict[str, Any] = {
            "limit": limit,
            "offset": offset,
        }

        # Per CLOB API docs: /data/trades endpoint
        # Parameters: market (condition ID), limit, offset, before, after
        if condition_id:
            params["market"] = condition_id  # API uses 'market' parameter for condition ID
        if token_id:
            # Note: token_id filtering may not be directly supported
            params["tokenId"] = token_id
        if status:
            params["status"] = status

        # Build path - per docs: /data/trades (requires L2 auth)
        path = "/data/trades"
        
        # Get auth headers if available, always include version headers
        headers = self._get_version_headers()
        try:
            api_key = self.settings.broker_api_key
            if hasattr(api_key, "get_secret_value"):
                api_key = api_key.get_secret_value()
            if api_key:
                headers.update(self._get_auth_headers("GET", path))
            else:
                logger.debug("no_auth_available_for_trades", endpoint=path)
        except Exception as e:
            # If auth not available, log but continue (will fail with 401)
            logger.debug("auth_error_for_trades", endpoint=path, error=str(e))

        try:
            response = self.client.get(f"{self.base_url}{path}", params=params, headers=headers)

            log_external_api_call(
                logger,
                method="GET",
                url=f"{self.base_url}{path}",
                status_code=response.status_code,
                condition_id=condition_id,
                token_id=token_id,
                limit=limit,
                offset=offset,
            )

            # Check API version for compatibility monitoring
            self._check_api_version(response, path)

            if response.status_code == 200:
                data = response.json()
                # API may return {"data": [...]} or directly as a list
                if isinstance(data, dict):
                    return data.get("data", data.get("trades", []))
                return data if isinstance(data, list) else []
            elif response.status_code == 401:
                # Authentication required
                logger.warning(
                    "trades_endpoint_requires_auth",
                    endpoint=path,
                    message="CLOB /data/trades requires L2 authentication",
                )
                raise DataError("CLOB trades endpoint requires authentication (L2 header)")
            else:
                raise DataError(f"Failed to get trades: {response.status_code} - {response.text}")

        except httpx.RequestError as e:
            logger.error("api_request_failed", endpoint=path, error=str(e))
            raise BrokerConnectionError(f"Failed to connect to CLOB API: {e}") from e

    # =========================================================================
    # ASYNC METHODS - High-performance async versions for latency-critical ops
    # =========================================================================
    # Use these methods in async contexts for better performance:
    #   - place_order_async() instead of place_order()
    #   - get_orderbook_async() instead of get_orderbook()
    #   - cancel_order_async() instead of cancel_order()
    # =========================================================================

    async def _get_async_client(self) -> httpx.AsyncClient:
        """Get or create the async HTTP client (lazy initialization)."""
        if self._async_client is None:
            # Enable HTTP/2 to appear more browser-like
            self._async_client = httpx.AsyncClient(
                timeout=self.timeout,
                limits=self._async_limits,
                http2=True,
            )
        return self._async_client

    async def place_order_async(
        self,
        market_id: str,
        outcome_id: str,
        side: OrderSide,
        size: float,
        price: Optional[float] = None,
        order_type: OrderType = OrderType.LIMIT,
    ) -> dict[str, Any]:
        """Async version of place_order - use for better latency.

        Args:
            market_id: Market ID.
            outcome_id: Outcome/asset ID.
            side: BUY or SELL.
            size: Order size in shares.
            price: Limit price (required for limit orders).
            order_type: Order type (LIMIT or MARKET).

        Returns:
            Order response dictionary.

        Raises:
            OrderRejectedError: If order is rejected.
            ExecutionError: If order placement fails.
        """
        if order_type == OrderType.LIMIT and price is None:
            raise ExecutionError("Price is required for limit orders")

        path = "/order"
        body = {
            "market": market_id,
            "asset": outcome_id,
            "side": "BUY" if side == OrderSide.BUY else "SELL",
            "size": str(size),
        }

        if order_type == OrderType.LIMIT:
            body["price"] = str(price)

        import json as json_lib
        body_str = json_lib.dumps(body)

        # Rate limit
        self.rate_limiter.acquire()

        try:
            client = await self._get_async_client()
            headers = self._get_auth_headers("POST", path, body_str)
            timeout = self.TIMEOUTS.get("order_placement", self.timeout)

            response = await client.post(
                f"{self.base_url}{path}",
                json=body,
                headers=headers,
                timeout=timeout,
            )

            log_external_api_call(
                logger,
                method="POST",
                url=f"{self.base_url}{path}",
                status_code=response.status_code,
                market_id=market_id,
                outcome_id=outcome_id,
            )

            if response.status_code in (200, 201):
                return response.json()
            elif response.status_code == 400:
                error_msg = response.json().get("message", "Order rejected")
                raise OrderRejectedError(f"Order rejected: {error_msg}")
            elif response.status_code in (401, 403):
                from polytrader.core.exceptions import AuthenticationError
                raise AuthenticationError(f"Authentication failed: {response.status_code}")
            else:
                raise ExecutionError(f"Failed to place order: {response.status_code}")

        except httpx.TimeoutException as e:
            logger.error("async_order_placement_timeout", endpoint=path, error=str(e))
            raise BrokerTimeoutError(f"Async order placement timed out: {e}") from e
        except httpx.RequestError as e:
            logger.error("async_api_request_failed", endpoint=path, error=str(e))
            raise BrokerConnectionError(f"Failed to connect to CLOB API: {e}") from e

    async def get_orderbook_async(
        self,
        market_id: str,
        outcome_id: str,
    ) -> OrderbookSnapshot:
        """Async version of get_orderbook - use for better latency.

        Args:
            market_id: Market ID.
            outcome_id: Outcome ID.

        Returns:
            OrderbookSnapshot with bids and asks.
        """
        path = f"/book"
        params = {"token_id": outcome_id}

        # Rate limit
        self.rate_limiter.acquire()

        try:
            client = await self._get_async_client()
            headers = self._get_version_headers()
            timeout = self.TIMEOUTS.get("orderbook", self.timeout)

            response = await client.get(
                f"{self.base_url}{path}",
                params=params,
                headers=headers,
                timeout=timeout,
            )

            log_external_api_call(
                logger,
                method="GET",
                url=f"{self.base_url}{path}",
                status_code=response.status_code,
                market_id=market_id,
            )

            if response.status_code != 200:
                raise DataError(f"Failed to get orderbook: {response.status_code}")

            data = response.json()
            return self._parse_orderbook(data, market_id, outcome_id)

        except httpx.TimeoutException as e:
            logger.error("async_orderbook_timeout", endpoint=path, error=str(e))
            raise BrokerTimeoutError(f"Async orderbook request timed out: {e}") from e
        except httpx.RequestError as e:
            logger.error("async_api_request_failed", endpoint=path, error=str(e))
            raise BrokerConnectionError(f"Failed to connect to CLOB API: {e}") from e

    async def cancel_order_async(self, order_id: str) -> dict[str, Any]:
        """Async version of cancel_order - use for better latency.

        Args:
            order_id: Order ID to cancel.

        Returns:
            Cancel response dictionary.
        """
        path = f"/order/{order_id}"

        # Rate limit
        self.rate_limiter.acquire()

        try:
            client = await self._get_async_client()
            headers = self._get_auth_headers("DELETE", path)
            timeout = self.TIMEOUTS.get("order_cancel", self.timeout)

            response = await client.delete(
                f"{self.base_url}{path}",
                headers=headers,
                timeout=timeout,
            )

            log_external_api_call(
                logger,
                method="DELETE",
                url=f"{self.base_url}{path}",
                status_code=response.status_code,
                order_id=order_id,
            )

            if response.status_code in (200, 204):
                return {"status": "cancelled", "order_id": order_id}
            elif response.status_code == 404:
                raise DataNotFoundError(f"Order not found: {order_id}")
            else:
                raise ExecutionError(f"Failed to cancel order: {response.status_code}")

        except httpx.TimeoutException as e:
            logger.error("async_cancel_timeout", endpoint=path, error=str(e))
            raise BrokerTimeoutError(f"Async cancel timed out: {e}") from e
        except httpx.RequestError as e:
            logger.error("async_api_request_failed", endpoint=path, error=str(e))
            raise BrokerConnectionError(f"Failed to connect to CLOB API: {e}") from e

    async def close_async(self) -> None:
        """Close async HTTP client connection."""
        if self._async_client is not None:
            await self._async_client.aclose()
            self._async_client = None

    def close(self) -> None:
        """Close HTTP client connection."""
        self.client.close()
        # Note: async client should be closed with close_async() in async context

    def __enter__(self) -> "CLOBClient":
        """Context manager entry."""
        return self

    def __exit__(self, exc_type, exc_val, exc_tb) -> None:
        """Context manager exit."""
        self.close()

    async def __aenter__(self) -> "CLOBClient":
        """Async context manager entry."""
        await self._get_async_client()
        return self

    async def __aexit__(self, exc_type, exc_val, exc_tb) -> None:
        """Async context manager exit."""
        await self.close_async()
