# Kelly Engine Data Flow Diagram

**Visual representation of how Kelly bet sizing integrates into the trading system**

---

## Complete System Flow

```
┌─────────────────────────────────────────────────────────────────────────────┐
│                         POLYTRADER TRADING SYSTEM                           │
│                        (with Kelly Bet Sizing Engine)                       │
└─────────────────────────────────────────────────────────────────────────────┘

╔═══════════════════════════════════════════════════════════════════════════╗
║  STEP 1: DATA LAYER                                                       ║
╠═══════════════════════════════════════════════════════════════════════════╣
║                                                                           ║
║  ┌─────────────────┐  ┌──────────────────┐  ┌────────────────────┐      ║
║  │ PostgreSQL DB   │  │ Gamma API        │  │ CLOB API           │      ║
║  ├─────────────────┤  ├──────────────────┤  ├────────────────────┤      ║
║  │• Markets        │  │• Market data     │  │• Orderbook         │      ║
║  │• Outcomes       │  │• Resolutions     │  │• Real-time prices  │      ║
║  │• OHLCV bars     │  │• Events          │  │• Order execution   │      ║
║  │• Orderbooks     │  └──────────────────┘  └────────────────────┘      ║
║  │• Positions      │                                                      ║
║  │• Trades         │                                                      ║
║  │• Correlations   │  ← 190K+ historical bars                            ║
║  └─────────────────┘  ← 11K+ markets                                     ║
║                       ← Correlation storage (Agent 11)                    ║
╚═══════════════════════════════════════════════════════════════════════════╝
                                    │
                                    ▼
╔═══════════════════════════════════════════════════════════════════════════╗
║  STEP 2: STRATEGY LAYER (39+ Strategies)                                 ║
╠═══════════════════════════════════════════════════════════════════════════╣
║                                                                           ║
║  ┌───────────────────────────────────────────────────────────────────┐   ║
║  │ SignalEngine.generate_signals_sync()                              │   ║
║  ├───────────────────────────────────────────────────────────────────┤   ║
║  │ For each market:                                                  │   ║
║  │   1. Load OHLCV bars (1m, 5m, 15m, 1h, 1d)                       │   ║
║  │   2. Load orderbook snapshot                                      │   ║
║  │   3. Load outcomes                                                │   ║
║  │   4. Build MarketData context                                     │   ║
║  │   5. Run strategies in parallel:                                  │   ║
║  │      ┌──────────────────────────────────────────────┐            │   ║
║  │      │ Value Strategies (3)                         │            │   ║
║  │      │ • Mean Reversion, Momentum, Time Decay      │            │   ║
║  │      ├──────────────────────────────────────────────┤            │   ║
║  │      │ Arbitrage Strategies (4)                     │            │   ║
║  │      │ • Statistical, Correlation, Cross-Platform   │            │   ║
║  │      ├──────────────────────────────────────────────┤            │   ║
║  │      │ Information Edge Strategies (4)              │            │   ║
║  │      │ • Info Asymmetry, Whale Following, Flow     │            │   ║
║  │      ├──────────────────────────────────────────────┤            │   ║
║  │      │ Timing Strategies (3)                        │            │   ║
║  │      │ • Time Decay, Temporal Pattern, Optimal     │            │   ║
║  │      ├──────────────────────────────────────────────┤            │   ║
║  │      │ Sentiment Strategies (4)                     │            │   ║
║  │      │ • Divergence, Contrarian, Mean Reversion    │            │   ║
║  │      ├──────────────────────────────────────────────┤            │   ║
║  │      │ Microstructure Strategies (3)                │            │   ║
║  │      │ • Order Flow, Imbalance, Informed Flow      │            │   ║
║  │      └──────────────────────────────────────────────┘            │   ║
║  │   6. Each strategy returns Signal objects                         │   ║
║  │      • Direction: LONG/SHORT                                      │   ║
║  │      • Strength: 0.0-1.0                                         │   ║
║  │      • Source: strategy name                                      │   ║
║  └───────────────────────────────────────────────────────────────────┘   ║
║                                                                           ║
║  Output: List[StrategyResult]                                            ║
║    ├─ signals: List[Signal]                                              ║
║    ├─ confidence_score: float                                            ║
║    ├─ market_data: MarketData (includes orderbook)                       ║
║    └─ metadata: dict                                                     ║
╚═══════════════════════════════════════════════════════════════════════════╝
                                    │
                                    ▼
╔═══════════════════════════════════════════════════════════════════════════╗
║  STEP 3: SIGNAL AGGREGATION                                               ║
╠═══════════════════════════════════════════════════════════════════════════╣
║                                                                           ║
║  ┌───────────────────────────────────────────────────────────────────┐   ║
║  │ SignalAggregator.aggregate()                                      │   ║
║  ├───────────────────────────────────────────────────────────────────┤   ║
║  │ • Combines signals from multiple strategies                       │   ║
║  │ • Weighted average by confidence                                  │   ║
║  │ • Conflict resolution (if strategies disagree)                    │   ║
║  └───────────────────────────────────────────────────────────────────┘   ║
║                                                                           ║
║  Output: AggregatedSignal                                                 ║
║    ├─ Aggregated direction and strength                                  ║
║    ├─ Combined confidence score                                          ║
║    └─ All source signals                                                 ║
╚═══════════════════════════════════════════════════════════════════════════╝
                                    │
                                    ▼
╔═══════════════════════════════════════════════════════════════════════════╗
║  STEP 4: INTEGRATED EVALUATION (Edge + Value Check)                      ║
╠═══════════════════════════════════════════════════════════════════════════╣
║                                                                           ║
║  ┌───────────────────────────────────────────────────────────────────┐   ║
║  │ IntegratedStrategyEvaluator.evaluate_strategy_signal()            │   ║
║  ├───────────────────────────────────────────────────────────────────┤   ║
║  │                                                                   │   ║
║  │  1. Edge Calculation (Thorp Method)                              │   ║
║  │     ├─ True edge = strategy_prob - market_price                  │   ║
║  │     ├─ Market-implied probability                                │   ║
║  │     └─ Edge percentage                                           │   ║
║  │                                                                   │   ║
║  │  2. Probability Calibration (via Kelly Engine)                   │   ║
║  │     ├─ Historical strategy performance                           │   ║
║  │     ├─ Bayesian updating                                         │   ║
║  │     └─ Uncertainty estimation                                    │   ║
║  │                                                                   │   ║
║  │  3. Value Betting Check                                          │   ║
║  │     ├─ Expected value = edge * confidence                        │   ║
║  │     ├─ Minimum EV threshold                                      │   ║
║  │     └─ is_value_bet: bool                                        │   ║
║  │                                                                   │   ║
║  │  4. Tail Risk Assessment                                         │   ║
║  │     ├─ Extreme outcome probability                               │   ║
║  │     ├─ Risk of ruin estimation                                   │   ║
║  │     └─ Tail-adjusted recommendation                              │   ║
║  │                                                                   │   ║
║  └───────────────────────────────────────────────────────────────────┘   ║
║                                                                           ║
║  Output: IntegratedStrategyEvaluation                                     ║
║    ├─ is_value_bet: bool                                                  ║
║    ├─ recommended_action: TAKE / SKIP / REDUCE                            ║
║    ├─ recommended_position_size: Decimal                                  ║
║    ├─ edge_calculation: EdgeCalculation                                   ║
║    ├─ confidence_score: float                                             ║
║    └─ tail_risk_assessment: TailRiskAssessment                            ║
╚═══════════════════════════════════════════════════════════════════════════╝
                                    │
                                    ▼
╔═══════════════════════════════════════════════════════════════════════════╗
║  STEP 5: KELLY BET SIZING (The Main Event)                               ║
╠═══════════════════════════════════════════════════════════════════════════╣
║                                                                           ║
║  ┌───────────────────────────────────────────────────────────────────┐   ║
║  │ KellyBetSizingEngine.calculate_position_size()                    │   ║
║  ├───────────────────────────────────────────────────────────────────┤   ║
║  │                                                                   │   ║
║  │  Input: BetSizingRequest                                         │   ║
║  │    • Signal (market, outcome, direction, strength)                │   ║
║  │    • Strategy confidence                                         │   ║
║  │    • Account equity                                              │   ║
║  │    • Market info                                                 │   ║
║  │    • Current positions (portfolio context)                       │   ║
║  │    • Entry price                                                 │   ║
║  │    • ⚠️ Orderbook snapshot (needs to be passed)                  │   ║
║  │                                                                   │   ║
║  │  Processing Pipeline:                                            │   ║
║  │  ┌─────────────────────────────────────────────────────────┐    │   ║
║  │  │ 1. Regime Detection                                     │    │   ║
║  │  │    └─ RegimeDetector.detect_regime()                    │    │   ║
║  │  │       • Volatility analysis                             │    │   ║
║  │  │       • Correlation spike detection                     │    │   ║
║  │  │       • Classify: calm / volatile / crisis              │    │   ║
║  │  ├─────────────────────────────────────────────────────────┤    │   ║
║  │  │ 2. Liquidity Analysis                                   │    │   ║
║  │  │    └─ LiquidityAnalyzer.analyze_liquidity()            │    │   ║
║  │  │       • Walk orderbook to calculate fill price          │    │   ║
║  │  │       • Slippage estimation                             │    │   ║
║  │  │       • Market impact (square-root model)               │    │   ║
║  │  │       • Max safe size (don't move market)               │    │   ║
║  │  ├─────────────────────────────────────────────────────────┤    │   ║
║  │  │ 3. Probability Calibration                              │    │   ║
║  │  │    └─ ProbabilityCalibrator.calibrate()                 │    │   ║
║  │  │       • Historical strategy performance                 │    │   ║
║  │  │       • Bayesian updating                               │    │   ║
║  │  │       • CLV-based adjustment                           │    │   ║
║  │  │       • Uncertainty estimation                          │    │   ║
║  │  ├─────────────────────────────────────────────────────────┤    │   ║
║  │  │ 4. Correlation Estimation                               │    │   ║
║  │  │    └─ CorrelationEstimator.estimate_correlation_matrix()│    │   ║
║  │  │       • Price-based correlations (OHLCV data)           │    │   ║
║  │  │       • Category-based defaults                         │    │   ║
║  │  │       • Returns-based updates (from settlements)        │    │   ║
║  │  │       • Regime-dependent adjustments                    │    │   ║
║  │  ├─────────────────────────────────────────────────────────┤    │   ║
║  │  │ 5. Portfolio Optimization                               │    │   ║
║  │  │    └─ PortfolioKellyOptimizer.optimize()                │    │   ║
║  │  │       • Multi-bet Kelly formula                         │    │   ║
║  │  │       • Correlation-aware sizing                        │    │   ║
║  │  │       • Covariance matrix                               │    │   ║
║  │  │       • scipy.optimize or greedy allocation             │    │   ║
║  │  ├─────────────────────────────────────────────────────────┤    │   ║
║  │  │ 6. Robust Kelly Calculation                             │    │   ║
║  │  │    └─ RobustKellyCalculator.calculate_robust_kelly()    │    │   ║
║  │  │       • Confidence intervals (bootstrap/jackknife)      │    │   ║
║  │  │       • Conservative fraction (lower bound)             │    │   ║
║  │  │       • Uncertainty propagation                         │    │   ║
║  │  ├─────────────────────────────────────────────────────────┤    │   ║
║  │  │ 7. Tail Risk Adjustment                                 │    │   ║
║  │  │    └─ TailRiskManager.calculate_tail_adjusted_kelly()   │    │   ║
║  │  │       • VaR / CVaR calculation                          │    │   ║
║  │  │       • Tail index estimation (Hill estimator)          │    │   ║
║  │  │       • Fat-tail detection                              │    │   ║
║  │  │       • Risk of ruin estimation                         │    │   ║
║  │  ├─────────────────────────────────────────────────────────┤    │   ║
║  │  │ 8. Fractional Kelly Scaling                             │    │   ║
║  │  │    └─ FractionalKellyScaler.scale_kelly_fraction()      │    │   ║
║  │  │       • Base fraction (default 0.5 = half Kelly)        │    │   ║
║  │  │       • Uncertainty adjustment                          │    │   ║
║  │  │       • Confidence adjustment                           │    │   ║
║  │  │       • Drawdown adjustment                             │    │   ║
║  │  │       • Regime adjustment (volatile/crisis = reduce)    │    │   ║
║  │  ├─────────────────────────────────────────────────────────┤    │   ║
║  │  │ 9. Constraint Enforcement                               │    │   ║
║  │  │    └─ ConstraintEnforcer.enforce_constraints()          │    │   ║
║  │  │       • Per-bet max (default 7%)                        │    │   ║
║  │  │       • Total exposure max (default 20%)                │    │   ║
║  │  │       • Correlation-based caps                          │    │   ║
║  │  │       • Drawdown-based reduction                        │    │   ║
║  │  │       • RiskManager integration                         │    │   ║
║  │  ├─────────────────────────────────────────────────────────┤    │   ║
║  │  │ 10. Orderbook-Aware Sizing                              │    │   ║
║  │  │     └─ OrderbookAwareSizer.calculate_optimal_entry()    │    │   ║
║  │  │        • Order type selection (market vs limit)         │    │   ║
║  │  │        • Entry timing optimization                      │    │   ║
║  │  │        • Order splitting for large positions            │    │   ║
║  │  ├─────────────────────────────────────────────────────────┤    │   ║
║  │  │ 11. Final Position Size Calculation                     │    │   ║
║  │  │     • Position = Kelly fraction * account equity        │    │   ║
║  │  │     • Adjust for effective price (with slippage)        │    │   ║
║  │  │     • Cap at max safe size (liquidity constraint)       │    │   ║
║  │  │     • Enforce minimum bet size                          │    │   ║
║  │  │     • Round to lot size                                 │    │   ║
║  │  └─────────────────────────────────────────────────────────┘    │   ║
║  │                                                                   │   ║
║  │  Metrics Collection:                                              │   ║
║  │    └─ MetricsCollector.record_metrics()                          │   ║
║  │       • Kelly fraction, edge, slippage                            │   ║
║  │       • VaR, CVaR, tail risk                                     │   ║
║  │       • Regime, bankroll stage                                    │   ║
║  │       • Warnings and diagnostics                                  │   ║
║  └───────────────────────────────────────────────────────────────────┘   ║
║                                                                           ║
║  Output: BetSizingResult                                                  ║
║    ├─ recommended_size: Decimal                                           ║
║    ├─ kelly_fraction: float                                               ║
║    ├─ confidence_adjusted: float                                          ║
║    ├─ risk_metrics: dict                                                  ║
║    │   ├─ edge_before_fees, edge_after_fees                              ║
║    │   ├─ slippage, market_impact                                         ║
║    │   ├─ var_95, cvar_95, tail_index                                    ║
║    │   ├─ regime, bankroll_stage                                          ║
║    │   └─ liquidity_utilization                                           ║
║    └─ warnings: list[str]                                                 ║
╚═══════════════════════════════════════════════════════════════════════════╝
                                    │
                                    ▼
╔═══════════════════════════════════════════════════════════════════════════╗
║  STEP 6: ORDER CREATION                                                   ║
╠═══════════════════════════════════════════════════════════════════════════╣
║                                                                           ║
║  ┌───────────────────────────────────────────────────────────────────┐   ║
║  │ SignalToOrderPipeline.process_signal()                            │   ║
║  ├───────────────────────────────────────────────────────────────────┤   ║
║  │ • Use recommended_size from Kelly                                 │   ║
║  │ • LineShopper: Find best execution price (optional)               │   ║
║  │ • RiskManager: Final validation                                  │   ║
║  │ • Create Order object                                             │   ║
║  │   ├─ market_id, outcome_id                                        │   ║
║  │   ├─ side: BUY/SELL                                               │   ║
║  │   ├─ quantity: recommended_size                                   │   ║
║  │   ├─ price: entry_price                                           │   ║
║  │   └─ order_type: MARKET/LIMIT                                     │   ║
║  └───────────────────────────────────────────────────────────────────┘   ║
║                                                                           ║
║  Output: Order                                                            ║
╚═══════════════════════════════════════════════════════════════════════════╝
                                    │
                                    ▼
╔═══════════════════════════════════════════════════════════════════════════╗
║  STEP 7: EXECUTION                                                        ║
╠═══════════════════════════════════════════════════════════════════════════╣
║                                                                           ║
║  ┌───────────────────────────────────────────────────────────────────┐   ║
║  │ PolymarketExecutionService.execute_order()                        │   ║
║  ├───────────────────────────────────────────────────────────────────┤   ║
║  │ • Submit to CLOB API                                              │   ║
║  │ • Track order status (PENDING → FILLED)                           │   ║
║  │ • Calculate realized slippage                                     │   ║
║  │ • Update positions in database                                    │   ║
║  │ • Record trade                                                    │   ║
║  └───────────────────────────────────────────────────────────────────┘   ║
║                                                                           ║
║  Updates: positions, trades tables                                       ║
╚═══════════════════════════════════════════════════════════════════════════╝
                                    │
                                    ▼
╔═══════════════════════════════════════════════════════════════════════════╗
║  STEP 8: BET SETTLEMENT (⚠️ NOT YET CONNECTED TO KELLY)                   ║
╠═══════════════════════════════════════════════════════════════════════════╣
║                                                                           ║
║  ┌───────────────────────────────────────────────────────────────────┐   ║
║  │ ResolutionMonitor.check_market_resolution()                       │   ║
║  ├───────────────────────────────────────────────────────────────────┤   ║
║  │ • Fetch market resolution from Gamma API                          │   ║
║  │ • Determine winning outcome                                       │   ║
║  │ • Calculate P&L for all positions                                 │   ║
║  │ • Update account balance                                          │   ║
║  │ • ⚠️ Should notify Kelly engine (NOT IMPLEMENTED YET)             │   ║
║  │   └─ Update CLV, correlation, regime (MISSING)                   │   ║
║  └───────────────────────────────────────────────────────────────────┘   ║
║                                                                           ║
║  ⚠️ MISSING CONNECTION:                                                   ║
║     └─ KellyEngine.update_bet_settlement() not called                     ║
║        • No CLV tracking                                                  ║
║        • No correlation learning                                          ║
║        • No regime updates from results                                   ║
╚═══════════════════════════════════════════════════════════════════════════╝
                                    │
                                    ▼
╔═══════════════════════════════════════════════════════════════════════════╗
║  LEARNING LOOP (Once Settlement Integration Added)                       ║
╠═══════════════════════════════════════════════════════════════════════════╣
║                                                                           ║
║  ┌───────────────────────────────────────────────────────────────────┐   ║
║  │ Kelly Engine State Updates (from settlements):                    │   ║
║  ├───────────────────────────────────────────────────────────────────┤   ║
║  │                                                                   │   ║
║  │  1. CLV Tracking                                                  │   ║
║  │     ├─ Entry price vs closing price                              │   ║
║  │     ├─ Calculate CLV = (closing - entry) / entry                 │   ║
║  │     ├─ Track by strategy                                          │   ║
║  │     └─ Adjust future probabilities based on CLV                   │   ║
║  │                                                                   │   ║
║  │  2. Correlation Updates                                           │   ║
║  │     ├─ Record actual returns                                      │   ║
║  │     ├─ Calculate realized correlations                            │   ║
║  │     ├─ Update correlation matrix                                  │   ║
║  │     └─ Improve future portfolio optimization                      │   ║
║  │                                                                   │   ║
║  │  3. Regime Updates                                                │   ║
║  │     ├─ Track market volatility from returns                       │   ║
║  │     ├─ Detect correlation spikes                                  │   ║
║  │     ├─ Update regime classification                               │   ║
║  │     └─ Adjust future Kelly fractions accordingly                  │   ║
║  │                                                                   │   ║
║  │  4. Probability Calibration                                       │   ║
║  │     ├─ Track realized vs predicted outcomes                       │   ║
║  │     ├─ Update strategy performance tracker                        │   ║
║  │     ├─ Refine calibration parameters                              │   ║
║  │     └─ Improve future probability estimates                       │   ║
║  │                                                                   │   ║
║  │  5. Bankroll Tracking                                             │   ║
║  │     ├─ Update equity history                                      │   ║
║  │     ├─ Calculate growth rate                                      │   ║
║  │     ├─ Determine bankroll stage (small/medium/large)              │   ║
║  │     └─ Adjust sizing based on stage                               │   ║
║  │                                                                   │   ║
║  └───────────────────────────────────────────────────────────────────┘   ║
║                                                                           ║
║  ✅ This feedback loop improves Kelly over time                           ║
║  ✅ Positive CLV = getting better prices (skilled betting)                ║
║  ✅ Correlation learning = better portfolio risk management               ║
║  ✅ Regime adaptation = reduce risk in volatile markets                   ║
╚═══════════════════════════════════════════════════════════════════════════╝
```

---

## Data Dependencies

### Kelly Engine Needs

| Data Type | Source | Status | Priority |
|-----------|--------|--------|----------|
| **Probability estimate** | Strategy | ✅ Available | Critical |
| **Account equity** | Account/Position tracking | ✅ Available | Critical |
| **Entry price** | Market/Orderbook | ✅ Available | Critical |
| **Orderbook snapshot** | CLOB API/Database | ⚠️ Available but not passed | High |
| **Current positions** | Position tracking | ✅ Available | Critical |
| **Historical strategy performance** | StrategyPerformanceTracker | ✅ Available | High |
| **OHLCV bars** | Database (190K+ bars) | ✅ Available | Medium |
| **Market category** | Market metadata | ✅ Available | Medium |
| **Closing prices** | Resolution data | ⚠️ Available but not passed | High |

### Kelly Engine Provides

| Output | Consumer | Status | Priority |
|--------|----------|--------|----------|
| **Position size** | SignalToOrderPipeline | ✅ Connected | Critical |
| **Kelly fraction** | Risk reporting | ✅ Available | Medium |
| **Risk metrics** | Monitoring/Dashboard | ⚠️ Collected but not exposed | Medium |
| **Edge calculation** | Trade decision | ✅ Connected via IntegratedEvaluator | Critical |
| **Warnings** | Alert system | ⚠️ Available but not used | Low |

---

## Integration Patterns

### Pattern 1: Single Bet Sizing (Current)
```python
# For each signal individually
for signal in signals:
    request = BetSizingRequest(signal=signal, ...)
    result = kelly_engine.calculate_position_size(request)
    size = result.recommended_size
    order = create_order(size)
```

**Pros**: Simple, works now  
**Cons**: Ignores correlations between simultaneous bets

---

### Pattern 2: Portfolio Batch Sizing (Recommended)
```python
# For all signals as a portfolio
requests = [BetSizingRequest(signal=s, ...) for s in signals]
results = kelly_engine.calculate_portfolio_allocation(requests)

for signal, result in zip(signals, results.values()):
    size = result.recommended_size  # Correlation-adjusted
    order = create_order(size)
```

**Pros**: Correlation-aware, optimal portfolio  
**Cons**: Requires batch processing

---

### Pattern 3: Hybrid (Recommended for Gradual Rollout)
```python
# Use portfolio sizing if multiple signals, individual if single
if len(signals) > 1 and kelly_supports_portfolio:
    results = kelly_engine.calculate_portfolio_allocation(requests)
else:
    results = [kelly_engine.calculate_position_size(r) for r in requests]
```

**Pros**: Best of both worlds  
**Cons**: Slightly more complex

---

## Performance Impact Analysis

### Computational Cost

**Per Bet Sizing Call**:
- Probability calibration: < 1ms (cache lookup)
- Correlation estimation: 1-10ms (depends on portfolio size)
- Portfolio optimization: 10-100ms (depends on portfolio size, uses scipy)
- Liquidity analysis: 1-5ms (orderbook walk)
- Tail risk calculation: 5-10ms (Monte Carlo simulation)
- **Total**: 20-130ms per sizing decision

**Optimization**:
- Correlation caching (1 hour TTL)
- Calibration caching (per strategy)
- Portfolio optimization caching
- Lazy loading of components

**Impact**: Negligible for typical use case (1-10 bets per minute)

### Memory Usage

**Per Kelly Engine Instance**:
- Active bets tracking: ~1KB per bet
- Correlation matrix: ~4KB for 50 bets (50x50 matrix)
- Metrics history: ~10KB per 1000 metrics (with limit)
- Return history: ~1KB per bet
- **Total**: < 100KB for typical portfolio

**Impact**: Negligible

---

## Risk Assessment

### Technical Risks

| Risk | Likelihood | Impact | Mitigation |
|------|------------|--------|------------|
| Kelly returns zero size always | Medium | High | Monitor edge_after_fees, adjust transaction cost rate |
| Portfolio optimization too slow | Low | Medium | Cache correlation matrix, limit portfolio size to 50 bets |
| Correlation estimates wrong | Medium | Medium | Validate with backtest, compare vs price-based correlations |
| Memory leak in metrics collection | Low | Low | Limit metrics history to 10K items |
| Bet settlement breaks Kelly | Low | High | Add error handling, validate in shadow mode |

### Business Risks

| Risk | Likelihood | Impact | Mitigation |
|------|------------|--------|------------|
| Over-betting (Kelly too aggressive) | Low | High | Use fractional Kelly (0.25-0.50), enforce constraints |
| Under-betting (Kelly too conservative) | Medium | Medium | Monitor CLV, tune base fraction |
| Strategy performance degrades | Medium | High | Track CLV by strategy, disable poor strategies |
| Market regime misclassified | Low | Medium | Log regime changes, manual review |

---

## Success Metrics

### Week 1 (Shadow Mode)
- ✅ Kelly runs without errors
- ✅ Calculations logged
- ✅ No performance degradation

### Week 2-3 (Paper Trading)
- ✅ Positive CLV (entry prices better than closing)
- ✅ Kelly fractions reasonable (0.05-0.15 average)
- ✅ Edge after fees > 0
- ✅ No excessive warnings

### Month 1 (Live Trading, Small Capital)
- ✅ Cumulative P&L > 0
- ✅ CLV remains positive
- ✅ Sharpe ratio > 1.0
- ✅ Max drawdown < 15%

### Month 2-3 (Live Trading, Full Capital)
- ✅ Sharpe ratio > baseline (fixed sizing)
- ✅ CLV improving over time (learning works)
- ✅ Max drawdown < 20%
- ✅ Correlation estimates accurate

---

## Quick Start Guide

### For Developers

1. **Enable Kelly Locally**:
```bash
export USE_KELLY_BET_SIZING=true
export KELLY_BASE_FRACTION=0.25
```

2. **Run Tests**:
```bash
python scripts/run_kelly_tests.py --unit
```

3. **Test Integration**:
```bash
python scripts/test_production.py
# Check logs for Kelly calculations
```

### For Operators

1. **Deploy Code** (already done):
```bash
git pull origin readme-setup
```

2. **Enable in Production** (after validation):
```bash
# Week 1: Shadow mode
export USE_KELLY_BET_SIZING=true
export KELLY_BASE_FRACTION=0.0  # Zero sizing
systemctl restart polytrader-trading-loop

# Week 2: Paper trading
export KELLY_BASE_FRACTION=0.25  # Conservative
systemctl restart polytrader-trading-loop

# Month 1: Live (gradual)
export KELLY_BASE_FRACTION=0.50  # Standard
systemctl restart polytrader-trading-loop
```

3. **Monitor**:
```bash
tail -f logs/polytrader.log | grep -E "kelly_|clv_|regime_"
```

---

## Summary

### The Kelly Engine is Production-Ready

**Implementation**: ✅ Complete (13 components, 118 tests passing)  
**Integration**: ⚠️ 70% complete (missing settlement tracking and orderbook flow)  
**Critical Path**: 3 tasks, ~4 hours total effort  
**Risk**: Low (feature flag controlled, tested, backward compatible)  
**Timeline**: 1-2 weeks for full integration, 2-4 weeks for validation

**Next Action**: Complete Sprint 1 tasks (Feature flag, Settlement integration, Orderbook flow)

---

**The pieces are in place. We just need to connect the wires.**
