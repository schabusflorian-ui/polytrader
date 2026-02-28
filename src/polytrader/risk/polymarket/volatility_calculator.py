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
            Annualized volatility (std dev of daily returns), clamped to [0, 1].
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
        
        # Get prices
        if prices is None:
            if self.database is not None:
                prices = self._get_prices_from_database(market_id, lookback_days)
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
            
            # Annualize (assuming daily data, multiply by sqrt(365))
            # For intraday data, this would need adjustment
            annualized_vol = volatility * np.sqrt(365)
            
            # Clamp to reasonable range [0, 1]
            clamped_vol = max(0.0, min(1.0, annualized_vol))
            
            # Cache result
            self._volatility_cache[market_id] = (datetime.now(timezone.utc), clamped_vol)
            
            logger.debug(
                "volatility_calculated",
                market_id=market_id,
                volatility=f"{clamped_vol:.4f}",
                sample_size=len(log_returns),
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
    
    def _get_prices_from_database(self, market_id: str, lookback_days: int) -> list[float]:
        """Get OHLCV prices from database.

        Args:
            market_id: Market ID.
            lookback_days: Days of history.

        Returns:
            List of closing prices (most recent last).
        """
        try:
            from datetime import datetime, timedelta, timezone
            from sqlalchemy import and_
            from polytrader.data.storage.models import OHLCVBarModel

            # Calculate lookback timestamp
            since = datetime.now(timezone.utc) - timedelta(days=lookback_days)

            # Query OHLCV bars for daily timeframe
            with self.database.session() as session:
                bars = (
                    session.query(OHLCVBarModel)
                    .filter(
                        and_(
                            OHLCVBarModel.market_id == market_id,
                            OHLCVBarModel.timeframe == "1d",  # Daily bars for volatility
                            OHLCVBarModel.timestamp >= since,
                        )
                    )
                    .order_by(OHLCVBarModel.timestamp)  # Ascending order
                    .all()
                )

                # Extract close prices, convert Decimal to float
                prices = [float(bar.close) for bar in bars if bar.close]

                logger.info(
                    "volatility_prices_loaded",
                    market_id=market_id,
                    price_count=len(prices),
                    lookback_days=lookback_days,
                    date_range=f"{bars[0].timestamp} to {bars[-1].timestamp}" if bars else None,
                )

                return prices

        except Exception as e:
            logger.error(
                "volatility_database_query_failed",
                market_id=market_id,
                error=str(e),
                exc_info=True,
            )
            return []
    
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
