"""
Technical indicators for price analysis.

Includes MACD, Stochastic, ADX, ATR, and other momentum/trend indicators.
"""

from __future__ import annotations

from typing import Optional

import pandas as pd


def calculate_macd(
    prices: pd.Series,
    fast_period: int = 12,
    slow_period: int = 26,
    signal_period: int = 9,
) -> dict[str, pd.Series]:
    """Calculate MACD (Moving Average Convergence Divergence).
    
    Args:
        prices: Price series (typically close prices).
        fast_period: Fast EMA period (default 12).
        slow_period: Slow EMA period (default 26).
        signal_period: Signal line EMA period (default 9).
    
    Returns:
        Dictionary with 'macd', 'signal', and 'histogram' series.
    """
    if len(prices) < slow_period + signal_period:
        return {"macd": pd.Series(), "signal": pd.Series(), "histogram": pd.Series()}
    
    ema_fast = prices.ewm(span=fast_period, adjust=False).mean()
    ema_slow = prices.ewm(span=slow_period, adjust=False).mean()
    macd_line = ema_fast - ema_slow
    signal_line = macd_line.ewm(span=signal_period, adjust=False).mean()
    histogram = macd_line - signal_line
    
    return {
        "macd": macd_line,
        "signal": signal_line,
        "histogram": histogram,
    }


def calculate_stochastic(
    high: pd.Series,
    low: pd.Series,
    close: pd.Series,
    k_period: int = 14,
    d_period: int = 3,
) -> dict[str, pd.Series]:
    """Calculate Stochastic Oscillator (%K and %D).
    
    Args:
        high: High price series.
        low: Low price series.
        close: Close price series.
        k_period: %K period (default 14).
        d_period: %D period (default 3).
    
    Returns:
        Dictionary with 'k' (%K) and 'd' (%D) series.
    """
    if len(close) < k_period:
        return {"k": pd.Series(), "d": pd.Series()}
    
    lowest_low = low.rolling(window=k_period).min()
    highest_high = high.rolling(window=k_period).max()
    
    k_percent = 100 * ((close - lowest_low) / (highest_high - lowest_low))
    d_percent = k_percent.rolling(window=d_period).mean()
    
    return {
        "k": k_percent,
        "d": d_percent,
    }


def calculate_adx(
    high: pd.Series,
    low: pd.Series,
    close: pd.Series,
    period: int = 14,
) -> dict[str, pd.Series]:
    """Calculate ADX (Average Directional Index).
    
    Measures trend strength (0-100), higher values indicate stronger trend.
    
    Args:
        high: High price series.
        low: Low price series.
        close: Close price series.
        period: ADX period (default 14).
    
    Returns:
        Dictionary with 'adx', '+di', and '-di' series.
    """
    if len(close) < period * 2:
        return {"adx": pd.Series(), "+di": pd.Series(), "-di": pd.Series()}
    
    # Calculate True Range
    tr1 = high - low
    tr2 = abs(high - close.shift())
    tr3 = abs(low - close.shift())
    tr = pd.concat([tr1, tr2, tr3], axis=1).max(axis=1)
    
    # Calculate Directional Movement
    plus_dm = high.diff()
    minus_dm = -low.diff()
    plus_dm[plus_dm < 0] = 0
    minus_dm[minus_dm < 0] = 0
    
    # Calculate smoothed values
    atr = tr.rolling(window=period).mean()
    plus_di = 100 * (plus_dm.rolling(window=period).mean() / atr)
    minus_di = 100 * (minus_dm.rolling(window=period).mean() / atr)
    
    # Calculate DX and ADX
    dx = 100 * abs(plus_di - minus_di) / (plus_di + minus_di)
    adx = dx.rolling(window=period).mean()
    
    return {
        "adx": adx,
        "+di": plus_di,
        "-di": minus_di,
    }


def calculate_atr(
    high: pd.Series,
    low: pd.Series,
    close: pd.Series,
    period: int = 14,
) -> pd.Series:
    """Calculate ATR (Average True Range).
    
    Measures volatility/price movement range.
    
    Args:
        high: High price series.
        low: Low price series.
        close: Close price series.
        period: ATR period (default 14).
    
    Returns:
        ATR series.
    """
    if len(close) < period:
        return pd.Series()
    
    # Calculate True Range
    tr1 = high - low
    tr2 = abs(high - close.shift())
    tr3 = abs(low - close.shift())
    tr = pd.concat([tr1, tr2, tr3], axis=1).max(axis=1)
    
    # Calculate ATR (smoothed moving average of TR)
    atr = tr.rolling(window=period).mean()
    
    return atr
