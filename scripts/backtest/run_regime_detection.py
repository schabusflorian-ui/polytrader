#!/usr/bin/env python3
"""
Regime Detection Runner.

Analyzes historical market data to classify market regimes and suggest
appropriate strategies for each market condition.

Usage:
    python scripts/backtest/run_regime_detection.py [--limit 100] [--output reports/regime_analysis.json]
"""

from __future__ import annotations

import argparse
import json
import sys
from collections import defaultdict
from dataclasses import asdict
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent.parent))

import pandas as pd
from sqlalchemy import text

from polytrader.backtest.regime_detector import (
    RegimeDetector,
    RegimeClassification,
    MarketRegime,
    create_regime_report,
)
from polytrader.core.logging import setup_logging, get_logger
from polytrader.data.storage import get_database

setup_logging()
logger = get_logger(__name__)


def load_market_ohlcv(session, market_id: str, limit: int = 500) -> pd.DataFrame:
    """Load OHLCV data for a market.
    
    Args:
        session: Database session.
        market_id: Market ID.
        limit: Maximum bars to load.
        
    Returns:
        DataFrame with OHLCV data.
    """
    result = session.execute(text("""
        SELECT timestamp, open, high, low, close, volume
        FROM ohlcv_bars
        WHERE market_id = :market_id
        ORDER BY timestamp DESC
        LIMIT :limit
    """), {"market_id": market_id, "limit": limit})
    
    rows = result.fetchall()
    
    if not rows:
        return pd.DataFrame()
    
    df = pd.DataFrame(rows, columns=['timestamp', 'open', 'high', 'low', 'close', 'volume'])
    df = df.sort_values('timestamp')
    
    # Convert to float
    for col in ['open', 'high', 'low', 'close', 'volume']:
        df[col] = pd.to_numeric(df[col], errors='coerce')
    
    return df


def run_regime_analysis(
    limit: int = 100,
    min_bars: int = 50,
    output_path: str = None,
) -> dict:
    """Run regime analysis on historical data.
    
    Args:
        limit: Maximum markets to analyze.
        min_bars: Minimum bars required for analysis.
        output_path: Output JSON path.
        
    Returns:
        Analysis results dict.
    """
    db = get_database()
    detector = RegimeDetector()
    
    print("\n" + "=" * 80)
    print("MARKET REGIME DETECTION")
    print("=" * 80)
    
    with db.session() as session:
        # Get markets with sufficient data
        result = session.execute(text("""
            SELECT DISTINCT market_id
            FROM ohlcv_bars
            GROUP BY market_id
            HAVING COUNT(*) >= :min_bars
            ORDER BY COUNT(*) DESC
            LIMIT :limit
        """), {"min_bars": min_bars, "limit": limit})
        
        market_ids = [row[0] for row in result.fetchall()]
        
        print(f"\nAnalyzing {len(market_ids)} markets with {min_bars}+ bars...")
        
        classifications = []
        regime_counts = defaultdict(int)
        strategy_recommendations = defaultdict(int)
        
        for i, market_id in enumerate(market_ids):
            ohlcv_df = load_market_ohlcv(session, market_id)
            
            if len(ohlcv_df) < min_bars:
                continue
            
            try:
                classification = detector.classify_regime(
                    ohlcv_df=ohlcv_df,
                    market_id=market_id,
                )
                
                classifications.append(classification)
                regime_counts[classification.regime.value] += 1
                
                for strategy in classification.suggested_strategies:
                    strategy_recommendations[strategy] += 1
                
                if (i + 1) % 20 == 0:
                    print(f"  Processed {i + 1}/{len(market_ids)} markets...")
                    
            except Exception as e:
                logger.warning(
                    "regime_detection_failed",
                    market_id=market_id,
                    error=str(e),
                )
    
    # Generate report
    print("\n" + create_regime_report(classifications))
    
    # Detailed analysis
    print("\n📊 REGIME ANALYSIS SUMMARY")
    print("-" * 50)
    
    total = len(classifications)
    print(f"Total Markets Analyzed: {total}")
    print(f"\nRegime Distribution:")
    for regime, count in sorted(regime_counts.items(), key=lambda x: -x[1]):
        pct = 100 * count / total if total > 0 else 0
        bar = "█" * int(pct / 5)
        print(f"  {regime:<20} {count:>4} ({pct:>5.1f}%) {bar}")
    
    print(f"\n🎯 STRATEGY RECOMMENDATIONS")
    print("-" * 50)
    print("Based on current market regimes, allocate resources to:")
    
    for strategy, count in sorted(strategy_recommendations.items(), key=lambda x: -x[1])[:10]:
        pct = 100 * count / total if total > 0 else 0
        print(f"  {strategy:<40} {pct:>5.1f}%")
    
    # Calculate regime-specific metrics
    print(f"\n📈 REGIME CHARACTERISTICS")
    print("-" * 50)
    
    regime_metrics = defaultdict(lambda: {"volatility": [], "adx": [], "hurst": []})
    
    for c in classifications:
        regime_metrics[c.regime.value]["volatility"].append(c.indicators.volatility)
        regime_metrics[c.regime.value]["adx"].append(c.indicators.adx)
        regime_metrics[c.regime.value]["hurst"].append(c.indicators.hurst_exponent)
    
    for regime, metrics in sorted(regime_metrics.items()):
        if metrics["volatility"]:
            avg_vol = sum(metrics["volatility"]) / len(metrics["volatility"])
            avg_adx = sum(metrics["adx"]) / len(metrics["adx"])
            avg_hurst = sum(metrics["hurst"]) / len(metrics["hurst"])
            print(f"\n  {regime}:")
            print(f"    Avg Volatility: {avg_vol:.3f}")
            print(f"    Avg ADX:        {avg_adx:.1f}")
            print(f"    Avg Hurst:      {avg_hurst:.2f}")
    
    print("\n" + "=" * 80)
    
    # Prepare output
    output = {
        "analysis_date": datetime.now(timezone.utc).isoformat(),
        "markets_analyzed": total,
        "regime_distribution": dict(regime_counts),
        "strategy_recommendations": dict(strategy_recommendations),
        "classifications": [
            {
                "market_id": c.market_id,
                "regime": c.regime.value,
                "confidence": c.confidence,
                "suggested_strategies": c.suggested_strategies,
                "indicators": {
                    "adx": c.indicators.adx,
                    "volatility": c.indicators.volatility,
                    "hurst_exponent": c.indicators.hurst_exponent,
                    "momentum": c.indicators.momentum,
                    "trend_direction": c.indicators.trend_direction,
                },
            }
            for c in classifications[:100]  # Limit for file size
        ],
    }
    
    if output_path:
        with open(output_path, 'w') as f:
            json.dump(output, f, indent=2, default=str)
        print(f"\nReport saved to: {output_path}")
    
    return output


def main():
    parser = argparse.ArgumentParser(
        description="Run market regime detection on historical data",
    )
    parser.add_argument(
        "--limit",
        type=int,
        default=200,
        help="Maximum markets to analyze (default: 200)",
    )
    parser.add_argument(
        "--min-bars",
        type=int,
        default=50,
        help="Minimum bars required for analysis (default: 50)",
    )
    parser.add_argument(
        "--output",
        type=str,
        default="reports/regime_analysis.json",
        help="Output JSON file path",
    )
    
    args = parser.parse_args()
    
    run_regime_analysis(
        limit=args.limit,
        min_bars=args.min_bars,
        output_path=args.output,
    )


if __name__ == "__main__":
    main()
