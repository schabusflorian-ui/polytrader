# Tier 1 Strategy Investigation — Deep Dive

## 1. False Flag / Whale Trap Detection

### Strategy Angle

**The pattern we're hunting:** A whale builds a visible position (e.g., large BUY on YES side). Other participants — both bots and retail — follow the whale into the same direction (our own `WhaleFollowingStrategy` would do exactly this). The whale then reverses, dumping their position into the accumulated follower liquidity. Followers get trapped holding the wrong side.

This is the prediction market equivalent of "spoofing" in traditional finance, adapted for a market where positions are public via on-chain data.

**Three sub-strategies emerge:**

**1a. Defensive — Don't Get Trapped**
Before following a whale (via our existing whale strategies), check whether the whale has a history of reversal patterns. If a whale has reversed positions within 4-24h more than 30% of the time, downweight or skip their signals entirely.

**1b. Offensive — Trade the Reversal**
When we detect a whale building a position AND follower accumulation beginning, prepare to trade WITH the whale's eventual reversal rather than with their initial entry. This requires detecting the "follower saturation" point — when enough retail/bots have piled in.

**1c. Ecosystem Intelligence — Flag Deceptive Whales**
Build a whale deception score per address. Whales who frequently reverse positions after followers accumulate get flagged. This feeds into `WhaleQualityScorer` as a negative signal, improving ALL whale-related strategies.

### Edge Source

The edge comes from **second-order information asymmetry**: not "what is the whale doing" (first order, already captured) but "what is the whale's INTENT" (second order, currently uncaptured).

Empirical basis:
- Our `whale_position_snapshots` table stores position history at ~15min intervals per whale
- Our `whale_derived_trades` table has entry/exit timestamps with PnL
- Our `wallet_trades` table has follower trade timestamps
- Cross-referencing whale exits with follower entry timing reveals the trap pattern

### What Already Exists (Use These)

| Component | File | What It Does |
|-----------|------|-------------|
| Position snapshots | `whale_position_snapshots` table | 15-min whale position history |
| Derived trades | `WhaleTradeDeriver` → `whale_derived_trades` | Entry/exit events with PnL |
| Follower detection | `EnhancedInsiderDetector._check_whale_follower()` | Detects wallets trading within 60 min of whale |
| Reverse line movement | `FlowTracker.detect_reverse_movement()` | Price vs. public flow divergence |
| Whale quality scoring | `WhaleQualityScorer` | ELITE/STRONG/COMPETENT/UNRANKED tiers |
| Smart money indicator | `ReverseLineMovement.smart_money_indicator` | 0-1 score for sharp money action |
| Position change detection | `WhalePositionMonitor._detect_changes()` | NEW/CLOSED/SIZE_CHANGE events with significance |
| Liquidity events | `OrderbookAnalyzer.detect_liquidity_events()` | Sudden depth add/remove (>10%) |
| Informed trading score | `OrderbookAnalyzer.detect_informed_trading()` | 4-component scoring (stability, consistency, predictive, regret) |

### What to Focus On

**Phase 1 — Data study (no code changes):**
- Query `whale_derived_trades` for whales with >5 completed trades
- Calculate per-whale: reversal rate (position opened then closed < 24h with < 5% gain)
- Cross-reference with `wallet_trades` timing: did other wallets enter BETWEEN whale entry and whale exit?
- Compute: for whales with high reversal rates, what's the follower PnL?
- **This answers:** Is the trap pattern real in our data, or theoretical?

**Phase 2 — Whale deception score:**
- Add `deception_score` field to whale quality model
- Inputs: reversal rate, avg time between entry and exit, follower-to-reversal timing correlation
- Feed into `WhaleQualityScorer` as negative weight
- **Immediate impact:** All whale-following strategies automatically downweight deceptive whales

**Phase 3 — Reversal signal:**
- New signal: when a known-deceptive whale enters AND follower volume reaches threshold → signal OPPOSITE direction
- Uses existing `detect_reverse_movement()` as confirmation
- Edge: whale's initial entry is noise; their reversal is the signal

### Key Risk

False positives: not every position closure is deceptive. Whales may have legitimate stop-losses or time-based exits. Mitigation: require PATTERN (>3 trap events) not isolated incidents. Also require follower accumulation to have occurred — a whale closing a position with no followers isn't a trap.

---

## 2. Counter-Bot Strategy (Bot Fingerprinting + Adversarial Trading)

### Strategy Angle

**The insight:** 68% of Polymarket wallets lose money. Many losing wallets are bots running naive strategies (simple momentum, mean reversion, spread capture). The a4385 manipulation case (Idea #10, $233K profit) proved that understanding what bots WILL DO and positioning against them is extremely profitable.

**We don't need to manipulate markets** like a4385 did. We just need to identify predictable bot behaviors and position on the other side when conditions favor the counter-trade.

**Three concrete sub-strategies:**

**2a. Momentum-Follower Fade**
Identify bots that buy when price rises and sell when price falls (momentum-following). When these bots are active AND our regime model shows MEAN_REVERTING conditions, take the opposite side. The bot provides our exit liquidity.

**2b. Spread-Capture Counter**
Identify bots running spread capture (buy YES + NO < $1.00). These bots are profitable in calm markets but vulnerable during volatility spikes. When volatility regime shifts, these bots take losses. Position to benefit from the volatility event they'll lose on.

**2c. Follower-Crowding Fade**
When `BotActivityDetector` shows high bot activity (score > 0.7) AND `ExploitabilityScorer` shows high crowding_risk, the market is dominated by correlated bot strategies all doing the same thing. Any exogenous shock will cause a crowded unwind. Position for the unwind.

### Edge Source

The edge is **predator-prey dynamics** from market microstructure theory (Brunnermeier & Pedersen 2005). When multiple participants run correlated strategies, their collective behavior becomes predictable. The counter-trader profits from:
1. Providing exit liquidity that bots desperately need (premium capture)
2. Positioning ahead of predictable bot actions (front-running)
3. Fading overextensions caused by bot crowding (mean reversion)

### What Already Exists (Use These)

| Component | File | What It Does |
|-----------|------|-------------|
| Bot detection | `BotActivityDetector` | Scores 0-1 based on order size CV, trade frequency, price clustering |
| Exploitability scoring | `ExploitabilityScorer` | Ranks markets by bias/participant/inefficiency/asymmetry/liquidity |
| Crowding risk | `ExploitabilityScore.crowding_risk` | 0-1 crowding risk per market |
| Squeeze risk | `ExploitabilityScore.squeeze_risk` | 0-1 squeeze risk per market |
| Cascade detection | `BiasExploitationStrategy` cascade signals | EARLY/MIDDLE/LATE/EXHAUSTED stages |
| Regime detection | `MarkovRegimeModel` | CALM/TRENDING/VOLATILE/CRISIS/EFFICIENT/INEFFICIENT |
| Trader profiling | `TraderProfiler` | Tier, risk profile, trading style per wallet |
| Wallet clustering | `WalletClusterDetector` | Coordinated wallet groups with behavior similarity |
| Flow toxicity | `OrderbookAnalyzer.calculate_flow_toxicity()` | VPIN-based adverse selection probability |
| False positive filters | `EnhancedInsiderDetector` | Bot/arbitrageur/market-maker/whale-follower classification |

### What to Focus On

**Phase 1 — Bot strategy fingerprinting (extend `BotActivityDetector`):**
- Current detection tells us IF bots are present, not WHAT they're doing
- Extend with strategy classification using existing `wallet_trades` data:
  - **Momentum bots:** Enter same direction as recent price move (correlation > 0.7 between price direction and trade direction across 10+ trades)
  - **Mean reversion bots:** Enter opposite direction to recent price move
  - **Spread capture bots:** Buy both YES and NO in same market within short window
  - **Copy bots:** Trade within 60s of a known whale (already detected by `_check_whale_follower()`)
- Output: `BotStrategyFingerprint` enum: MOMENTUM, MEAN_REVERSION, SPREAD_CAPTURE, COPY, UNKNOWN

**Phase 2 — Counter-signals:**
- When bots with MOMENTUM fingerprint are active + regime = MEAN_REVERTING → counter-signal
- When bots with SPREAD_CAPTURE fingerprint are active + regime = VOLATILE → opportunity signal
- When cascading is EXHAUSTED + bot activity > 0.7 → fade signal
- Integrate with existing `BiasExploitationStrategy` cascade fade logic

**Phase 3 — Crowding monitor:**
- Track bot_activity_score over time per market
- Alert when score transitions from < 0.5 to > 0.7 (bots entering)
- Alert when score transitions from > 0.7 to < 0.5 (bots exiting — potential opportunity)
- Combine with `crowding_risk_factor` from `FactorScores`

### Key Risk

- Bot strategies evolve. Fingerprints may decay.
- Counter-trading bots requires being on the other side of a trade — if the bot is right, we lose.
- Mitigation: only counter-trade when regime model AND flow indicators BOTH confirm. Never pure counter — always require independent confirmation.

---

## 3. Orderflow Strategy Discovery (Competitive Intelligence)

### Strategy Angle

**The concept:** Instead of using orderflow as a direct trading signal (already done by `OrderFlowStrategy`, `PredictiveOrderFlowStrategy`, `InformationFlowStrategy`), use it as **intelligence about what strategies competitors are deploying**.

When a new flow pattern emerges — e.g., a cluster of wallets consistently buying 3 minutes before resolution with specific sizing — that IS a strategy being executed. By recognizing the pattern, we can:
1. **Follow** if the strategy appears profitable (amplify the signal)
2. **Counter** if the strategy creates predictable price distortions (fade the signal)
3. **Avoid** markets where the strategy dominates (reduce adverse selection)

This is analogous to how hedge funds analyze 13F filings to reverse-engineer other funds' strategies.

### Edge Source

The edge is **meta-level awareness** — understanding the competitive landscape, not just market fundamentals. Specific alpha sources:

1. **New strategy detection:** If a previously unseen flow signature appears and correlates with profitable outcomes, we've discovered alpha someone else found first. We can follow before the edge is crowded away.

2. **Strategy crowding early warning:** If we detect 5 wallets all running the same momentum pattern, that strategy's edge is compressing. We can rotate away before edge decays.

3. **Adverse selection avoidance:** If we detect that a market is dominated by a strategy we can't beat (e.g., insider trading cluster), we can skip that market entirely — improving our overall hit rate.

### What Already Exists (Use These)

| Component | File | What It Does |
|-----------|------|-------------|
| Trade size distribution | `market_flow_metrics` table | small/medium/large/whale counts per 5-min interval |
| Wallet-level trades | `wallet_trades` table (TimescaleDB) | Per-wallet, per-trade with timestamp, size, side |
| Wallet clustering | `WalletClusterDetector` | Groups wallets by synchronized timing, funding links, behavioral similarity |
| Trader profiling | `TraderProfiler` | Tier, style (scalper/day/swing/investor), risk profile |
| Informed trading detection | `InformedTradingScore` | 4-component scoring (stability, consistency, predictive, regret) |
| Reverse line movement | `ReverseLineMovementDetector` | Detects sharp money moving against retail |
| Flow tracker | `FlowTracker.calculate_and_store_flow_metrics()` | 5-min interval flow snapshots to DB |
| VPIN | `OrderbookAnalyzer.calculate_flow_toxicity()` | Volume-synchronized probability of informed trading |
| Hidden orders | `OrderbookAnalyzer.detect_hidden_orders()` | Iceberg order detection |
| Factor scores | `FactorScores` model | flow_imbalance, smart_money, whale_activity, steam_move, reverse_line |

### What to Focus On

**Phase 1 — Flow pattern fingerprinting (data study first):**
- Define 5-6 canonical "strategy archetypes" from flow signatures:

| Archetype | Flow Signature | Detection Method |
|-----------|---------------|-----------------|
| **Insider** | Large single-direction trades, < 48h before resolution, fresh wallets | Already detected by `InsiderDetector` |
| **Momentum bot** | Trades in direction of recent price movement, high frequency, uniform sizing | Correlation(price_direction, trade_direction) > 0.7 over 10+ trades |
| **Mean reversion bot** | Trades against price extremes, moderate frequency | Entry at price > 0.75 or < 0.25, exits at 0.40-0.60 |
| **Spread capture** | Buys both YES and NO within same market, tight time window | Both-side trades within 5min window |
| **Informed accumulator** | Slow, patient buying against flow, low regret, high stability | High `informed_trading_score`, low `flow_toxicity` for this wallet |
| **Liquidity provider** | Orders on both sides, thin margins, high frequency | Both-side open positions, tight spread contribution |

- Query `wallet_trades` grouped by `trader_address` and classify each active wallet into an archetype
- Track archetype distribution per market over time

**Phase 2 — Strategy concentration alerts:**
- For each market, compute: % of volume from each archetype
- Alert when any single archetype exceeds 60% of volume (crowding)
- Alert when a new archetype appears that wasn't present 24h ago (new strategy entering)
- This feeds into `StrategySelector` as a market-level filter

**Phase 3 — Cross-market strategy propagation:**
- When a new profitable strategy is detected in Market A, check if similar flow patterns appear in Markets B, C (strategy spreading)
- Early detection of strategy propagation = early crowding warning
- Uses `WalletClusterDetector` behavioral similarity + cross-market `wallet_trades` joins

### Key Risk

- Overfitting: with enough patterns, you can "discover" strategies that are just noise
- Mitigation: require minimum 5 wallets AND minimum 20 trades matching an archetype before classifying
- Mitigation: validate that archetype classification is PREDICTIVE (does momentum-classified flow actually predict momentum?)
- Data sparsity: `market_flow_metrics` currently covers <1% of markets. Strategy discovery requires broader flow coverage.

---

## Cross-Strategy Synergies

These three strategies are deeply interconnected:

```
Whale Trap Detection (#1) ←→ Counter-Bot (#2)
  - Deceptive whales CREATE the traps
  - Naive bots ARE the victims
  - Detecting both sides of the same interaction

Counter-Bot (#2) ←→ Orderflow Discovery (#3)
  - Bot fingerprinting IS a form of strategy discovery
  - Strategy archetypes ARE bot classification categories
  - Same data infrastructure (`wallet_trades`, flow metrics)

Orderflow Discovery (#3) ←→ Whale Trap Detection (#1)
  - "Informed accumulator" archetype includes deceptive whales
  - Strategy concentration alerts include whale reversal patterns
  - Whale deception score feeds into strategy classification
```

**Implementation recommendation:** Build these as a unified "Competitive Intelligence Module" rather than three separate strategies. Shared infrastructure:
- `wallet_trades` time-series analysis
- `TraderProfiler` extensions (add strategy fingerprint)
- `FactorScores` extensions (add crowding_concentration, deception_risk)
- Single new factor computation service that produces all three signal types

---

## Recommended Investigation Order

1. **Data study first** — Query existing `whale_derived_trades` and `wallet_trades` to validate that trap patterns and bot fingerprints actually exist in our data. If the patterns aren't there, the strategies are theoretical.

2. **Whale deception score** — Lowest implementation cost, highest defensive value. Improves ALL existing whale strategies immediately by downweighting deceptive actors.

3. **Bot strategy fingerprinting** — Extends existing `BotActivityDetector` with classification. Natural next step after whale deception work since it uses the same `wallet_trades` data.

4. **Counter-signals** — Only after fingerprinting is validated. Requires regime model confirmation + flow indicator alignment.

5. **Strategy concentration monitoring** — Market-level alerting that feeds into `StrategySelector`. Requires broader flow metrics coverage.

---

*Investigation date: 2026-03-08*
*Status: Deep dive complete. Awaiting decision on implementation priority.*
