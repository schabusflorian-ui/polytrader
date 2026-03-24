# Strategy Catalog

Ground truth list of all trading strategies in Polytrader.

*Auto-generated from code on 2026-02-20*

---

## Active Strategies (Exported in `__init__.py`)

| Strategy | File | Agent | Purpose |
|----------|------|-------|---------|
| ImbalanceReversionStrategy | microstructure_strategies.py | Microstructure | Trade against extreme orderbook imbalances (mean reversion) |
| InformedFlowFollowingStrategy | microstructure_strategies.py | Microstructure | Follow direction of informed/whale orders |
| InformationAsymmetryStrategy | information_asymmetry_strategy.py | 04 (Information Edge) | Detect information before it's priced in by analyzing smart money positioning |
| WhaleFollowingStrategy | whale_following_strategy.py | 04 (Information Edge) | Follow high-performing whale traders into positions |
| InformationFlowStrategy | information_flow_strategy.py | 04 (Information Edge) | Detect and trade information cascades through trader networks |
| PredictiveOrderFlowStrategy | predictive_orderflow_strategy.py | 04 (Information Edge) | Predict prices from informed order flow and microstructure signals |
| TimeDecayStrategy | time_decay_strategy.py | 05 (Timing Master) | Event-driven time-decay strategy with resolution proximity trading |
| TemporalPatternStrategy | temporal_pattern_strategy.py | 05 (Timing Master) | Detect time-of-day and day-of-week patterns |
| OptimalTimingStrategy | optimal_timing_strategy.py | 05 (Timing Master) | Calculate optimal entry/exit timing using convergence models |
| TailRiskOptionalityStrategy | tail_risk_strategy.py | 08 (Universa Tail Risk) | Small bets on low-probability outcomes with large payoffs |
| TalebStyleTailRiskStrategy | tail_risk_taleb_style.py | 08 (Universa Tail Risk) | True Universa-style: NO stop-loss, convexity-based signals |
| TalebStyleConservativeStrategy | tail_risk_taleb_style.py | 08 (Universa Tail Risk) | Taleb-style with minimal safety nets (wide stops) |
| TechnicalPatternStrategy | technical_pattern_strategy.py | 10 (Technical Execution) | MACD + Stochastic + DI alignment with cost-aware gating |
| SumOfProbArbitrageStrategy | sum_of_prob_arbitrage_strategy.py | Arbitrage | Exploit mispricings where P(Yes) + P(No) != 1.0 |

---

## Strategy Details

### ImbalanceReversionStrategy

- **File**: `src/polytrader/signals/polymarket/strategies/microstructure_strategies.py`
- **Agent**: Microstructure
- **Version**: 1.1.0
- **Purpose**: Trade against extreme order imbalances (mean reversion)

**Core Thesis**:
- Extreme orderbook imbalances often revert to balance
- Large one-sided depth suggests temporary mispricing
- Works best in liquid markets with no new information

**Entry Requirements**:
- Orderbook imbalance > 3:1
- Flow toxicity < 0.4 (mostly uninformed flow)
- Spread < 3%
- No large liquidity removals in last 5 minutes
- Time to close: 6-48 hours

**Risk Controls**:
- Target profit: 0.5-2%
- Stop loss: 0.3%

**Data Requirements**: OrderbookAnalyzer, OHLCV proxy fallback supported

---

### InformedFlowFollowingStrategy

- **File**: `src/polytrader/signals/polymarket/strategies/microstructure_strategies.py`
- **Agent**: Microstructure
- **Version**: 1.0.0
- **Purpose**: Follow direction of informed/whale orders

**Core Thesis**:
- Informed traders (whales, insiders) have edge
- Following their flow can be profitable
- Must distinguish informed from noise

**Entry Requirements**:
- Informed score > 0.7
- Net flow in consistent direction
- Large order activity (>$1000)
- Time to close: 12-72 hours

**Risk Controls**:
- Target profit: 1-5%
- Stop loss: 0.5%

**Data Requirements**: OrderbookAnalyzer, orderbook streaming

---

### InformationAsymmetryStrategy

- **File**: `src/polytrader/signals/polymarket/strategies/information_asymmetry_strategy.py`
- **Agent**: 04 (Information Edge)
- **Version**: 1.0.0
- **Purpose**: Detect information before it's priced in by analyzing smart money positioning

**Core Edge**: Early information detection before market prices it in.

**Entry Logic**:
1. Identify whale positioning using factor scores
2. Calculate weighted average of whale positions
3. Compare to current market price
4. Signal when divergence > threshold (information asymmetry exists)

**Signal Direction**:
- LONG if whales are more bullish than market price suggests
- SHORT if whales are more bearish than market price suggests

**Risk Controls**:
- Stop-loss: -10% (information takes time to price in)
- Take-profit: +25% (information asymmetry can be significant)
- Time exit: 2 days

**Data Requirements**: Factor scores (smart_money_factor, whale_activity_factor, quality_factor)

**Registration**: `register_agent04_strategies()`

---

### WhaleFollowingStrategy

- **File**: `src/polytrader/signals/polymarket/strategies/whale_following_strategy.py`
- **Agent**: 04 (Information Edge)
- **Version**: 1.0.0
- **Purpose**: Follow high-performing whale traders into positions

**Core Edge**: Follow traders who have demonstrated consistent alpha generation.

**Entry Logic**:
1. Identify whale positions using smart_money_factor and whale_activity_factor
2. Filter whales by historical performance (win rate, composite score)
3. Track consensus among quality whales
4. Generate signal when multiple high-quality whales align

**Risk Controls**:
- Stop-loss: -8% (whales can be wrong short-term)
- Take-profit: +20% (follow whale edge)
- Trailing stop: 5% once profit > 10%
- Time exit: 3 days

**Data Requirements**: Factor scores, WhaleSignalProvider (Subgraph)

**Registration**: `register_agent04_strategies()`

---

### InformationFlowStrategy

- **File**: `src/polytrader/signals/polymarket/strategies/information_flow_strategy.py`
- **Agent**: 04 (Information Edge)
- **Version**: 1.0.0
- **Purpose**: Detect and trade information cascades through trader networks

**Core Edge**: Early detection of information propagation and momentum.

**Key Insight**: Information doesn't spread instantly - it cascades from smart money to retail. Detecting cascades early provides edge before momentum peaks.

**Entry Logic**:
1. Detect flow acceleration (net_flow increasing)
2. Verify leadership by informed traders (smart_money_factor high)
3. Measure cascade strength (momentum factor)
4. Enter early before cascade peaks

**Risk Controls**:
- Stop-loss: -12% (cascades can reverse quickly)
- Take-profit: +30% (cascades can run far)
- Time exit: 1 day (cascades are short-lived)

**Data Requirements**: Factor scores (momentum_factor, flow_imbalance_factor, smart_money_factor, whale_activity_factor)

**Registration**: `register_agent04_strategies()`

---

### PredictiveOrderFlowStrategy

- **File**: `src/polytrader/signals/polymarket/strategies/predictive_orderflow_strategy.py`
- **Agent**: 04 (Information Edge)
- **Version**: 1.0.0
- **Purpose**: Predict short-term price movements from informed order flow

**Core Edge**: Microstructure edge from informed order flow prediction.

**Key Insight**: Not all order flow is equal - whale/informed flow predicts prices better than retail flow.

**Entry Logic**:
1. Analyze whale order flow (whale_net_flow from market_flow_metrics)
2. Check orderbook imbalance alignment
3. Calculate informed trading score
4. Predict short-term price impact
5. Enter when prediction exceeds threshold

**Risk Controls**:
- Stop-loss: -5% (order flow signals are short-term)
- Take-profit: +15% (capture microstructure edge quickly)
- Time exit: 12 hours (order flow effects decay fast)

**Data Requirements**: Factor scores (flow_imbalance_factor, smart_money_factor, whale_activity_factor, liquidity_factor)

**Registration**: `register_agent04_strategies()`

---

### TimeDecayStrategy

- **File**: `src/polytrader/signals/polymarket/strategies/time_decay_strategy.py`
- **Agent**: 05 (Timing Master) / 08 (Time Decay & Convergence)
- **Version**: 1.1.0
- **Purpose**: Event-driven timing strategy optimizing entry based on convergence patterns

**Features**:
- Resolution proximity trading (enter early, exit before settlement)
- Time-decay exploitation using convergence models
- Category-specific timing windows
- Exit before settlement buffer (default: 1 hour)

**Note**: This strategy requires `end_date` to function - timing IS the core strategy.

**Risk Controls**:
- Stop-loss: -8%
- Take-profit: +20%
- Time exit: Variable based on expected hold time
- Trailing stop: 10%

**Data Requirements**: OHLCV bars, market end_date, TimeDecayAnalyzer

**Registration**: `get_default_registry()` (auto-registered)

---

### TemporalPatternStrategy

- **File**: `src/polytrader/signals/polymarket/strategies/temporal_pattern_strategy.py`
- **Agent**: 05 (Timing Master)
- **Version**: 1.0.0
- **Purpose**: Detect and exploit time-of-day and day-of-week patterns

**Features**:
- Time-of-day pattern analysis (market open/close effects)
- Day-of-week behavior detection (weekend vs weekday)
- Intraday volume/volatility patterns
- Category-specific timing behaviors

**Risk Controls**:
- Stop-loss: -8%
- Take-profit: +20%
- Time exit: 2.5 days

**Data Requirements**: OHLCV bars with timestamps

**Registration**: `get_default_registry()` (auto-registered)

---

### OptimalTimingStrategy

- **File**: `src/polytrader/signals/polymarket/strategies/optimal_timing_strategy.py`
- **Agent**: 05 (Timing Master)
- **Version**: 1.0.0
- **Purpose**: Calculate optimal entry/exit timing using convergence models

**Features**:
- Optimal entry window calculation based on convergence models
- Dynamic hold period optimization (balance edge vs time decay)
- Category-specific timing parameters
- Expected return estimation
- Timing quality scoring

**Note**: This strategy requires `end_date` to function - timing optimization IS the core strategy.

**Risk Controls**:
- Stop-loss: -7%
- Take-profit: +18%
- Time exit: Variable (capped at max_hold_days)
- Trailing stop: 10%

**Data Requirements**: OHLCV bars, market end_date, TimeDecayAnalyzer

**Registration**: `get_default_registry()` (auto-registered)

---

### TailRiskOptionalityStrategy

- **File**: `src/polytrader/signals/polymarket/strategies/tail_risk_strategy.py`
- **Agent**: 08 (Universa Tail Risk)
- **Version**: 1.0.0
- **Purpose**: Spitznagel/Taleb-style tail optionality - small bets on low-probability outcomes with large payoffs

**Core Concept**:
- Tail = low price (low implied probability)
- Optionality = payoff multiplier >= threshold (default 10x)

**Entry Requirements**:
- Price <= tail_probability_threshold (default 0.10)
- Payoff multiplier >= optionality_multiplier (default 10x)
- Min liquidity: $1,000
- Min 24h volume: $500
- Time to close: 24h - 90 days

**Risk Controls**:
- Stop-loss: -25% (tail strategies need room for premium decay)
- Take-profit: +100% (tail events have large payoffs)
- Time exit: Resolution-aware, max 60 days

**Data Requirements**: OHLCV (optional, for volatility regime), market outcomes with prices

**Registration**: `get_default_registry()` (auto-registered)

---

### TalebStyleTailRiskStrategy

- **File**: `src/polytrader/signals/polymarket/strategies/tail_risk_taleb_style.py`
- **Agent**: 08 (Universa Tail Risk)
- **Version**: 2.0.0
- **Purpose**: True Universa-style implementation following Spitznagel/Taleb principles

**Key Principles**:
1. **NO STOP-LOSS** on tail positions (by default) - accept small losses for occasional huge wins
2. Convexity-based signal strength using GreeksCalculator
3. High take-profit or none at all - let winners run
4. Optionality-based exits (not price-based)
5. Portfolio-level bleed monitoring
6. Volatility smile mispricing detection

**Entry Requirements**:
- Price <= 0.12
- Convexity ratio >= 5.0
- Gamma >= 3.0
- Time to close: 48h - 120 days

**Risk Controls** (Taleb-style defaults):
- Stop-loss: DISABLED (can enable with -80% wide stop)
- Take-profit: DISABLED (can enable at +1000%)
- Trailing stop: Activates at +200%, trails by 50%
- Time exit: Resolution-aware, max 90 days

**Data Requirements**: OHLCV (for volatility), GreeksCalculator, VolatilitySmileAnalyzer (optional)

**Registration**: `get_default_registry()` (auto-registered)

---

### TalebStyleConservativeStrategy

- **File**: `src/polytrader/signals/polymarket/strategies/tail_risk_taleb_style.py`
- **Agent**: 08 (Universa Tail Risk)
- **Version**: 2.0.0
- **Purpose**: Conservative variant with minimal safety nets

**Differences from TalebStyleTailRiskStrategy**:
- Stop-loss: ENABLED at -70% (very wide)
- Take-profit: ENABLED at +500% (very high)
- Trailing stop: Activates at +150%, trails by 40%

**Registration**: `get_default_registry()` (auto-registered)

---

### TechnicalPatternStrategy

- **File**: `src/polytrader/signals/polymarket/strategies/technical_pattern_strategy.py`
- **Agent**: 10 (Technical Execution)
- **Version**: 2.2.0
- **Purpose**: HF-style technical pattern recognition with MACD + Stochastic + DI alignment

**Features**:
- MACD histogram crossover detection
- Stochastic confirmation (oversold/overbought)
- +DI/-DI directional alignment
- ADX regime band filter (trending, not exhausted)
- ATR volatility filter
- Cost-aware gating
- Max spread filter

**Entry Requirements**:
- MACD histogram crossover
- ADX in band: 22-45 (trending but not exhausted)
- Stochastic confirmation (optional)
- DI alignment (optional)
- Edge after costs > threshold

**Risk Controls**:
- Stop-loss: -10%
- Take-profit: +30%
- Time exit: 7 days (configurable)
- Trailing stop: Activates at +15%, trails by 5%

**Data Requirements**: OHLCV (minimum 35 bars)

**Registration**: `register_technical_execution_strategies()`

---

### SumOfProbArbitrageStrategy

- **File**: `src/polytrader/signals/polymarket/strategies/sum_of_prob_arbitrage_strategy.py`
- **Agent**: Arbitrage
- **Version**: 1.0.0
- **Purpose**: Exploit mispricings in binary markets where P(Yes) + P(No) != 1.0

**Mathematical Guarantee**:
- If P(Yes) + P(No) > 1.0: SHORT both (overpriced)
- If P(Yes) + P(No) < 1.0: LONG both (underpriced)
- Edge = |1.0 - (P(Yes) + P(No))| / 2

**Entry Requirements**:
- Exactly 2 outcomes (binary market)
- Deviation from 1.0 >= 1% (min_deviation)
- Deviation <= 20% (suspicious if larger)
- Liquidity >= $1,000
- Volume 24h >= $100

**Risk Controls**:
- Stop-loss: -8% (wider than edge to avoid noise)
- Take-profit: +10%
- Time exit: 7 days

**Note**: Both legs must execute simultaneously to capture arbitrage.

**Registration**: `register_arbitrage_strategies()`

---

## Additional Strategies (Registered but not in `__all__`)

### EnhancedWhaleFollowingStrategy

- **File**: `src/polytrader/signals/polymarket/strategies/whale_following_enhanced.py`
- **Agent**: 04 (Information Edge)
- **Purpose**: Phase 1 upgraded whale following with quality scoring and adaptive sizing

**Improvements over base WhaleFollowingStrategy**:
1. Dynamic Whale Quality Scoring (+30% alpha)
2. Adaptive Position Sizing with Kelly criterion (+40% alpha)
3. Smart Timing Engine (+20% alpha)

**Registration**: `register_agent04_strategies()`

---

### InsiderSignalStrategy

- **File**: `src/polytrader/signals/polymarket/strategies/insider_signal_strategy.py`
- **Agent**: 04 (Information Edge)
- **Purpose**: Trade based on detected insider activity (fresh wallet detection)

**Key Insight**: Fresh wallets making large bets, coordinated wallet clusters, and volume anomalies often precede major price moves.

**Risk Management**:
- Conservative position sizing (1-5% of portfolio)
- Strict stop losses (50% of position value)
- Time-based exits (72h default)
- False positive filtering

**Configuration**: `config/insider_strategy_thresholds.yaml`

**Registration**: `register_agent04_strategies()`

---

### Agent05Enhanced

- **File**: `src/polytrader/signals/polymarket/strategies/agent_05_enhanced.py`
- **Agent**: 05 (Timing Master)
- **Purpose**: Meta-strategy integrating all Phase 1 enhancements

**Integrates**:
1. Smart Money Validation
2. Market Quality Filtering
3. Ensemble Signal Combination
4. Confidence Calibration

**Expected Performance**:
- Sharpe Ratio: 2.5-3.0 (vs 1.0 baseline)
- Win Rate: 58-60% (vs 53% baseline)
- Max Drawdown: -12% (vs -18% baseline)

**Registration**: `get_default_registry()` (auto-registered)

---

### Tail Risk Variants (Paper Trading)

Located in `src/polytrader/signals/polymarket/strategies/tail_risk_variants.py`:

| Variant | Purpose |
|---------|---------|
| TailRiskVolScaledStrategy | Vol-regime position scaling (reduce bleed in calm, concentrate in stress) |
| FavoriteOverpricingStrategy | Income leg: buy underdog when favorite overpriced (financing) |
| TailRiskFinancedStrategy | Combined tail + favorite financing in one strategy |

**Registration**: `get_default_registry()` (auto-registered)

---

## Registration Functions

| Function | Location | Description |
|----------|----------|-------------|
| `register_agent04_strategies()` | register_agent04_strategies.py | Registers all Agent 04 (Information Edge) strategies |
| `register_technical_execution_strategies()` | register_technical_execution_strategies.py | Registers Agent 10 (Technical Execution) strategies |
| `auto_register_strategies()` | auto_register.py | Auto-discovers and registers strategies from a module |
| `get_default_registry()` | auto_register.py | Returns StrategyRegistry with all strategies pre-registered |

---

## Helpers and Utilities (NOT Strategies)

These files are **NOT** strategies - they are helpers, mixins, models, or utilities:

| File | Type | Description |
|------|------|-------------|
| base_strategy.py | Base Class | Abstract base class for all strategies |
| market_data.py | Data Model | MarketData model for strategy input |
| strategy_context.py | Context | StrategyContext with account info, factors |
| strategy_result.py | Result Model | StrategyResult with signals, confidence |
| strategy_registry.py | Registry | StrategyRegistry for managing strategies |
| strategy_validator.py | Validator | Validates strategy configurations |
| strategy_config.py | Config | Strategy configuration utilities |
| time_decay_mixin.py | Mixin | Time decay calculation mixin |
| market_efficiency_mixin.py | Mixin | Market efficiency calculation mixin |
| orderbook_integration_mixin.py | Mixin | Orderbook integration mixin |
| helpers.py | Utilities | General helper functions |
| helpers_binary.py | Utilities | Binary market helper functions |
| state_manager.py | State | Strategy state management |
| adaptive_parameters.py | Parameters | Adaptive parameter management |
| volatility_regime_detector.py | Detector | Volatility regime detection |
| whale_signal_provider.py | Provider | Whale signal data provider |
| convergence_calibration.py | Calibration | Convergence profile calibration |
| tail_risk_position_manager.py | Manager | Tail risk position management |
| clear_win_detection.py | Detection | Clear win detection utilities |
| value_based_market_selection.py | Selection | Value-based market selection |

---

## Agent Summary

| Agent | Focus | Strategies |
|-------|-------|------------|
| 04 (Information Edge) | Whale/smart money tracking | InformationAsymmetryStrategy, WhaleFollowingStrategy, InformationFlowStrategy, PredictiveOrderFlowStrategy, EnhancedWhaleFollowingStrategy, InsiderSignalStrategy |
| 05 (Timing Master) | Entry/exit timing optimization | TimeDecayStrategy, TemporalPatternStrategy, OptimalTimingStrategy, Agent05Enhanced |
| 08 (Universa Tail Risk) | Low-probability, high-payoff | TailRiskOptionalityStrategy, TalebStyleTailRiskStrategy, TalebStyleConservativeStrategy, TailRiskVolScaledStrategy, FavoriteOverpricingStrategy, TailRiskFinancedStrategy |
| 10 (Technical Execution) | Technical patterns & execution | TechnicalPatternStrategy |
| Microstructure | Orderbook microstructure | ImbalanceReversionStrategy, InformedFlowFollowingStrategy |
| Arbitrage | Price arbitrage | SumOfProbArbitrageStrategy |
