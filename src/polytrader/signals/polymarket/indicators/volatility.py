"""
Volatility indicators for market analysis.

Includes RSI, Bollinger Bands, and volatility measures.
"""

from __future__ import annotations

from typing import Optional

import pandas as pd


def calculate_rsi(prices: pd.Series, period: int = 14) -> pd.Series:
    """Calculate RSI (Relative Strength Index).
    
    Momentum oscillator measuring speed and magnitude of price changes.
    Values range from 0-100, with >70 overbought and <30 oversold.
    
    Args:
        prices: Price series (typically close prices).
        period: RSI period (default 14).
    
    Returns:
        RSI series (0-100).
    """
    if len(prices) < period + 1:
        return pd.Series()
    
    delta = prices.diff()
    gain = (delta.where(delta > 0, 0)).rolling(window=period).mean()
    loss = (-delta.where(delta < 0, 0)).rolling(window=period).mean()
    
    rs = gain / loss
    rsi = 100 - (100 / (1 + rs))
    
    return rsi


def calculate_bollinger_bands(
    prices: pd.Series,
    period: int = 20,
    num_std: float = 2.0,
) -> dict[str, pd.Series]:
    """Calculate Bollinger Bands.
    
    Upper and lower bands based on moving average and standard deviation.
    
    Args:
        prices: Price series (typically close prices).
        period: Moving average period (default 20).
        num_std: Number of standard deviations (default 2.0).
    
    Returns:
        Dictionary with 'upper', 'middle' (SMA), and 'lower' series.
    """
    if len(prices) < period:
        return {"upper": pd.Series(), "middle": pd.Series(), "lower": pd.Series()}
    
    sma = prices.rolling(window=period).mean()
    std = prices.rolling(window=period).std()
    
    upper = sma + (num_std * std)
    lower = sma - (num_std * std)
    
    return {
        "upper": upper,
        "middle": sma,
        "lower": lower,
    }


def calculate_volatility(
    prices: pd.Series,
    period: int = 20,
    method: str = "std",
) -> pd.Series:
    """Calculate price volatility.
    
    Args:
        prices: Price series (typically close prices).
        period: Period for volatility calculation (default 20).
        method: Method ('std' for standard deviation, 'range' for high-low range).
    
    Returns:
        Volatility series.
    """
    if len(prices) < period:
        return pd.Series()
    
    if method == "std":
        returns = prices.pct_change()
        volatility = returns.rolling(window=period).std()
    elif method == "range":
        # Use price range as volatility measure
        volatility = (prices.rolling(window=period).max() - prices.rolling(window=period).min()) / prices.rolling(window=period).mean()
    else:
        raise ValueError(f"Unknown volatility method: {method}")
    
    return volatility
