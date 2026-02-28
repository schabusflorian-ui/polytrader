#!/usr/bin/env python3
"""
Factor Discovery Workflow Runner.

Tests potential new alpha factors from historical data with built-in
data snooping prevention via train/test splits.

Usage:
    python scripts/backtest/run_factor_discovery.py [--output reports/factor_discovery.json]
"""

from __future__ import annotations

import argparse
import json
import sys
from dataclasses import asdict, dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Callable, Optional

sys.path.insert(0, str(Path(__file__).parent.parent.parent))

import numpy as np
import pandas as pd
from scipy import stats
from sqlalchemy import text

from polytrader.core.logging import setup_logging, get_logger
from polytrader.data.storage import get_database

setup_logging()
logger = get_logger(__name__)


@dataclass
class FactorTestResult:
    """Result of testing a single factor."""
    factor_name: str
    description: str
    train_ic: float
    test_ic: float
    train_pvalue: float
    test_pvalue: float
    ic_decay: float  # How much IC dropped from train to test
    sample_size: int
    data_snooping_risk: str
    recommendation: str


@dataclass
class FactorDiscoveryReport:
    """Complete factor discovery report."""
    report_date: str
    factors_tested: int
    factors_recommended: int
    results: list[dict]
    top_factors: list[str]


def calculate_ic(factor_values: np.ndarray, returns: np.ndarray) -> tuple[float, float]:
    """Calculate Information Coefficient (Spearman correlation) and p-value.
    
    Args:
        factor_values: Factor scores.
        returns: Forward returns.
        
    Returns:
        Tuple of (IC, p-value).
    """
    if len(factor_values) < 10:
        return 0.0, 1.0
    
    # Remove NaN values
    mask = ~(np.isnan(factor_values) | np.isnan(returns))
    factor_values = factor_values[mask]
    returns = returns[mask]
    
    if len(factor_values) < 10:
        return 0.0, 1.0
    
    try:
        ic, pvalue = stats.spearmanr(factor_values, returns)
        return float(ic) if not np.isnan(ic) else 0.0, float(pvalue) if not np.isnan(pvalue) else 1.0
    except Exception:
        return 0.0, 1.0


# =========================================================================
# FACTOR DEFINITIONS
# These are potential alpha factors to test
# =========================================================================

def factor_momentum(df: pd.DataFrame, lookback: int = 20) -> Optional[float]:
    """Price momentum factor - recent returns predict future returns."""
    if len(df) < lookback:
        return None
    returns = df['close'].pct_change(lookback).iloc[-1]
    return float(returns) if not pd.isna(returns) else None


def factor_volatility(df: pd.DataFrame, lookback: int = 20) -> Optional[float]:
    """Volatility factor - low vol predicts better risk-adjusted returns."""
    if len(df) < lookback:
        return None
    vol = df['close'].pct_change().rolling(lookback).std().iloc[-1]
    return -float(vol) if not pd.isna(vol) else None  # Negative because low vol is good


def factor_mean_reversion(df: pd.DataFrame, lookback: int = 20) -> Optional[float]:
    """Mean reversion factor - deviation from moving average."""
    if len(df) < lookback:
        return None
    ma = df['close'].rolling(lookback).mean().iloc[-1]
    current = df['close'].iloc[-1]
    if ma > 0:
        deviation = (ma - current) / ma  # Positive when price below MA
        return float(deviation) if not pd.isna(deviation) else None
    return None


def factor_volume_surge(df: pd.DataFrame, lookback: int = 10) -> Optional[float]:
    """Volume surge factor - unusual volume predicts movement."""
    if len(df) < lookback or 'volume' not in df.columns:
        return None
    avg_volume = df['volume'].rolling(lookback).mean().iloc[-1]
    current_volume = df['volume'].iloc[-1]
    if avg_volume > 0:
        surge = current_volume / avg_volume
        return float(surge) if not pd.isna(surge) else None
    return None


def factor_price_level(df: pd.DataFrame) -> Optional[float]:
    """Price level factor - mid-range prices may be more predictable."""
    if len(df) < 1:
        return None
    price = df['close'].iloc[-1]
    # Favor prices near 0.5 (maximum uncertainty)
    if 0 < price < 1:
        return -abs(price - 0.5)  # Higher when closer to 0.5
    return None


def factor_trend_strength(df: pd.DataFrame, short_period: int = 5, long_period: int = 20) -> Optional[float]:
    """Trend strength factor - strength of recent trend."""
    if len(df) < long_period:
        return None
    short_ma = df['close'].rolling(short_period).mean().iloc[-1]
    long_ma = df['close'].rolling(long_period).mean().iloc[-1]
    if long_ma > 0:
        trend = (short_ma - long_ma) / long_ma
        return float(trend) if not pd.isna(trend) else None
    return None


def factor_range_compression(df: pd.DataFrame, lookback: int = 20) -> Optional[float]:
    """Range compression factor - compressed ranges may predict breakouts."""
    if len(df) < lookback or 'high' not in df.columns or 'low' not in df.columns:
        return None
    avg_range = (df['high'] - df['low']).rolling(lookback).mean().iloc[-1]
    recent_range = (df['high'] - df['low']).iloc[-5:].mean()
    if avg_range > 0:
        compression = avg_range / (recent_range + 1e-10)
        return float(compression) if not pd.isna(compression) else None
    return None


def factor_rsi_divergence(df: pd.DataFrame, period: int = 14) -> Optional[float]:
    """RSI divergence factor - extreme RSI levels may predict reversals."""
    if len(df) < period + 1:
        return None
    
    delta = df['close'].diff()
    gain = (delta.where(delta > 0, 0)).rolling(period).mean()
    loss = (-delta.where(delta < 0, 0)).rolling(period).mean()
    
    rs = gain / (loss + 1e-10)
    rsi = 100 - (100 / (1 + rs))
    
    current_rsi = rsi.iloc[-1]
    if pd.isna(current_rsi):
        return None
    
    # Favor extreme RSI (oversold < 30, overbought > 70)
    if current_rsi < 30:
        return float(30 - current_rsi)  # Positive for oversold
    elif current_rsi > 70:
        return float(70 - current_rsi)  # Negative for overbought
    return 0.0


# Factor registry
FACTORS = [
    ("momentum", "Price momentum - recent returns predict future", factor_momentum),
    ("volatility", "Low volatility predicts better risk-adjusted returns", factor_volatility),
    ("mean_reversion", "Deviation from moving average predicts reversion", factor_mean_reversion),
    ("volume_surge", "Unusual volume predicts price movement", factor_volume_surge),
    ("price_level", "Mid-range prices (near 0.5) are more predictable", factor_price_level),
    ("trend_strength", "Strong trends tend to persist", factor_trend_strength),
    ("range_compression", "Compressed ranges predict breakouts", factor_range_compression),
    ("rsi_divergence", "Extreme RSI levels predict reversals", factor_rsi_divergence),
]


def load_market_data(session, market_id: str, lookback_days: int = 30) -> pd.DataFrame:
    """Load OHLCV data for a market."""
    result = session.execute(text("""
        SELECT timestamp, open, high, low, close, volume
        FROM ohlcv_bars
        WHERE market_id = :market_id
        ORDER BY timestamp DESC
        LIMIT :limit
    """), {"market_id": market_id, "limit": lookback_days * 24})  # Assuming hourly
    
    rows = result.fetchall()
    if not rows:
        return pd.DataFrame()
    
    df = pd.DataFrame(rows, columns=['timestamp', 'open', 'high', 'low', 'close', 'volume'])
    df = df.sort_values('timestamp').reset_index(drop=True)
    
    for col in ['open', 'high', 'low', 'close', 'volume']:
        df[col] = pd.to_numeric(df[col], errors='coerce')
    
    return df


def calculate_forward_return(df: pd.DataFrame, horizon: int = 24) -> Optional[float]:
    """Calculate forward return for a market."""
    if len(df) < horizon + 1:
        return None
    
    current_price = df['close'].iloc[-(horizon + 1)]
    future_price = df['close'].iloc[-1]
    
    if current_price > 0:
        return float((future_price - current_price) / current_price)
    return None


def test_factor(
    factor_name: str,
    description: str,
    factor_func: Callable,
    market_data: dict[str, pd.DataFrame],
    train_ratio: float = 0.7,
) -> FactorTestResult:
    """Test a single factor with train/test split.
    
    Args:
        factor_name: Name of the factor.
        description: Factor description.
        factor_func: Function to calculate factor value.
        market_data: Dict of market_id -> OHLCV DataFrame.
        train_ratio: Fraction of data for training.
        
    Returns:
        FactorTestResult with metrics.
    """
    # Calculate factor values and forward returns
    factor_values = []
    forward_returns = []
    timestamps = []
    
    for market_id, df in market_data.items():
        if len(df) < 50:  # Need minimum data
            continue
        
        try:
            # Use earlier data for factor, later data for return
            factor_df = df.iloc[:-24]  # Exclude last 24 bars (forward window)
            
            factor_value = factor_func(factor_df)
            forward_return = calculate_forward_return(df)
            
            if factor_value is not None and forward_return is not None:
                factor_values.append(factor_value)
                forward_returns.append(forward_return)
                timestamps.append(df['timestamp'].iloc[0])
        except Exception as e:
            continue
    
    if len(factor_values) < 30:
        return FactorTestResult(
            factor_name=factor_name,
            description=description,
            train_ic=0.0,
            test_ic=0.0,
            train_pvalue=1.0,
            test_pvalue=1.0,
            ic_decay=0.0,
            sample_size=len(factor_values),
            data_snooping_risk="insufficient_data",
            recommendation="REJECT - Insufficient data",
        )
    
    # Sort by timestamp and split
    sorted_indices = np.argsort(timestamps)
    factor_values = np.array(factor_values)[sorted_indices]
    forward_returns = np.array(forward_returns)[sorted_indices]
    
    n_train = int(len(factor_values) * train_ratio)
    
    train_factors = factor_values[:n_train]
    train_returns = forward_returns[:n_train]
    test_factors = factor_values[n_train:]
    test_returns = forward_returns[n_train:]
    
    # Calculate ICs
    train_ic, train_pvalue = calculate_ic(train_factors, train_returns)
    test_ic, test_pvalue = calculate_ic(test_factors, test_returns)
    
    # Calculate IC decay
    ic_decay = 0.0
    if abs(train_ic) > 0.01:
        ic_decay = (abs(train_ic) - abs(test_ic)) / abs(train_ic)
    
    # Assess data snooping risk
    if ic_decay > 0.5:
        data_snooping_risk = "high"
    elif ic_decay > 0.3:
        data_snooping_risk = "moderate"
    elif (train_ic > 0 and test_ic < 0) or (train_ic < 0 and test_ic > 0):
        data_snooping_risk = "high"  # Sign flip
    else:
        data_snooping_risk = "low"
    
    # Generate recommendation
    if data_snooping_risk == "high":
        recommendation = "REJECT - High data snooping risk"
    elif abs(test_ic) < 0.03:
        recommendation = "REJECT - Test IC too low"
    elif test_pvalue > 0.10:
        recommendation = "WEAK - Test IC not significant"
    elif abs(test_ic) >= 0.05 and test_pvalue < 0.05 and data_snooping_risk == "low":
        recommendation = "STRONG - Ready for production"
    else:
        recommendation = "PROMISING - Consider with caution"
    
    return FactorTestResult(
        factor_name=factor_name,
        description=description,
        train_ic=train_ic,
        test_ic=test_ic,
        train_pvalue=train_pvalue,
        test_pvalue=test_pvalue,
        ic_decay=ic_decay,
        sample_size=len(factor_values),
        data_snooping_risk=data_snooping_risk,
        recommendation=recommendation,
    )


def run_factor_discovery(
    limit: int = 500,
    min_bars: int = 50,
    output_path: Optional[str] = None,
) -> FactorDiscoveryReport:
    """Run factor discovery on historical data.
    
    Args:
        limit: Maximum markets to analyze.
        min_bars: Minimum bars required.
        output_path: Output JSON path.
        
    Returns:
        FactorDiscoveryReport with all results.
    """
    db = get_database()
    
    print("\n" + "=" * 80)
    print("FACTOR DISCOVERY WORKFLOW")
    print("=" * 80)
    print(f"\nTesting {len(FACTORS)} potential alpha factors...")
    
    with db.session() as session:
        # Load market data
        result = session.execute(text("""
            SELECT DISTINCT market_id
            FROM ohlcv_bars
            GROUP BY market_id
            HAVING COUNT(*) >= :min_bars
            LIMIT :limit
        """), {"min_bars": min_bars, "limit": limit})
        
        market_ids = [row[0] for row in result.fetchall()]
        
        print(f"Loading data for {len(market_ids)} markets...")
        
        market_data = {}
        for market_id in market_ids:
            df = load_market_data(session, market_id)
            if len(df) >= min_bars:
                market_data[market_id] = df
        
        print(f"Loaded data for {len(market_data)} markets with sufficient history")
    
    # Test each factor
    results = []
    
    print(f"\n📊 TESTING FACTORS")
    print("-" * 80)
    
    for factor_name, description, factor_func in FACTORS:
        print(f"\n  Testing: {factor_name}")
        
        result = test_factor(
            factor_name=factor_name,
            description=description,
            factor_func=factor_func,
            market_data=market_data,
        )
        
        results.append(result)
        
        status = "✓" if "STRONG" in result.recommendation or "PROMISING" in result.recommendation else "⚠"
        print(f"    {status} Train IC: {result.train_ic:+.3f}, Test IC: {result.test_ic:+.3f}")
        print(f"      Decay: {result.ic_decay:.1%}, Risk: {result.data_snooping_risk}")
        print(f"      {result.recommendation}")
    
    # Generate report
    recommended = [r for r in results if "STRONG" in r.recommendation or "PROMISING" in r.recommendation]
    
    report = FactorDiscoveryReport(
        report_date=datetime.now(timezone.utc).isoformat(),
        factors_tested=len(results),
        factors_recommended=len(recommended),
        results=[asdict(r) for r in results],
        top_factors=[r.factor_name for r in sorted(recommended, key=lambda x: abs(x.test_ic), reverse=True)],
    )
    
    # Print summary
    print("\n" + "=" * 80)
    print("FACTOR DISCOVERY RESULTS")
    print("=" * 80)
    
    print(f"\n📈 SUMMARY")
    print(f"  Factors Tested:      {report.factors_tested}")
    print(f"  Factors Recommended: {report.factors_recommended}")
    
    print(f"\n🏆 TOP FACTORS (by Test IC)")
    print("-" * 60)
    print(f"  {'Factor':<25} {'Train IC':>10} {'Test IC':>10} {'Status'}")
    print("-" * 60)
    
    for r in sorted(results, key=lambda x: abs(x.test_ic), reverse=True):
        status = "✓" if "STRONG" in r.recommendation else "~" if "PROMISING" in r.recommendation else "✗"
        print(f"  {r.factor_name:<25} {r.train_ic:>+10.3f} {r.test_ic:>+10.3f} {status}")
    
    print(f"\n💡 RECOMMENDATIONS")
    print("-" * 40)
    
    strong = [r for r in results if "STRONG" in r.recommendation]
    promising = [r for r in results if "PROMISING" in r.recommendation]
    weak = [r for r in results if "WEAK" in r.recommendation]
    rejected = [r for r in results if "REJECT" in r.recommendation]
    
    if strong:
        print(f"  STRONG: {', '.join(r.factor_name for r in strong)}")
    if promising:
        print(f"  PROMISING: {', '.join(r.factor_name for r in promising)}")
    if weak:
        print(f"  WEAK: {', '.join(r.factor_name for r in weak)}")
    if rejected:
        print(f"  REJECTED: {', '.join(r.factor_name for r in rejected)}")
    
    print("\n" + "=" * 80)
    
    if output_path:
        with open(output_path, 'w') as f:
            json.dump(asdict(report), f, indent=2, default=str)
        print(f"\nReport saved to: {output_path}")
    
    return report


def main():
    parser = argparse.ArgumentParser(
        description="Run factor discovery workflow",
    )
    parser.add_argument(
        "--limit",
        type=int,
        default=500,
        help="Maximum markets to analyze (default: 500)",
    )
    parser.add_argument(
        "--min-bars",
        type=int,
        default=50,
        help="Minimum bars required (default: 50)",
    )
    parser.add_argument(
        "--output",
        type=str,
        default="reports/factor_discovery.json",
        help="Output JSON file path",
    )
    
    args = parser.parse_args()
    
    run_factor_discovery(
        limit=args.limit,
        min_bars=args.min_bars,
        output_path=args.output,
    )


if __name__ == "__main__":
    main()
