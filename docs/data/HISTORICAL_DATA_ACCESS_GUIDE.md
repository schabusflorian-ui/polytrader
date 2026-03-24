# Historical Data Access Guide

**Last Updated**: 2026-01-19  
**Status**: ✅ Large backfill complete - 190K+ bars available

---

## Executive Summary

As of January 19, 2026, the Polytrader system has **190,154 OHLCV bars** covering **11,043 markets** with **47+ hours of historical data**. This data is ready for strategy development, backtesting, and live trading.

**Quick Stats:**
- **Total Bars**: 190,154
- **Timeframe**: 5-minute bars
- **Date Range**: January 17-19, 2026 (47+ hours)
- **Markets**: 11,043 unique markets
- **Outcomes**: 11,043 unique outcomes
- **Quality**: Top markets have 390-417 bars (full continuous coverage)

---

## What Data is Available

### ✅ OHLCV Bars (Fully Populated)

**Available**: 190,154 bars across 11,043 markets

**Coverage Details:**
- **Timeframe**: 5-minute bars only
- **Date Range**: 2026-01-17 22:00:00 to 2026-01-19 20:35:00
- **Continuity**: Most active markets have complete 47-hour coverage
- **Quality**: Sufficient for technical indicators (MA, RSI, Bollinger Bands, etc.)

**Top Markets by Bar Count:**
1. André Ventura Portugal presidential election: 417 bars
2. Seattle Seahawks Super Bowl: 409 bars
3. António José Seguro Portugal presidential: 405 bars
4. Fed interest rates January 2026: 391 bars
5. US strikes Iran by January 31: 390 bars

### ❌ Not Yet Available

**Orderbook Snapshots**: 0 (collection infrastructure ready, not yet started)
**Trade Data**: 0 (requires user authentication)

---

## How to Access Historical Data

### Method 1: In Strategy `analyze()` Method (Recommended)

When your strategy's `analyze()` method is called, historical data is automatically loaded into `market_data.ohlcv_data`:

```python
from polytrader.signals.polymarket.strategies import BaseStrategy
from polytrader.signals.polymarket.strategies.market_data import MarketData
from polytrader.signals.polymarket.strategies.strategy_context import StrategyContext
from polytrader.signals.polymarket.strategies.strategy_result import StrategyResult
from polytrader.core.models_polymarket import Market

class MyStrategy(BaseStrategy):
    def analyze(
        self,
        market: Market,
        market_data: MarketData,
        context: StrategyContext,
    ) -> StrategyResult:
        # Check if OHLCV data is available
        if market_data.ohlcv_data is None:
            return StrategyResult(
                strategy_name=self.name,
                signals=[],
                confidence=0.0,
                metadata={"reason": "No OHLCV data available"},
            )
        
        # Access the pandas DataFrame
        df = market_data.ohlcv_data
        
        # Check minimum bars for indicators
        if len(df) < 20:
            return StrategyResult(
                strategy_name=self.name,
                signals=[],
                confidence=0.0,
                metadata={"reason": f"Insufficient bars: {len(df)} < 20"},
            )
        
        # Calculate indicators
        df['ma_20'] = df['close'].rolling(window=20).mean()
        df['rsi_14'] = self._calculate_rsi(df['close'], period=14)
        
        # Current values
        current_price = df['close'].iloc[-1]
        current_ma = df['ma_20'].iloc[-1]
        current_rsi = df['rsi_14'].iloc[-1]
        
        # Generate trading logic
        if current_price > current_ma and current_rsi < 70:
            # Bullish signal
            signal = Signal(
                market_id=market.id,
                outcome_id=market_data.outcome_id,
                direction=SignalDirection.LONG,
                strength=0.8,
                price=Decimal(str(current_price)),
                source=self.name,
                metadata={
                    "ma_20": str(current_ma),
                    "rsi_14": str(current_rsi),
                }
            )
            return StrategyResult(
                strategy_name=self.name,
                signals=[signal],
                confidence=0.8,
            )
        
        return StrategyResult(strategy_name=self.name, signals=[])
```

### Method 2: Direct Database Query

For advanced use cases or debugging, query the database directly:

```python
from polytrader.data.storage import OHLCVBarRepository, get_database
from polytrader.core.types import Timeframe
from datetime import datetime, timedelta

# Get database connection
db = get_database()

with db.session() as session:
    # Create repository
    repo = OHLCVBarRepository(session)
    
    # Query recent bars
    bars = repo.get_recent(
        market_id="0xa7e13cf2e6692ff79e13aa00ce1748be17fe79fc",
        outcome_id="0x74d1f61f284f98b76df8d87d862b2f558c4e5667e9e9e3fc3f6cb4e7e2f",
        timeframe=Timeframe.MINUTE_5,
        limit=100  # Last 100 bars (~8.3 hours)
    )
    
    # Process bars
    print(f"Retrieved {len(bars)} bars")
    for bar in bars[-5:]:  # Last 5 bars
        print(f"{bar.timestamp}: O={bar.open:.4f} H={bar.high:.4f} "
              f"L={bar.low:.4f} C={bar.close:.4f} V={bar.volume:.0f}")
    
    # Query bars in date range
    start_date = datetime(2026, 1, 18, 0, 0, 0)
    end_date = datetime(2026, 1, 19, 0, 0, 0)
    
    bars_range = repo.get_range(
        market_id="market_id_here",
        outcome_id="outcome_id_here",
        timeframe=Timeframe.MINUTE_5,
        start_date=start_date,
        end_date=end_date,
    )
    print(f"Bars in range: {len(bars_range)}")
```

### Method 3: Through BacktestEngine (Automatic)

When running backtests, data is automatically loaded by the `DataProvider`:

```python
from polytrader.backtest import BacktestEngine
from polytrader.data.storage import get_database
from datetime import datetime

# Create engine
engine = BacktestEngine(database=get_database())

# Run backtest - data loaded automatically
result = engine.run(
    strategy=my_strategy,
    markets=markets,
    start_date=datetime(2026, 1, 17, 22, 0, 0),
    end_date=datetime(2026, 1, 19, 20, 0, 0),
    initial_capital=10000,
)

# Data was automatically:
# 1. Loaded from database via DataProvider
# 2. Filtered to prevent look-ahead bias
# 3. Passed to strategy at each time step
```

---

## Common Use Cases

### Use Case 1: Calculate Technical Indicators

```python
def analyze(self, market: Market, market_data: MarketData, context: StrategyContext) -> StrategyResult:
    df = market_data.ohlcv_data
    
    if df is None or len(df) < 50:
        return StrategyResult(strategy_name=self.name, signals=[])
    
    # Simple Moving Averages
    df['sma_10'] = df['close'].rolling(10).mean()
    df['sma_20'] = df['close'].rolling(20).mean()
    df['sma_50'] = df['close'].rolling(50).mean()
    
    # Exponential Moving Average
    df['ema_12'] = df['close'].ewm(span=12).mean()
    
    # Bollinger Bands
    df['bb_middle'] = df['close'].rolling(20).mean()
    df['bb_std'] = df['close'].rolling(20).std()
    df['bb_upper'] = df['bb_middle'] + (df['bb_std'] * 2)
    df['bb_lower'] = df['bb_middle'] - (df['bb_std'] * 2)
    
    # RSI
    delta = df['close'].diff()
    gain = (delta.where(delta > 0, 0)).rolling(14).mean()
    loss = (-delta.where(delta < 0, 0)).rolling(14).mean()
    rs = gain / loss
    df['rsi'] = 100 - (100 / (1 + rs))
    
    # Use indicators for signal generation
    current_price = df['close'].iloc[-1]
    current_rsi = df['rsi'].iloc[-1]
    # ... generate signals
```

### Use Case 2: Check Data Availability

```python
def analyze(self, market: Market, market_data: MarketData, context: StrategyContext) -> StrategyResult:
    # Defensive check
    if market_data.ohlcv_data is None:
        return StrategyResult(
            strategy_name=self.name,
            signals=[],
            confidence=0.0,
            metadata={"skip_reason": "no_ohlcv_data"}
        )
    
    df = market_data.ohlcv_data
    required_bars = 20  # For 20-period MA
    
    if len(df) < required_bars:
        return StrategyResult(
            strategy_name=self.name,
            signals=[],
            confidence=0.0,
            metadata={
                "skip_reason": "insufficient_bars",
                "have": len(df),
                "need": required_bars,
            }
        )
    
    # Proceed with analysis
    # ...
```

### Use Case 3: Multi-Timeframe Analysis

Currently only 5-minute bars are available. To create higher timeframes, resample:

```python
def analyze(self, market: Market, market_data: MarketData, context: StrategyContext) -> StrategyResult:
    df_5m = market_data.ohlcv_data
    
    if df_5m is None or len(df_5m) < 60:
        return StrategyResult(strategy_name=self.name, signals=[])
    
    # Resample to 1-hour bars
    df_1h = df_5m.resample('1H', on='timestamp').agg({
        'open': 'first',
        'high': 'max',
        'low': 'min',
        'close': 'last',
        'volume': 'sum',
    }).dropna()
    
    # Now analyze both timeframes
    trend_1h = self._get_trend(df_1h)
    entry_5m = self._get_entry_signal(df_5m)
    
    # Trade in direction of 1h trend, entry on 5m signal
    if trend_1h == 'bullish' and entry_5m == 'buy':
        # Generate long signal
        pass
```

### Use Case 4: Volume Analysis

```python
def analyze(self, market: Market, market_data: MarketData, context: StrategyContext) -> StrategyResult:
    df = market_data.ohlcv_data
    
    if df is None or len(df) < 20:
        return StrategyResult(strategy_name=self.name, signals=[])
    
    # Calculate average volume
    avg_volume = df['volume'].rolling(20).mean()
    current_volume = df['volume'].iloc[-1]
    
    # Volume spike detection
    if current_volume > avg_volume.iloc[-1] * 2.0:
        # Significant volume spike
        price_change = (df['close'].iloc[-1] - df['close'].iloc[-2]) / df['close'].iloc[-2]
        
        if price_change > 0.02:  # 2% up with volume
            # Strong bullish signal
            signal = Signal(...)
            return StrategyResult(signals=[signal], confidence=0.9)
```

---

## Data Limitations & Considerations

### Current Limitations

1. **Timeframe**: Only 5-minute bars available
   - No 1-hour or 1-day aggregations yet
   - Must resample if higher timeframes needed

2. **Time Window**: 47 hours of data (2+ days)
   - Sufficient for: Short-term MAs (10, 20, 50 periods)
   - Insufficient for: Long-term MAs (200 periods), weekly patterns

3. **No Orderbook History**: Microstructure strategies limited
   - Can't analyze historical bid/ask spreads
   - Can't detect historical order flow
   - Real-time collection coming soon

4. **No Trade Data**: Can't analyze execution history
   - Trade-level analysis not possible
   - Must infer from OHLCV bars

### Best Practices

**✅ DO:**
- Check for `None` before accessing `market_data.ohlcv_data`
- Verify minimum bar count before calculating indicators
- Use appropriate indicator periods (≤50 for current data)
- Resample to higher timeframes if needed
- Handle missing data gracefully

**❌ DON'T:**
- Assume data always exists
- Use indicators requiring >100 bars (not enough history)
- Use weekly/monthly patterns (insufficient time window)
- Ignore data quality checks

### Recommended Indicators (47-hour window)

**Works Well** (sufficient data):
- Moving Averages: 5, 10, 20, 50 periods
- RSI: 14 periods
- Bollinger Bands: 20 periods
- MACD: 12/26/9 (borderline, but usable)
- Stochastic: 14 periods
- Volume analysis: 20-period average

**Not Recommended** (insufficient data):
- 200-period MA (needs 16+ hours continuous data per market)
- Weekly patterns (need 7+ days)
- Monthly seasonality (need 30+ days)
- Long-term trend analysis

---

## Checking Data Coverage for a Market

```python
from polytrader.data.storage import OHLCVBarRepository, get_database
from polytrader.core.types import Timeframe

def check_market_data_quality(market_id: str, outcome_id: str):
    """Check data availability and quality for a market."""
    db = get_database()
    
    with db.session() as session:
        repo = OHLCVBarRepository(session)
        
        # Get all bars
        bars = repo.get_recent(
            market_id=market_id,
            outcome_id=outcome_id,
            timeframe=Timeframe.MINUTE_5,
            limit=10000,
        )
        
        if not bars:
            print(f"❌ No data for market {market_id[:12]}...")
            return None
        
        # Analyze coverage
        timestamps = [bar.timestamp for bar in bars]
        start = min(timestamps)
        end = max(timestamps)
        duration_hours = (end - start).total_seconds() / 3600
        
        # Calculate gaps
        timestamps.sort()
        gaps = []
        for i in range(1, len(timestamps)):
            gap_minutes = (timestamps[i] - timestamps[i-1]).total_seconds() / 60
            if gap_minutes > 6:  # More than 1 bar missing
                gaps.append(gap_minutes)
        
        print(f"✅ Market: {market_id[:12]}...")
        print(f"   Bars: {len(bars)}")
        print(f"   Coverage: {duration_hours:.1f} hours")
        print(f"   Start: {start}")
        print(f"   End: {end}")
        print(f"   Gaps: {len(gaps)} (avg {sum(gaps)/len(gaps) if gaps else 0:.1f} min)")
        print(f"   Quality: {'Excellent' if len(gaps) == 0 else 'Good' if len(gaps) < 5 else 'Fair'}")
        
        return {
            'bars': len(bars),
            'hours': duration_hours,
            'gaps': len(gaps),
            'quality': 'excellent' if len(gaps) == 0 else 'good' if len(gaps) < 5 else 'fair',
        }

# Usage
check_market_data_quality("market_id_here", "outcome_id_here")
```

---

## Future Data Collection

### Coming Soon

**Orderbook Snapshots** (infrastructure ready):
- Real-time collection via WebSocket
- Full bid/ask depth
- Sub-second granularity
- Will enable microstructure strategies

**Trade Data** (requires authentication):
- User-specific trade history
- Execution analysis
- Slippage tracking

### How to Prepare

1. **Design strategies to be data-flexible**:
   ```python
   def analyze(self, market, market_data, context):
       # Use OHLCV if available
       if market_data.ohlcv_data is not None:
           # OHLCV-based logic
           pass
       
       # Use orderbook if available (future)
       if market_data.orderbook is not None:
           # Microstructure logic
           pass
       
       # Combine both if available
       if market_data.ohlcv_data and market_data.orderbook:
           # Enhanced logic
           pass
   ```

2. **Use SignalEngine's data loading** - automatically loads all available data types

3. **Test with current data** - OHLCV strategies work now, will enhance later

---

## Examples

See [`examples/historical_data_access.py`](../examples/historical_data_access.py) for complete working examples.

---

## Troubleshooting

### Issue: `market_data.ohlcv_data` is None

**Causes:**
- Market has no historical data (check database)
- Outcome ID incorrect
- Data not loaded (check SignalEngine config)

**Solutions:**
```python
# Defensive check
if market_data.ohlcv_data is None:
    logger.warning("no_ohlcv_data", market_id=market.id)
    return StrategyResult(strategy_name=self.name, signals=[])

# Query directly to verify
with get_database().session() as session:
    repo = OHLCVBarRepository(session)
    bars = repo.get_recent(market.id, outcome_id, Timeframe.MINUTE_5, limit=10)
    print(f"Found {len(bars)} bars")
```

### Issue: Not enough bars for indicator

**Cause:** Market has data but less than needed for indicator

**Solution:**
```python
required_bars = 50  # For 50-period MA
if len(market_data.ohlcv_data) < required_bars:
    # Skip this market or use shorter period
    return StrategyResult(strategy_name=self.name, signals=[])
```

### Issue: Gaps in data

**Cause:** Some 5-minute intervals missing (normal)

**Solution:**
```python
# Forward-fill missing data
df = market_data.ohlcv_data.copy()
df = df.resample('5T').ffill()  # Fill gaps with previous values
```

---

## Summary

**What You Have:**
- ✅ 190K+ OHLCV bars (5-minute)
- ✅ 11K+ markets covered
- ✅ 47+ hours of history
- ✅ Sufficient for technical indicators
- ✅ Ready for strategy development & backtesting

**How to Use:**
1. Access via `market_data.ohlcv_data` in strategies
2. Query directly via `OHLCVBarRepository`
3. Automatic loading in backtests

**Key Takeaway:** The "data drought" is over. You now have rich historical data to develop sophisticated trading strategies. Use it!

For questions or issues, check:
- This guide first
- [`examples/historical_data_access.py`](../examples/historical_data_access.py) for code
- Database directly to verify data availability
