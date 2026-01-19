"""
Volume indicators for market analysis.

Includes OBV, Volume SMA, VWAP, and other volume-based indicators.
"""

from __future__ import annotations

from typing import Optional

import pandas as pd


def calculate_obv(close: pd.Series, volume: pd.Series) -> pd.Series:
    """Calculate OBV (On-Balance Volume).
    
    Cumulative volume indicator that adds volume on up days and
    subtracts on down days.
    
    Args:
        close: Close price series.
        volume: Volume series.
    
    Returns:
        OBV series.
    """
    if len(close) != len(volume) or len(close) < 2:
        return pd.Series()
    
    obv = pd.Series(index=close.index, dtype=float)
    obv.iloc[0] = volume.iloc[0]
    
    for i in range(1, len(close)):
        if close.iloc[i] > close.iloc[i - 1]:
            obv.iloc[i] = obv.iloc[i - 1] + volume.iloc[i]
        elif close.iloc[i] < close.iloc[i - 1]:
            obv.iloc[i] = obv.iloc[i - 1] - volume.iloc[i]
        else:
            obv.iloc[i] = obv.iloc[i - 1]
    
    return obv


def calculate_volume_sma(volume: pd.Series, period: int = 20) -> pd.Series:
    """Calculate Simple Moving Average of volume.
    
    Args:
        volume: Volume series.
        period: SMA period (default 20).
    
    Returns:
        Volume SMA series.
    """
    if len(volume) < period:
        return pd.Series()
    
    return volume.rolling(window=period).mean()


def calculate_volume_weighted_price(
    high: pd.Series,
    low: pd.Series,
    close: pd.Series,
    volume: pd.Series,
) -> pd.Series:
    """Calculate VWAP (Volume Weighted Average Price).
    
    Typical price weighted by volume.
    
    Args:
        high: High price series.
        low: Low price series.
        close: Close price series.
        volume: Volume series.
    
    Returns:
        VWAP series.
    """
    if len(close) != len(volume) or len(close) < 1:
        return pd.Series()
    
    typical_price = (high + low + close) / 3
    vwap = (typical_price * volume).cumsum() / volume.cumsum()
    
    return vwap
