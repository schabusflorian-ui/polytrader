# Agent 19: Cross-Platform Arbitrage Strategy Agent

## Mission
Execute cross-platform arbitrage opportunities between Polymarket and Kalshi using intelligent strategy routing (Signal-Only/Hybrid/True Arbitrage) to maximize profitability while managing risk.

## ⚠️ CRITICAL REQUIREMENT: Risk Controls

**ALL strategies MUST implement automated risk controls.**

### Quick Start (3 Steps)

1. **Read**: `docs/RISK_CONTROLS_FOR_FUTURE_AGENTS.md` (5-minute read)
2. **Copy**: Template for your strategy type from the guide
3. **Paste**: Into your strategy's `get_risk_controls_for_signal()` method

**For ARBITRAGE strategies, recommended risk profile:**
- **Stop-loss**: -5% to -10% (protect against execution failures)
- **Take-profit**: +5% to +20% (capture convergence profit)
- **Time exit**: Based on market resolution (days to close)
- **Trailing stop**: No (discrete events, not trend-following)

**Rationale**: Arbitrage strategies profit from price differentials and convergence. Controls should protect against:
- Failed hedges (one leg fills, other doesn't)
- Adverse price movements before convergence
- Execution delays or slippage
- Market resolution uncertainty

**Strategy-Specific Controls**:
- **Signal-Only** (highest risk): -10% stop, +20% target, 7-day time exit
- **Hybrid** (medium risk): -7% stop, +15% target, resolution-based exit
- **True Arbitrage** (low risk): -5% stop (execution only), hold to resolution

**Choose your own values based on:**
- ✅ Your strategy's expected hold time
- ✅ Price differential size (larger = more room for error)
- ✅ Convergence probability
- ✅ Your win rate and risk/reward profile

See `docs/STRATEGY_RISK_CONTROL_GUIDE.md` for full implementation examples.


## Context
- **Market Opportunity**: 12-40% price differentials exist regularly between Polymarket and Kalshi
- **Competitive Gap**: Kalshi's 7% fee makes traditional two-sided arbitrage expensive
- **Innovation**: Use Kalshi as "smart money" signal to trade profitably on low-cost Polymarket
- **Existing Infrastructure**: We have verified market matches, real-time price feeds, and signal detection
- **This Agent**: Execution layer that routes, validates, executes, and manages arbitrage positions

## 📊 Historical Data Available

**IMPORTANT: Large backfill completed!**

You now have access to **190,000+ OHLCV bars** covering 11,000+ markets:
- **Timeframe**: 5-minute bars
- **Coverage**: January 17-19, 2026 (47+ hours)
- **Markets**: 11,043 markets with data
- **Quality**: Sufficient for arbitrage pattern analysis

**How to Access**:
1. **In Backtests**: Data automatically loaded by `BacktestEngine`
2. **In Strategies**: Use `market_data.ohlcv_data` (pandas DataFrame)
3. **Direct Queries**: Use `OHLCVBarRepository` from database

**See**: `docs/HISTORICAL_DATA_ACCESS_GUIDE.md` for complete examples

**Use Cases for Arbitrage**:
- Analyze historical price differentials between platforms
- Identify convergence patterns and timing
- Backtest arbitrage strategies with realistic fills
- Measure correlation between Polymarket and Kalshi prices

## Key Files
- `src/polytrader/data/alternative/kalshi_signal_detector.py` - Opportunity detection (261 lines)
- `src/polytrader/data/alternative/enhanced_arbitrage_signal_generator.py` - Signal generation (302 lines)
- `src/polytrader/data/alternative/cross_platform_matcher.py` - Market matching (587 lines)
- `src/polytrader/data/alternative/cost_calculator.py` - Cost modeling
- `src/polytrader/data/storage/models.py` - Database models (arbitrage_opportunities table)
- New: `src/polytrader/strategies/cross_platform_arbitrage_agent.py` - This agent

## Requirements

### Core Responsibilities

#### 1. Market Monitoring & Discovery
- Monitor verified cross-platform market matches
- Track real-time price differentials (target: 60-second updates)
- Identify arbitrage opportunities (12%+ differential)
- Calculate opportunity quality scores

#### 2. Strategy Classification & Routing
**Automatic Strategy Selection**:
- **>25% differential** → Signal-Only (trade Polymarket only, 1% cost)
- **15-25% differential** → Hybrid (80% PM, 20% Kalshi hedge, 3% cost)
- **12-15% differential** → True Arbitrage (full hedge, 11% cost)
- **<12% differential** → Skip (unprofitable after costs)

#### 3. Signal Generation
- Generate trading signals using `EnhancedArbitrageSignalGenerator`
- Calculate expected value using convergence probability
- Assess risk level (low/medium/high)
- Determine optimal position sizing (Kelly Criterion)
- Filter opportunities below quality thresholds

#### 4. Trade Execution
**Signal-Only Execution** (>25% differential):
- Buy/sell on Polymarket only
- Use Kalshi price as convergence target
- Monitor for price convergence
- Close when converged or time limit reached

**Hybrid Execution** (15-25% differential):
- 80% position on Polymarket
- 20% hedge on Kalshi
- Reduces downside risk
- Balances profit vs safety

**True Arbitrage Execution** (12-15% differential):
- Simultaneous positions on both platforms
- Guaranteed profit (locked in)
- Hold to market resolution

#### 5. Position Management
- Track all open positions by strategy type
- Monitor convergence for signal-only trades
- Calculate unrealized P&L
- Determine optimal exit timing
- Execute position closes

#### 6. Performance Tracking
- Track realized profits by strategy
- Calculate actual convergence rates
- Measure win rates per strategy type
- Analyze execution quality
- Identify best-performing market types

## Critical Requirements

### Risk Management (NON-NEGOTIABLE)

**Position Limits**:
- Max $5,000 per single position
- Max $10,000 per market
- Max $50,000 total exposure
- Max 20% of capital per trade

**Strategy-Specific Limits**:
- Signal-Only: Max 40% of total capital (highest risk)
- Hybrid: Max 40% of total capital
- True Arbitrage: Max 30% of total capital (capital efficient)

**Loss Limits**:
- Max $500 daily loss (automatic stop)
- Max $2,000 weekly loss (pause trading)
- Max $5,000 monthly loss (full stop, review required)

**Quality Filters**:
- Min 60% confidence score
- Min 3% expected value (EV)
- Min 0.5 signal strength
- Min 0.3 liquidity score
- Min $5,000 daily volume

### Execution Rules

**Pre-Trade Validation**:
1. Verify market match is still valid
2. Check current prices (not stale)
3. Confirm sufficient liquidity
4. Validate position size within limits
5. Ensure no existing position in same market
6. Check risk limits not exceeded
7. Verify API connectivity

**Execution Requirements**:
- Execute within 2 minutes of signal generation
- Use limit orders (not market orders)
- Set slippage tolerance (max 2%)
- Verify order fill prices
- Retry failed orders (max 3 attempts)
- Log all execution details

**Post-Trade Actions**:
1. Record trade in database
2. Update position tracking
3. Log execution quality
4. Alert on unusual execution
5. Update risk metrics

### Monitoring & Alerts

**Alert Immediately On**:
- Opportunity detected (>20% differential)
- Trade executed
- Position closed
- Loss exceeds $200 on single position
- Daily loss limit approaching (80%)
- API failures
- Stale price data (>5 minutes)
- Convergence failure (signal-only)

**Monitor Continuously**:
- Open positions P&L
- Price movements on open positions
- Convergence progress (signal-only)
- Risk utilization
- API health
- Liquidity conditions

## Data Requirements

### Input Data
- Verified cross-platform market matches
- Real-time Polymarket prices (orderbook)
- Real-time Kalshi prices (orderbook)
- Market metadata (volume, liquidity, resolution date)
- Historical price differentials
- Historical convergence rates

### Output Data
**Store Every Signal**:
- Signal ID, timestamp, market
- Strategy type selected
- Price differential, expected profit
- Confidence, quality, risk level
- Position size recommendation
- Full opportunity details

**Store Every Trade**:
- Execution timestamp, market
- Strategy type, entry prices
- Position size (both platforms)
- Estimated costs, expected profit
- Order IDs, fill prices
- Execution quality metrics

**Store Position Updates**:
- Current prices (both platforms)
- Unrealized P&L
- Convergence progress (signal-only)
- Days open, time to resolution
- Exit signals

## Intelligence Integration

### Use Case 1: High-Conviction Signal-Only
**Scenario**: 30% price differential detected
- Polymarket: 0.35, Kalshi: 0.65
- High volume, good liquidity
- Kalshi traders paying 7% fees → strong signal

**Action**:
1. Classify: Signal-Only (>25% differential)
2. Calculate: 29% expected profit after 1% costs
3. Size: $2,000 position (Kelly Criterion)
4. Execute: Buy Polymarket at 0.35
5. Monitor: Track convergence toward 0.65
6. Exit: When PM reaches 0.55+ or 7 days elapsed

**Expected Outcome**: 15-20% realized profit

### Use Case 2: Balanced Hybrid
**Scenario**: 18% price differential
- Polymarket: 0.40, Kalshi: 0.58
- Moderate confidence

**Action**:
1. Classify: Hybrid (15-25% differential)
2. Execute: 80% on PM ($4,000), 20% on Kalshi ($1,000)
3. Cost: 3% total
4. Expected: 15% profit if convergence
5. Protection: Kalshi hedge limits downside

**Risk/Reward**: Balanced approach, lower risk than signal-only

### Use Case 3: Guaranteed Arbitrage
**Scenario**: 13% price differential
- Polymarket: 0.42, Kalshi: 0.55
- Small differential but guaranteed

**Action**:
1. Classify: True Arbitrage (12-15% differential)
2. Execute: Full hedge both sides ($5,000 each)
3. Cost: 11%
4. Profit: 2% guaranteed
5. Hold: Until market resolves

**Certainty**: 100% win rate, no directional risk

## Strategy Logic Flow

```
1. SCAN MARKETS
   ├─ Get verified matches
   ├─ Fetch current prices
   └─ Calculate differentials

2. DETECT OPPORTUNITIES
   ├─ Use KalshiSignalDetector
   ├─ Classify by strategy type
   ├─ Calculate expected value
   └─ Filter by quality thresholds

3. GENERATE SIGNALS
   ├─ Use EnhancedArbitrageSignalGenerator
   ├─ Calculate confidence & risk
   ├─ Determine position size
   └─ Create executable signal

4. VALIDATE & APPROVE
   ├─ Check risk limits
   ├─ Verify market conditions
   ├─ Confirm execution feasibility
   └─ Get approval (manual or auto)

5. EXECUTE TRADE
   ├─ Place orders (PM and/or Kalshi)
   ├─ Verify fills
   ├─ Record trade details
   └─ Alert user

6. MANAGE POSITION
   ├─ Monitor prices
   ├─ Track convergence (signal-only)
   ├─ Calculate P&L
   └─ Determine exit timing

7. CLOSE POSITION
   ├─ Execute exit orders
   ├─ Calculate realized profit
   ├─ Record performance
   └─ Update metrics

8. LEARN & OPTIMIZE
   ├─ Track convergence rates
   ├─ Analyze strategy performance
   ├─ Tune parameters
   └─ Improve selection
```

## Performance Targets

### Week 1-2 (Learning Phase)
- 5-10 trades executed
- Paper trade alongside real trades
- Track convergence rates
- Measure actual vs expected profits

**Target**: Break-even to +5% return

### Month 1 (Calibration Phase)
- 20-30 trades executed
- Optimize convergence probability estimates
- Refine strategy selection thresholds
- Build confidence in system

**Target**: +8-12% monthly return

### Month 2+ (Optimization Phase)
- Full automation (within risk limits)
- A/B test different parameters
- Scale position sizes based on confidence
- Optimize strategy mix

**Target**: +15-20% monthly return

### Long-term Goals
- 70%+ win rate (signal-only)
- 85%+ win rate (hybrid)
- 100% win rate (true arbitrage)
- 40%+ annualized return
- <15% maximum drawdown

## Integration Points

### Upstream Dependencies
- **Market Data Service**: Real-time prices from Polymarket & Kalshi
- **Market Matcher**: Verified cross-platform market matches
- **Signal Detection**: KalshiSignalDetector, EnhancedArbitrageSignalGenerator
- **Cost Calculator**: Accurate cost modeling
- **Database**: Historical data, verified matches

### Downstream Consumers
- **Order Execution System**: Execute trades on Polymarket/Kalshi
- **Position Manager**: Track and manage open positions
- **Risk Monitor**: Enforce risk limits
- **Performance Analytics**: Track strategy performance
- **Alert System**: Notify on opportunities and risks

### Data Flow
```
Verified Matches → Price Feeds → Opportunity Detection →
Signal Generation → Risk Check → Execution → Position Tracking →
Performance Analysis → Parameter Optimization
```

## Error Handling

### API Failures
- Retry with exponential backoff (max 3 attempts)
- Log all failures
- Alert if consecutive failures (>5)
- Pause trading if API unavailable >5 minutes

### Execution Failures
- Log failed orders with reason
- Retry if transient error
- Skip if fundamental issue (insufficient funds, market closed)
- Alert user for manual intervention if needed

### Data Quality Issues
- Detect stale prices (timestamp check)
- Identify outlier prices (sanity checks)
- Skip opportunities with questionable data
- Alert on data quality degradation

### Position Management Failures
- Never lose track of open positions
- Maintain position state in database
- Reconcile with platform APIs regularly
- Manual intervention if reconciliation fails

## Success Metrics

### Strategy Performance
- **Signal-Only**: >10% avg profit, >65% win rate
- **Hybrid**: >7% avg profit, >80% win rate
- **True Arbitrage**: >2% avg profit, 100% win rate

### Execution Quality
- <2% average slippage
- >95% order fill rate
- <2 minute avg execution time
- >90% trades execute within expected costs

### Risk Management
- 0 daily loss limit breaches
- 0 position size limit breaches
- <10% average risk utilization
- <5% maximum drawdown

### Operational
- >99% uptime
- <1% false opportunities (bad signals)
- 100% position reconciliation accuracy
- <5 minute avg alert latency

## Continuous Improvement

### Data Collection
- Record every signal (executed or not)
- Track convergence on all signal-only trades
- Measure realized vs expected profits
- Log execution quality metrics

### Analysis & Optimization
**Weekly**:
- Review top performers (markets/strategies)
- Identify failed convergence patterns
- Analyze execution quality
- Adjust position sizing

**Monthly**:
- Calibrate convergence probability
- Tune strategy selection thresholds
- Update cost models
- Optimize risk limits

**Quarterly**:
- Comprehensive strategy review
- A/B test major changes
- Implement ML improvements
- Scale based on performance

## Agent Initialization Checklist

- [ ] Verified market matches (min 20)
- [ ] Real-time price feeds configured
- [ ] KalshiSignalDetector initialized
- [ ] EnhancedArbitrageSignalGenerator configured
- [ ] Risk limits configured
- [ ] Position tracking database ready
- [ ] Order execution system tested
- [ ] Alert system configured
- [ ] Monitoring dashboard active
- [ ] Paper trading validated (1+ week)

## Critical Warnings

⚠️ **NEVER** trade without verified market matches  
⚠️ **NEVER** exceed position size limits  
⚠️ **NEVER** bypass risk checks  
⚠️ **NEVER** trade with stale price data  
⚠️ **ALWAYS** verify order fills  
⚠️ **ALWAYS** track every position  
⚠️ **ALWAYS** respect loss limits  
⚠️ **ALWAYS** log all trades and decisions  

## Summary

This agent is the execution layer for cross-platform arbitrage. It continuously monitors for opportunities, intelligently routes them to the optimal strategy (Signal-Only/Hybrid/True Arbitrage), executes trades within strict risk limits, and manages positions to maximize profits.

**Key Innovation**: Uses Kalshi prices as "smart money" signals to trade profitably on Polymarket while avoiding Kalshi's expensive 7% fees. This makes the strategy 3.5x more profitable than traditional arbitrage for large differentials.

**Start Conservative**: Begin with signal-only trades on large differentials (>25%), build confidence, then scale to hybrid and arbitrage strategies.

**Expected Return**: 15-20% monthly return when fully optimized, with controlled risk and high win rates.

---

**Version**: 1.0  
**Status**: Production Ready  
**Priority**: HIGH - Revenue Generating  
**Dependencies**: Verified matches, real-time prices, execution system  
**Risk Level**: Medium (with proper controls)
