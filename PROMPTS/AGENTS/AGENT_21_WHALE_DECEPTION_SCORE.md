# Agent 21: Whale Deception Score

**Mission**: Build a deception scoring system that detects whales who build visible positions to attract followers, then reverse. Integrate the score into the existing whale quality model so all whale-following strategies automatically downweight deceptive actors.

**Type**: Defensive Alpha + Strategy Enhancement
**Priority**: HIGH — improves all whale-related strategies immediately
**Estimated Effort**: 4-6 days
**Dependencies**: Whale position monitoring, whale derived trades, wallet trades data

---

## Why This Matters

**The Problem:**
Our whale-following strategies assume whales are either smart (follow them) or random (ignore them). They never consider that a whale might be **deliberately deceptive** — building a position to attract followers, then reversing to profit from the accumulated follower liquidity.

**The Pattern:**
```
1. Whale enters large BUY on YES (visible on-chain)
2. Other participants follow (our WhaleFollowingStrategy would do exactly this)
3. Followers accumulate, price moves in whale's entry direction
4. Whale reverses — dumps position into follower liquidity
5. Followers get trapped holding the wrong side
```

**Evidence:**
- The a4385 manipulation case ($233K profit, Idea #10) proved that understanding what other participants WILL DO and positioning against them is extremely profitable
- Our `EnhancedInsiderDetector` already detects whale followers (trades within 60 min of whale) — we KNOW followers exist
- Our `whale_derived_trades` table stores entry/exit with PnL and timestamps — the reversal data already exists
- The only missing piece: cross-referencing whale reversals with follower accumulation timing

**Defensive value:** Don't get trapped by deceptive whales.
**Offensive value:** Trade WITH the whale's reversal, not their initial entry.

---

## Pre-Load These Files

**Read ALL of these before writing any code:**

1. `src/polytrader/analytics/factors/whale_position_monitor.py` — `PositionChange` dataclass (lines 30-58), `_detect_changes()` (lines 321-442), significance calculation
2. `src/polytrader/analytics/factors/whale_activity_tracker.py` — Tier system (HOT/WARM/COLD), `WhaleActivityState` dataclass
3. `src/polytrader/analytics/factors/whale_quality_scorer.py` — ELITE/STRONG/COMPETENT/UNRANKED tiers. **This is where deception_score integrates**
4. `src/polytrader/analytics/factors/flow_tracker.py` — `ReverseLineMovement` dataclass (lines 117-151), `detect_reverse_movement()`, smart_money_indicator
5. `src/polytrader/analytics/factors/enhanced_insider_detector.py` — `_check_whale_follower()` method — detects wallets trading within 60 min of whale. Reverse this: detect whales that GET followed
6. `src/polytrader/signals/polymarket/strategies/whale_following_strategy.py` — Understand how whale signals are consumed. This strategy should automatically benefit from deception scoring
7. `src/polytrader/signals/polymarket/strategies/whale_following_enhanced.py` — Enhanced version with dynamic quality scoring

**Database tables to understand:**
- `whale_position_snapshots` — 15-min position history per whale (schema in migration 026d)
- `whale_derived_trades` — Entry/exit events with PnL, timestamps, duration (migration 070)
- `wallet_trades` — Per-wallet, per-trade with timestamp, size, side (migration 040, TimescaleDB hypertable)
- `whale_activity_tiers` — Current tier assignments (migration 069)

---

## Deliverables

### Phase 1: Data Study (Day 1-2) — MUST COMPLETE BEFORE CODING

**File**: `scripts/analysis/whale_deception_study.py`

Before building anything, validate that the trap pattern exists in our data:

```python
"""
Whale Deception Pattern Study

Queries to run:
1. For each whale with >5 completed trades in whale_derived_trades:
   - Calculate reversal_rate: positions closed < 24h with < 5% gain
   - Calculate avg_hold_duration for reversed vs non-reversed trades
   - Flag whales with reversal_rate > 30%

2. For each flagged whale reversal:
   - Query wallet_trades for other wallets that entered the SAME market
     and SAME direction BETWEEN whale entry and whale exit timestamps
   - Count follower_count per reversal event
   - Calculate follower_pnl (did followers lose money?)

3. Aggregate:
   - How many whales show the trap pattern? (need >3 for it to be real)
   - What's the average follower loss per trap event?
   - What's the time between whale entry and follower saturation?

Output: JSON report with per-whale statistics + decision: PROCEED or SKIP
"""
```

**Decision gate:** If fewer than 3 whales show the pattern with >3 trap events each, SKIP Phase 2 and report findings. Don't build infrastructure for a pattern that doesn't exist in data.

### Phase 2: Deception Scorer (Day 3-4)

**File**: `src/polytrader/analytics/factors/whale_deception_scorer.py`

```python
@dataclass
class WhaleDeceptionProfile:
    """Deception assessment for a single whale address."""
    whale_address: str

    # Core metrics
    total_completed_trades: int
    reversal_count: int               # Positions closed < 24h with < 5% gain
    reversal_rate: float              # reversal_count / total_completed_trades
    trap_count: int                   # Reversals where followers accumulated BEFORE exit
    trap_rate: float                  # trap_count / reversal_count

    # Timing analysis
    avg_hold_before_reversal_hours: float   # How long does whale hold before dumping?
    avg_follower_delay_minutes: float       # How quickly do followers pile in?
    avg_follower_count_per_trap: float      # How many followers per trap event?

    # Impact
    avg_follower_loss_usd: float            # Average follower loss per trap
    total_estimated_extraction_usd: float   # Total value extracted from followers

    # Score
    deception_score: float            # 0.0 (clean) to 1.0 (highly deceptive)
    confidence: float                 # Based on sample size
    last_updated: datetime


class WhaleDeceptionScorer:
    """
    Scores whale addresses for deceptive behavior patterns.

    Deception = position reversal AFTER followers have accumulated.
    Not every reversal is deceptive — whales have legitimate stop-losses.
    The key signal: followers entered BECAUSE of the whale, then lost money
    when the whale reversed.

    Scoring formula:
        deception_score = (
            trap_rate * 0.50 +                    # Core: how often does reversal trap followers?
            min(1.0, trap_count / 10) * 0.25 +    # Pattern: is this repeated behavior?
            follower_loss_severity * 0.25           # Impact: how much do followers lose?
        )

    Confidence adjustment:
        if total_completed_trades < 10: confidence *= 0.5
        if total_completed_trades < 5: confidence = 0
    """

    # Configurable thresholds
    REVERSAL_MAX_HOLD_HOURS = 24      # Position held < 24h = potential reversal
    REVERSAL_MAX_GAIN_PCT = 5.0       # Gain < 5% = not a profitable exit, likely reversal
    FOLLOWER_WINDOW_MINUTES = 60      # Followers entering within 60 min of whale
    MIN_FOLLOWERS_FOR_TRAP = 2        # Need 2+ followers to call it a trap
    MIN_TRADES_FOR_SCORING = 5        # Need 5+ completed trades for any score

    async def score_whale(self, whale_address: str) -> WhaleDeceptionProfile:
        """Score a single whale for deception patterns."""

    async def score_all_tracked_whales(self) -> list[WhaleDeceptionProfile]:
        """Score all whales in whale_activity_tiers table."""

    async def get_deception_score(self, whale_address: str) -> float:
        """Quick lookup: returns deception_score or 0.0 if unknown."""
```

### Phase 3: Integration with Whale Quality Scorer (Day 4-5)

**File**: `src/polytrader/analytics/factors/whale_quality_scorer.py` (MODIFY)

Integrate deception score as a negative weight in whale quality:

```python
class WhaleQualityScorer:
    """
    Current tiers: ELITE, STRONG, COMPETENT, UNRANKED

    After integration:
    1. Calculate quality_score as before (win rate, volume, consistency)
    2. Fetch deception_score from WhaleDeceptionScorer
    3. Apply penalty: adjusted_quality = quality_score * (1 - deception_score * penalty_weight)
    4. penalty_weight = 0.8 (high deception = strong downweight, but don't zero out)
    5. If deception_score > 0.7: force tier to UNRANKED regardless of quality

    Effect: A whale with 70% win rate but 60% trap rate gets downweighted
    from STRONG to COMPETENT or UNRANKED. Their signals still count but
    with much lower weight in whale-following strategies.
    """
```

**No changes needed to whale-following strategies** — they already consume quality tiers. By changing the tier assignment, all downstream strategies automatically adjust.

### Phase 4: Reversal Signal (Day 5-6, OPTIONAL)

**File**: `src/polytrader/signals/polymarket/strategies/whale_reversal_strategy.py`

Only build this if Phase 1 data study shows the pattern is strong enough:

```python
class WhaleReversalStrategy:
    """
    OFFENSIVE use of deception detection.

    When a known-deceptive whale enters a position AND follower
    accumulation reaches a threshold, signal the OPPOSITE direction.

    Entry conditions:
    1. Whale with deception_score > 0.5 enters a market
    2. 2+ followers enter same direction within 60 minutes
    3. ReverseLineMovement.smart_money_indicator confirms divergence
    4. Market price has moved >3% in whale's entry direction (followers pushed it)

    Signal: OPPOSITE of whale's entry direction
    Confidence: Based on whale's historical trap success rate

    Risk controls:
    - Stop-loss: -8% (if whale is NOT reversing this time)
    - Take-profit: +20% (capture the reversal)
    - Time exit: 12 hours (if no reversal materializes)
    """
```

---

## Success Metrics

- [ ] Data study completed with clear PROCEED/SKIP decision
- [ ] At least 3 whales identified with deception_score > 0.3 (validates the pattern)
- [ ] `WhaleDeceptionScorer` produces scores for all tracked whales
- [ ] `WhaleQualityScorer` integrates deception penalty
- [ ] Whale-following strategies show improved Sharpe when deception-scored (fewer traps)
- [ ] Unit tests: scoring formula, edge cases (no trades, single trade, all reversals)
- [ ] Integration test: end-to-end from whale_derived_trades → deception_score → quality tier adjustment

---

## Gotchas

- **Not every reversal is deceptive.** Whales have legitimate stop-losses, time-based exits, and changed thesis. The KEY differentiator: did followers accumulate BETWEEN entry and exit? Without followers, it's just a bad trade.
- **Sample size matters.** A whale with 2 trades and 1 reversal is NOT 50% deceptive. Require 5+ completed trades and use Bayesian shrinkage (we have `BayesianEdgeCalibrator`) to pull scores toward 0 for low-sample whales.
- **Timing matters.** The whale_derived_trades are DERIVED from position snapshots (15-min intervals). A "reversal" that happens within a single snapshot interval may be invisible. Account for snapshot granularity.
- **Don't use this to front-run whales.** The reversal strategy (Phase 4) is only valid AFTER followers have accumulated. Without followers, there's no liquidity to exploit and no trap pattern.

---

## Getting Help

- Whale infrastructure: `src/polytrader/analytics/factors/whale_*.py`
- Trade data: `wallet_trades` table (TimescaleDB, indexed by trader_address + timestamp)
- Derived trades: `whale_derived_trades` table
- Quality scoring: `src/polytrader/analytics/factors/whale_quality_scorer.py`
- Research context: `reports/analysis/tier1_strategy_investigation.md` (Section 1)
- Common traps: `docs/ref/GOTCHAS.md`
