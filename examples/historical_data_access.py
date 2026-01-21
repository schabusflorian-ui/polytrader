#!/usr/bin/env python3
"""
Historical Data Access Examples

Demonstrates how to access and use the 190K+ OHLCV bars available in the system.

Run this file to see examples of:
1. Querying historical bars from database
2. Calculating technical indicators
3. Checking data availability
4. Using data in strategy development
"""

import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent.parent / "src"))

from polytrader.data.storage import get_database, OHLCVBarRepository, MarketRepository
from polytrader.core.types import Timeframe
from datetime import datetime
import pandas as pd

print("=" * 70)
print("HISTORICAL DATA ACCESS EXAMPLES")
print("=" * 70)
print("\n190K+ OHLCV bars available across 11K+ markets")
print("Coverage: January 17-19, 2026 (47+ hours)")
print("Timeframe: 5-minute bars\n")

# Get database connection
db = get_database()

# ============================================================================
# Example 1: Query Historical Bars for a Specific Market
# ============================================================================

print("\n" + "=" * 70)
print("EXAMPLE 1: Query Historical Bars")
print("=" * 70)

with db.session() as session:
    # Get a market with data
    market_repo = MarketRepository(session)
    markets = market_repo.get_all(limit=1)
    
    if not markets:
        print("No markets found in database")
        sys.exit(1)
    
    market = markets[0]
    print(f"\nMarket: {market.question[:60]}...")
    print(f"ID: {market.id}")
    
    # Query OHLCV bars
    bar_repo = OHLCVBarRepository(session)
    bars = bar_repo.get_recent(
        market_id=market.id,
        outcome_id=market.id,  # Using market_id as proxy (would need actual outcome_id)
        timeframe=Timeframe.MINUTE_5,
        limit=100  # Last 100 bars
    )
    
    if bars:
        print(f"\nRetrieved {len(bars)} bars")
        print(f"\nFirst 5 bars:")
        for i, bar in enumerate(bars[:5], 1):
            print(f"  {i}. {bar.timestamp}: O={bar.open:.4f} H={bar.high:.4f} "
                  f"L={bar.low:.4f} C={bar.close:.4f} V={bar.volume:.0f}")
        
        print(f"\nLast 5 bars:")
        for i, bar in enumerate(bars[-5:], len(bars)-4):
            print(f"  {i}. {bar.timestamp}: O={bar.open:.4f} H={bar.high:.4f} "
                  f"L={bar.low:.4f} C={bar.close:.4f} V={bar.volume:.0f}")
    else:
        print("No bars found for this market")


# ============================================================================
# Example 2: Convert to Pandas DataFrame and Calculate Indicators
# ============================================================================

print("\n" + "=" * 70)
print("EXAMPLE 2: Calculate Technical Indicators")
print("=" * 70)

with db.session() as session:
    # Find a market with substantial data
    bar_repo = OHLCVBarRepository(session)
    market_repo = MarketRepository(session)
    
    # Get first market
    markets = market_repo.get_all(limit=1)
    if markets:
        market = markets[0]
        bars = bar_repo.get_recent(
            market_id=market.id,
            outcome_id=market.id,
            timeframe=Timeframe.MINUTE_5,
            limit=500  # Get more bars for indicators
        )
        
        if len(bars) >= 50:
            # Convert to pandas DataFrame
            data = []
            for bar in bars:
                data.append({
                    'timestamp': bar.timestamp,
                    'open': float(bar.open),
                    'high': float(bar.high),
                    'low': float(bar.low),
                    'close': float(bar.close),
                    'volume': float(bar.volume),
                })
            
            df = pd.DataFrame(data)
            df = df.sort_values('timestamp')
            df = df.set_index('timestamp')
            
            print(f"\nDataFrame shape: {df.shape}")
            print(f"Date range: {df.index.min()} to {df.index.max()}")
            
            # Calculate indicators
            df['sma_10'] = df['close'].rolling(10).mean()
            df['sma_20'] = df['close'].rolling(20).mean()
            df['sma_50'] = df['close'].rolling(50).mean()
            
            # RSI
            delta = df['close'].diff()
            gain = (delta.where(delta > 0, 0)).rolling(14).mean()
            loss = (-delta.where(delta < 0, 0)).rolling(14).mean()
            rs = gain / loss
            df['rsi'] = 100 - (100 / (1 + rs))
            
            # Bollinger Bands
            df['bb_middle'] = df['close'].rolling(20).mean()
            df['bb_std'] = df['close'].rolling(20).std()
            df['bb_upper'] = df['bb_middle'] + (df['bb_std'] * 2)
            df['bb_lower'] = df['bb_middle'] - (df['bb_std'] * 2)
            
            # Volume indicators
            df['volume_ma'] = df['volume'].rolling(20).mean()
            df['volume_ratio'] = df['volume'] / df['volume_ma']
            
            print("\nLatest indicators:")
            latest = df.iloc[-1]
            print(f"  Close: {latest['close']:.4f}")
            print(f"  SMA 10: {latest['sma_10']:.4f}")
            print(f"  SMA 20: {latest['sma_20']:.4f}")
            print(f"  SMA 50: {latest['sma_50']:.4f}")
            print(f"  RSI: {latest['rsi']:.2f}")
            print(f"  BB Upper: {latest['bb_upper']:.4f}")
            print(f"  BB Lower: {latest['bb_lower']:.4f}")
            print(f"  Volume Ratio: {latest['volume_ratio']:.2f}")
            
            # Trading signal example
            print("\nSimple Trading Logic:")
            if latest['close'] > latest['sma_20'] and latest['rsi'] < 70:
                print("  📈 BULLISH: Price above MA20, RSI not overbought")
            elif latest['close'] < latest['sma_20'] and latest['rsi'] > 30:
                print("  📉 BEARISH: Price below MA20, RSI not oversold")
            else:
                print("  ⏸️  NEUTRAL: Wait for better setup")
        else:
            print(f"Insufficient bars: {len(bars)} < 50")


# ============================================================================
# Example 3: Check Data Quality Across Markets
# ============================================================================

print("\n" + "=" * 70)
print("EXAMPLE 3: Data Quality Check")
print("=" * 70)

with db.session() as session:
    market_repo = MarketRepository(session)
    bar_repo = OHLCVBarRepository(session)
    
    # Get sample of markets
    markets = market_repo.get_all(limit=10)
    
    print(f"\nChecking data quality for {len(markets)} markets:")
    
    quality_summary = {
        'excellent': 0,  # >300 bars
        'good': 0,       # 100-300 bars
        'fair': 0,       # 20-100 bars
        'poor': 0,       # <20 bars
    }
    
    for market in markets:
        bars = bar_repo.get_recent(
            market_id=market.id,
            outcome_id=market.id,
            timeframe=Timeframe.MINUTE_5,
            limit=1000
        )
        
        bar_count = len(bars)
        
        if bar_count >= 300:
            quality = 'excellent'
            symbol = '🟢'
        elif bar_count >= 100:
            quality = 'good'
            symbol = '🟡'
        elif bar_count >= 20:
            quality = 'fair'
            symbol = '🟠'
        else:
            quality = 'poor'
            symbol = '🔴'
        
        quality_summary[quality] += 1
        
        question = market.question[:40] + '...' if len(market.question) > 40 else market.question
        print(f"  {symbol} {question:45s} {bar_count:4d} bars ({quality})")
    
    print(f"\nQuality Summary:")
    print(f"  🟢 Excellent (>300 bars): {quality_summary['excellent']}")
    print(f"  🟡 Good (100-300 bars):   {quality_summary['good']}")
    print(f"  🟠 Fair (20-100 bars):    {quality_summary['fair']}")
    print(f"  🔴 Poor (<20 bars):       {quality_summary['poor']}")


# ============================================================================
# Example 4: Use in Strategy Development Pattern
# ============================================================================

print("\n" + "=" * 70)
print("EXAMPLE 4: Strategy Development Pattern")
print("=" * 70)

print("""
This is how you'd use historical data in a strategy:

```python
from polytrader.signals.polymarket.strategies import BaseStrategy
from polytrader.signals.polymarket.strategies.strategy_result import StrategyResult
from polytrader.core.models import Signal, SignalDirection
from decimal import Decimal

class MyStrategy(BaseStrategy):
    name = "my_strategy"
    version = "1.0.0"
    
    def analyze(self, market, market_data, context):
        # 1. Check if OHLCV data is available
        if market_data.ohlcv_data is None:
            return StrategyResult(
                strategy_name=self.name,
                signals=[],
                confidence=0.0,
                metadata={"skip_reason": "no_ohlcv_data"}
            )
        
        df = market_data.ohlcv_data
        
        # 2. Check minimum bars
        if len(df) < 20:
            return StrategyResult(
                strategy_name=self.name,
                signals=[],
                confidence=0.0,
                metadata={"skip_reason": "insufficient_bars"}
            )
        
        # 3. Calculate indicators
        df['ma_20'] = df['close'].rolling(20).mean()
        
        # 4. Generate signal
        current_price = df['close'].iloc[-1]
        current_ma = df['ma_20'].iloc[-1]
        
        if current_price > current_ma:
            signal = Signal(
                market_id=market.id,
                outcome_id=market_data.outcome_id,
                direction=SignalDirection.LONG,
                strength=0.8,
                price=Decimal(str(current_price)),
                source=self.name,
            )
            return StrategyResult(
                strategy_name=self.name,
                signals=[signal],
                confidence=0.8,
            )
        
        return StrategyResult(strategy_name=self.name, signals=[])
```

Key Points:
1. Always check if market_data.ohlcv_data exists
2. Verify minimum bar count for your indicators
3. Calculate indicators on the DataFrame
4. Generate signals based on indicator values
5. Handle edge cases gracefully
""")


# ============================================================================
# Example 5: Database Query Summary
# ============================================================================

print("\n" + "=" * 70)
print("EXAMPLE 5: Overall Data Summary")
print("=" * 70)

with db.session() as session:
    from sqlalchemy import text
    
    # Total bars
    result = session.execute(text('SELECT COUNT(*) FROM ohlcv_bars'))
    total_bars = result.scalar()
    
    # Unique markets
    result = session.execute(text('SELECT COUNT(DISTINCT market_id) FROM ohlcv_bars'))
    unique_markets = result.scalar()
    
    # Date range
    result = session.execute(text('SELECT MIN(timestamp), MAX(timestamp) FROM ohlcv_bars'))
    row = result.fetchone()
    min_date, max_date = row[0], row[1]
    
    # Coverage hours
    if min_date and max_date:
        coverage_hours = (max_date - min_date).total_seconds() / 3600
    else:
        coverage_hours = 0
    
    print(f"\nDatabase Summary:")
    print(f"  Total OHLCV bars: {total_bars:,}")
    print(f"  Unique markets: {unique_markets:,}")
    print(f"  Date range: {min_date} to {max_date}")
    print(f"  Coverage: {coverage_hours:.1f} hours")
    print(f"  Timeframe: 5-minute bars")
    
    # Average bars per market
    if unique_markets > 0:
        avg_bars = total_bars / unique_markets
        print(f"  Avg bars per market: {avg_bars:.1f}")


print("\n" + "=" * 70)
print("SUMMARY")
print("=" * 70)
print("""
You now have access to substantial historical data for strategy development!

Next Steps:
1. Read: docs/HISTORICAL_DATA_ACCESS_GUIDE.md
2. Develop: Create strategies using market_data.ohlcv_data
3. Backtest: Test strategies with BacktestEngine
4. Deploy: Run live with confidence in your indicators

Key Limitations:
- 5-minute bars only (resample for higher timeframes)
- 2-day window (47 hours)
- Short-term indicators only (MA 10/20/50, RSI, Bollinger Bands)

The data exists and is ready to use. Build great strategies!
""")
print("=" * 70)
