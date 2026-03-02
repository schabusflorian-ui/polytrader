"""
Simple volatility calculator from OHLCV price history.

Calculates volatility as the standard deviation of log returns,
annualized for consistency with financial metrics.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Optional

import numpy as np
from decimal import Decimal

from polytrader.core.logging import get_logger

logger = get_logger(__name__)

# Timeframe cascade: try 1h first (less microstructure noise), fall back to 5m.
# (timeframe_str, min_prices, periods_per_year)
_TIMEFRAME_CASCADE: list[tuple[str, int, int]] = [
    ("1h", 24, 365 * 24),        # 8760 periods/year, need ≥24 prices (1 day)
    ("5m", 48, 365 * 24 * 12),   # 105120 periods/year, need ≥48 prices (4 hours)
]
_DEFAULT_PERIODS_PER_YEAR = 365  # For caller-provided prices (assumed daily)


class VolatilityCalculator:
    """Calculate market volatility from price history."""

    def __init__(self, database=None):
        """Initialize volatility calculator.

        Args:
            database: Database connection for OHLCV queries (optional).
        """
        self.database = database
        self._volatility_cache = {}  # market_id -> (timestamp, volatility)
        self._cache_ttl_seconds = 3600  # Cache for 1 hour

    def calculate_volatility(
        self,
        market_id: str,
        lookback_days: int = 30,
        prices: Optional[list[float]] = None,
    ) -> float:
        """Calculate volatility from price history.

        Args:
            market_id: Market ID.
            lookback_days: Days of history to use.
            prices: Optional list of prices (if not provided, queries database).

        Returns:
            Annualized volatility (std dev of returns), clamped to [0, 1].
        """
        # Check cache
        if market_id in self._volatility_cache:
            cached_time, cached_vol = self._volatility_cache[market_id]
            age_seconds = (datetime.now(timezone.utc) - cached_time).total_seconds()
            if age_seconds < self._cache_ttl_seconds:
                logger.debug(
                    "volatility_from_cache",
                    market_id=market_id,
                    volatility=f"{cached_vol:.4f}",
                    cache_age_minutes=f"{age_seconds/60:.1f}",
                )
                return cached_vol

        # Annualization factor — default for caller-provided prices (assumed daily)
        periods_per_year = _DEFAULT_PERIODS_PER_YEAR

        # Get prices
        if prices is None:
            if self.database is not None:
                prices, periods_per_year = self._get_prices_from_database(
                    market_id, lookback_days
                )
            else:
                logger.warning(
                    "volatility_no_data_source",
                    market_id=market_id,
                    reason="no_database_and_no_prices",
                )
                return self._default_volatility(market_id)

        # Need at least 10 prices for reliable estimate
        if not prices or len(prices) < 10:
            logger.warning(
                "volatility_insufficient_data",
                market_id=market_id,
                price_count=len(prices) if prices else 0,
            )
            return self._default_volatility(market_id)

        try:
            # Calculate log returns
            prices_array = np.array(prices, dtype=float)

            # Filter out zeros and negatives (shouldn't happen but defensive)
            prices_array = prices_array[prices_array > 0]
            if len(prices_array) < 10:
                return self._default_volatility(market_id)

            log_returns = np.diff(np.log(prices_array))

            # Calculate volatility (std dev of returns)
            volatility = float(np.std(log_returns))

            # Annualize using the correct factor for the data timeframe
            annualized_vol = volatility * np.sqrt(periods_per_year)

            # Clamp to reasonable range [0, 1]
            clamped_vol = max(0.0, min(1.0, annualized_vol))

            # Cache result
            self._volatility_cache[market_id] = (datetime.now(timezone.utc), clamped_vol)

            logger.debug(
                "volatility_calculated",
                market_id=market_id,
                volatility=f"{clamped_vol:.4f}",
                sample_size=len(log_returns),
                periods_per_year=periods_per_year,
                lookback_days=lookback_days,
            )

            return clamped_vol

        except Exception as e:
            logger.error(
                "volatility_calculation_failed",
                market_id=market_id,
                error=str(e),
            )
            return self._default_volatility(market_id)

    def _get_prices_from_database(
        self, market_id: str, lookback_days: int
    ) -> tuple[list[float], int]:
        """Get OHLCV close prices, trying 1h bars then falling back to 5m.

        Filters by a single outcome_id (the one with the most bars) to avoid
        mixing YES and NO outcome prices.

        Args:
            market_id: Market ID.
            lookback_days: Days of history.

        Returns:
            (prices, periods_per_year) — close prices and annualization factor.
            Empty list with default factor if no data found.
        """
        from sqlalchemy import func
        from polytrader.data.storage.models import OHLCVBarModel

        since = datetime.now(timezone.utc) - timedelta(days=lookback_days)

        # Track best partial result in case no timeframe meets its ideal threshold
        best_partial: tuple[list[float], int] | None = None
        _MIN_USABLE = 10  # absolute minimum for a volatility estimate

        for timeframe, min_prices, periods_per_year in _TIMEFRAME_CASCADE:
            try:
                with self.database.session() as session:
                    # Pick the outcome_id with the most bars for this market+timeframe
                    outcome_subq = (
                        session.query(OHLCVBarModel.outcome_id)
                        .filter(
                            OHLCVBarModel.market_id == market_id,
                            OHLCVBarModel.timeframe == timeframe,
                            OHLCVBarModel.timestamp >= since,
                            OHLCVBarModel.outcome_id.isnot(None),
                        )
                        .group_by(OHLCVBarModel.outcome_id)
                        .order_by(func.count().desc())
                        .limit(1)
                        .scalar_subquery()
                    )

                    bars = (
                        session.query(OHLCVBarModel.close)
                        .filter(
                            OHLCVBarModel.market_id == market_id,
                            OHLCVBarModel.outcome_id == outcome_subq,
                            OHLCVBarModel.timeframe == timeframe,
                            OHLCVBarModel.timestamp >= since,
                        )
                        .order_by(OHLCVBarModel.timestamp)
                        .all()
                    )

                    prices = [float(row[0]) for row in bars if row[0]]

                    if len(prices) >= min_prices:
                        logger.info(
                            "volatility_prices_loaded",
                            market_id=market_id,
                            timeframe=timeframe,
                            price_count=len(prices),
                            lookback_days=lookback_days,
                        )
                        return prices, periods_per_year

                    # Below ideal threshold — remember as fallback if usable
                    if len(prices) >= _MIN_USABLE and (
                        best_partial is None or len(prices) > len(best_partial[0])
                    ):
                        best_partial = (prices, periods_per_year)

                    logger.debug(
                        "volatility_timeframe_insufficient",
                        market_id=market_id,
                        timeframe=timeframe,
                        price_count=len(prices),
                        min_required=min_prices,
                    )

            except Exception as e:
                logger.error(
                    "volatility_database_query_failed",
                    market_id=market_id,
                    timeframe=timeframe,
                    error=str(e),
                )

        # No timeframe met its ideal threshold — use best partial if available
        if best_partial is not None:
            logger.info(
                "volatility_using_partial_data",
                market_id=market_id,
                price_count=len(best_partial[0]),
                periods_per_year=best_partial[1],
            )
            return best_partial

        return [], _DEFAULT_PERIODS_PER_YEAR

    def _default_volatility(self, market_id: str) -> float:
        """Return a reasonable default volatility when calculation fails.

        Args:
            market_id: Market ID.

        Returns:
            Default volatility estimate (0.15 = 15% annual vol, reasonable for prediction markets).
        """
        # Prediction markets tend to have lower vol than crypto
        # but higher than traditional stocks
        default = 0.15

        logger.debug(
            "volatility_using_default",
            market_id=market_id,
            default_volatility=f"{default:.4f}",
        )

        return default

    def clear_cache(self) -> None:
        """Clear volatility cache (useful for testing)."""
        self._volatility_cache.clear()
        logger.debug("volatility_cache_cleared")


def calculate_simple_volatility(prices: list[float]) -> float:
    """Convenience function to calculate volatility from a list of prices.

    Args:
        prices: List of prices (any frequency).

    Returns:
        Volatility (std dev of log returns).
    """
    calc = VolatilityCalculator(database=None)
    return calc.calculate_volatility(
        market_id="temp",
        prices=prices,
        lookback_days=len(prices),
    )
