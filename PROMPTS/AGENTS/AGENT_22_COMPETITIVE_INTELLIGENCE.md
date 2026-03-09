# Agent 22: Competitive Intelligence Module

**Mission**: Build a system that identifies what strategies other participants are running, detects crowding, and generates counter-signals. Combines bot strategy fingerprinting, strategy concentration monitoring, and adversarial trading signals into a unified competitive intelligence layer.

**Type**: New Alpha Source + Defensive Infrastructure
**Priority**: HIGH — 68% of Polymarket wallets lose money, understanding WHY unlocks counter-alpha
**Estimated Effort**: 7-10 days
**Dependencies**: BotActivityDetector, ExploitabilityScorer, wallet_trades data, MarkovRegimeModel

---

## Why This Matters

**The Insight:**
Every participant on Polymarket is running a strategy — explicit or implicit. Momentum followers buy when price rises. Mean reversion bots buy when price drops. Spread capture bots buy both YES and NO. Copy bots follow whales. Each pattern is DETECTABLE from trade data and PREDICTABLE once identified.

**The a4385 case ($233K proof):**
A trader made $233K by understanding exactly what bots would do (sell based on Binance price direction) and positioning against them. He didn't need better data or faster execution — he needed to understand his counterparty's strategy.

**What we have today:**
- `BotActivityDetector`: Tells us IF bots are present (score 0-1), but not WHAT they do
- `ExploitabilityScorer`: Ranks markets by retail weakness, but doesn't identify specific strategies
- `BiasExploitationStrategy`: Fades behavioral biases, but doesn't model individual bot behavior
- `wallet_trades`: Full per-wallet, per-trade data with timestamps and sizes — THE RAW MATERIAL

**What we're building:**
- Bot strategy CLASSIFICATION (what are they doing?)
- Strategy CONCENTRATION monitoring (is the market crowded?)
- COUNTER-SIGNALS (when should we trade against predictable behavior?)

---

## Pre-Load These Files

**Read ALL of these before writing any code:**

1. `src/polytrader/signals/polymarket/bot_activity_detector.py` — Current detection: order size CV, trade frequency, price clustering. **Extend this, don't replace it**
2. `src/polytrader/analytics/biases/exploitability_scorer.py` — `ExploitabilityScore` dataclass with bias_score, participant_score, crowding_risk, squeeze_risk
3. `src/polytrader/analytics/factors/enhanced_insider_detector.py` — False positive filters: bot detection (<1s interval), arbitrageur (high frequency + <2% edge), market maker (both sides), whale follower (trades within 60 min). **These detection patterns are strategy fingerprints in reverse**
4. `src/polytrader/analytics/factors/flow_tracker.py` — `FlowMetrics` (small/medium/large/whale trade counts), `ReverseLineMovement`, whale vs retail flow split
5. `src/polytrader/signals/polymarket/strategies/bias_exploitation_strategy.py` — Cascade detection (EARLY/MIDDLE/LATE/EXHAUSTED), herding signals. Counter-signals integrate here
6. `src/polytrader/analytics/regime/markov_regime_model.py` — 6-state HMM (CALM/TRENDING/VOLATILE/CRISIS/EFFICIENT/INEFFICIENT). Counter-signals require regime confirmation
7. `src/polytrader/signals/polymarket/strategies/orderflow_strategy.py` — Current flow-based signal generation. Understand to avoid duplication

**Database tables:**
- `wallet_trades` — Per-wallet trades with timestamp, size, side, market_id (TimescaleDB hypertable)
- `trader_profiles` — Tier, risk profile, trading style per wallet
- `market_flow_metrics` — 5-min interval flow snapshots (small/medium/large/whale counts)
- `wallet_clusters` — Coordinated wallet groups
- `market_factor_scores` — Crowding risk, smart money, flow imbalance factors

---

## Deliverables

### Phase 1: Strategy Fingerprinting (Days 1-3)

**File**: `src/polytrader/analytics/factors/strategy_fingerprinter.py`

Classify active wallets into strategy archetypes based on their trading behavior:

```python
from enum import Enum

class StrategyArchetype(str, Enum):
    """Canonical strategy types detectable from trade patterns."""
    MOMENTUM = "momentum"           # Buys when price rises, sells when price falls
    MEAN_REVERSION = "mean_reversion"  # Buys dips, sells rallies
    SPREAD_CAPTURE = "spread_capture"  # Buys both YES and NO in same market
    WHALE_COPY = "whale_copy"       # Trades within 60s of known whale
    INSIDER = "insider"             # Fresh wallet + large bet + high win rate
    MARKET_MAKER = "market_maker"   # Orders on both sides, tight spread
    ACCUMULATOR = "accumulator"     # Slow, patient, one-direction, low regret
    UNKNOWN = "unknown"             # Insufficient data or no clear pattern


@dataclass
class StrategyFingerprint:
    """Strategy classification for a single wallet."""
    wallet_address: str
    archetype: StrategyArchetype
    confidence: float               # 0-1, based on pattern clarity + sample size
    sample_size: int                # Number of trades analyzed

    # Archetype-specific metrics
    direction_price_correlation: float   # +1 = momentum, -1 = mean reversion
    both_sides_rate: float              # % of markets with YES and NO trades
    whale_follow_rate: float            # % of trades within 60min of whale
    avg_trade_interval_seconds: float
    price_precision_rate: float         # % of orders with 3+ decimal places

    last_updated: datetime


class StrategyFingerprinter:
    """
    Classifies wallets by strategy archetype using wallet_trades history.

    Classification logic:

    1. MOMENTUM: direction_price_correlation > 0.5 over 10+ trades
       - Measures: correlation between trade side (BUY/SELL) and
         price direction in the 30 minutes BEFORE the trade
       - High positive correlation = buying into rallies, selling into dips

    2. MEAN_REVERSION: direction_price_correlation < -0.5 over 10+ trades
       - Inverse of momentum — buys dips, sells rallies

    3. SPREAD_CAPTURE: both_sides_rate > 0.3
       - Wallet buys both YES and NO in same market within 5-min window
       - Identifies complete-set arb and market-making variants

    4. WHALE_COPY: whale_follow_rate > 0.4
       - Already detected by EnhancedInsiderDetector._check_whale_follower()
       - Reuse that detection: trades within 60 min of whale, same direction

    5. INSIDER: Detected by InsiderDetector score > 0.5
       - Fresh wallet, pre-news timing, category specialization
       - Don't re-implement — query insider_scores table

    6. MARKET_MAKER: both_sides_rate > 0.5 AND avg_trade_interval < 60s
       - Both sides + high frequency = providing liquidity

    7. ACCUMULATOR: single-direction + low regret + informed_trading_score > 0.5
       - Patient, informed buying. Uses informed trading detection from OrderbookAnalyzer

    8. UNKNOWN: No pattern exceeds thresholds OR < 10 trades

    Minimum data: 10 trades in last 30 days for any classification.
    """

    async def fingerprint_wallet(
        self, wallet_address: str, lookback_days: int = 30
    ) -> StrategyFingerprint:
        """Classify a single wallet."""

    async def fingerprint_market_participants(
        self, market_id: str, lookback_days: int = 7
    ) -> list[StrategyFingerprint]:
        """Classify all active wallets in a specific market."""

    async def get_market_strategy_distribution(
        self, market_id: str
    ) -> dict[StrategyArchetype, float]:
        """
        Returns % of volume from each archetype in this market.
        Example: {"momentum": 0.35, "spread_capture": 0.25, "unknown": 0.40}
        """
```

**Data query for direction-price correlation:**
```sql
WITH wallet_history AS (
    SELECT
        wt.side,
        wt.timestamp,
        wt.market_id,
        wt.price,
        -- Price 30 minutes before this trade
        LAG(wt.price) OVER (
            PARTITION BY wt.market_id
            ORDER BY wt.timestamp
        ) as prev_price
    FROM wallet_trades wt
    WHERE wt.trader_address = :address
    AND wt.timestamp > NOW() - INTERVAL :lookback_days || ' days'
    ORDER BY wt.timestamp
)
SELECT
    -- +1 if BUY when price went up, SELL when price went down (momentum)
    -- -1 if BUY when price went down, SELL when price went up (mean reversion)
    CORR(
        CASE WHEN side = 'buy' THEN 1 ELSE -1 END,
        CASE WHEN price > prev_price THEN 1
             WHEN price < prev_price THEN -1
             ELSE 0 END
    ) as direction_price_correlation,
    COUNT(*) as trade_count
FROM wallet_history
WHERE prev_price IS NOT NULL
```

### Phase 2: Strategy Concentration Monitor (Days 4-5)

**File**: `src/polytrader/analytics/factors/strategy_concentration_monitor.py`

Track strategy distribution per market over time and alert on crowding:

```python
@dataclass
class StrategyConcentration:
    """Strategy distribution for a market at a point in time."""
    market_id: str
    timestamp: datetime

    # Distribution (sums to 1.0)
    distribution: dict[StrategyArchetype, float]

    # Derived metrics
    dominant_archetype: StrategyArchetype       # Largest share
    dominant_share: float                        # % of volume from dominant
    hhi: float                                   # Herfindahl-Hirschman concentration index
    is_crowded: bool                             # dominant_share > 0.6

    # Changes
    new_archetypes: list[StrategyArchetype]      # Not present 24h ago
    exiting_archetypes: list[StrategyArchetype]  # Present 24h ago, gone now
    concentration_change_24h: float              # HHI delta


@dataclass
class CrowdingAlert:
    """Alert when strategy concentration exceeds thresholds."""
    market_id: str
    alert_type: str  # "crowding_high", "new_strategy_entering", "strategy_exodus"
    dominant_archetype: StrategyArchetype
    dominant_share: float
    recommendation: str  # "avoid", "fade_dominant", "monitor"
    confidence: float
    timestamp: datetime


class StrategyConcentrationMonitor:
    """
    Monitors per-market strategy distribution and generates alerts.

    Alert conditions:
    1. CROWDING_HIGH: Any single archetype > 60% of market volume
       - Recommendation: "avoid" (if it's a strategy we can't beat)
       - Recommendation: "fade_dominant" (if regime contradicts the strategy)

    2. NEW_STRATEGY_ENTERING: An archetype not present 24h ago now > 10% of volume
       - Recommendation: "monitor" (could be new alpha or new adversary)

    3. STRATEGY_EXODUS: An archetype that was > 20% of volume now < 5%
       - Recommendation: "investigate" (why did they leave? opportunity?)

    Integration points:
    - Feed crowding alerts into StrategySelector as market-level filter
    - Feed HHI into ExploitabilityScorer.crowding_risk
    - Store concentration snapshots for trend analysis
    """

    CROWDING_THRESHOLD = 0.60
    NEW_ENTRY_THRESHOLD = 0.10
    EXIT_THRESHOLD = 0.05

    async def calculate_concentration(self, market_id: str) -> StrategyConcentration:
        """Calculate current strategy distribution for a market."""

    async def check_for_alerts(self, market_id: str) -> list[CrowdingAlert]:
        """Check if concentration exceeds alert thresholds."""

    async def scan_all_active_markets(self) -> list[CrowdingAlert]:
        """Run concentration check across all active markets with recent trades."""
```

### Phase 3: Counter-Signals (Days 6-8)

**File**: `src/polytrader/signals/polymarket/strategies/counter_strategy.py`

Generate trading signals that exploit predictable bot/participant behavior:

```python
class CounterStrategy(BaseStrategy):
    """
    Generates counter-signals against predictable participant strategies.

    Three signal types:

    1. MOMENTUM_FADE (counter momentum bots in mean-reverting regime):
       - Condition: momentum bots dominate (>30% of volume) AND
         MarkovRegimeModel = MEAN_REVERTING or CALM
       - Signal: Opposite direction to momentum bots' aggregate position
       - Edge: Momentum bots will lose in mean-reverting conditions
       - Confidence boost: Higher if ReverseLineMovement confirms divergence

    2. CROWDING_UNWIND (fade overcrowded strategies):
       - Condition: Single archetype >60% of volume AND
         ExploitabilityScorer.squeeze_risk > 0.5
       - Signal: Opposite direction to dominant archetype's aggregate position
       - Edge: Crowded unwinds create predictable price pressure
       - Requires: Exogenous catalyst (detected via flow acceleration or news)

    3. CASCADE_EXHAUSTION (existing signal, enhanced with fingerprinting):
       - Condition: BiasExploitationStrategy cascade_stage = EXHAUSTED AND
         bot_activity_score > 0.7
       - Signal: Fade the exhausted cascade
       - Edge: Bot-driven cascades overshoot more than human-driven ones
       - Enhancement: Weight signal higher when bots dominate the cascade

    CRITICAL: Never generate counter-signals based on fingerprinting alone.
    Always require REGIME CONFIRMATION from MarkovRegimeModel.
    A momentum bot is RIGHT in trending markets — only counter them
    when conditions favor mean reversion.

    Risk controls:
    - Stop-loss: -8% (counter-signals are inherently contrarian)
    - Take-profit: +15% (don't be greedy — capture the correction)
    - Time exit: 24 hours (if the counter-trade hasn't worked by then, exit)
    - Max position: 2% of portfolio (contrarian = higher uncertainty)
    """

    async def generate_signal(
        self,
        market: Market,
        outcome: Outcome,
        context: StrategyContext,
    ) -> Optional[Signal]:
        """
        Signal generation flow:

        1. Get strategy concentration for this market
        2. Get current regime from MarkovRegimeModel
        3. Check if any counter-signal conditions are met
        4. If yes, verify with flow indicators (reverse line movement, toxicity)
        5. Generate signal with appropriate confidence and sizing

        All three counter-signal types share this structure:
        - Identify dominant strategy
        - Check if regime contradicts the strategy
        - Confirm with flow/microstructure indicators
        - Signal opposite direction with conservative sizing
        """
```

### Phase 4: Integration (Days 8-10)

Wire the new components into the existing system:

**4a. Extend BotActivityDetector** (MODIFY existing file):
```python
class BotActivityDetector:
    """
    Add method:
    def get_strategy_fingerprint(
        self, market_id: str
    ) -> dict[StrategyArchetype, float]:
        # Delegates to StrategyFingerprinter
        # Returns market-level strategy distribution
    """
```

**4b. Feed into ExploitabilityScorer** (MODIFY existing file):
```python
class ExploitabilityScorer:
    """
    Enhance crowding_risk calculation:
    - Current: Uses market_factor_scores.crowding_risk_factor (sparse)
    - After: Also uses StrategyConcentrationMonitor.hhi when available
    - Formula: crowding_risk = max(existing_factor, hhi_based_risk)
    """
```

**4c. Feed into StrategySelector** (MODIFY existing file):
```python
class StrategySelector:
    """
    Add market-level filter:
    - If CrowdingAlert with recommendation="avoid", exclude market
    - If CrowdingAlert with recommendation="fade_dominant", prefer
      CounterStrategy for this market
    """
```

**4d. New factor score** (EXTEND FactorScores):
```python
@dataclass
class FactorScores:
    """Add field."""
    strategy_concentration_hhi: Optional[float] = None  # 0-1, higher = more concentrated
```

---

## Technical Constraints

- **Performance**: Fingerprinting is expensive (queries wallet_trades per wallet). Cache results with 1-hour TTL. Don't fingerprint on every signal cycle — run as background job every 15 minutes for active markets
- **Data availability**: `wallet_trades` coverage varies. Markets with <20 trades in last 7 days are unclassifiable — return UNKNOWN for all wallets
- **No new dependencies**: Use existing pandas, numpy, scipy. No ML libraries
- **Backward compatible**: All new features are additive. Existing strategies must work unchanged if fingerprinting data is unavailable (Optional fields, graceful degradation)

---

## Success Metrics

### Phase 1 (Fingerprinting)
- [ ] Fingerprinter classifies wallets into archetypes with >60% agreement on known patterns (e.g., wallets already flagged as bots by InsiderDetector should classify as MOMENTUM/SPREAD_CAPTURE/etc.)
- [ ] At least 4 of 8 archetypes populated across active markets
- [ ] Classification runs in <30s for a single market with <100 active wallets

### Phase 2 (Concentration)
- [ ] Concentration monitor produces HHI for all markets with >20 trades/week
- [ ] Crowding alerts fire for >5 markets (validates threshold tuning)
- [ ] New strategy entry alerts fire when test wallets start trading in a market

### Phase 3 (Counter-Signals)
- [ ] Counter-signals generated in backtest with >50 trades over 90-day period
- [ ] Sharpe > 0.5 for counter-signals in backtest (conservative threshold for contrarian strategy)
- [ ] Counter-signals ONLY fire when regime confirms (never standalone fingerprint-based)

### Phase 4 (Integration)
- [ ] ExploitabilityScorer.crowding_risk uses HHI when available
- [ ] StrategySelector respects crowding alerts
- [ ] All existing tests pass (backward compatible)

---

## Gotchas

- **Overfitting fingerprints**: With enough dimensions, any wallet looks like a pattern. Require MIN 10 trades and clear threshold separation (>0.5 correlation for momentum, >0.3 both-sides for spread capture). Validate that classification is PREDICTIVE — does knowing a wallet is "momentum" actually predict their next trade direction?
- **Survivorship bias**: We only see wallets that are STILL ACTIVE. Wallets that lost everything and left are invisible. The remaining population is skewed toward winners and persistent losers.
- **Regime timing**: Counter-signals require regime confirmation, but regime detection has latency. The Markov model may be 1-2 cycles behind. Use regime PROBABILITY (>0.6 for target regime) not just the point estimate.
- **wallet_trades coverage**: This table may not cover all markets equally. Check coverage before assuming fingerprinting is reliable for a given market.
- **Don't fight informed flow**: If `flow_toxicity > 0.6` (high adverse selection), do NOT generate counter-signals regardless of fingerprinting. The informed traders may be right even if bots are wrong.
- **Counter-bot ≠ front-running**: We're positioning AGAINST predictable behavior when conditions favor us. We're NOT front-running orders or exploiting execution latency.

---

## Getting Help

- Bot detection: `src/polytrader/signals/polymarket/bot_activity_detector.py`
- Exploitability: `src/polytrader/analytics/biases/exploitability_scorer.py`
- Flow analysis: `src/polytrader/analytics/factors/flow_tracker.py`
- Regime model: `src/polytrader/analytics/regime/markov_regime_model.py`
- Bias exploitation: `src/polytrader/signals/polymarket/strategies/bias_exploitation_strategy.py`
- Insider detection (reuse patterns): `src/polytrader/analytics/factors/enhanced_insider_detector.py`
- Research context: `reports/analysis/tier1_strategy_investigation.md`
- Market research: `reports/analysis/market_research_review_2026-03-06.md`
- Common traps: `docs/ref/GOTCHAS.md`
