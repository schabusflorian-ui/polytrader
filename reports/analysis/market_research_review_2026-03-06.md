# External Market Research Review — 2026-03-06

## Summary

Reviewed 22 external Polymarket trading ideas/strategies from LinkedIn, Twitter, GitHub, blog posts, and web crawl. Assessed for claims validity, novelty, overlap with existing polytrader systems, and actionability.

**Overall verdict:** One genuinely novel strategy vertical discovered (weather forecast arbitrage). One high-quality options-implied probability approach worth studying. Several minor refinements, one important backtest infrastructure audit, and one critical defensive threat model identified.

---

## Actionable Items (Priority Ordered)

### P0 — Cross-Venue Oracle Manipulation Defense

**Source:** Idea #10 (a4385 trader, $233K profit from manipulating bots)

**Finding:** A trader exploited short-dated crypto prediction markets by:
1. Buying "UP" shares on Polymarket against the spot trend (bots happily sold to him)
2. Two minutes before settlement, buying $1M XRP futures on Binance (100x leverage, $10K margin)
3. Weekend liquidity was thin enough that $1M moved XRP +0.5%, flipping the outcome
4. Net profit: ~$40K per execution on XRP, $233K total across multiple runs
5. Cost: ~$6K slippage/fees per execution

**Impact:** Any strategy that trades short-dated crypto markets and prices off spot/futures feeds is a sitting duck. The bots that lost money were running exactly the "CEX momentum" or "price-feed arb" strategies described in Ideas #3 and #7. Their "alpha" was someone else's attack surface.

**Actions:**
- **Avoid short-dated crypto prediction markets** (15-min BTC/ETH/XRP/SOL up/down). This is the strongest signal from the entire research session — multiple independent findings converge: latency arb doesn't work (Idea #2), edges are milliseconds (Idea #2), and now the counterparty risk includes deliberate manipulation.
- **If we ever trade these markets:** add manipulation detection — monitor for unusual PM price divergence from spot when volume spikes near settlement. Pattern: aggressive buying against spot direction near expiry = manipulation setup.
- **Never sell shares "because spot disagrees with PM price"** on short-dated crypto markets without considering that someone may be planning to move spot.
- **Add to GOTCHAS.md** as a documented threat vector.

---

### P1 — Backtest Fill Model Audit

**Source:** Idea #2 (Arbitrage Lifetime Analysis)

**Finding:** External analysis measured YES+NO < 1 arbitrage opportunity lifetimes on Polymarket at **median 11ms, average ~30ms**. Our backtest engine:
- Has a `latency_ms` parameter that is **dead code** (stored but never read)
- Fills orders at signal price in the same timestep (zero latency)
- Does not run `ExecutionValidator` during backtests
- Operates at 1-hour OHLCV resolution by default (sub-minute edges invisible)
- Has `EdgeDecayModel` with correct 60s microstructure half-life but it's **not connected to the backtest engine**

**Impact:** Any strategy backtested against short-lived edges (spread capture, liquidity farming, sum-of-prob arb) is overstating returns. Information-based strategies (whale following, insider detection, sentiment) are less affected due to longer edge durations.

**Action:** Audit and fix backtest fill model. Key files:
- `src/polytrader/backtest/simulator.py` — wire up `latency_ms`, implement next-bar fill
- `src/polytrader/backtest/engine.py` — integrate `ExecutionValidator` in backtest path
- `src/polytrader/risk/polymarket/edge_decay_model.py` — connect to backtest engine

**Full audit results:** Agent explored all 7 dimensions (fill model, execution validator, spread/liquidity strategies, orderbook staleness, edge duration, live-vs-backtest divergence, order placement timing). All findings documented in conversation.

---

### P2 — Verify Gamma API Bid vs CLOB API Ask Price Mismatch in Gotchas

**Source:** Idea #4 (Mario Alves blog post — lost 37.81%)

**Finding:** Author lost real money because paper trading used Gamma API bid prices for signal generation but CLOB API ask prices for actual execution. Paper profits were "fantasy" — price feeds were mismatched.

**Action:** Check `docs/ref/GOTCHAS.md` for this specific trap. If not documented, add it:
```
G-0XX: Gamma API returns BID prices, CLOB API returns ASK prices. Using Gamma
for signal generation and CLOB for execution creates a systematic price mismatch
that inflates paper trading results. Always use CLOB prices for both signal and
execution, or account for the bid-ask spread explicitly.
```

---

### P3 — Whale Strategy Minor Refinements

**Source:** Idea #5 (influenz.eth reverse engineering)

Three small improvements worth checking:

1. **Taker vs Maker distinction in whale monitoring** — Whale crossing the spread (taker) signals higher conviction than resting limit orders (maker). Verify if `WhaleActivityTracker` or `WhaleMonitoringService` distinguishes trade type. If not, add as a conviction weight.

2. **Price range filter (0.35-0.65)** — Only entering whale-following trades when market price is near fair value (not extreme probabilities) improves risk/reward. Check if `EnhancedWhaleFollowingStrategy` has this filter. Easy win if missing.

3. **Slippage stress test for whale strategies** — The external backtest showed whale-following is slippage-insensitive (Sharpe drops only 4.7% at 5x slippage). We should validate the same for our whale strategies. Confirms they're information-based edges with longer lifetimes.

---

### P4 — Platform PnL Base Rates for Benchmarking

**Source:** Idea #8 (Full Polymarket on-chain analysis)

**Key numbers from 1.65M addresses (through Dec 2025):**

| Percentile | PnL |
|-----------|-----|
| Median (50th) | -$0.98 |
| 75th | +$0.57 |
| 90th | +$33.99 |
| 95th | +$160.76 |
| 99th | +$2,758.17 |

- 68% of addresses are unprofitable
- Total platform PnL: +$43M (house + smart money take)
- Only 32% of addresses are profitable

**Action:** Use these as base rates when evaluating our paper trading performance. Being profitable at all puts us in the top third. Meaningful profits (>$2,758) put us in the top 1%.

---

### P5 — Market Composition for Strategy Allocation

**Source:** Idea #8

| Segment | % Markets | % Volume | Recommendation |
|---------|----------|----------|---------------|
| Crypto micro-binaries | 42% | ~15% | **Deprioritize.** Latency-dominated, edge lifetime ~11ms. |
| Sports | 30-35% | Large | **Selective.** Efficient pricing from sportsbook crossover. |
| Politics/macro/geopolitics | <10% | Disproportionate | **Primary focus.** Capital-dense, information asymmetry, longer edge duration. |
| "Say X / do X" (NLP-verifiable) | ~5% | Low | **Future exploration.** Automation edge potential. |
| Real-world data feeds | ~5% | Low | **Future exploration.** API-verifiable outcomes. |

Additional: 75% of markets resolve in under a week. Top 10% of markets = 80% of volume.

---

### P6 — Weather Forecast Arbitrage Strategy (NEW VERTICAL)

**Source:** Ideas #15, #19 (gopfan2 $2M+, multiple independent operators, open-source implementations)

**Finding:** Professional meteorological models (GFS 31-member ensemble, ECMWF 50-member, ICON) price temperature outcomes far more accurately than Polymarket crowds. The edge is information latency — model updates every 6h, crowd reacts slower. Edge duration is hours-to-days, perfectly aligned with our strategy thesis.

**Verified results:** gopfan2 $2M+ net, other bots $24K-$65K, 50-80% win rates. Multiple cities (NYC, London, Seoul, Chicago, Miami, Denver). Markets include daily high/low temperature, precipitation, wind speed.

**Why this is different from everything else we reviewed:**
- Genuinely novel vertical (Overlap: 2/10 with existing polytrader)
- Edge is information-based, not speed-based (robust to execution latency)
- Free, structured, API-accessible data sources
- Clear settlement mechanics (NWS/weather station observations)
- Multiple independent operators confirm profitability (not just one claim)

**If we build this, exceed existing implementations:**
1. **Multi-ensemble weighting** — GFS + ECMWF + ICON + NBM (200+ members total). Current open-source bots use only GFS (31 members).
2. **Proper calibration** — Validate ensemble probabilities against realized outcomes. Compute Brier scores by lead time, city, season.
3. **Fee-adjusted edge** — Subtract 2-2.5% Polymarket fees from raw edge before trading.
4. **Portfolio correlation** — NYC temps correlate with nearby cities. Don't hold 10 correlated positions.
5. **HRRR integration** — High-Resolution Rapid Refresh (3km, hourly) for <12h forecasts (current bots don't use this).
6. **Backtesting** — 6+ months of historical ensemble forecasts vs. NWS observations vs. Polymarket prices.

**Data sources (all free):**
- Open-Meteo Ensemble API (GFS 31-member)
- Open-Meteo ECMWF API (50-member)
- NWS API (observations for settlement verification)
- Polymarket Gamma API (market discovery + prices)

**Estimated implementation scope:** Medium. New data pipeline + strategy + market matching. No changes to core execution or risk infrastructure.

---

### P7 — Options-Implied Probability Reference (STUDY)

**Source:** Idea #18 (djienne/POLYMARKET_UP_DOWN_DERIBIT_STRATEGY)

**Finding:** SSVI surface calibration + Breeden-Litzenberger density extraction produces option-implied terminal probabilities. This is a fundamentally different signal source (forward-looking consensus from options markets) vs. spot price or technical indicators. Implementation is production-grade (8/10 code quality).

**Action:** Bookmark as reference architecture. Not deployable on crypto UP/DOWN (P0 avoidance zone), but the methodology transfers if Polymarket expands into asset price level outcomes. The edge detection function ("doubt compression") is worth testing against our threshold-based entry logic:
```python
required_model_prob(p, alpha=1.5, floor=0.35) = max(floor, 1-(1-p)^alpha)
```

---

Additional: 75% of markets resolve in under a week. Top 10% of markets = 80% of volume.

---

## Ideas Reviewed (Full Log)

### Idea #1: PolyMind XGBoost Execution Gate
- **Source:** LinkedIn post
- **Thesis:** XGBoost model on orderbook features (depth, volatility, spread) gates execution. Reject trades below 90% confidence.
- **Verdict: HARD PASS**
- Synthetic training data, straw man benchmark (naive bot vs. gated bot), no out-of-sample validation
- "Don't trade in bad conditions" is what our `ExecutionValidator` already does, better
- Overlap: ~95%

### Idea #2: Arbitrage Lifetime Analysis (C++ low-latency client)
- **Source:** LinkedIn post + GitHub repo
- **Thesis:** Pure arb (YES+NO < 1) has median 11ms lifetime. Execution latency (~40ms RTT) dominates. Taker strategies can't capture. Maker approach shifts problem to inventory/queue management.
- **Verdict: PASS on strategy, HIGH value insight**
- Real empirical measurement on Polymarket (not synthetic)
- Honest about failure (couldn't fill both legs)
- Triggered P1 backtest audit above
- Overlap: 3/10 (we don't measure edge lifetimes)

### Idea #3: "$50 to $435K" Latency Arb
- **Source:** LinkedIn post + Dev.to article + YouTube
- **Thesis:** BTC contract prices lag real-time feeds by >0.3%. Low-latency Rust bot exploits <100ms windows.
- **Verdict: HARD PASS**
- $50 → $435K (8,700x) with 0.5% risk per trade requires ~1,800 consecutive wins
- No wallet address, no transaction hashes, "public traces" unspecified
- Edge conveniently dead ("Polymarket patched it")
- Content marketing / engagement farming piece
- Overlap: 8/10

### Idea #4: "I Lost 37.81%" (Mario Alves, LayerX CEO)
- **Source:** LinkedIn article + blog post
- **Thesis:** Four strategies tested, three failed, Bregman Projection Arbitrage (sum-of-prob arb with convex optimization) is the survivor.
- **Verdict: PASS on strategy, minor value**
- Honest about failures — real learning trajectory
- Bregman/Frank-Wolfe is over-engineering on sum-of-prob arb (we already have `sum_of_prob_arbitrage_strategy.py`)
- Price feed mismatch gotcha (Gamma bid vs CLOB ask) triggered P2 above
- Overlap: 9/10

### Idea #5: influenz.eth Whale Reverse Engineering (GitHub: LiCheng-Li)
- **Source:** GitHub repo with full backtest code and report
- **Thesis:** Cross-Domain Divergence (CDD) — follow whale influenz.eth when volume Z-score spikes, sentiment is low, and aggressive buying detected. +47.62% over 14 days.
- **Verdict: PASS on strategy, minor refinements extracted**
- Best-quality code submission. Real on-chain data, proper risk management, slippage stress test.
- Fatal flaws: 14-day backtest (34 trades), mock sentiment (circular), single-whale dependency, one trade = 59% of PnL
- Sharpe 9.40 is meaningless at this sample size
- Triggered P3 refinements above
- Overlap: 9/10 (we have 3 whale strategies + full infrastructure)

### Idea #6: "10GB Backtest Data Collection" Tweet
- **Source:** Twitter/X
- **Thesis:** Collecting 4 days of data for "solid backtests," planning to test many parameter sets.
- **Verdict: HARD PASS**
- 4 days is not enough data for any backtest
- Explicitly planning to overfit (try many parameters, pick the best)
- No strategy to evaluate
- Overlap: N/A

### Idea #7: "78% Win Rate Still Losing Money"
- **Source:** Twitter/X with Monte Carlo chart
- **Thesis:** High win rate + bad payoff ratio = negative EV. Kelly sizing fixes risk of ruin.
- **Verdict: HARD PASS**
- Trading 101. Kelly Criterion (1956). Every textbook covers this.
- We have `KellyBetSizingEngine`, `FractionalKellyScaler`, `TailRiskManager`, `BankrollManager`
- Overlap: 10/10

### Idea #8: "I Lost $70 So I Downloaded All of Polymarket"
- **Source:** LinkedIn article
- **Thesis:** Full on-chain analysis of Polymarket structure — market composition, volume distribution, PnL distribution across 1.65M addresses.
- **Verdict: PASS on implementation, HIGH reference value**
- No strategy claims — pure EDA, which is the correct approach
- PnL distribution base rates and market composition data are genuinely useful
- Parquet data dump potentially useful for backtest data pipeline
- Triggered P4 and P5 above
- Overlap: 2/10 (we don't have platform-wide analysis)

### Idea #9: Polymarket Slippage Calculator Browser Extension
- **Source:** LinkedIn post
- **Thesis:** Chrome extension + FastAPI backend that walks the orderbook to show true fill price before execution.
- **Verdict: HARD PASS**
- Useful retail UX tool, not a strategy
- `ExecutionValidator.estimate_slippage()` does exactly this for every trade automatically
- Overlap: 10/10

### Idea #10: Cross-Venue Oracle Manipulation ($233K profit)
- **Source:** Twitter/community post about trader a4385
- **Thesis:** Buy prediction market shares against spot direction, then manipulate the underlying asset price on Binance futures (100x leverage, $1M notional) to force the prediction market outcome. $233K net across multiple executions on XRP and BTC.
- **Verdict: NEVER IMPLEMENT. Critical defensive insight.**
- Economics are sound: $6K cost vs $40K profit per execution on XRP
- Exploits naive bots that price PM contracts off spot feeds
- Short-dated crypto markets (15-min) are structurally vulnerable
- We must ensure we are never on the losing side of this trade
- Triggered P0 defensive action above
- Overlap: 0/10 (we have no manipulation detection)
- **Defensive value: 9/10**

### Idea #12: gabagool — "Inside the Mind of a Polymarket Bot" ($200K+ profit)
- **Source:** [CoinsBench article](https://coinsbench.com/inside-the-mind-of-a-polymarket-bot-3184e9481f0a) by Michal Stefanow + [gabagool22.com](https://gabagool22.com/) product page
- **Thesis:** Three-strategy Rust bot on 5m/15m/1h crypto UP/DOWN markets: (1) spread capture (buy YES+NO < $1 across timestamps), (2) momentum from Binance sub-second feed, (3) two-sided market making with adverse selection detection. $200K+ profit verified via wallet @0x732F1. Now sold as a product.
- **Verdict: PASS. Confirms our strategic avoidance of short-dated crypto markets.**
- Real product, real profits, serious engineering (Rust, Docker, 50GB+ historical data)
- The $58/cycle spread capture math is arithmetically sound: $0.966 combined cost → $1.00 payout
- **Critical link to Idea #10:** gabagool-type bots are almost certainly the victims of the cross-venue manipulation attack ($233K loss). They sell shares based on Binance price direction and get adversely selected when the underlying is deliberately pumped before settlement.
- Strategy edge is declining: platform fee changes, increased competition, documented manipulation vectors
- Overlap: 7/10 (we have all three sub-strategies but chose not to deploy on these markets)
- Our decision to focus on information-based edges with longer durations on non-crypto markets is validated

### Idea #13: LiCheng-Li "Certainty Arbitrage" (polymarket-strategy2)
- **Source:** GitHub repo (same author as Idea #5, 0 stars)
- **Thesis:** Buy near-certain markets ($0.86-$0.99) and hold to settlement/near-settlement. "Certainty arb" on ECB decisions, BTC price thresholds, Elon tweet counts, sports, elections.
- **Verdict: HARD PASS. Insurance-selling disguised as arbitrage.**
- 14-day backtest (same period as Idea #5): +89.5% return, Sharpe 33.88 — **no legitimate strategy has Sharpe 33**
- 65 losing trades out of 179 on "certainties" — proves they aren't certain
- Identical to Idea #4's Strategy 1 (which lost 37.81%) — "bet on what looks like a sure thing"
- Classic "picking up pennies in front of a steamroller" — small premiums collected, catastrophic tail risk unobserved in short backtest
- Same author, same methodology flaws as Idea #5: real data, decent code, fatally short backtest window
- Overlap: 6/10

### Idea #14: SerenAI "Polymarket Strategy Skills"
- **Source:** [serendb.com blog post](https://serendb.com/blog/seren-polymarket-strategy-skills)
- **Thesis:** 5 pre-built trading skills for AI agents: maker rebate bot (+467%), liquidity paired basis maker (+38%), high-throughput paired basis maker (+26%), paired market basis maker (+20%), general AI trading bot (-35%).
- **Verdict: HARD PASS. Marketing materials, not research.**
- No backtest periods, no Sharpe ratios, no drawdowns, no fill model disclosed — just return numbers
- +467% maker rebate bot: no context for when/how; Polymarket rebate structure is unclear/changing
- AI-powered general bot **loses 35%** — confirms signal generation isn't the bottleneck
- Product pitch for their agent payments platform, not reproducible research
- Useful operational pattern: "Replay → Gate → Intent" execution contract
- Paired basis / relative-value across linked time-structured markets is a legitimate concept worth checking
- Overlap: 7/10

### Idea #15: Weather Market Forecast Arbitrage (gopfan2, $2M+) — FROM TWITTER CRAWL
- **Source:** [Polymarket profile](https://polymarket.com/profile/@gopfan2), [Weather guide](https://ezzekielnjuguna.medium.com/people-are-making-millions-on-polymarket-betting-on-the-weather-and-i-will-teach-you-how-24c9977b277c), [Bot walkthrough](https://blog.devgenius.io/found-the-weather-trading-bots-quietly-making-24-000-on-polymarket-and-built-one-myself-for-free-120bd34d6f09)
- **Thesis:** Trade the gap between professional weather forecast models (GFS, ECMWF, ICON) and Polymarket crowd pricing. Buy YES when price < $0.15 and 3+ models agree; buy NO when price > $0.45 and models disagree. ~$1 positions, 50-80% win rate.
- **Verdict: WORTH DEEPER INVESTIGATION. First genuinely novel strategy concept in this session.**
- Verified profits: gopfan2 $2M+, neobrother $20K+, others $24K-$65K
- Edge is **information latency** (model updates every 6h, crowd reacts slower) — NOT speed latency
- Aligns perfectly with our "information-based edges persist longer" thesis
- Weather data is free, structured, API-accessible (GFS, ECMWF public APIs)
- Edge duration is hours-to-days, not milliseconds — robust to execution latency
- Concerns: thin liquidity (small positions suggest this), edge compression as more bots automate
- **Overlap: 2/10 — we have NO weather data pipeline or meteorological model integration**
- **This is a genuinely new vertical for polytrader**

### Idea #16: Ensemble Probability Model Bot ($2.2M in 60 days) — FROM TWITTER CRAWL
- **Source:** [Igor Mikerin tweet](https://x.com/igor_mikerin/status/2003418239255068913), [LiveBitcoinNews](https://www.livebitcoinnews.com/this-polymarket-trader-made-2-2m-in-60-days-using-ai-heres-what-that-means-for-prediction-markets/)
- **Thesis:** ML ensemble trained on news + social + legislative trackers + sports data estimates true probabilities. Trades when model diverges from market price.
- **Verdict: Interesting concept, unverifiable claims.**
- $2.2M in 60 days is an extraordinary claim — no wallet address in accessible sources
- The concept is essentially what our factor system does — aggregate signals into fair value
- Igor Mikerin is a crypto content creator, not a known quant
- Built with Claude AI as coding partner (same AI-builds-trading-bot narrative)
- Overlap: 7/10 (our factor system + probability calibration + 50 strategies is an ensemble model)

### Idea #17: "Bot Profitability Nearly Impossible" Meta-Analysis — FROM TWITTER CRAWL
- **Source:** [Gorynich tweet](https://x.com/Kropanchik/status/2025730323342876944), various articles
- **Key data:** Arbitrage windows shrank 12.3s (2024) → 2.7s (2026); 73% of arb profits to sub-100ms bots; only 7.6% of wallets profitable (120K/1.58M); Jump Trading-level infrastructure now competes; "$10K + Python era is dead"
- **Verdict: Not a strategy — meta-research that validates our entire session's findings.**
- Confirms P0 (avoid short-dated crypto), Idea #2 (edge lifetime compression), Meta-Observation #1 (edge compression)
- The 7.6% profitable wallets stat aligns with Idea #8's finding (32% profitable but most profits are tiny)
- Reinforces our strategic focus on information edges over speed edges

### Idea #11: agenttrader — MCP-Powered Strategy Framework (GitHub: finnfujimura)
- **Source:** GitHub repo (6 stars, created 2026-02-24, active development)
- **Thesis:** Open-source toolkit for AI agents to research, backtest, and paper-trade prediction market strategies on Polymarket and Kalshi. MCP server interface for Claude Code/Cursor/Codex.
- **Verdict: PASS on implementation. Bookmark as reference.**
- Well-architected framework (clean layered design, multi-source data routing, experiment tracking)
- Honest backtest defaults: `strict_price_only` mode — no synthetic orderbooks, conservative fill assumptions
- Cross-platform: Polymarket + Kalshi (we only do Polymarket currently)
- **NOT a trading system** — no built-in strategies, no risk management, no execution validation, no intelligence layer
- Competitive threat: None as a trader; Low-Medium as an ecosystem signal (lowers barrier to entry for competitors)
- Extractable patterns: (1) experiment tracking/comparison, (2) default-to-conservative backtest philosophy
- Overlap: 3/10 (different category — framework vs. trading system)

### Idea #18: Deribit Options-Implied Terminal Probability (GitHub: djienne)
- **Source:** [djienne/POLYMARKET_UP_DOWN_DERIBIT_STRATEGY](https://github.com/djienne/POLYMARKET_UP_DOWN_DERIBIT_STRATEGY)
- **Thesis:** Extract risk-neutral probability distributions from Deribit BTC options using SSVI surface calibration (Gatheral & Jacquier 2014) + Breeden-Litzenberger density extraction. Calculate P(BTC > K at expiry) via 1M-path Monte Carlo. Trade Polymarket when option-implied probability diverges from PM crowd price.
- **Verdict: PASS. High-quality reference implementation. Study but don't deploy on crypto.**
- **Code quality: 8/10.** Best-engineered repo in this entire review session. Dual model approach (SSVI primary, Heston fallback), butterfly arbitrage validation, Numba JIT Monte Carlo, comprehensive test suite, mathematical theory docs, golden reference regression tests.
- **Key pipeline:** Deribit options (5min) → SSVI surface fit (30-50s) → Breeden-Litzenberger density → Monte Carlo terminal probability → edge detection vs Polymarket → Kelly sizing.
- **Edge detection:** Continuous "doubt compression" function: `required_model_prob(p) = max(0.35, 1-(1-p)^1.5)`. Trade when model > required at market price.
- **What's genuinely novel:** Options-implied probabilities are a fundamentally different information source than spot price feeds or technical indicators. The risk-neutral density captures the market's aggregated forward-looking view, including tail risks. No other Polymarket bot we've seen uses options surfaces.
- **Why we shouldn't deploy it directly:** It only works on BTC UP/DOWN markets, which are our P0 avoidance zone (oracle manipulation, edge lifetime compression). The calculation takes 50-100s — meaningless for 5-minute markets.
- **What's extractable:**
  1. The SSVI + Breeden-Litzenberger methodology could apply to **non-crypto** outcomes with options markets (e.g., S&P 500 level bets, if Polymarket ever offers them)
  2. The edge detection function (doubt compression) is elegant and worth testing against our existing threshold-based entry logic
  3. The Monte Carlo + Numba pattern for terminal probability simulation
- **Limitations:** All data sources public (no API keys), but Deribit options are only liquid for BTC/ETH. No live trading integration. SSVI local vol approximation (sticky-moneyness) is heuristic, not arbitrage-free.
- Overlap: 1/10 (we have zero options-based probability infrastructure)

### Idea #19: Weather Forecast Trading Bot (GitHub: suislanchez/polymarket-kalshi-weather-bot)
- **Source:** [GitHub repo](https://github.com/suislanchez/polymarket-kalshi-weather-bot)
- **Thesis:** Multi-platform bot trading weather temperature markets on Polymarket and Kalshi using 31-member GFS ensemble forecasts from Open-Meteo. Kelly criterion sizing, signal calibration, React dashboard.
- **Verdict: PASS. Best open-source implementation of weather strategy (Idea #15). Reference for our own implementation.**
- **Architecture:** FastAPI + SQLite + APScheduler. Async throughout, multi-exchange crypto fallbacks (Coinbase→Kraken→Binance→Bybit), WebSocket dashboard.
- **GFS integration:** Fetches 31-member ensemble from Open-Meteo. Probability = count(members > threshold) / 31. Caches 15 min.
- **Edge calculation:** `model_prob - market_price`. Min edge 8%. No fee adjustment (weakness).
- **Kelly sizing:** Mathematically correct. Fractional Kelly 0.15, capped at 5% bankroll and $100/trade.
- **Market matching:** Regex parsing of Polymarket titles → city/threshold/date extraction → ensemble lookup. Supports NYC, Chicago, Miami, LA, Denver.
- **Strengths:** Sound math, good architecture, multi-platform (Polymarket + Kalshi), free data sources, comprehensive signal logging.
- **Weaknesses:** No actual trade execution (simulation only), no backtesting engine, no ensemble calibration (treats all 31 members equally), no fee subtraction, no portfolio correlation check (could hold 10 correlated NYC bets), no Brier score validation. Code quality 6.5/10.
- **Key technical gaps:**
  1. Uses only GFS (31 members). ECMWF has 50 members, NBM has 200+. No HRRR for <12h forecasts.
  2. Probability capped at [0.05, 0.95] — suppresses unanimous ensemble signals.
  3. No validation that ensemble probabilities match realized outcomes (calibration).
  4. BTC 5-min strategy is a bolt-on with weak technical indicators constrained to [0.35, 0.65] model probability.
- **If we build weather strategy, do better:** Multiple ensembles (GFS + ECMWF + ICON), skill weighting, proper calibration against NWS observations, fee-adjusted edge, portfolio-level correlation limits, backtesting against 6+ months of historical data.
- Overlap: 2/10 (overlaps with Idea #15 concept, but we have no implementation)

### Idea #20: Cross-Platform Polymarket vs Kalshi Arbitrage (predictionhunt.com)
- **Source:** [predictionhunt.com](https://predictionhunt.com/), [Degen Doppler](https://degendoppler.com/), web search results
- **Thesis:** Live scanner showing ~50 active arbitrage opportunities between Polymarket, Kalshi, and other platforms. 5%+ price divergences appear 15-20% of the time.
- **Verdict: HARD PASS. We already have this — comprehensively.**
- Our existing implementation: `cross_platform_arbitrage_strategy.py` (311 lines), `kalshi_client.py` (492 lines), `kalshi_signal_detector.py` (566 lines), `cross_platform_matcher.py` (587+ lines), `cost_calculator.py`, `arbitrage_detector.py`, `arbitrage_service.py`, `price_aggregator.py`
- Agent 19 spec (`AGENT_19_CROSS_PLATFORM_ARBITRAGE.md`): Full autonomous execution spec with strategy routing by differential size
- Research docs: `CROSS_PLATFORM_ARBITRAGE_RESEARCH.md` (575 lines), `KALSHI_SIGNAL_STRATEGY.md` (485 lines)
- Database: 4 migrations, full schema for cross-platform matching
- Tests: Unit + integration coverage
- **Overlap: 10/10**

### Idea #21: polybot — Complete-Set Arbitrage Reverse Engineering (GitHub: ent0n29)
- **Source:** [GitHub repo](https://github.com/ent0n29/polybot) (195 stars, 67 forks, Java/Spring Boot)
- **Thesis:** Reverse-engineer "every polymarket strategy" — in practice implements only Gabagool22-style complete-set arbitrage on BTC/ETH UP/DOWN 15m/1h markets. Maker-quoting with inventory skew, taker top-up, adaptive positioning.
- **Verdict: HARD PASS. Single-strategy replication of Idea #12 (gabagool) on markets we avoid.**
- Clean Java microservices architecture (5 services + monitoring), but massive overkill for one strategy
- ClickHouse analytics pipeline for trade-print replication scoring is mildly interesting
- Complete-set arb on short-dated crypto = exactly the killing field we identified in P0
- No novel risk management, no factor signals, no diversification
- Overlap: 7/10

### Idea #22: 5-Minute Crypto "Last-Second Dynamics" Strategy
- **Source:** [Medium article by Benjamin-Cup](https://medium.com/@benjamin.bigdev/unlocking-edges-in-polymarkets-5-minute-crypto-markets-last-second-dynamics-bot-strategies-and-db8efcb5c196) (Feb 2026)
- **Thesis:** 15-20% of 5-minute BTC periods resolve based on movements in the final 10 seconds. Bet in last 30-60s when implied probability from live feeds diverges >5-10% from Polymarket odds.
- **Verdict: HARD PASS. Everything we've already concluded about short-dated crypto, repackaged.**
- Thin liquidity ($5K-$50K per window), latency-dependent, oracle manipulation vulnerable
- Same market universe as P0 avoidance zone
- Sub-10s execution needed on Polygon — we're not optimizing for this
- Overlap: 8/10 (our spread_capture and crypto strategies already model this)

---

## Meta-Observations

1. **Edge compression is real.** More people are building Polymarket bots (including non-developers using AI coding tools). Edge half-lives are shortening. agenttrader (#11) explicitly lowers the barrier further. Arb windows shrank from 12.3s to 2.7s in two years (#17).

2. **Latency arb is dead or dying.** Ideas #2, #3, #6, #7, and #17 all converge: sub-second edges on Polymarket are not capturable without colocation-grade infrastructure. 73% of arb profits go to sub-100ms bots (#17).

3. **Information-based edges persist longer.** Whale following, insider detection, sentiment divergence, and **weather forecast arbitrage** (#15) operate on minutes-to-days timescales, making them robust to execution latency.

4. **Short-dated crypto markets are a killing field.** Convergent evidence from Ideas #2, #3, #6, #7, #8, #10, and #12: latency arb doesn't work, edges are milliseconds, fees compress margins, manipulation is documented, and even successful bots (gabagool) face declining edges.

5. **Domain-specific data feeds are the next frontier.** Weather forecast arbitrage (#15, #19) is the standout novel concept. The pattern — structured external data feed vs. crowd pricing — extends to: meteorological models (GFS/ECMWF/ICON), options-implied probabilities (#18), sports injury APIs, legislative trackers, economic data releases, flight delay data. Our existing infrastructure has zero coverage here.

6. **Most public "strategies" are beginner learning exercises.** Of 22 ideas reviewed, only 5 (#2, #8, #10, #15, #18) contained genuinely useful information. #15/#19 (weather) and #18 (options-implied probability) are the only ones with potential for new strategy development.

7. **Our existing infrastructure is comprehensive for Polymarket-native strategies.** Every Polymarket-specific strategy proposed was already implemented at equal or greater sophistication. The main gaps: backtest realism (P1), manipulation defense (P0), and external data feed integration (weather, options).

8. **The real alpha is in defense.** The most valuable insight wasn't a new strategy — it was understanding how our strategies could be exploited (#10). Risk management and threat modeling compound more reliably than signal generation.

9. **Conservative backtest defaults matter.** Both our P1 audit and agenttrader's philosophy (#11) converge: backtest fill assumptions should be pessimistic by default. "Fantasy profits" from optimistic fill models (#4) are endemic in the space.

10. **Only 7.6% of Polymarket wallets are profitable.** This is the ultimate base rate (#8, #17). Being consistently profitable at all puts us in an elite minority.

11. **Options-implied probabilities are an untapped information source.** Idea #18 demonstrates that Deribit options surfaces encode forward-looking consensus that's fundamentally different from spot price feeds. The SSVI + Breeden-Litzenberger pipeline is mathematically sound and well-tested. While we shouldn't deploy on crypto UP/DOWN markets (P0), the methodology is transferable if Polymarket expands into asset price level outcomes.

12. **Weather markets have real, verified alpha.** Multiple independent operators ($2M+ gopfan2, $65K others, $24K bots) confirm that professional meteorological models (GFS, ECMWF) price temperature outcomes more accurately than Polymarket crowds. Edge duration is hours-to-days (aligns with our strategy thesis). If we build this, we should exceed the current open-source implementations by using multi-ensemble weighting and proper calibration.

---

*Review conducted: 2026-03-06, updated 2026-03-08*
*Reviewed: 22 ideas (LinkedIn, Twitter, GitHub, blog posts, web crawl)*
*Next review: As new ideas are submitted*
