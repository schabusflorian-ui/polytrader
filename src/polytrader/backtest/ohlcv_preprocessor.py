"""OHLCV data preprocessing for sparse time series.

Handles gaps in OHLCV data caused by zero-trade periods in prediction markets.
When no trades occur, there are no OHLCV bars recorded. This module fills those
gaps to enable technical indicator calculations.
"""

import pandas as pd
from datetime import datetime, timedelta
from typing import Optional

from polytrader.core.logging import get_logger

logger = get_logger(__name__)


def fill_ohlcv_gaps(
    ohlcv: pd.DataFrame,
    freq: str = "1h",
    method: str = "ffill",
    max_gap_hours: int = 24,
) -> pd.DataFrame:
    """Fill gaps in OHLCV data caused by zero-trade periods.

    Args:
        ohlcv: OHLCV DataFrame with timestamp index
        freq: Frequency string (e.g., "1h" for hourly, pandas 2.x compatible)
        method: Fill method - "ffill" (forward-fill) or "interpolate"
        max_gap_hours: Maximum gap to fill (default 24h)

    Returns:
        OHLCV DataFrame with gaps filled

    Example:
        # Original data (gaps when no trades):
        2024-10-01 10:00 | 0.50 | ...
        2024-10-01 11:00 | 0.52 | ...
        # GAP: no data for 12:00-15:00 (no trades)
        2024-10-01 16:00 | 0.54 | ...

        # After fill_ohlcv_gaps:
        2024-10-01 10:00 | 0.50 | ...
        2024-10-01 11:00 | 0.52 | ...
        2024-10-01 12:00 | 0.52 | ... (forward-filled)
        2024-10-01 13:00 | 0.52 | ... (forward-filled)
        2024-10-01 14:00 | 0.52 | ... (forward-filled)
        2024-10-01 15:00 | 0.52 | ... (forward-filled)
        2024-10-01 16:00 | 0.54 | ...

    Technical Behavior:
        - Forward-fill (ffill): Carries last known price forward
        - Sets volume=0 for filled periods (no trades occurred)
        - Limits fill to max_gap_hours to avoid unrealistic fills
        - Drops periods that can't be filled (gaps too large)
    """
    if ohlcv is None or len(ohlcv) == 0:
        logger.debug("ohlcv_empty_skipping_gap_fill")
        return ohlcv

    original_bars = len(ohlcv)

    # Ensure timestamp is index
    if "timestamp" in ohlcv.columns:
        ohlcv = ohlcv.set_index("timestamp")

    # Ensure index is datetime
    if not isinstance(ohlcv.index, pd.DatetimeIndex):
        logger.warning(
            "ohlcv_index_not_datetime",
            index_type=type(ohlcv.index).__name__,
        )
        try:
            ohlcv.index = pd.to_datetime(ohlcv.index)
        except Exception as e:
            logger.error(
                "failed_to_convert_index_to_datetime",
                error=str(e),
            )
            return ohlcv

    # Create complete time range
    start = ohlcv.index.min()
    end = ohlcv.index.max()

    logger.debug(
        "creating_complete_time_range",
        start=start,
        end=end,
        freq=freq,
        original_bars=original_bars,
    )

    complete_range = pd.date_range(start=start, end=end, freq=freq)

    # Handle duplicate timestamps (keep last value for each timestamp)
    if ohlcv.index.duplicated().any():
        duplicate_count = ohlcv.index.duplicated().sum()
        logger.debug(
            "removing_duplicate_timestamps",
            duplicate_count=duplicate_count,
        )
        ohlcv = ohlcv[~ohlcv.index.duplicated(keep="last")]

    # Reindex to complete range
    ohlcv_filled = ohlcv.reindex(complete_range)

    # Count gaps before filling
    gaps_before = ohlcv_filled.isna().sum()

    # Apply filling method to price columns (OHLC)
    price_columns = [col for col in ["open", "high", "low", "close"] if col in ohlcv_filled.columns]

    if method == "ffill":
        # Forward-fill: carry last known value
        for col in price_columns:
            ohlcv_filled[col] = ohlcv_filled[col].ffill(limit=max_gap_hours)
    elif method == "interpolate":
        # Linear interpolation
        for col in price_columns:
            ohlcv_filled[col] = ohlcv_filled[col].interpolate(method="linear", limit=max_gap_hours)
    else:
        logger.warning(
            "unknown_fill_method",
            method=method,
            using_default="ffill",
        )
        for col in price_columns:
            ohlcv_filled[col] = ohlcv_filled[col].ffill(limit=max_gap_hours)

    # For volume: fill with 0 (no trades = no volume)
    if "volume" in ohlcv_filled.columns:
        ohlcv_filled["volume"] = ohlcv_filled["volume"].fillna(0)

    # Count gaps after filling
    gaps_after = ohlcv_filled.isna().sum()

    # Drop rows that couldn't be filled (gaps too large)
    rows_before_drop = len(ohlcv_filled)
    ohlcv_filled = ohlcv_filled.dropna()
    rows_dropped = rows_before_drop - len(ohlcv_filled)

    filled_bars = len(ohlcv_filled) - original_bars

    logger.debug(
        "ohlcv_gap_filling_complete",
        original_bars=original_bars,
        filled_bars=filled_bars,
        final_bars=len(ohlcv_filled),
        gaps_before=gaps_before.to_dict() if hasattr(gaps_before, "to_dict") else str(gaps_before),
        gaps_after=gaps_after.to_dict() if hasattr(gaps_after, "to_dict") else str(gaps_after),
        rows_dropped=rows_dropped,
    )

    return ohlcv_filled


def should_fill_gaps(
    ohlcv: pd.DataFrame,
    min_bars: int = 5,
    min_fill_ratio: float = 0.3,
) -> bool:
    """Determine if gap filling should be applied.

    Args:
        ohlcv: OHLCV DataFrame
        min_bars: Minimum bars required to consider filling
        min_fill_ratio: Minimum ratio of gaps to total bars to justify filling

    Returns:
        True if gap filling is recommended

    Example:
        # 10 bars with 5 gaps (50% gaps) -> should fill
        # 100 bars with 5 gaps (5% gaps) -> no need to fill
    """
    if ohlcv is None or len(ohlcv) < min_bars:
        return False

    # Check for gaps
    if "timestamp" in ohlcv.columns:
        timestamps = pd.to_datetime(ohlcv["timestamp"])
    else:
        timestamps = ohlcv.index

    if len(timestamps) < 2:
        return False

    # Calculate expected bars based on time range
    time_range = timestamps.max() - timestamps.min()
    expected_bars = int(time_range.total_seconds() / 3600)  # Assume hourly

    if expected_bars == 0:
        return False

    # Calculate gap ratio
    actual_bars = len(ohlcv)
    gap_ratio = 1 - (actual_bars / expected_bars)

    logger.debug(
        "gap_fill_decision",
        actual_bars=actual_bars,
        expected_bars=expected_bars,
        gap_ratio=gap_ratio,
        min_fill_ratio=min_fill_ratio,
        should_fill=gap_ratio >= min_fill_ratio,
    )

    return gap_ratio >= min_fill_ratio
