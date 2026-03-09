# Agent 23: Weather Forecast Alpha

**Mission**: Build a weather forecast trading strategy that exploits the structural gap between numerical weather prediction (NWP) ensemble probabilities and Polymarket crowd-derived prices for daily temperature markets.

**Type**: New Alpha Source (External Data Feed)
**Priority**: HIGH — proven edge category, $125K-$375K daily volume per market, 342+ active weather markets
**Estimated Effort**: 8-12 days
**Dependencies**: Open-Meteo API (or NOAA/ECMWF direct), existing signal pipeline, market discovery

---

## Epistemic and Conceptual Analysis

### Why This Edge Exists (First Principles)

**The fundamental claim**: NWP ensemble forecasts produce better-calibrated probability estimates for weather outcomes than the aggregate of Polymarket participants.

This claim rests on three pillars. All three must hold for the strategy to work. If any fails, the strategy fails.

**Pillar 1: Ensemble forecasts are well-calibrated probability machines.**

A numerical weather prediction model solves the primitive equations of atmospheric dynamics (Navier-Stokes + thermodynamics + radiation) on a discrete grid. A single model run produces a single deterministic forecast — not a probability. The trick is *ensembles*: you run the same model 31 times (GFS) or 51 times (ECMWF) with slightly perturbed initial conditions, sampling the space of plausible atmospheric states. The fraction of ensemble members predicting a given outcome IS the probability estimate.

This is not an analogy. It is a direct Monte Carlo estimate of the outcome probability, grounded in physics. When 25 of 31 GFS ensemble members predict Chicago max temperature above 75°F, the model is saying P(Tmax > 75°F) ≈ 0.81.

**How well-calibrated is this?** For temperature at 1-3 day horizons: very well. ECMWF reliability diagrams show near-perfect calibration — when the ensemble says 80%, the outcome occurs ~80% of the time. At 4-7 days, calibration degrades but remains superior to human intuition. For precipitation, there is a known wet bias (ensembles predict rain slightly too often), but this is well-documented and correctable with statistical post-processing (MOS, EMOS).

**Key risk to Pillar 1**: Calibration is measured *on average* across many events. For any single market on a single day, the ensemble can be wrong. The edge is statistical — it accrues over hundreds of trades, not individual bets. This is standard for quant strategies but must be sized accordingly.

**Pillar 2: The crowd on Polymarket uses inferior information and methods.**

Who trades daily temperature markets on Polymarket?
- **Retail participants** checking weather.com or their phone's weather app. These apps show a single deterministic forecast (usually the GFS control run or a blended model), not the ensemble spread. They have NO access to probability distributions.
- **Casual bettors** anchoring on recent weather, current temperature, or gut feeling. Known biases: recency bias (yesterday was hot, so tomorrow will be hot), extremity bias (overweighting dramatic scenarios), anchoring on round numbers.
- **Existing weather bots** — there ARE bots running GFS ensemble strategies. They are profitable. But most use single-model (GFS-only) approaches without statistical post-processing or multi-model ensembling.
- **Market makers** providing liquidity without weather expertise, pricing based on flow rather than fundamentals.

The crowd does NOT collectively replicate an NWP ensemble. Unlike political markets (where Nate Silver followers might trade calibrated probabilities), weather market participants generally lack access to ensemble-derived probabilities. The information asymmetry is structural, not temporary.

**Key risk to Pillar 2**: As more weather bots enter, the crowd effectively BECOMES the ensemble. This is edge decay, and it is the primary long-term risk. See "Edge Decay Model" below.

**Pillar 3: The market structure allows profitable execution.**

- **342+ active weather markets** — enough diversification that individual market noise averages out.
- **$125K-$375K daily volume per market** — sufficient liquidity for meaningful position sizes.
- **Daily resolution** — rapid capital recycling (positions rarely held >24h).
- **Objective resolution source** (NWS official readings) — no ambiguity, no subjective judgment.
- **Polymarket fee structure**: Taker fee ~2% on winnings only. For a strategy that wins ~60% of the time at fair odds, this is manageable.
- **Execution latency irrelevant**: Weather markets converge over hours, not milliseconds. Our 1-minute signal generation cycle and 500ms execution P95 are more than adequate. This is NOT a speed game.

**Key risk to Pillar 3**: If market liquidity dries up or Polymarket delists weather markets, the strategy dies. Weather markets have existed since 2024 and are growing, so this seems unlikely near-term but is worth monitoring.

### Where The Ensemble Edge Specifically Manifests

Not all weather markets are equally mispriced. The edge is largest where:

1. **The ensemble disagrees with the obvious guess.** If it's been 90°F for three days and the ensemble says tomorrow is 73°F due to a cold front, the market is likely to underweight the front arrival. This is classic "base rate vs. latest evidence" — the crowd anchors on recent conditions.

2. **The outcome is near a bucket boundary.** Polymarket temperature markets use buckets (e.g., 70-74°F, 75-79°F). When the ensemble mean sits right on a boundary with high spread, one bucket may be dramatically mispriced.

3. **The event is 2-5 days out.** At 1 day, models and humans converge (the weather is already mostly determined). At 7+ days, model skill drops. The sweet spot is 2-5 days, where models have genuine skill but human intuition is poor.

4. **Extreme temperatures.** Extremes are rarer, and human probability estimation is particularly poor for rare events (favorite-longshot bias).

### The Competition (Honest Assessment)

Existing weather bots are documented making $24K-$65K+ profits. They use:
- **GFS 31-member ensemble** via Open-Meteo API
- **Kelly criterion** sizing (typically 15% fractional Kelly)
- **Simple bucket probability**: count ensemble members in each temperature range, compare to market price
- **Both Polymarket and Kalshi** for some bots

What they DON'T use (our potential edge):
- **ECMWF IFS ensemble** (51 members, 9km resolution) — newly free as of October 2025, considered the best NWP model globally. Most bots haven't incorporated this.
- **HRRR** (High-Resolution Rapid Refresh) — 3km resolution, hourly updates, US-only. Best model for short-range (<18h) city-specific temperature forecasts. No documented bot uses this.
- **Multi-model ensembling** — combining GFS + ECMWF + HRRR with proper calibration weights produces better probabilities than any single model. This is standard in operational meteorology but not in prediction market bots.
- **Statistical post-processing** — techniques like EMOS (Ensemble Model Output Statistics) that correct systematic biases in raw ensemble output. Adds ~5-10% improvement in calibration.
- **Spatial interpolation** — NWP grid points don't align with measurement stations. Proper interpolation to station locations reduces systematic bias.

### Edge Decay Model

The edge will decay as more bots enter. Expected trajectory:
- **Now**: GFS-only bots capture the easy alpha. Multi-model approach has clear edge.
- **6-12 months**: More bots adopt ECMWF (now free). Multi-model edge narrows but post-processing and calibration remain differentiators.
- **12-24 months**: Sophisticated bots adopt multi-model + post-processing. Edge moves to station-specific bias correction and real-time observation assimilation.
- **24+ months**: If many sophisticated bots compete, edge compresses to transaction costs. But 342+ markets across multiple cities provides natural fragmentation that slows convergence.

**Implication for design**: Build the multi-model infrastructure from day one. Don't start with GFS-only "just to get something running" — the edge over existing bots IS the multi-model approach. Shipping GFS-only means competing head-to-head with existing bots at no advantage.

### What Could Go Wrong (Pre-Mortem)

1. **Model failure during unusual weather**: NWP models perform worst during rare events (polar vortex breakdowns, record heat waves). These are exactly when markets are most mispriced AND when our model-based approach is least reliable. Solution: widen confidence intervals during extreme events, reduce position sizes.

2. **Polymarket resolution disputes**: If NWS readings are contested or delayed, positions may be stuck. Mitigation: monitor resolution sources, exit positions before ambiguous closings.

3. **Systematic bias we don't detect**: If our ensemble-to-probability mapping has a systematic error (e.g., always overestimates probability of warmer outcomes in winter), losses accumulate silently. Mitigation: continuous calibration monitoring with reliability diagrams.

4. **Liquidity withdrawal**: If market makers leave weather markets, spreads widen and execution degrades. Monitor bid-ask spreads and reduce sizing when spreads exceed 5%.

5. **Category delisting**: Polymarket could discontinue weather markets due to low demand or regulatory pressure. Low probability but terminal. Monitor category health.

---

## Pre-Load These Files

**Read ALL of these before writing any code:**

1. `src/polytrader/signals/polymarket/strategies/base_strategy.py` — Strategy interface. `analyze()` method signature. Must return `StrategyResult` with `Signal` objects
2. `src/polytrader/signals/polymarket/strategies/strategy_context.py` — `StrategyContext` dataclass with market data, regime, factor scores
3. `src/polytrader/signals/polymarket/strategies/convergence_calibration.py` — `CONVERGENCE_PROFILES[MarketCategory.WEATHER]`: optimal entry 2-12h before close, convergence rate 0.85, reliability 0.80
4. `src/polytrader/data/alternative/alternative_data_service.py` — Pattern for external data integration. Follow this service pattern for weather data
5. `src/polytrader/data/alternative/news_collector.py` — Example of external data collector implementation (batch collection, quality filtering, database storage)
6. `src/polytrader/signals/polymarket/trade_planner.py` — How strategies get selected and invoked. Note `categories_excluded` / `categories_preferred` in strategy metadata
7. `src/polytrader/signals/polymarket/strategies/strategy_registry.py` — How to register a new strategy
8. `src/polytrader/risk/polymarket/kelly/config.py` — Kelly sizing parameters (0.50 fractional Kelly, 0.15 max bet, 0.01 min edge threshold)
9. `src/polytrader/core/models.py` — `Signal` dataclass (direction, confidence, edge, metadata fields)
10. `src/polytrader/data/polymarket/clob_client.py` — CLOB API client, rate limiting (15 req/s), timeouts

**Database tables** (existing):
- `markets` — Market metadata including category, slug, resolution_date
- `market_ohlcv_1h` — Hourly price history for markets (TimescaleDB)
- `alternative_data_signals` — Pattern for storing external data signals

**External references:**
- Open-Meteo Ensemble API: `https://open-meteo.com/en/docs/ensemble-api`
- ECMWF Open Data: `https://www.ecmwf.int/en/forecasts/datasets/open-data`
- GFS via NOAA: `https://nomads.ncep.noaa.gov/`

---

## Deliverables

### Phase 0: Data Study (MANDATORY — Day 1-2)

**Do NOT write strategy code until this phase is complete.**

Before building anything, answer these questions empirically:

1. **How many weather markets are currently active on Polymarket?** Query the Gamma API for markets with category "weather" or question text containing "temperature", "weather", "precipitation". Count them, categorize by type (daily temp, monthly precip, etc.), and assess liquidity distribution.

2. **What do the market structures look like?** Pick 5 representative daily temperature markets. Document: number of outcomes/buckets, bucket boundaries, current prices, total volume, resolution source and timing.

3. **What does the ensemble data look like?** Fetch GFS and ECMWF ensemble forecasts for the same cities via Open-Meteo. Compare ensemble probability distribution to market prices. Calculate the spread (model probability - market price) for each bucket. This is the RAW EDGE before any strategy.

4. **Is the edge real?** Look at 30+ recently resolved weather markets. For each: what did the ensemble say? What did the market price? Who was right? Calculate: model calibration (reliability diagram), average edge, win rate. If the ensemble doesn't beat the market historically, STOP — the strategy doesn't work.

**Decision gate**: If the data study shows average |model - market| < 5% (i.e., the market is already efficient), DO NOT proceed to implementation. Report findings and stop.

**Output**: `reports/analysis/weather_alpha_data_study.md` with raw numbers, charts if possible, and a GO/NO-GO recommendation.

### Phase 1: Weather Data Collector (Days 2-4)

**File**: `src/polytrader/data/alternative/weather_forecast_collector.py`

Build a data collector that fetches and stores NWP ensemble forecasts:

```python
from dataclasses import dataclass
from datetime import datetime
from enum import Enum


class NWPModel(str, Enum):
    """Numerical weather prediction models we consume."""
    GFS = "gfs"               # NOAA Global Forecast System, 31 members, 4x/day
    ECMWF_IFS = "ecmwf_ifs"   # ECMWF Integrated Forecasting System, 51 members, 2x/day
    HRRR = "hrrr"             # High-Resolution Rapid Refresh, deterministic, hourly (US only)


@dataclass
class EnsembleForecast:
    """Ensemble forecast for a specific location and time."""
    model: NWPModel
    init_time: datetime              # When the model run was initialized (UTC)
    valid_time: datetime             # What time the forecast is for (UTC)
    latitude: float
    longitude: float
    station_id: str                  # NWS station ID (e.g., "KORD" for Chicago O'Hare)

    # Temperature ensemble (Fahrenheit, to match Polymarket resolution)
    temperature_members: list[float]  # One value per ensemble member
    temperature_mean: float
    temperature_std: float

    # Derived probabilities for market buckets
    bucket_probabilities: dict[str, float]  # {"70-74": 0.35, "75-79": 0.42, ...}

    fetch_timestamp: datetime        # When we fetched this data


class WeatherForecastCollector:
    """
    Fetches NWP ensemble forecasts and converts to market-aligned probabilities.

    Data sources:
    - Open-Meteo Ensemble API (GFS + ECMWF, free tier or $29/mo)
      Endpoint: GET https://ensemble-api.open-meteo.com/v1/ensemble
      Parameters: latitude, longitude, models=gfs_seamless,ecmwf_ifs,
                  hourly=temperature_2m, forecast_days=7
      Returns: Per-member hourly temperature forecasts

    - HRRR (via Open-Meteo or NOAA direct)
      Higher resolution (3km), hourly updates, US only
      Best for <18h forecasts of specific US city temperatures

    Collection schedule:
    - GFS: 4x/day after model runs complete (~5h after init)
      Init times: 00Z, 06Z, 12Z, 18Z
    - ECMWF: 2x/day after model runs complete (~7h after init)
      Init times: 00Z, 12Z
    - HRRR: Hourly, available ~45min after init

    The collector should:
    1. Fetch ensemble member forecasts for each tracked city
    2. Convert Celsius → Fahrenheit (Polymarket uses Fahrenheit)
    3. Compute bucket probabilities by counting members in each range
    4. Store raw forecasts + derived probabilities to database
    5. Handle API failures gracefully (skip model, use remaining)

    Station-to-coordinate mapping:
    Map Polymarket market cities to NWS observation stations:
    - New York → KLGA (LaGuardia) or KNYC (Central Park)
    - Chicago → KORD (O'Hare)
    - Miami → KMIA (Miami International)
    - Austin → KAUS (Austin-Bergstrom)
    - London → EGLL (Heathrow) — ECMWF only, not in HRRR
    - Seoul → RKSS (Gimpo) — ECMWF only, not in HRRR

    IMPORTANT: Polymarket resolves based on NWS Daily Climate Report readings.
    The observation station used for resolution may differ from the airport station
    used by NWP. Verify which station Polymarket uses per city by reading
    the market resolution source text. Station mismatch = systematic bias.
    """

    async def fetch_ensemble_forecast(
        self,
        station_id: str,
        model: NWPModel,
        target_date: datetime,
    ) -> EnsembleForecast:
        """Fetch ensemble forecast for a station and date."""

    async def fetch_all_models(
        self, station_id: str, target_date: datetime
    ) -> dict[NWPModel, EnsembleForecast]:
        """Fetch forecasts from all available models for a location."""

    def compute_bucket_probabilities(
        self,
        ensemble_members: list[float],
        bucket_boundaries: list[tuple[float, float]],
    ) -> dict[str, float]:
        """
        Count fraction of ensemble members falling in each bucket.

        Example:
          members = [72.1, 74.3, 76.0, 73.8, 75.2, ...]  (31 values)
          buckets = [(70, 74.99), (75, 79.99), (80, 84.99)]
          result  = {"70-74": 0.45, "75-79": 0.42, "80-84": 0.13}
        """

    async def collect_forecasts_for_active_markets(self) -> int:
        """
        Main entry point. Called by scheduler.

        1. Query active weather markets from database
        2. Extract city + target date from market metadata
        3. Fetch ensemble forecasts for each city/date
        4. Store results
        5. Return count of forecasts collected
        """
```

**Database table** (new):
```sql
CREATE TABLE weather_ensemble_forecasts (
    id BIGSERIAL PRIMARY KEY,
    market_id TEXT NOT NULL,
    station_id TEXT NOT NULL,
    model TEXT NOT NULL,            -- 'gfs', 'ecmwf_ifs', 'hrrr'
    init_time TIMESTAMPTZ NOT NULL, -- Model initialization time
    valid_time TIMESTAMPTZ NOT NULL, -- Forecast valid time
    temperature_mean REAL NOT NULL,
    temperature_std REAL NOT NULL,
    temperature_members REAL[] NOT NULL,  -- Array of member values
    bucket_probabilities JSONB NOT NULL,  -- {"70-74": 0.35, ...}
    fetch_timestamp TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE(market_id, model, init_time)
);

CREATE INDEX idx_weather_ensemble_market ON weather_ensemble_forecasts(market_id, init_time DESC);
```

### Phase 2: Multi-Model Ensemble Combiner (Days 4-6)

**File**: `src/polytrader/signals/polymarket/weather/ensemble_combiner.py`

Combine multiple NWP models into a single calibrated probability distribution:

```python
@dataclass
class CombinedForecast:
    """Multi-model combined forecast."""
    station_id: str
    target_date: datetime

    # Individual model forecasts
    model_forecasts: dict[NWPModel, EnsembleForecast]
    models_available: list[NWPModel]

    # Combined probability distribution
    combined_bucket_probabilities: dict[str, float]  # Calibrated, sums to 1.0
    combined_temperature_mean: float
    combined_temperature_std: float

    # Confidence metrics
    model_agreement: float       # 0-1, how much models agree
    forecast_horizon_hours: float # Hours until the forecast is valid
    calibration_confidence: float # 0-1, based on historical calibration at this horizon


class EnsembleCombiner:
    """
    Combines GFS, ECMWF, and HRRR into a single probability distribution.

    Combination method:
    1. SIMPLE AVERAGE (Phase 1 — start here):
       - Pool all ensemble members across models (31 GFS + 51 ECMWF = 82 members)
       - Weight ECMWF at 1.2x and GFS at 1.0x (ECMWF has demonstrated
         higher skill globally, see Hagedorn et al. 2008)
       - HRRR: Use as bias correction for <18h forecasts, not as ensemble member
         (HRRR is deterministic, not ensemble)

    2. CALIBRATED COMBINATION (Phase 2 — if data study supports):
       - Use EMOS (Ensemble Model Output Statistics) to post-process each model
       - Fit location-scale model: T ~ N(a + b*ensemble_mean, c + d*ensemble_spread)
       - Coefficients a,b,c,d learned from recent verification data (rolling 30-day window)
       - Produces properly calibrated predictive distribution
       - Reference: Gneiting et al. (2005) "Calibrated Probabilistic Forecasting
         Using Ensemble Model Output Statistics"

    Model agreement metric:
    - Compare top-probability bucket across models
    - If all models agree on the same bucket: model_agreement = 1.0
    - If models split: model_agreement = fraction of models agreeing with plurality
    - Low model_agreement → wider uncertainty → smaller position sizes

    Forecast horizon adjustment:
    - 0-24h: Full confidence (models highly skilled)
    - 24-72h: 0.9x confidence
    - 72-120h: 0.7x confidence
    - 120h+: 0.5x confidence (approaching climatology)
    - Source: Hamill (2001), "Interpretation of Rank Histograms for Verifying
      Ensemble Forecasts"

    DO NOT over-engineer this. Start with simple member pooling.
    Only add EMOS if the data study shows systematic bias in raw probabilities.
    """

    def combine_forecasts(
        self,
        forecasts: dict[NWPModel, EnsembleForecast],
        bucket_boundaries: list[tuple[float, float]],
    ) -> CombinedForecast:
        """Combine multiple model forecasts into calibrated distribution."""

    def assess_model_agreement(
        self,
        forecasts: dict[NWPModel, EnsembleForecast],
    ) -> float:
        """Calculate inter-model agreement (0-1)."""
```

### Phase 3: Weather Trading Strategy (Days 6-9)

**File**: `src/polytrader/signals/polymarket/strategies/weather_forecast_strategy.py`

```python
class WeatherForecastStrategy(BaseStrategy):
    """
    Trades weather markets by comparing NWP ensemble probabilities to market prices.

    Signal generation logic:

    1. For each active weather market with available ensemble data:
       a. Get combined multi-model probability per bucket (from EnsembleCombiner)
       b. Get current market price per bucket (from CLOB)
       c. Calculate edge per bucket: edge = model_probability - market_price
       d. Filter: only trade buckets where |edge| > MIN_EDGE

    2. Direction:
       - If model_prob > market_price by > MIN_EDGE: BUY YES
       - If model_prob < market_price by > MIN_EDGE: BUY NO (i.e., sell YES)
       - Never trade both directions in the same market simultaneously

    3. Confidence calculation:
       confidence = base_confidence * model_agreement * horizon_factor * calibration_factor
       Where:
       - base_confidence: Proportional to |edge| (larger edge → higher confidence)
       - model_agreement: From EnsembleCombiner (inter-model agreement)
       - horizon_factor: Decays with forecast horizon (see EnsembleCombiner)
       - calibration_factor: From historical reliability at this confidence level

    4. Sizing via Kelly:
       - Pass edge and confidence to the Kelly sizer
       - The strategy does NOT size — it provides edge and confidence, the
         Kelly module handles sizing
       - MIN_EDGE threshold: 5% (models need meaningful disagreement with market)
         Why 5%: At ~2% taker fee on winnings and ~60% win rate, the break-even
         edge is ~3.3%. A 5% threshold provides ~50% margin of safety.

    5. Timing (integration with ConvergenceCalibrator):
       - Weather markets have optimal_entry_window = (2.0, 12.0) hours before close
       - But our edge is HIGHEST when a new model run arrives:
         * GFS: ~5h after init (00Z, 06Z, 12Z, 18Z)
         * ECMWF: ~7h after init (00Z, 12Z)
       - Trade when: new model run available AND within entry window AND edge > threshold
       - Don't trade if last model run is >12h old (stale data)

    6. Market matching:
       - Parse Polymarket weather market slugs to extract city + date
       - Map city to NWS station ID
       - Map market outcome text to temperature bucket boundaries
       - This parsing is fragile — log warnings for unparseable markets, don't crash

    Risk controls:
    - Max 3% of portfolio in any single weather market
    - Max 15% of portfolio in weather category total
    - Stop-loss: Not applicable (binary markets resolve at 0 or 1)
    - Time exit: Hold to resolution (daily markets)
    - Min liquidity: $5,000 in target outcome (don't trade illiquid buckets)
    - Max markets: 20 simultaneous weather positions (diversification benefit
      diminishes beyond ~20 independent bets)

    Category metadata:
    - categories_preferred: ["weather"]
    - categories_excluded: None
    """

    @property
    def name(self) -> str:
        return "weather_forecast"

    @property
    def version(self) -> str:
        return "1.0.0"

    def analyze(
        self,
        market: Market,
        market_data: MarketData,
        context: StrategyContext,
    ) -> StrategyResult:
        """
        Main analysis method.

        1. Check if market is a weather market (category check)
        2. Extract city, date, bucket boundaries from market metadata
        3. Get latest combined forecast from EnsembleCombiner
        4. Compare model probabilities to market prices
        5. Generate signals for mispriced buckets
        6. Apply confidence adjustments and risk controls
        7. Return StrategyResult with zero or more signals
        """
```

### Phase 4: Market Parser + Integration (Days 9-11)

**File**: `src/polytrader/signals/polymarket/weather/market_parser.py`

```python
@dataclass
class WeatherMarketInfo:
    """Parsed metadata from a Polymarket weather market."""
    market_id: str
    city: str
    station_id: str                          # NWS station ID
    target_date: datetime                    # Date the forecast is for
    market_type: str                         # "daily_high_temp", "precipitation", etc.
    bucket_boundaries: list[tuple[float, float]]  # Temperature ranges per outcome
    outcome_ids: dict[str, str]              # {"70-74": "outcome_id_xyz", ...}
    resolution_source: str                   # "NWS Daily Climate Report"


class WeatherMarketParser:
    """
    Parses Polymarket weather market metadata into structured format.

    Extracts from market slug, question text, and outcome descriptions:
    - City name → NWS station ID mapping
    - Target date
    - Temperature bucket boundaries
    - Outcome IDs for each bucket

    Known Polymarket weather market patterns:
    - "Highest temperature in {City} on {Date}?" with outcomes like
      "70°F - 74°F", "75°F - 79°F", etc.
    - "Precipitation in {City} in {Month}?" with outcomes like
      "Under 2 inches", "2-4 inches", etc.

    FRAGILITY WARNING: This parser depends on Polymarket's naming conventions.
    If they change market formats, this breaks. Build with extensive logging
    and graceful fallback (unparseable markets → skip, don't crash).

    City-to-station mapping (verify against Polymarket resolution sources):
    CITY_STATION_MAP = {
        "New York": "KNYC",      # Central Park — verify this
        "Chicago": "KORD",       # O'Hare
        "Miami": "KMIA",         # Miami International
        "Austin": "KAUS",        # Austin-Bergstrom
        "Los Angeles": "KLAX",   # LAX
        "London": "EGLL",        # Heathrow — may not be NWS, check resolution
        "Seoul": "RKSS",         # Gimpo — may not be NWS, check resolution
    }

    Add cities as new markets appear. Log unknown cities loudly.
    """

    def parse_market(self, market: Market) -> Optional[WeatherMarketInfo]:
        """Parse a market into structured weather info. Returns None if not parseable."""

    def discover_weather_markets(self, markets: list[Market]) -> list[WeatherMarketInfo]:
        """Filter and parse all weather markets from a list of markets."""
```

**Integration checklist (Day 11):**

1. **Register strategy** in `strategy_registry.py` (or via auto-registration)
2. **Add scheduler job** for `WeatherForecastCollector.collect_forecasts_for_active_markets()` — run every 60 minutes (aligned with model availability, not on every signal cycle)
3. **Add migration** for `weather_ensemble_forecasts` table
4. **Wire into signal pipeline** — the strategy auto-registers via `BaseStrategy`; verify it gets invoked for weather markets
5. **Add weather category preference** to at least one agent's market selector config
6. **Verify convergence calibration** — confirm the WEATHER profile in `convergence_calibration.py` is appropriate given what the data study revealed

### Phase 5: Validation + Calibration Monitoring (Days 11-12)

**File**: `src/polytrader/signals/polymarket/weather/calibration_monitor.py`

```python
class CalibrationMonitor:
    """
    Monitors forecast calibration and strategy performance.

    Tracks:
    1. Reliability: For each confidence bucket (0.5-0.6, 0.6-0.7, etc.),
       what fraction of predictions are correct?
       Perfect calibration: 70% confident → 70% correct.

    2. Model-vs-market accuracy: Does the model beat the market price?
       For resolved markets, compare:
       - Model Brier score: mean((model_prob - actual_outcome)²)
       - Market Brier score: mean((market_price - actual_outcome)²)
       If model Brier > market Brier consistently, the edge is gone.

    3. Edge decay tracking: Is the average |model - market| spread
       decreasing over time? Plot this weekly.

    4. Per-city performance: Some cities may have worse calibration than
       others (e.g., coastal cities have more weather variability).

    Alert conditions:
    - Model Brier score > market Brier score for 30+ resolved markets → PAUSE STRATEGY
    - Average edge < 3% for 14 consecutive days → REDUCE POSITION SIZES
    - Any city with win rate < 45% over 50+ trades → EXCLUDE CITY
    """

    async def update_calibration(self, resolved_market_id: str) -> None:
        """Called when a weather market resolves. Updates calibration stats."""

    async def get_calibration_report(self) -> dict:
        """Returns current calibration metrics for monitoring."""

    async def should_pause_strategy(self) -> bool:
        """Returns True if calibration has degraded below threshold."""
```

---

## Technical Constraints

- **No ML libraries**: Use numpy/scipy for statistical computation (mean, std, correlation). No sklearn, tensorflow, pytorch. The EMOS calibration is a simple linear regression — implement with `numpy.linalg.lstsq`.
- **No new external dependencies** beyond `httpx` (already used) for API calls. Open-Meteo returns JSON via REST.
- **Rate limiting**: Open-Meteo free tier has rate limits. Implement exponential backoff. Cache forecasts aggressively — model runs only update 2-4x/day.
- **Temperature units**: Open-Meteo returns Celsius. Polymarket uses Fahrenheit. Convert early, convert once, annotate units in variable names (`temp_f`, `temp_c`).
- **Timezone handling**: Model init times are UTC. Market resolution times may be local. NWS daily climate reports use local calendar day. Be explicit about timezone conversions.
- **Backward compatible**: All new files. No modifications to existing strategies. The weather strategy is additive.

---

## Success Metrics

### Phase 0 (Data Study)
- [ ] Documented ≥50 active weather markets with volume and liquidity data
- [ ] Compared ensemble probabilities to market prices for ≥10 markets
- [ ] Calculated average |model - market| spread (must be >5% to proceed)
- [ ] GO/NO-GO decision documented with evidence

### Phase 1 (Collector)
- [ ] Successfully fetches GFS and ECMWF ensemble data via Open-Meteo
- [ ] Stores forecasts to database with correct bucket probabilities
- [ ] Handles API failures gracefully (logs warning, continues with available models)
- [ ] Collection runs in <60s for 20 cities

### Phase 2 (Combiner)
- [ ] Multi-model combination produces probabilities that sum to 1.0
- [ ] Model agreement metric differentiates clear vs. uncertain forecasts
- [ ] ECMWF + GFS combined outperforms either alone on 30-day backtest

### Phase 3 (Strategy)
- [ ] Generates signals for weather markets with edge > 5%
- [ ] Signals have appropriate confidence (0.3-0.8 range, not all 0.9+)
- [ ] Paper trading produces >20 trades per week across weather markets
- [ ] Win rate > 55% over 100+ resolved trades
- [ ] Positive PnL in paper trading over 30-day period

### Phase 5 (Calibration)
- [ ] Reliability diagram shows model within ±5% of perfect calibration
- [ ] Model Brier score consistently < market Brier score
- [ ] Edge decay tracking operational with weekly reports

---

## Gotchas

- **Station mismatch is the #1 risk**: Polymarket resolves based on a specific NWS station reading. If you're forecasting for O'Hare (KORD) but the market resolves based on Midway (KMDW), you have a systematic bias. **Verify the resolution station for every city before trading.**
- **Bucket boundary precision**: Does "75°F - 79°F" mean [75.0, 79.0], [75.0, 79.9], or [75, 80)? Get this wrong and your bucket probabilities are off. Read the market resolution rules carefully.
- **Fahrenheit conversion**: C → F is `F = C * 9/5 + 32`. Get the rounding wrong and you misassign ensemble members to buckets. Use raw float comparison, not rounded integers.
- **Model availability timing**: GFS data isn't available at init time — it's available ~4-5 hours later. Don't query for the 12Z run at 12:30Z; you'll get stale data or an error.
- **Open-Meteo API quirks**: The `models` parameter for ensemble API accepts specific model names. `gfs_seamless` blends GFS and HRRR automatically. Test the exact parameter combinations.
- **Polymarket market structure**: Some weather markets may have more outcomes than simple temperature buckets (e.g., "under 60°F" as a catch-all). Handle variable-length outcome lists.
- **Weekend/holiday resolution**: NWS daily climate reports may be delayed on weekends or holidays. Don't assume same-day resolution.
- **Wind chill / Heat index**: Polymarket likely resolves on actual temperature, not "feels like." Confirm this — ensemble members forecast actual 2m temperature, not wind chill.

---

## Other Interesting Categories (For Reference, Not In Scope)

The following categories were evaluated and are documented here for future reference:

### Award Shows (Moderate Opportunity)
- **Volume**: Oscars Best Picture $25.9M, Best Actor $5.6M. 167 active entertainment markets.
- **Edge source**: Guild award precursors (DGA predicts Best Director 88% of the time, PGA predicts Best Picture 80%). Models are open source (Numlock/FiveThirtyEight successor).
- **Limitation**: Seasonal (6-8 week window/year). Precursor reliability is declining. Annual revenue opportunity is capped.
- **Recommendation**: Build if weather strategy succeeds and team wants to diversify external data sources. Same infrastructure pattern (external data → probability → compare to market).

### SCOTUS Decisions (Moderate Opportunity)
- **Volume**: $5-10M per high-profile case. 105+ active markets.
- **Edge source**: Academic models (Katz et al. 2017) achieve 70% accuracy using case characteristics + oral argument analysis. Open source on GitHub.
- **Limitation**: Models barely beat the 68% baseline (petitioner usually wins). Thin edge.
- **Recommendation**: Interesting research problem but unlikely to justify dedicated infrastructure given thin edge.

### Natural Disasters (High Edge, No Liquidity)
- **Volume**: $65K-$229K total (not daily). $4K-$8K liquidity.
- **Edge source**: NWP hurricane track models are provably superior to crowd. ECMWF + HWRF.
- **Limitation**: Markets are far too thin. Can't execute meaningful positions.
- **Recommendation**: Monitor. If Polymarket scales disaster markets to $1M+, the same NWP infrastructure used for daily temperature could be extended to hurricane track forecasting.

---

## Getting Help

- Strategy interface: `src/polytrader/signals/polymarket/strategies/base_strategy.py`
- Strategy registration: `src/polytrader/signals/polymarket/strategies/strategy_registry.py`
- Alternative data pattern: `src/polytrader/data/alternative/alternative_data_service.py`
- Data collector pattern: `src/polytrader/data/alternative/news_collector.py`
- Convergence profiles: `src/polytrader/signals/polymarket/strategies/convergence_calibration.py`
- Kelly sizing: `src/polytrader/risk/polymarket/kelly/config.py`
- Market categories: `src/polytrader/signals/polymarket/strategies/convergence_calibration.py` (MarketCategory enum)
- Trade planner: `src/polytrader/signals/polymarket/trade_planner.py`
- CLOB client: `src/polytrader/data/polymarket/clob_client.py`
- Research context: `reports/analysis/market_research_review_2026-03-06.md` (Ideas #19, P6)
- Tier 1 investigation: `reports/analysis/tier1_strategy_investigation.md`
- Common traps: `docs/ref/GOTCHAS.md`