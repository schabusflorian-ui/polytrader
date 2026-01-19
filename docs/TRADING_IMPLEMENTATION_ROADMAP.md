# Taking the Signal Strategy Live - Implementation Roadmap

**Goal**: Go from production-ready code to executing profitable trades

**Timeline**: 2-4 weeks to first live trade

---

## Phase 1: Market Discovery & Matching (Week 1)

### Step 1.1: Connect to Live Kalshi Data

**Goal**: Start fetching real Kalshi markets

```python
# Create a service to fetch Kalshi markets
from polytrader.data.alternative.kalshi_client import KalshiClient

async def discover_kalshi_markets():
    """Fetch live Kalshi markets."""
    kalshi = KalshiClient()
    
    # Get all open markets
    markets = await kalshi.get_markets(
        status="open",
        limit=100,
    )
    
    print(f"Found {len(markets)} open Kalshi markets")
    return markets
```

**Run it**:
```bash
python3 -c "
import asyncio
from polytrader.data.alternative.kalshi_client import KalshiClient

async def main():
    kalshi = KalshiClient()
    markets = await kalshi.get_markets(status='open', limit=10)
    for m in markets:
        print(f'{m.get(\"ticker\")}: {m.get(\"title\")}')

asyncio.run(main())
"
```

### Step 1.2: Find Matching Polymarket Markets

**Goal**: Match Kalshi markets with Polymarket markets

```python
# In your matching script
from polytrader.data.alternative.cross_platform_matcher import EnhancedCrossPlatformMatcher

async def match_markets():
    """Match Kalshi and Polymarket markets."""
    matcher = EnhancedCrossPlatformMatcher(min_similarity=0.7)
    
    # Get Polymarket markets (from your DB)
    poly_markets = await get_active_polymarket_markets()
    
    # Get Kalshi markets
    kalshi_markets = await discover_kalshi_markets()
    
    # Match them
    matches = []
    for poly_market in poly_markets:
        candidates = matcher.match_with_confidence(
            poly_market,
            kalshi_markets,
            platform="kalshi"
        )
        
        # Store high-confidence matches
        for candidate in candidates:
            if candidate.ensemble_score > 0.8:
                await store_match_in_db(candidate)
                matches.append(candidate)
    
    return matches
```

### Step 1.3: Manual Verification

**Goal**: Verify matches before trading

**Create verification script**:
```python
# scripts/verify_matches.py
async def verify_pending_matches():
    """Show pending matches for manual verification."""
    db = get_database()
    
    async with db.session() as session:
        matches = await session.execute(
            "SELECT * FROM cross_platform_markets "
            "WHERE verification_status = 'pending' "
            "AND ensemble_score > 0.7 "
            "ORDER BY ensemble_score DESC"
        )
        
        for match in matches:
            print(f"\nMatch ID: {match.id}")
            print(f"Polymarket: {match.polymarket_question}")
            print(f"Kalshi: {match.platform_question}")
            print(f"Confidence: {match.ensemble_score:.2%}")
            
            # Fetch current prices to verify
            poly_price = await get_polymarket_price(match.polymarket_market_id)
            kalshi_price = await get_kalshi_price(match.platform_ticker)
            
            print(f"PM Price: {poly_price:.2f}")
            print(f"Kalshi Price: {kalshi_price:.2f}")
            print(f"Differential: {abs(kalshi_price - poly_price):.1%}")
            
            # Manual verification
            verify = input("Verify this match? (y/n/skip): ")
            
            if verify == 'y':
                await mark_verified(match.id)
                print("✅ Verified")
            elif verify == 'n':
                await mark_rejected(match.id)
                print("❌ Rejected")
```

**Target**: Verify 20-50 high-quality matches

---

## Phase 2: Live Price Monitoring (Week 1-2)

### Step 2.1: Set Up Price Polling

**Goal**: Monitor prices on verified matches

```python
# services/price_monitor.py
from polytrader.data.alternative.price_aggregator import PriceAggregator

class LivePriceMonitor:
    """Monitor prices for verified matches."""
    
    def __init__(self):
        self.aggregator = PriceAggregator()
        self.running = False
    
    async def start(self):
        """Start monitoring prices."""
        self.running = True
        
        while self.running:
            # Get verified matches
            matches = await get_verified_matches()
            
            # Fetch prices for all matches
            for match in matches:
                try:
                    price = await self.aggregator.get_prices(match)
                    
                    # Store in database
                    await store_price(price)
                    
                    # Check for opportunities
                    if abs(price.price_differential) > 0.12:
                        print(f"🎯 Opportunity: {match.platform_ticker}")
                        print(f"   Differential: {price.price_differential:.1%}")
                    
                except Exception as e:
                    logger.error(f"Error fetching prices for {match.id}: {e}")
            
            # Wait before next poll
            await asyncio.sleep(60)  # Every 60 seconds
```

**Run it**:
```bash
python3 -c "
import asyncio
from services.price_monitor import LivePriceMonitor

async def main():
    monitor = LivePriceMonitor()
    await monitor.start()

asyncio.run(main())
"
```

### Step 2.2: Set Up Opportunity Detection

**Goal**: Detect profitable opportunities in real-time

```python
# services/opportunity_detector.py
from polytrader.data.alternative.kalshi_signal_detector import KalshiSignalDetector
from polytrader.signals.polymarket.enhanced_arbitrage_signal import EnhancedArbitrageSignalGenerator

class RealTimeOpportunityDetector:
    """Detect opportunities from live prices."""
    
    def __init__(self):
        self.signal_detector = KalshiSignalDetector(
            min_differential=0.12,
            convergence_rate=0.70  # Tune based on your data
        )
        self.signal_generator = EnhancedArbitrageSignalGenerator(
            min_expected_value=0.03,  # 3% minimum
        )
    
    async def detect_from_price(self, price):
        """Detect opportunity from price data."""
        # Detect signal opportunity
        opportunity = await self.signal_detector.detect_signal_opportunity(
            market_match_id=price.market_match_id,
            polymarket_market_id=price.polymarket_market_id,
            platform=price.platform,
            platform_ticker=price.platform_market_id,
            polymarket_price=price.polymarket_mid,
            kalshi_price=price.platform_mid,
            polymarket_spread=price.polymarket_spread,
            kalshi_spread=price.platform_spread,
            volume_24h=price.polymarket_volume_24h + price.platform_volume_24h,
            liquidity_score=self._calculate_liquidity_score(price),
        )
        
        if not opportunity:
            return None
        
        # Generate trading signal
        signal = await self.signal_generator.generate_signal(opportunity)
        
        if signal:
            # Log the opportunity
            logger.info(
                "opportunity_detected",
                market=signal['market_id'],
                strategy=signal['strategy_subtype'],
                differential=signal['price_differential'],
                expected_profit=signal['expected_edge'],
            )
            
            # Store in database
            await store_arbitrage_opportunity(opportunity)
            
            return signal
        
        return None
```

---

## Phase 3: Paper Trading (Week 2)

### Step 3.1: Implement Paper Trading Logic

**Goal**: Test execution logic without real money

```python
# services/paper_trader.py
class PaperTrader:
    """Simulate trades without executing."""
    
    def __init__(self):
        self.positions = []
        self.capital = 10000  # $10k paper money
    
    async def execute_signal(self, signal):
        """Paper trade a signal."""
        position_size = min(
            signal['recommended_position_size'],
            self.capital * 0.2  # Max 20% per trade
        )
        
        # Record the paper trade
        trade = {
            'timestamp': datetime.utcnow(),
            'signal_id': signal['signal_id'],
            'strategy': signal['strategy_subtype'],
            'market_id': signal['market_id'],
            'entry_price': signal['polymarket_price'],
            'kalshi_price': signal['kalshi_price'],
            'position_size': position_size,
            'expected_profit': signal['expected_edge'] * position_size,
            'status': 'open',
        }
        
        self.positions.append(trade)
        
        print(f"📝 Paper Trade Executed:")
        print(f"   Strategy: {trade['strategy']}")
        print(f"   Size: ${trade['position_size']:,.0f}")
        print(f"   Expected: ${trade['expected_profit']:,.0f}")
        
        # Save to database
        await store_paper_trade(trade)
        
        return trade
    
    async def check_positions(self):
        """Check if positions should be closed."""
        for position in self.positions:
            if position['status'] != 'open':
                continue
            
            # Get current price
            current_price = await get_current_price(position['market_id'])
            
            # Check if we should close
            if self._should_close(position, current_price):
                await self.close_position(position, current_price)
    
    def _should_close(self, position, current_price):
        """Determine if position should be closed."""
        if position['strategy'] == 'signal_only':
            # Close if price converged
            target = position['kalshi_price']
            if abs(current_price - target) < 0.05:  # Within 5%
                return True
            
            # Close if time passed (e.g., 7 days)
            days_open = (datetime.utcnow() - position['timestamp']).days
            if days_open > 7:
                return True
        
        elif position['strategy'] == 'true_arbitrage':
            # Arbitrage: hold to resolution
            market_resolved = await check_if_resolved(position['market_id'])
            if market_resolved:
                return True
        
        return False
```

### Step 3.2: Run Paper Trading for 1-2 Weeks

**Goal**: Validate the system with fake money

```bash
# Start paper trading
python3 -c "
import asyncio
from services.paper_trader import PaperTrader
from services.opportunity_detector import RealTimeOpportunityDetector

async def main():
    detector = RealTimeOpportunityDetector()
    trader = PaperTrader()
    
    print('Starting paper trading...')
    
    while True:
        # Check for opportunities
        signals = await detector.scan_all_markets()
        
        for signal in signals:
            await trader.execute_signal(signal)
        
        # Check existing positions
        await trader.check_positions()
        
        # Wait 60 seconds
        await asyncio.sleep(60)

asyncio.run(main())
"
```

**Track**:
- Number of opportunities detected
- Strategies chosen (signal/hybrid/arb)
- Theoretical profits
- Convergence rates

---

## Phase 4: Real Money Setup (Week 3)

### Step 4.1: Set Up Trading Accounts

**Polymarket**:
1. Create wallet (MetaMask)
2. Fund with USDC on Polygon
3. Start with $500-$1,000

**Kalshi** (if using hybrid/arbitrage):
1. Create account at kalshi.com
2. Complete KYC
3. Fund account ($1,000+)

### Step 4.2: Implement Real Execution

**Goal**: Execute trades on real platforms

```python
# services/live_trader.py
from polytrader.execution.order_executor import PolymarketExecutor

class LiveTrader:
    """Execute real trades."""
    
    def __init__(self, max_position_size=1000):
        self.poly_executor = PolymarketExecutor()
        self.max_position_size = max_position_size
        self.active_positions = []
    
    async def execute_signal(self, signal):
        """Execute a real trade."""
        # Pre-flight checks
        if not self._preflight_checks(signal):
            return None
        
        # Determine position size (start small!)
        position_size = min(
            signal['recommended_position_size'],
            self.max_position_size,
            500  # Start with max $500 per trade
        )
        
        # Execute based on strategy
        if signal['strategy_subtype'] == 'signal_only':
            # Trade only on Polymarket
            trade = await self._execute_polymarket_only(signal, position_size)
        
        elif signal['strategy_subtype'] == 'hybrid':
            # 80% Polymarket, 20% Kalshi
            trade = await self._execute_hybrid(signal, position_size)
        
        elif signal['strategy_subtype'] == 'true_arbitrage':
            # Both sides
            trade = await self._execute_arbitrage(signal, position_size)
        
        # Track position
        self.active_positions.append(trade)
        
        # Alert
        await send_alert(f"Trade executed: {signal['market_id']}")
        
        return trade
    
    def _preflight_checks(self, signal):
        """Safety checks before executing."""
        # Check if we already have position in this market
        if any(p['market_id'] == signal['market_id'] for p in self.active_positions):
            logger.warning("Already have position in this market")
            return False
        
        # Check expected value
        if signal['expected_edge'] < 0.03:
            logger.warning("Expected edge too low")
            return False
        
        # Check confidence
        if signal['confidence'] < 0.6:
            logger.warning("Confidence too low")
            return False
        
        # Check if we need manual review
        if signal['requires_manual_review']:
            logger.warning("Requires manual review")
            return False
        
        return True
    
    async def _execute_polymarket_only(self, signal, size):
        """Execute signal-only strategy."""
        # Buy on Polymarket
        side = signal['direction']  # 'buy' or 'sell'
        
        order = await self.poly_executor.place_market_order(
            market_id=signal['market_id'],
            side=side,
            size_usd=size,
        )
        
        logger.info(
            "signal_only_executed",
            market=signal['market_id'],
            size=size,
            side=side,
        )
        
        return {
            'strategy': 'signal_only',
            'polymarket_order': order,
            'kalshi_order': None,
            'size': size,
            'timestamp': datetime.utcnow(),
        }
```

### Step 4.3: Add Risk Controls

**Goal**: Protect against losses

```python
# services/risk_manager.py
class RiskManager:
    """Enforce risk limits."""
    
    def __init__(self):
        self.daily_loss_limit = 200  # $200 max loss per day
        self.max_position_size = 1000  # $1k max per position
        self.max_total_exposure = 5000  # $5k max total
        self.daily_pnl = 0
    
    def can_trade(self, signal, position_size):
        """Check if trade is allowed."""
        # Check daily loss limit
        if self.daily_pnl < -self.daily_loss_limit:
            logger.warning("Daily loss limit hit")
            return False
        
        # Check position size
        if position_size > self.max_position_size:
            logger.warning("Position size too large")
            return False
        
        # Check total exposure
        total_exposure = self._calculate_total_exposure()
        if total_exposure + position_size > self.max_total_exposure:
            logger.warning("Total exposure limit hit")
            return False
        
        # Check strategy-specific limits
        if signal['strategy_subtype'] == 'signal_only':
            # Signal-only has directional risk
            if signal['downside_risk_pct'] > 0.60:
                logger.warning("Downside risk too high")
                return False
        
        return True
```

---

## Phase 5: Live Trading (Week 3-4)

### Step 5.1: Start Small

**First Week**:
- Max $500 per trade
- Only high-confidence opportunities (>0.8 confidence)
- Only large differentials (>20%)
- Manual approval for each trade

**Sample Execution Flow**:
```python
async def conservative_trading_loop():
    """Conservative trading with manual approval."""
    detector = RealTimeOpportunityDetector()
    trader = LiveTrader(max_position_size=500)
    risk_manager = RiskManager()
    
    while True:
        # Scan for opportunities
        signals = await detector.scan_all_markets()
        
        # Filter for high quality
        high_quality = [
            s for s in signals
            if s['confidence'] > 0.8
            and s['expected_edge'] > 0.05
            and abs(s['price_differential']) > 0.20
        ]
        
        for signal in high_quality:
            # Show to user
            print(f"\n🎯 High-Quality Opportunity:")
            print(f"   Market: {signal['market_id']}")
            print(f"   Strategy: {signal['strategy_subtype']}")
            print(f"   Differential: {signal['price_differential']:.1%}")
            print(f"   Expected Profit: {signal['expected_edge']:.1%}")
            print(f"   Confidence: {signal['confidence']:.1%}")
            
            # Manual approval
            approve = input("Execute this trade? (y/n): ")
            
            if approve == 'y':
                # Risk check
                if risk_manager.can_trade(signal, 500):
                    await trader.execute_signal(signal)
                    print("✅ Trade executed!")
                else:
                    print("❌ Risk check failed")
        
        # Check positions every 10 minutes
        await trader.check_positions()
        
        await asyncio.sleep(600)
```

### Step 5.2: Monitor & Learn

**Track These Metrics**:
```python
# Daily monitoring queries
SELECT 
    strategy_subtype,
    COUNT(*) as trades,
    AVG(expected_edge) as avg_expected,
    AVG(realized_profit) as avg_realized,
    SUM(realized_profit) as total_profit
FROM trades
WHERE DATE(executed_at) = CURRENT_DATE
GROUP BY strategy_subtype;
```

**Convergence Analysis**:
```python
# For signal-only trades, track convergence
SELECT 
    market_id,
    entry_price,
    kalshi_signal_price,
    current_price,
    (current_price - entry_price) as convergence,
    CASE 
        WHEN ABS(current_price - kalshi_signal_price) < 0.05 THEN 'converged'
        WHEN current_price > entry_price THEN 'partially_converged'
        ELSE 'diverged'
    END as convergence_status
FROM signal_only_trades
WHERE status = 'open';
```

### Step 5.3: Gradually Scale

**Week 1**: $500 max per trade, manual approval
**Week 2**: $1,000 max, semi-automated (notify + timeout)
**Week 3**: $2,000 max, fully automated for high-confidence
**Week 4**: $5,000 max, normal operations

---

## Phase 6: Optimization (Ongoing)

### Step 6.1: Calibrate Parameters

**Based on your data**, adjust:

```python
# After 2 weeks of trading, calculate realized metrics
realized_convergence_rate = (
    converged_trades / total_signal_only_trades
)

# Update detector
detector = KalshiSignalDetector(
    convergence_rate=realized_convergence_rate,  # Use real data!
    min_differential=0.15,  # Adjust based on what actually profits
)

# Adjust signal generator
generator = EnhancedArbitrageSignalGenerator(
    min_expected_value=0.03,  # Lower if too conservative
    min_signal_strength=0.6,  # Adjust based on performance
)
```

### Step 6.2: A/B Test Strategies

Track performance by strategy:

| Strategy | Trades | Win Rate | Avg Profit | Best For |
|----------|--------|----------|------------|----------|
| Signal-Only | 15 | 73% | 8.2% | >25% diff |
| Hybrid | 8 | 88% | 5.1% | 15-25% diff |
| True Arb | 5 | 100% | 2.3% | 12-15% diff |

Optimize allocation based on results.

---

## Critical Implementation Checklist

### Before First Trade ✅

- [ ] Verified 20+ market matches
- [ ] Paper traded for 1+ week
- [ ] Set up risk limits
- [ ] Funded accounts (small amounts)
- [ ] Tested execution on both platforms
- [ ] Set up monitoring/alerts
- [ ] Documented kill switch procedure

### Safety Features Required ✅

- [ ] Daily loss limit ($200)
- [ ] Position size limit ($500-$1k)
- [ ] Total exposure limit ($5k)
- [ ] Manual approval for large trades
- [ ] Automatic stop if API fails
- [ ] Heartbeat monitoring
- [ ] Alert on unusual activity

### Monitoring Dashboard ✅

Track these live:
- Open positions
- P&L (realized + unrealized)
- Opportunities detected (last hour)
- Convergence rate (signal-only trades)
- Risk utilization
- API health

---

## Expected Performance

### Conservative Estimates (First Month)

**Capital**: $5,000  
**Trades per Week**: 3-5  
**Avg Trade Size**: $1,000  
**Avg Net Profit**: 3-5% per trade  

**Monthly P&L**: $500-$1,000 (10-20% return)

### Realistic Scenarios

**Good Month** (10 winning trades):
- 7 signal-only trades @ 8% avg = +$560
- 2 hybrid trades @ 5% avg = +$100
- 1 arbitrage trade @ 2% = +$20
- **Total**: +$680 (13.6% return)

**Bad Month** (2 losses, 5 wins):
- 3 winning signal trades @ 8% = +$240
- 2 losing signal trades @ -40% = -$800
- 2 hybrid trades @ 5% = +$100
- **Total**: -$460 (-9.2% return)

**Expected** (conservative):
- Win rate: 70% for signal-only
- Win rate: 85% for hybrid
- Win rate: 100% for arbitrage
- **Average monthly return**: 8-12%

---

## Quick Start Commands

### 1. Match Markets
```bash
python3 scripts/match_markets.py --min-confidence 0.7 --limit 50
```

### 2. Verify Matches
```bash
python3 scripts/verify_matches.py --interactive
```

### 3. Start Price Monitoring
```bash
python3 services/price_monitor.py --interval 60
```

### 4. Paper Trade
```bash
python3 services/paper_trader.py --capital 10000 --max-per-trade 1000
```

### 5. Go Live (after paper trading)
```bash
python3 services/live_trader.py --conservative --max-per-trade 500
```

---

## Risk Warning ⚠️

**Before trading real money**:

1. **Understand the Risks**:
   - Signal-only trades have directional risk
   - Prices may not converge
   - You can lose your entire position
   - Kalshi has 7% fees (expensive)

2. **Start Very Small**:
   - First trade: $100-$200
   - Build confidence gradually
   - Don't risk more than you can lose

3. **Monitor Constantly**:
   - Check positions daily
   - Track convergence
   - Be ready to adjust strategy

4. **Have a Kill Switch**:
   - Know how to stop trading immediately
   - Have a max loss limit
   - Don't chase losses

---

## Summary: Path to Live Trading

**Week 1**: Match markets, verify, monitor prices  
**Week 2**: Paper trade, collect data  
**Week 3**: First real trade ($500), conservative only  
**Week 4**: Scale to $1-2k per trade, semi-automate  
**Month 2+**: Full automation, optimize based on data  

**Start with**: Signal-only on large differentials (>25%)  
**Then add**: Hybrid for medium differentials (15-25%)  
**Finally**: True arbitrage for guaranteed small wins  

**The key**: Start small, learn from real data, scale gradually! 🚀

---

**Ready to start?** Begin with Phase 1: Market Discovery
