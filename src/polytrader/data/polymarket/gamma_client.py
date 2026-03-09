"""
Gamma API client for Polymarket market discovery.

The Gamma API provides market metadata, categories, outcomes, and resolution information.
"""

from __future__ import annotations

import logging
import random
import time
from typing import Any, Optional

import httpx
from cachetools import TTLCache

from polytrader.core.cache import get_cache
from polytrader.core.circuit_breaker import get_circuit_breaker, CircuitBreakerConfig, CircuitBreakerOpenError
from polytrader.core.config import get_settings
from polytrader.core.exceptions import BrokerConnectionError, DataError, DataNotFoundError
from polytrader.core.logging import get_logger, log_external_api_call
from polytrader.core.models_polymarket import Market, MarketStatus, MarketType, Outcome
from polytrader.core.rate_limiter import get_rate_limiter
from polytrader.core.retry import retry_api_call

logger = get_logger(__name__)

# Pool of realistic browser User-Agents to rotate between
# Helps avoid bot detection by varying request fingerprints
BROWSER_USER_AGENTS = [
    # Chrome on Windows
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/119.0.0.0 Safari/537.36",
    # Chrome on macOS
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
    # Firefox on Windows
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64; rv:121.0) Gecko/20100101 Firefox/121.0",
    # Firefox on macOS
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10.15; rv:121.0) Gecko/20100101 Firefox/121.0",
    # Safari on macOS
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.1 Safari/605.1.15",
    # Edge on Windows
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36 Edg/120.0.0.0",
]

# Request delay range (seconds) to avoid bot detection patterns
# Adding jitter makes traffic patterns less predictable
REQUEST_DELAY_MIN = 0.1  # 100ms
REQUEST_DELAY_MAX = 0.3  # 300ms


def _get_random_user_agent() -> str:
    """Get a random User-Agent from the pool."""
    return random.choice(BROWSER_USER_AGENTS)


# Polymarket event tag slug → internal category mapping.
# Tags come from the Gamma /events endpoint as [{"label": "...", "slug": "..."}].
# Our internal categories: crypto, politics, sports, entertainment, business, science, weather, health.
_TAG_SLUG_TO_CATEGORY: dict[str, str] = {
    # Crypto
    "crypto": "crypto", "nfts": "crypto", "floor-prices": "crypto",
    "prices": "crypto", "airdrops": "crypto", "stablecoins": "crypto",
    "market-caps": "crypto", "exchanges": "crypto", "exploits": "crypto",
    "friend-tech": "crypto",
    # Politics
    "politics": "politics", "elections": "politics", "trump": "politics",
    "biden": "politics", "us-politics": "politics", "global-politics": "politics",
    "courts": "politics", "bills-and-legislation": "politics",
    "middle-east": "politics", "polls": "politics", "geopolitics": "politics",
    # Sports
    "sports": "sports", "basketball": "sports", "football": "sports",
    "soccer": "sports", "baseball": "sports", "hockey": "sports",
    "golf": "sports", "tennis": "sports", "cricket": "sports",
    "boxing-mma": "sports", "esports": "sports", "racing": "sports",
    "chess": "sports", "poker": "sports", "biking": "sports",
    "olympics": "sports", "nba": "sports", "nfl": "sports", "mlb": "sports",
    # Entertainment
    "pop-culture": "entertainment", "art": "entertainment",
    "celebrities": "entertainment", "film-and-tv": "entertainment",
    "music": "entertainment", "twitter": "entertainment",
    "entertainment": "entertainment",
    # Business / Economics
    "business": "business", "finance": "business", "economy": "business",
    "inflation": "business", "fed-interest-rates": "business",
    "commodity-prices": "business", "forex": "business",
    "unemployment": "business", "tech": "business", "billionaires": "business",
    "travel": "business", "oil": "business", "stocks": "business",
    # Science
    "science": "science", "academia": "science", "space": "science",
    "ai": "science", "chat-bots": "science",
    # Weather (distinct from science for insider detection tuning)
    "climate-and-weather": "weather", "weather": "weather",
    # Health
    "coronavirus": "health", "cases": "health",
    "vaccinations": "health", "variants": "health",
}


def map_tags_to_category(tags: list[dict[str, str]] | None) -> str | None:
    """Map Polymarket event tags to internal category.

    Tags are an array of {"label": "...", "slug": "..."} objects at event level.
    First recognized tag slug wins.

    Args:
        tags: List of tag dicts from Gamma API event response.

    Returns:
        Internal category string, or None if no tags match.
    """
    if not tags:
        return None
    for tag in tags:
        slug = tag.get("slug", "").lower()
        if slug in _TAG_SLUG_TO_CATEGORY:
            return _TAG_SLUG_TO_CATEGORY[slug]
    return None


class GammaClient:
    """Client for Polymarket Gamma API (market discovery)."""

    BASE_URL = "https://gamma-api.polymarket.com"

    def __init__(
        self,
        base_url: Optional[str] = None,
        timeout: int = 30,
        http2: bool = True,
        antibot_delay: tuple[float, float] = (REQUEST_DELAY_MIN, REQUEST_DELAY_MAX),
        market_cache_ttl: int = 60,
    ) -> None:
        """Initialize Gamma API client.

        Args:
            base_url: Override base URL (defaults to production).
            timeout: Request timeout in seconds.
            http2: Use HTTP/2 (default True). Set False to avoid requiring httpx[http2]/h2.
            antibot_delay: (min, max) seconds for random delay in get_market(). Reduce for
                high-throughput internal callers where rate limiter alone is sufficient.
            market_cache_ttl: TTL in seconds for the dedicated get_market() cache.
                The global InMemoryCache ignores per-entry TTL, so get_market() uses a
                dedicated TTLCache to support configurable TTL.
        """
        self.base_url = base_url or self.BASE_URL
        self.timeout = timeout
        # Enable HTTP/2 to appear more browser-like (optional; requires httpx[http2]/h2)
        self.client = httpx.Client(timeout=timeout, http2=http2)
        self.cache = get_cache()
        self._antibot_delay = antibot_delay
        # Dedicated market cache — bypasses global cache TTL limitation
        # (InMemoryCache.set() ttl param is stored but never enforced on read)
        self._market_cache: TTLCache = TTLCache(maxsize=500, ttl=market_cache_ttl)
        # Use shared rate limiter to coordinate across all GammaClient instances
        # Reduced from 10 req/s to 5 req/s sustained to avoid bot detection patterns
        # Lower capacity (10 vs 20) prevents bursts that trigger Cloudflare blocking
        self.rate_limiter = get_rate_limiter("gamma_api", rate=5.0, capacity=10)

        # Initialize circuit breaker for Gamma API
        self.circuit_breaker = get_circuit_breaker(
            "gamma_api",
            config=CircuitBreakerConfig(
                failure_threshold=10,
                timeout_seconds=60,
                expected_exception=(BrokerConnectionError, DataError),
            ),
        )

    def _flatten_events_to_markets(
        self, events: list[dict[str, Any]]
    ) -> list[dict[str, Any]]:
        """Flatten event responses to market dicts, injecting category from event tags.

        Polymarket's /events endpoint returns events with nested markets and
        event-level tags. This method extracts each market and sets its category
        from the parent event's tags (if the market doesn't already have one).

        Args:
            events: List of event dicts from Gamma /events endpoint.

        Returns:
            Flat list of market dicts with category populated from event tags.
        """
        markets: list[dict[str, Any]] = []
        for event in events:
            event_category = map_tags_to_category(event.get("tags"))
            event_markets = event.get("markets", [])
            if event_markets:
                for m in event_markets:
                    if event_category and not m.get("category"):
                        m["category"] = event_category
                    markets.append(m)
            else:
                # Event itself is the market (no nested markets array)
                if event_category and not event.get("category"):
                    event["category"] = event_category
                markets.append(event)
        return markets

    def get_markets(
        self,
        status: Optional[str] = None,
        category: Optional[str] = None,
        limit: int = 100,
        offset: int = 0,
    ) -> list[dict[str, Any]]:
        """Fetch list of markets/events with circuit breaker protection.

        Args:
            status: Filter by status ('open', 'closed', 'resolved').
            category: Filter by category slug.
            limit: Maximum number of results.
            offset: Pagination offset.

        Returns:
            List of market dictionaries.

        Raises:
            DataError: If API request fails.
            CircuitBreakerOpenError: If circuit breaker is open.
        """
        try:
            return self.circuit_breaker.call(
                self._get_markets_impl, status, category, limit, offset
            )
        except CircuitBreakerOpenError:
            logger.warning(
                "gamma_api_circuit_breaker_open",
                message="Gamma API circuit breaker is open, using cached data if available",
            )
            raise

    @retry_api_call(max_attempts=5, min_wait=1.0, max_wait=10.0, rate_limit_min_wait=60.0, rate_limit_max_wait=300.0)
    def _get_markets_impl(
        self,
        status: Optional[str] = None,
        category: Optional[str] = None,
        limit: int = 100,
        offset: int = 0,
    ) -> list[dict[str, Any]]:
        """Internal implementation of get_markets (with retry logic)."""
        # Rate limit before API call
        self.rate_limiter.acquire(tokens=1, blocking=True)

        # Add random delay to avoid bot detection patterns
        time.sleep(random.uniform(REQUEST_DELAY_MIN, REQUEST_DELAY_MAX))

        params: dict[str, Any] = {
            "limit": limit,
            "offset": offset,
        }

        if status:
            params["status"] = status
        if category:
            params["category"] = category

        try:
            # Use random User-Agent for each request
            headers = {"User-Agent": _get_random_user_agent()}
            response = self.client.get(f"{self.base_url}/events", params=params, headers=headers)
            log_external_api_call(
                logger,
                method="GET",
                url=f"{self.base_url}/events",
                status_code=response.status_code,
                **params,
            )

            if response.status_code == 200:
                data = response.json()
                events = data if isinstance(data, list) else data.get("data", [])
                return self._flatten_events_to_markets(events)
            elif response.status_code == 404:
                raise DataNotFoundError(f"Markets not found with filters: {params}")
            elif response.status_code == 429:
                # Enhanced logging for rate limit errors
                logger.warning(
                    "gamma_api_rate_limited",
                    endpoint="/events",
                    status=429,
                    response_text=response.text[:200],
                    cf_ray=response.headers.get("cf-ray"),
                    retry_after=response.headers.get("retry-after"),
                )
                raise DataError(f"Failed to fetch markets: {response.status_code} - {response.text}")
            else:
                raise DataError(f"Failed to fetch markets: {response.status_code} - {response.text}")

        except httpx.RequestError as e:
            logger.error("api_request_failed", endpoint="/events", error=str(e))
            raise BrokerConnectionError(f"Failed to connect to Gamma API: {e}") from e

    def get_active_markets(
        self,
        limit: int = 100,
        offset: int = 0,
    ) -> list[dict[str, Any]]:
        """Fetch active (tradeable) markets from /events endpoint.

        Uses /events?active=true&closed=false to get event-level tags for
        category mapping. Markets are flattened from events with category injected.

        Args:
            limit: Maximum number of results.
            offset: Pagination offset.

        Returns:
            List of market dictionaries with category populated from event tags.
        """
        try:
            return self.circuit_breaker.call(
                self._get_active_markets_impl, limit, offset
            )
        except CircuitBreakerOpenError:
            logger.warning(
                "gamma_api_circuit_breaker_open",
                message="Gamma API circuit breaker is open",
            )
            raise

    @retry_api_call(max_attempts=5, min_wait=1.0, max_wait=10.0, rate_limit_min_wait=60.0, rate_limit_max_wait=300.0)
    def _get_active_markets_impl(
        self,
        limit: int = 100,
        offset: int = 0,
    ) -> list[dict[str, Any]]:
        """Internal implementation of get_active_markets."""
        # Rate limit before API call
        self.rate_limiter.acquire(tokens=1, blocking=True)

        # Add random delay to avoid bot detection patterns
        time.sleep(random.uniform(REQUEST_DELAY_MIN, REQUEST_DELAY_MAX))

        params: dict[str, Any] = {
            "active": "true",
            "closed": "false",
            "limit": limit,
            "offset": offset,
        }

        try:
            # Use random User-Agent for each request
            headers = {"User-Agent": _get_random_user_agent()}
            response = self.client.get(f"{self.base_url}/events", params=params, headers=headers)
            log_external_api_call(
                logger,
                method="GET",
                url=f"{self.base_url}/events",
                status_code=response.status_code,
                **params,
            )

            if response.status_code == 200:
                data = response.json()
                events = data if isinstance(data, list) else data.get("data", [])
                return self._flatten_events_to_markets(events)
            elif response.status_code == 404:
                return []
            elif response.status_code == 429:
                # Enhanced logging for rate limit errors
                logger.warning(
                    "gamma_api_rate_limited",
                    endpoint="/events",
                    status=429,
                    response_text=response.text[:200],
                    cf_ray=response.headers.get("cf-ray"),
                    retry_after=response.headers.get("retry-after"),
                )
                raise DataError(f"Failed to fetch active markets: {response.status_code} - {response.text}")
            else:
                raise DataError(f"Failed to fetch active markets: {response.status_code} - {response.text}")

        except httpx.RequestError as e:
            logger.error("api_request_failed", endpoint="/events", error=str(e))
            raise BrokerConnectionError(f"Failed to connect to Gamma API: {e}") from e


    def get_market(self, market_id: str, use_cache: bool = True) -> dict[str, Any]:
        """Fetch market details by ID with caching.

        Uses a dedicated TTLCache (not the global cache) so that the TTL is
        actually enforced per-entry. The global InMemoryCache ignores per-entry TTL.

        Args:
            market_id: Polymarket market ID.
            use_cache: Whether to use cache (default: True).

        Returns:
            Market dictionary with full details.

        Raises:
            DataNotFoundError: If market not found.
            DataError: If API request fails.
        """
        # Check dedicated market cache first
        if use_cache:
            try:
                cached = self._market_cache[market_id]
                logger.debug("market_cache_hit", market_id=market_id)
                return cached
            except KeyError:
                pass

        # Rate limit before API call
        if not self.rate_limiter.acquire(blocking=True):
            logger.warning("rate_limiter_blocked", endpoint="get_market")

        # Add random delay to avoid bot detection patterns
        time.sleep(random.uniform(*self._antibot_delay))

        # Fetch from API
        result = self._get_market_from_api(market_id)

        # Cache the result in dedicated market cache
        if use_cache:
            self._market_cache[market_id] = result

        return result

    @retry_api_call(max_attempts=5, min_wait=1.0, max_wait=10.0, rate_limit_min_wait=60.0, rate_limit_max_wait=300.0)
    def _get_market_from_api(self, market_id: str) -> dict[str, Any]:
        """Internal method to fetch market from API (used by get_market).

        Args:
            market_id: Polymarket market ID.

        Returns:
            Market dictionary.

        Raises:
            DataNotFoundError: If market not found.
            DataError: If API request fails.
        """
        try:
            # Use random User-Agent for each request
            headers = {"User-Agent": _get_random_user_agent()}
            response = self.client.get(f"{self.base_url}/markets/{market_id}", headers=headers)
            log_external_api_call(
                logger,
                method="GET",
                url=f"{self.base_url}/markets/{market_id}",
                status_code=response.status_code,
            )

            if response.status_code == 200:
                return response.json()
            elif response.status_code == 404:
                raise DataNotFoundError(f"Market not found: {market_id}")
            else:
                raise DataError(f"Failed to fetch market: {response.status_code} - {response.text}")

        except httpx.RequestError as e:
            logger.error("api_request_failed", endpoint=f"/markets/{market_id}", error=str(e))
            raise BrokerConnectionError(f"Failed to connect to Gamma API: {e}") from e

    @retry_api_call(max_attempts=5, min_wait=1.0, max_wait=10.0, rate_limit_min_wait=60.0, rate_limit_max_wait=300.0)
    def get_market_outcomes(self, market_id: str) -> list[dict[str, Any]]:
        """Fetch outcomes for a market.

        Outcomes are embedded in the market data, so we fetch the market and extract outcomes.

        Args:
            market_id: Polymarket market ID.

        Returns:
            List of outcome dictionaries.

        Raises:
            DataNotFoundError: If market not found.
            DataError: If API request fails.
        """
        # Rate limit before API call
        self.rate_limiter.acquire(tokens=1, blocking=True)

        # Add random delay to avoid bot detection patterns
        time.sleep(random.uniform(REQUEST_DELAY_MIN, REQUEST_DELAY_MAX))

        try:
            # Get market details (outcomes are embedded)
            # Use random User-Agent for each request
            headers = {"User-Agent": _get_random_user_agent()}
            response = self.client.get(f"{self.base_url}/markets/{market_id}", headers=headers)
            log_external_api_call(
                logger,
                method="GET",
                url=f"{self.base_url}/markets/{market_id}",
                status_code=response.status_code,
            )

            if response.status_code == 200:
                market_data = response.json()
                # Outcomes are embedded in the market data
                outcomes_raw = market_data.get("outcomes", [])
                clob_token_ids_raw = market_data.get("clobTokenIds", [])
                outcome_prices = market_data.get("outcomePrices", [])
                
                # Parse outcomes if it's a JSON string
                import json
                if isinstance(outcomes_raw, str):
                    try:
                        outcomes = json.loads(outcomes_raw)
                    except json.JSONDecodeError:
                        logger.warning("failed_to_parse_outcomes", market_id=market_id)
                        outcomes = []
                elif isinstance(outcomes_raw, list):
                    outcomes = outcomes_raw
                else:
                    outcomes = []
                
                # Ensure outcomes is a list
                if not isinstance(outcomes, list):
                    outcomes = []
                
                # Parse clobTokenIds if it's a JSON string
                if isinstance(clob_token_ids_raw, str):
                    try:
                        clob_token_ids = json.loads(clob_token_ids_raw)
                    except json.JSONDecodeError:
                        logger.warning("failed_to_parse_clob_token_ids", market_id=market_id)
                        clob_token_ids = []
                else:
                    clob_token_ids = clob_token_ids_raw if isinstance(clob_token_ids_raw, list) else []
                
                # Parse outcome_prices if it's a JSON string
                if isinstance(outcome_prices, str):
                    try:
                        outcome_prices = json.loads(outcome_prices)
                    except json.JSONDecodeError:
                        logger.warning("failed_to_parse_outcome_prices", market_id=market_id)
                        outcome_prices = []
                
                # Ensure outcome_prices is a list
                if not isinstance(outcome_prices, list):
                    outcome_prices = []
                
                # Combine outcomes with clobTokenIds and prices
                result = []
                for i, outcome_name in enumerate(outcomes):
                    # Skip if outcome_name is not a valid string (e.g., single character from parsing error)
                    if not isinstance(outcome_name, str) or len(outcome_name.strip()) == 0:
                        continue
                    # Safely parse price
                    price = 0.0
                    if i < len(outcome_prices):
                        try:
                            price_val = outcome_prices[i]
                            # Handle if it's a string representation of a number or list
                            if isinstance(price_val, str):
                                # Remove brackets and parse
                                price_val = price_val.strip('[]').strip()
                                price = float(price_val) if price_val else 0.0
                            elif isinstance(price_val, (int, float)):
                                price = float(price_val)
                            elif isinstance(price_val, list) and len(price_val) > 0:
                                # If it's a list, take first element
                                price = float(price_val[0])
                        except (ValueError, TypeError, IndexError) as e:
                            logger.debug("price_parse_error", index=i, value=price_val, error=str(e))
                            price = 0.0
                    
                    outcome_dict = {
                        "id": f"{market_id}-{i}",  # Generate outcome ID
                        "name": outcome_name,
                        "clobTokenId": clob_token_ids[i] if i < len(clob_token_ids) else None,
                        "price": price,
                    }
                    result.append(outcome_dict)
                
                return result
            elif response.status_code == 404:
                raise DataNotFoundError(f"Market not found: {market_id}")
            else:
                raise DataError(f"Failed to fetch outcomes: {response.status_code} - {response.text}")

        except httpx.RequestError as e:
            logger.error("api_request_failed", endpoint=f"/markets/{market_id}", error=str(e))
            raise BrokerConnectionError(f"Failed to connect to Gamma API: {e}") from e

    def get_market_by_slug(
        self, slug: str, use_cache: bool = True
    ) -> Optional[dict[str, Any]]:
        """Fetch market by slug.

        Uses the slug to look up the market and retrieve its data including
        the numeric ID. This is used for migrating markets that were stored
        with condition_id as their primary key.

        Args:
            slug: The market slug (URL identifier).
            use_cache: Whether to use cache (default: True).

        Returns:
            Market dictionary if found, None otherwise.

        Raises:
            DataError: If API request fails.
        """
        if not slug:
            return None

        # Check cache first
        if use_cache:
            cache_key = f"gamma:market:slug:{slug}"
            cached = self.cache.get(cache_key)
            if cached:
                logger.debug("cache_hit", cache_key=cache_key)
                return cached

        # Rate limit before API call
        if not self.rate_limiter.acquire(blocking=True):
            logger.warning("rate_limiter_blocked", endpoint="get_market_by_slug")

        # Add random delay to avoid bot detection patterns
        time.sleep(random.uniform(REQUEST_DELAY_MIN, REQUEST_DELAY_MAX))

        # Fetch from API
        result = self._get_market_by_slug_impl(slug)

        # Cache the result if found
        if result and use_cache:
            cache_key = f"gamma:market:slug:{slug}"
            self.cache.set(cache_key, result, ttl=300)  # 5 minute TTL

        return result

    @retry_api_call(max_attempts=5, min_wait=1.0, max_wait=10.0, rate_limit_min_wait=60.0, rate_limit_max_wait=300.0)
    def _get_market_by_slug_impl(self, slug: str) -> Optional[dict[str, Any]]:
        """Internal implementation of get_market_by_slug."""
        try:
            params = {"slug": slug, "limit": 1}
            # Use random User-Agent for each request
            headers = {"User-Agent": _get_random_user_agent()}
            response = self.client.get(f"{self.base_url}/markets", params=params, headers=headers)
            log_external_api_call(
                logger,
                method="GET",
                url=f"{self.base_url}/markets",
                status_code=response.status_code,
                slug=slug,
            )

            if response.status_code == 200:
                data = response.json()
                markets = data if isinstance(data, list) else data.get("data", [])
                if markets:
                    return markets[0]

            # Not found
            logger.debug("market_not_found_by_slug", slug=slug)
            return None

        except httpx.RequestError as e:
            logger.error(
                "api_request_failed",
                endpoint="/markets",
                slug=slug,
                error=str(e),
            )
            raise BrokerConnectionError(f"Failed to connect to Gamma API: {e}") from e

    def get_categories(self) -> list[dict[str, Any]]:
        """Fetch list of market categories.

        Returns:
            List of category dictionaries.

        Raises:
            DataError: If API request fails.
        """
        # Rate limit before API call
        self.rate_limiter.acquire(tokens=1, blocking=True)

        # Add random delay to avoid bot detection patterns
        time.sleep(random.uniform(REQUEST_DELAY_MIN, REQUEST_DELAY_MAX))

        try:
            # Use random User-Agent for each request
            headers = {"User-Agent": _get_random_user_agent()}
            response = self.client.get(f"{self.base_url}/categories", headers=headers)
            log_external_api_call(
                logger,
                method="GET",
                url=f"{self.base_url}/categories",
                status_code=response.status_code,
            )

            if response.status_code == 200:
                data = response.json()
                return data if isinstance(data, list) else data.get("data", [])
            else:
                raise DataError(f"Failed to fetch categories: {response.status_code} - {response.text}")

        except httpx.RequestError as e:
            logger.error("api_request_failed", endpoint="/categories", error=str(e))
            raise BrokerConnectionError(f"Failed to connect to Gamma API: {e}") from e

    def parse_market(self, data: dict[str, Any]) -> Market:
        """Parse market data from API response into Market model.

        Args:
            data: Market data dictionary from API (can be event or market).

        Returns:
            Market model instance.
        """
        # Handle both event and market structures
        # NOTE: We use numeric 'id' as primary key for backward compatibility
        # conditionId will be stored separately for OHLCV matching.
        # Prefer 'id' (from /markets) over event_id (from /events) so same slug
        # consistently yields same PK when API returns both.
        market_id = data.get("id") or data.get("market_id") or data.get("event_id")
        if not market_id:
            raise ValueError("Market data missing ID field")
        if str(market_id).strip().lower().startswith("0x"):
            raise ValueError(
                "API returned condition_id as id; cannot use as market id. "
                "Need numeric id from Gamma (id/event_id)."
            )
        # Handle market type - API may return "normal" which maps to "binary"
        market_type_str = data.get("marketType") or data.get("market_type", "binary")
        if market_type_str == "normal":
            market_type_str = "binary"
        
        # Try to parse market type, default to binary if invalid
        try:
            market_type = MarketType(market_type_str)
        except ValueError:
            logger.warning(
                "invalid_market_type",
                market_id=market_id,
                market_type=market_type_str,
            )
            market_type = MarketType.BINARY
        
        # Determine market status
        # API may not include status field, so check for resolution indicators
        status_str = data.get("status")
        resolution_date = self._parse_timestamp(data.get("resolutionDate") or data.get("resolution_date"))
        resolved_outcome_id = data.get("resolvedOutcomeId") or data.get("resolved_outcome_id")
        
        # Check for additional resolution indicators from API
        resolved_by = data.get("resolvedBy")
        closed = data.get("closed", False)
        closed_time = self._parse_timestamp(data.get("closedTime"))
        
        # If status is missing but market has resolution indicators, mark as resolved
        if not status_str:
            # Market is resolved if it has any of these indicators:
            # - resolved_outcome_id (actual resolution outcome set)
            # - resolution_date (market has been resolved)
            # - closed=True with closedTime (indicates market closed/resolved)
            # NOTE: Do NOT use resolvedBy - that's the designated resolver ADDRESS,
            # not an indicator that resolution has occurred
            if resolved_outcome_id or resolution_date or (closed and closed_time):
                status_str = "resolved"
            else:
                status_str = "open"
        
        # Parse status, default to open if invalid
        try:
            status = MarketStatus(status_str)
        except ValueError:
            logger.warning(
                "invalid_market_status",
                market_id=market_id,
                status=status_str,
            )
            status = MarketStatus.OPEN
        
        # Extract conditionId for OHLCV matching (stored separately in database)
        condition_id = data.get("conditionId") or data.get("condition_id")
        
        # Note: Gamma API uses 'volume24hr' (with 'hr' suffix), not 'volume24h'
        volume_24h_raw = data.get("volume24hr", 0) or data.get("volume24h", 0) or data.get("volume_24h", 0)
        liquidity_raw = data.get("liquidity", 0)

        market = Market(
            id=market_id,
            slug=data.get("slug"),
            question=data.get("question") or data.get("title") or data.get("name", ""),
            description=data.get("description"),
            category=data.get("category"),
            status=status,
            market_type=market_type,
            start_date=self._parse_timestamp(data.get("startDate") or data.get("start_date")),
            end_date=self._parse_timestamp(data.get("endDate") or data.get("end_date")),
            resolution_date=resolution_date,
            resolved_outcome_id=resolved_outcome_id,
            volume_total=self._parse_decimal(data.get("volume", 0) or data.get("volumeNum", 0) or data.get("volume_total", 0)),
            volume_24h=self._parse_decimal(volume_24h_raw),
            liquidity=self._parse_decimal(liquidity_raw or data.get("liquidityNum", 0)),
            condition_id=condition_id,
        )

        return market

    def parse_outcome(self, data: dict[str, Any], market_id: str) -> Outcome:
        """Parse outcome data from API response into Outcome model.

        Args:
            data: Outcome data dictionary from API.
            market_id: Parent market ID.

        Returns:
            Outcome model instance.
        """
        return Outcome(
            id=data["id"],
            market_id=market_id,
            name=data.get("name", ""),
            clob_token_id=data.get("clobTokenId"),
            price=self._parse_decimal(data.get("price", 0)),
            resolved_price=self._parse_decimal(data.get("resolvedPrice")),
            is_winning=data.get("isWinning"),
        )

    @staticmethod
    def _parse_timestamp(value: Optional[str]) -> Optional[Any]:
        """Parse timestamp string to datetime.

        Args:
            value: Timestamp string or None.

        Returns:
            Datetime object or None.
        """
        if not value:
            return None

        from datetime import datetime

        try:
            # Try ISO format
            return datetime.fromisoformat(value.replace("Z", "+00:00"))
        except (ValueError, AttributeError):
            return None

    @staticmethod
    def _parse_decimal(value: Any) -> Any:
        """Parse value to Decimal.

        Args:
            value: Numeric value.

        Returns:
            Decimal instance.
        """
        from decimal import Decimal

        if value is None:
            return Decimal("0")
        return Decimal(str(value))

    def close(self) -> None:
        """Close HTTP client connection."""
        self.client.close()

    def __enter__(self) -> "GammaClient":
        """Context manager entry."""
        return self

    def __exit__(self, exc_type, exc_val, exc_tb) -> None:
        """Context manager exit."""
        self.close()
