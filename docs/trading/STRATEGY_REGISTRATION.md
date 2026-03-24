# Strategy Registration Reference

Single source of truth for which strategy classes are registered and where. Use this to avoid drift when adding new strategies or registration modules.

**How to update:** When adding a new `BaseStrategy` subclass, register it in the appropriate `register_*` module (or `auto_register.py`) and add a row below. When adding a new registration module, add a section.

---

## Registration modules and what they register

| Module | Strategies registered |
|--------|------------------------|
| **register_value_hunter_strategies** | ValueBasedMarketSelection, ClearWinDetection, MeanReversionValueStrategy, MomentumValueStrategy, TimeDecayValueStrategy |
| **register_arbitrage_strategies** | StatisticalArbitrageStrategy, CorrelationArbitrageStrategy, CrossPlatformArbitrageStrategy, TriangularArbitrageStrategy |
| **register_sentiment_strategies** | SentimentDivergenceStrategy, ContrarianStrategy, SentimentMeanReversionStrategy, VolatilitySentimentStrategy, SentimentMeanReversionEnhanced, ContrarianStrategyEnhanced |
| **register_agent04_strategies** | InformationAsymmetryStrategy, WhaleFollowingStrategy, InformationFlowStrategy, PredictiveOrderFlowStrategy, EnhancedWhaleFollowingStrategy |
| **register_agent06_strategies** | OrderFlowStrategy, SpreadCaptureStrategy, LiquidityFarmingStrategy, BondingStrategy |
| **register_agent07_strategies** | MarketEfficiencyStrategy |
| **register_agent09_strategies** | SystematicRiskParityStrategy, RegimeAdaptiveSystematicStrategy, ThorpQuantitativeStrategy |
| **register_technical_execution_strategies** | TechnicalPatternStrategy |
| **register_orderflow_strategy** | OrderFlowStrategy (duplicate name; config may differ) |
| **register_microstructure_strategies** | ImbalanceReversionStrategy, InformedFlowFollowingStrategy |
| **auto_register.py** (Agent 05 block) | TimeDecayStrategy, TemporalPatternStrategy, OptimalTimingStrategy, Agent05Enhanced |
| **auto_register.py** (Agent 08 block) | TailRiskOptionalityStrategy |
| **auto_register_strategies(examples)** | All `BaseStrategy` subclasses in `strategies/examples/` (e.g. SmartMoneyFollowingStrategy, QualityMarketSelectorStrategy, TrendFollowingStrategy, MeanReversionStrategy, StatefulLearningStrategy) |

---

## Entry points that load the registry

- **Paper trading:** `scripts/core/deploy/deploy_all_agents_paper_trading.py` calls `get_default_registry()` then register_agent04, 06, 09, sentiment, arbitrage, value_hunter. So it gets auto_register’s defaults plus those bundles.
- **Trade planner:** `trade_planner.py` lazily calls register_agent04, 06, 09, microstructure (and others) on the planner’s registry.
- **List strategies:** `scripts/list_registered_strategies.py` can load the same bundles to print registered strategy names.

---

## Unregistered strategies

None at last review. If you add a new `BaseStrategy` subclass and do **not** register it (e.g. experimental or deprecated), document it here so it is not treated as dead code:

| Strategy class | File | Reason unregistered |
|----------------|------|---------------------|
| _(none)_ | — | — |
