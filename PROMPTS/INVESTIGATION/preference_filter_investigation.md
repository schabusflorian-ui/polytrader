# Investigation: Strategy Preference Filter Optimization

## Context

The signal pipeline uses a two-stage preference filter that selects the top 10 strategies per market from 37 registered strategies. Currently, **27 strategies never get evaluated** because they score below the top-10 cutoff. Only 5 of the 10 that pass actually generate signals — the other 5 return empty due to missing factor data.

### Current Behavior (from production logs)

- 37 strategies registered across 11 agents
- Preference filter reduces to 10 per market (hardcoded at `trade_planner.py:1795`)
- Same 10 strategies always selected (scoring is deterministic per market regime)
- Only `whale_following_enhanced` generates signals consistently
- 4 others fire intermittently: `mean_reversion_value_strategy`, `contrarian_enhanced`, `insider_signal`, `sentiment_mean_reversion_enhanced`
- The 5 non-firing top-10 strategies (`information_asymmetry`, `information_flow`, `market_efficiency_strategy`, `imbalance_reversion`, `counter_strategy`, `volatility_sentiment`) all require factor scores that are NULL

### Key Files

- **Fit scoring**: `src/polytrader/signals/polymarket/strategy_selector.py` — `evaluate_strategy_fit()` (lines 173-251)
- **Top-10 cutoff**: `src/polytrader/signals/polymarket/trade_planner.py:1795` — `strategy_selections[:10]`
- **Market preference filter**: `src/polytrader/signals/polymarket/trade_planner.py` — `_filter_markets_for_strategy()` (lines 961-1038)
- **IC boost**: `src/polytrader/signals/polymarket/strategy_selector.py` — `_get_ic_score_boost()` (lines 349-378)

### Scoring Formula

Base score: 0.5
- Market regime: +0.2 to +0.3 (trending→momentum, ranging→mean-reversion, volatile→arbitrage)
- Information-edge tag: +0.3 (always boosted)
- IC performance: +0.0 to +0.2 (but IC table has no real data — only test seeds from Jan 19)
- Low liquidity: -0.2
- Arbitrage opportunity: +0.3 for "arbitrage" tagged
- Crowding intelligence: -0.2 for momentum in crowded, +0.15 for contrarian

Final score clipped to [0.0, 1.0], top 10 selected.

## Investigation Tasks

### 1. Score Distribution Analysis
- For the current 20 evaluated markets, what are the actual fit scores for all 37 strategies?
- Is there a cluster of strategies at similar scores being cut by the top-10 boundary?
- Would increasing to top-15 or top-20 add meaningful diversity?
- Consider: what is the actual compute cost per additional strategy evaluation?

### 2. Static vs Dynamic Selection
- The current scoring depends heavily on market regime tags ("trend", "mean-reversion", "arbitrage")
- Many strategies don't have these tags → they get base score 0.5 → always lose to tagged strategies with 0.7+
- Should all strategies get a minimum "evaluation chance" regardless of fit score?
- Consider: round-robin or random sampling to give all strategies periodic evaluation

### 3. Factor Dependency Gap
- 5 of the top-10 strategies require enhanced factor scores (`smart_money_factor`, `whale_activity_factor`, `flow_imbalance_factor`)
- These factors are NULL in `market_factor_scores` table — the factors service doesn't compute them
- Trace: which factor calculator is responsible for smart_money/whale/flow? Is it the `polytrader-factors` service or a different one?
- The factors service logs show it computes base factors (liquidity, volume, momentum) but check if enhanced factors are configured

### 4. IC Bootstrap Problem
- IC table (`strategy_ic_metrics`) has only test seed data from 2026-01-19
- No real IC computation has run since
- All strategies get cold-start bypass (IC=None → allowed through)
- The IC computation service (`src/polytrader/orchestration/ic_computation_service.py`) may not be running
- Check: is the IC computation scheduled in the trading loop? Is it deployed?

### 5. Recommendation Options

**Option A: Increase top-N limit**
- Change `strategy_selections[:10]` to `[:20]` or remove limit entirely
- Pro: Simple, all strategies get evaluated
- Con: Increases signal generation time (currently 24-134s for 20 markets × 10 strategies)

**Option B: Ensure all agents get at least 1 strategy evaluated**
- Force-include top strategy from each agent (like whale_following_enhanced is force-included today)
- Pro: Diverse agent coverage
- Con: May include low-fit strategies

**Option C: Fix factor data pipeline**
- Ensure enhanced factors (smart_money, whale, flow) are computed and stored
- Pro: Unblocks 5 strategies that already pass the filter but return empty
- Con: Requires factors service changes

**Option D: Remove preference filter for paper trading**
- Set top-N = 37 (all strategies) during PAPER stage
- Use filter only in CANARY/LIVE where compute cost matters
- Pro: Maximum learning from paper trading
- Con: Slower signal generation cycles

### Deliverables

1. Analysis of score distribution for all 37 strategies
2. Root cause for why enhanced factors aren't being computed
3. Recommendation on filter configuration for paper trading phase
4. If changing the filter: implementation plan with performance impact estimate
