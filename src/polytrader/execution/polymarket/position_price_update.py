"""
Position price update service.

Updates position current_price from latest market data to enable real-time P&L calculation.
"""

from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from decimal import Decimal, ROUND_HALF_UP
from typing import TYPE_CHECKING, Optional

import httpx

from polytrader.core.exceptions import DataError, DatabaseError
from polytrader.core.logging import get_logger
from polytrader.data.storage import Database, get_database
from polytrader.data.storage.repositories import MarketRepository, OutcomeRepository, PositionRepository, OHLCVBarRepository, OrderbookSnapshotRepository
from polytrader.execution.polymarket.price_freshness import PriceFreshnessValidator
from polytrader.observability.metrics import get_counter, get_gauge, get_histogram

if TYPE_CHECKING:
    from polytrader.data.polymarket.clob_client import CLOBClient
    from polytrader.data.storage.models import OutcomeModel

logger = get_logger(__name__)

# Metrics
_metrics_initialized = False
_position_price_updates_total = None
_position_price_updates_success = None
_position_price_updates_errors = None
_position_price_updates_duration = None
_position_price_updates_skipped = None
_positions_updated_gauge = None


def _init_metrics() -> None:
    """Initialize metrics (lazy initialization)."""
    global _metrics_initialized
    global _position_price_updates_total
    global _position_price_updates_success
    global _position_price_updates_errors
    global _position_price_updates_duration
    global _position_price_updates_skipped
    global _positions_updated_gauge

    if _metrics_initialized:
        return

    _position_price_updates_total = get_counter(
        "polytrader_position_price_updates_total",
        "Total position price update attempts",
    )
    _position_price_updates_success = get_counter(
        "polytrader_position_price_updates_success",
        "Successful position price updates",
    )
    _position_price_updates_errors = get_counter(
        "polytrader_position_price_updates_errors",
        "Failed position price updates",
    )
    _position_price_updates_duration = get_histogram(
        "polytrader_position_price_updates_duration_seconds",
        "Position price update duration in seconds",
    )
    _position_price_updates_skipped = get_counter(
        "polytrader_position_price_updates_skipped",
        "Skipped position price updates (no change)",
    )
    _positions_updated_gauge = get_gauge(
        "polytrader_positions_updated",
        "Current number of positions with updated prices",
    )

    _metrics_initialized = True


class PositionPriceUpdateService:
    """Service for updating position prices from market data."""

    def __init__(
        self,
        database: Optional[Database] = None,
        validate_freshness: bool = True,
        clob_client: Optional[CLOBClient] = None,
        fetch_live_prices: bool = True,
    ) -> None:
        """Initialize position price update service.

        Args:
            database: Database instance (uses global if None).
            validate_freshness: Enable price freshness validation (default: True).
            clob_client: CLOB client for fetching live midpoint prices (created if None).
            fetch_live_prices: Fetch live prices from CLOB API before updating positions.
        """
        self.database = database or get_database()
        self.validate_freshness = validate_freshness
        self.freshness_validator = PriceFreshnessValidator() if validate_freshness else None
        self.fetch_live_prices = fetch_live_prices
        self._clob_client = clob_client
        self._gamma_http_client: Optional[httpx.Client] = None

    def _get_gamma_http_client(self) -> httpx.Client:
        """Get or lazily create a lightweight httpx client for Gamma API."""
        if self._gamma_http_client is None:
            self._gamma_http_client = httpx.Client(
                base_url="https://gamma-api.polymarket.com",
                timeout=10.0,
            )
        return self._gamma_http_client

    def _fetch_gamma_price(self, market_id: str, outcome_name: str) -> Optional[Decimal]:
        """Fetch outcome price from Gamma API as a last-resort fallback.

        The Gamma API reliably returns outcomePrices for all open markets,
        unlike the CLOB which returns "Invalid token id" for some markets.

        Args:
            market_id: Market ID.
            outcome_name: Outcome name (e.g. "Yes", "No") to match the correct price.

        Returns:
            Decimal price, or None if fetch failed.
        """
        try:
            client = self._get_gamma_http_client()
            response = client.get(f"/markets/{market_id}")

            if response.status_code != 200:
                return None

            data = response.json()

            # Parse outcomePrices (may be JSON string or list)
            raw_prices = data.get("outcomePrices", [])
            if isinstance(raw_prices, str):
                raw_prices = json.loads(raw_prices)
            if not raw_prices:
                return None

            # Parse outcomes list to match by name
            raw_outcomes = data.get("outcomes", [])
            if isinstance(raw_outcomes, str):
                raw_outcomes = json.loads(raw_outcomes)

            # Find the matching outcome index by name
            price_val = None
            if raw_outcomes:
                for i, name in enumerate(raw_outcomes):
                    if i < len(raw_prices) and str(name).strip().lower() == outcome_name.strip().lower():
                        price_val = float(raw_prices[i])
                        break

            # Fallback: use first price for binary markets if name match failed
            if price_val is None and len(raw_prices) >= 1:
                price_val = float(raw_prices[0])

            if price_val is None or price_val <= 0:
                return None

            gamma_price = Decimal(str(price_val)).quantize(Decimal("0.0001"), rounding=ROUND_HALF_UP)
            logger.debug(
                "live_price_gamma_fallback",
                market_id=market_id,
                outcome_name=outcome_name,
                price=str(gamma_price),
            )
            return gamma_price

        except Exception as e:
            logger.debug(
                "live_price_gamma_fetch_failed",
                market_id=market_id,
                error=str(e),
            )
            return None

    def _get_clob_client(self) -> CLOBClient:
        """Get or lazily create CLOBClient (no auth needed for read-only endpoints)."""
        if self._clob_client is None:
            from polytrader.data.polymarket.clob_client import CLOBClient

            self._clob_client = CLOBClient()
        return self._clob_client

    def _fetch_live_price(self, outcome: OutcomeModel, market_repo: MarketRepository, snapshot_repo: OrderbookSnapshotRepository, ohlcv_repo: OHLCVBarRepository) -> Optional[Decimal]:
        """Fetch live midpoint price from CLOB API and update outcome.price.

        Args:
            outcome: Outcome model to update.
            market_repo: Market repository for looking up condition_id.

        Returns:
            Fresh price as Decimal, or None if fetch failed/skipped.
        """
        market = market_repo.get(outcome.market_id)
        if not market or not market.condition_id:
            logger.debug(
                "live_price_skip_no_condition_id",
                outcome_id=outcome.id,
                market_id=outcome.market_id,
            )
            return None

        if market.status in ("resolved", "closed"):
            logger.debug(
                "live_price_skip_resolved_market",
                outcome_id=outcome.id,
                market_id=outcome.market_id,
                status=market.status,
            )
            return None

        if not outcome.clob_token_id:
            logger.debug(
                "live_price_skip_no_clob_token_id",
                outcome_id=outcome.id,
                market_id=outcome.market_id,
            )
            return None

        try:
            clob = self._get_clob_client()
            midpoint = clob.get_midpoint(market.condition_id, outcome.clob_token_id)

            if midpoint <= 0:
                logger.debug(
                    "live_price_skip_zero_midpoint",
                    outcome_id=outcome.id,
                    midpoint=midpoint,
                )
                return None

            fresh_price = Decimal(str(midpoint)).quantize(Decimal("0.0001"), rounding=ROUND_HALF_UP)
            old_price = outcome.price

            outcome.price = fresh_price
            outcome.updated_at = datetime.now(timezone.utc)

            logger.debug(
                "live_price_fetched",
                outcome_id=outcome.id,
                market_id=outcome.market_id,
                old_price=str(old_price),
                new_price=str(fresh_price),
            )
            return fresh_price

        except Exception as e:
            error_str = str(e)
            is_known_api_limit = "Invalid token id" in error_str

            # Known CLOB limitation — not actionable, keep at debug
            log_fn = logger.debug if is_known_api_limit else logger.warning
            log_fn(
                "live_price_fetch_failed",
                outcome_id=outcome.id,
                market_id=outcome.market_id,
                error=error_str,
            )

            if not is_known_api_limit:
                return None

            now = datetime.now(timezone.utc)

            # Tier 1: orderbook snapshot midpoint (true bid/ask midpoint, sub-minute freshness)
            snapshot = snapshot_repo.get_latest(
                market_id=outcome.market_id,
                outcome_id=outcome.id,
            )
            if (
                snapshot is not None
                and snapshot.midpoint is not None
                and snapshot.midpoint > 0
                and snapshot.timestamp >= now - timedelta(minutes=15)
            ):
                # Sanity check: reject snapshots with extreme spread (corrupted data).
                # Normal Polymarket spreads are < 10%. Corrupted snapshots from
                # complementary-outcome data have bid=0.001/ask=0.999 (spread=99.8%).
                snapshot_spread = Decimal("0")
                if snapshot.best_ask_price and snapshot.best_bid_price:
                    snapshot_spread = snapshot.best_ask_price - snapshot.best_bid_price
                if snapshot_spread > Decimal("0.20"):
                    logger.warning(
                        "live_price_snapshot_rejected_extreme_spread",
                        outcome_id=outcome.id,
                        market_id=outcome.market_id,
                        bid=str(snapshot.best_bid_price),
                        ask=str(snapshot.best_ask_price),
                        spread=str(snapshot_spread),
                        midpoint=str(snapshot.midpoint),
                    )
                    # Fall through to Tier 2 (OHLCV) instead
                else:
                    fallback_price = Decimal(str(snapshot.midpoint)).quantize(
                        Decimal("0.0001"), rounding=ROUND_HALF_UP
                    )
                    outcome.price = fallback_price
                    outcome.updated_at = now
                    logger.debug(
                        "live_price_snapshot_fallback",
                        outcome_id=outcome.id,
                        market_id=outcome.market_id,
                        price=str(fallback_price),
                        snapshot_age_seconds=(now - snapshot.timestamp).total_seconds(),
                    )
                    return fallback_price

            # Tier 2: OHLCV bar close (trade price approximation, hourly resolution)
            bars = ohlcv_repo.get_recent(
                market_id=outcome.market_id,
                outcome_id=outcome.id,
                limit=1,
            )
            if (
                bars
                and bars[0].close
                and bars[0].close > 0
                and bars[0].timestamp >= now - timedelta(hours=2)
            ):
                fallback_price = Decimal(str(bars[0].close)).quantize(
                    Decimal("0.0001"), rounding=ROUND_HALF_UP
                )
                outcome.price = fallback_price
                outcome.updated_at = now
                logger.debug(
                    "live_price_ohlcv_fallback",
                    outcome_id=outcome.id,
                    market_id=outcome.market_id,
                    price=str(fallback_price),
                    bar_age_seconds=(now - bars[0].timestamp).total_seconds(),
                )
                return fallback_price

            # Tier 3: Gamma API outcomePrices (reliable for all open markets)
            gamma_price = self._fetch_gamma_price(outcome.market_id, outcome.name)
            if gamma_price is not None and gamma_price > 0:
                outcome.price = gamma_price
                outcome.updated_at = now
                logger.debug(
                    "live_price_gamma_fallback_applied",
                    outcome_id=outcome.id,
                    market_id=outcome.market_id,
                    price=str(gamma_price),
                )
                return gamma_price

            return None

    def update_all_positions(self) -> int:
        """Update all position prices from latest market data.

        Returns:
            Number of positions updated.

        Raises:
            DatabaseError: If database operation fails.
        """
        import time

        _init_metrics()
        start_time = time.time()

        updated_count = 0
        error_count = 0
        skipped_count = 0
        live_price_count = 0

        try:
            with self.database.session() as session:
                position_repo = PositionRepository(session)
                outcome_repo = OutcomeRepository(session)
                market_repo = MarketRepository(session)
                snapshot_repo = OrderbookSnapshotRepository(session)
                ohlcv_repo = OHLCVBarRepository(session)

                # Get all active positions
                positions = position_repo.get_all_active_positions()
                total_positions = len(positions)

                for position in positions:
                    if not position.market_id or not position.outcome_id:
                        skipped_count += 1
                        _position_price_updates_skipped.inc()
                        logger.debug(
                            "position_skipped",
                            position_id=position.id,
                            reason="missing_market_or_outcome_id",
                        )
                        continue

                    try:
                        # Get latest price from outcome
                        outcome = outcome_repo.get(position.outcome_id)
                        if not outcome:
                            skipped_count += 1
                            _position_price_updates_skipped.inc()
                            logger.debug(
                                "position_skipped",
                                position_id=position.id,
                                outcome_id=position.outcome_id,
                                reason="outcome_not_found",
                            )
                            continue

                        # Fetch live price from CLOB API (updates outcome.price in-place)
                        if self.fetch_live_prices:
                            fresh = self._fetch_live_price(outcome, market_repo, snapshot_repo, ohlcv_repo)
                            if fresh is not None:
                                live_price_count += 1

                        if not outcome.price:
                            skipped_count += 1
                            _position_price_updates_skipped.inc()
                            logger.debug(
                                "position_skipped",
                                position_id=position.id,
                                outcome_id=position.outcome_id,
                                reason="outcome_price_not_available",
                            )
                            continue

                        # Validate price freshness (warn but NEVER skip —
                        # a stale price is better than an infinitely-stale
                        # position that triggers false drawdown breaches)
                        if self.validate_freshness and self.freshness_validator:
                            self.freshness_validator.validate_outcome_price(
                                outcome_id=position.outcome_id,
                                outcome_price=outcome.price,
                                outcome_updated_at=outcome.updated_at,
                                raise_on_stale=False,
                            )

                        # Sanity check: reject price updates that jump too far in a
                        # single cycle. Corrupted orderbook data (e.g. depth from the
                        # complementary outcome) can produce prices like 0.999 for
                        # a position at 0.07, causing phantom PnL swings that trigger
                        # bankruptcy protection.
                        #
                        # Compare against current_price (not entry_price) so legitimate
                        # gradual drift is allowed while sudden jumps are caught.
                        # After 1 hour of staleness, force the update through — a stale
                        # price is more dangerous than a potentially-wrong one (false
                        # drawdown breaches).
                        _MAX_CYCLE_RATIO = Decimal("5")
                        _STALE_OVERRIDE_SECONDS = 3600  # 1 hour
                        reference_price = position.current_price or position.entry_price
                        if (
                            reference_price
                            and reference_price > 0
                            and outcome.price is not None
                        ):
                            price_ratio = outcome.price / reference_price
                            if price_ratio > _MAX_CYCLE_RATIO or price_ratio < (1 / _MAX_CYCLE_RATIO):
                                now_utc = datetime.now(timezone.utc)
                                age_seconds = (
                                    (now_utc - position.updated_at).total_seconds()
                                    if position.updated_at
                                    else float("inf")
                                )
                                if age_seconds > _STALE_OVERRIDE_SECONDS:
                                    # Stale position — accept the update despite the jump.
                                    logger.warning(
                                        "position_price_update_forced_stale_override",
                                        position_id=position.id,
                                        market_id=position.market_id,
                                        reference_price=str(reference_price),
                                        proposed_price=str(outcome.price),
                                        ratio=str(price_ratio),
                                        age_seconds=round(age_seconds),
                                    )
                                    # Fall through to the update below
                                else:
                                    # Recent update + big jump = likely corruption
                                    logger.warning(
                                        "position_price_update_rejected_unreasonable",
                                        position_id=position.id,
                                        market_id=position.market_id,
                                        reference_price=str(reference_price),
                                        proposed_price=str(outcome.price),
                                        ratio=str(price_ratio),
                                        age_seconds=round(age_seconds),
                                    )
                                    skipped_count += 1
                                    _position_price_updates_skipped.inc()
                                    continue

                        # Only update if price changed (avoid unnecessary writes)
                        if position.current_price != outcome.price:
                            position.current_price = outcome.price
                            position.updated_at = datetime.now(timezone.utc)
                            updated_count += 1
                            _position_price_updates_success.inc()
                            logger.debug(
                                "position_price_updated",
                                position_id=position.id,
                                market_id=position.market_id,
                                outcome_id=position.outcome_id,
                                old_price=str(position.current_price) if position.current_price else None,
                                new_price=str(outcome.price),
                            )
                        else:
                            skipped_count += 1
                            _position_price_updates_skipped.inc()
                    except DatabaseError as e:
                        error_count += 1
                        _position_price_updates_errors.inc()
                        logger.error(
                            "position_price_update_database_error",
                            position_id=position.id,
                            market_id=position.market_id,
                            outcome_id=position.outcome_id,
                            error=str(e),
                            exc_info=True,
                        )
                    except Exception as e:
                        error_count += 1
                        _position_price_updates_errors.inc()
                        logger.warning(
                            "position_price_update_failed",
                            position_id=position.id,
                            market_id=position.market_id,
                            outcome_id=position.outcome_id,
                            error=str(e),
                            exc_info=True,
                        )

                try:
                    session.commit()
                except Exception as commit_err:
                    # StaleDataError occurs when drawdown protector concurrently
                    # deletes positions while we're updating prices. Safe to skip.
                    if "StaleDataError" in type(commit_err).__name__ or "stale" in str(commit_err).lower():
                        session.rollback()
                        logger.warning(
                            "position_price_update_stale_data",
                            message="Positions modified concurrently (likely drawdown reset). Skipping.",
                        )
                        return 0
                    raise

            # Record metrics
            duration = time.time() - start_time
            _position_price_updates_total.inc()
            _position_price_updates_duration.observe(duration)
            _positions_updated_gauge.set(updated_count)

            logger.info(
                "position_prices_update_completed",
                updated=updated_count,
                errors=error_count,
                skipped=skipped_count,
                total=total_positions,
                live_prices_fetched=live_price_count,
                duration_seconds=round(duration, 2),
            )
            return updated_count

        except Exception as e:
            duration = time.time() - start_time
            _position_price_updates_total.inc()
            _position_price_updates_duration.observe(duration)
            _position_price_updates_errors.inc()
            logger.error(
                "position_price_update_service_failed",
                error=str(e),
                exc_info=True,
            )
            raise DatabaseError(f"Failed to update position prices: {e}") from e

    def update_position(self, market_id: str, outcome_id: str) -> bool:
        """Update price for a specific position.

        Args:
            market_id: Market ID.
            outcome_id: Outcome ID.

        Returns:
            True if position was updated, False otherwise.

        Raises:
            DatabaseError: If database operation fails.
        """
        try:
            with self.database.session() as session:
                position_repo = PositionRepository(session)
                outcome_repo = OutcomeRepository(session)

                # Get position
                position = position_repo.get(market_id=market_id, outcome_id=outcome_id)
                if not position:
                    logger.debug(
                        "position_not_found",
                        market_id=market_id,
                        outcome_id=outcome_id,
                    )
                    return False

                # Get latest price from outcome
                outcome = outcome_repo.get(outcome_id)
                if not outcome:
                    logger.debug(
                        "outcome_not_found",
                        outcome_id=outcome_id,
                    )
                    return False

                if not outcome.price:
                    logger.debug(
                        "outcome_price_not_available",
                        outcome_id=outcome_id,
                    )
                    return False

                # Update if price changed
                if position.current_price != outcome.price:
                    position.current_price = outcome.price
                    position.updated_at = datetime.now(timezone.utc)
                    try:
                        session.commit()
                    except Exception as commit_err:
                        if "StaleDataError" in type(commit_err).__name__ or "stale" in str(commit_err).lower():
                            session.rollback()
                            logger.warning(
                                "position_price_update_stale_data",
                                position_id=position.id,
                                message="Position modified concurrently (likely drawdown reset). Skipping.",
                            )
                            return False
                        raise
                    logger.debug(
                        "position_price_updated",
                        position_id=position.id,
                        market_id=market_id,
                        outcome_id=outcome_id,
                        old_price=str(position.current_price) if position.current_price else None,
                        new_price=str(outcome.price),
                    )
                    return True

                return False

        except DatabaseError as e:
            logger.error(
                "position_update_database_error",
                market_id=market_id,
                outcome_id=outcome_id,
                error=str(e),
                exc_info=True,
            )
            raise
        except Exception as e:
            logger.error(
                "position_update_failed",
                market_id=market_id,
                outcome_id=outcome_id,
                error=str(e),
                exc_info=True,
            )
            raise DatabaseError(f"Failed to update position: {e}") from e
