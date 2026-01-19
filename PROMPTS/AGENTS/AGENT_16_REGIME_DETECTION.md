# Agent 16: Adaptive Regime Detection

**Mission**: Build a regime detection system that identifies when market conditions have fundamentally changed, allowing strategies to adapt or pause trading during unfavorable regimes.

**Type**: Market Regime Analysis & Adaptive Trading  
**Complexity**: Medium-High  
**Estimated Effort**: 1-2 weeks  
**Dependencies**: Historical price data, volatility metrics, correlation data

**Priority**: 🟢 LOW (Exploratory - Build only if clear regime changes observed)

---

## Why This Might Matter

**The Question:**
Do Polymarket markets have distinct "regimes" like traditional markets?

**Traditional Market Regimes:**
- **Bull market**: Stocks go up, volatility low, correlations low
- **Bear market**: Stocks go down, volatility high, correlations high
- **Crisis**: Everything crashes, correlations → 1.0

**Polymarket Regimes (Hypothetical):**
- **Election season**: High volume in politics, low sports activity
- **Quiet period**: Low volume across all categories
- **Major event**: Sudden spike in specific category (e.g., crypto news)
- **Bot-dominated**: High-frequency trading, narrow spreads, efficient pricing
- **Retail-dominated**: Slower trading, wider spreads, inefficient pricing

**Why We Might Care:**
- **Strategy adaptation**: Momentum works in trending regimes, mean reversion in ranging regimes
- **Risk adjustment**: Increase Kelly fraction in favorable regimes, decrease in unfavorable
- **Trading pause**: Stop trading entirely during bot-dominated or crisis regimes
- **Portfolio rebalancing**: Different allocations for different regimes

**Reality Check:**
This is **highly exploratory**. Unlike stocks (clear regime changes), Polymarket:
- Is event-driven (each market is unique)
- Has short market lifespans (days to months)
- May not have stable regimes
- Limited historical data (<3 years)

**Warning**: This could be academic noise. Only build if:
- You observe clear regime changes in your data
- You have 2+ years of historical data
- You're willing to iterate and possibly abandon this

---

## Practitioner Philosophy

### What Works (Do This)
✅ **Simple regime indicators**: Volatility, volume, correlation  
✅ **Hidden Markov Models (HMM)**: 2-3 states, interpretable  
✅ **Regime-specific metrics**: Track strategy performance by regime  
✅ **Manual overrides**: Allow traders to force regime changes  
✅ **Conservative regime switching**: Don't flip-flop daily

### What Doesn't Work (Avoid This)
❌ **Complex state-space models**: Kalman filters, particle filters (overkill)  
❌ **Too many regimes**: >5 states will overfit  
❌ **Daily regime switching**: Trades too much, unstable  
❌ **Blind regime following**: "Model says regime 2 → trade" (need human judgment)  
❌ **External regime indicators**: VIX, economic data (not relevant to Polymarket)

---

## Core Components

### 1. Regime Feature Calculator (`RegimeFeatureCalculator`)

**Purpose**: Calculate features that might indicate regime changes

**Implementation**:
```python
from dataclasses import dataclass
import numpy as np

@dataclass
class RegimeFeatures:
    """Features used for regime detection."""
    timestamp: datetime
    
    # Volatility features
    market_volatility: float  # Average volatility across markets
    volatility_regime: str  # "low" | "medium" | "high"
    
    # Volume features
    total_volume_24h: float
    volume_regime: str  # "quiet" | "normal" | "active"
    
    # Correlation features
    avg_correlation: float  # Average pairwise correlation
    correlation_regime: str  # "low" | "medium" | "high"
    
    # Market microstructure
    avg_bid_ask_spread: float
    avg_liquidity: float
    
    # Category-specific
    politics_volume_share: float  # % of volume in politics
    crypto_volume_share: float
    sports_volume_share: float
    
    # Derived features
    market_efficiency_score: float  # 0-1 (1 = highly efficient)
    regime_signal: Optional[str]  # Current regime label


class RegimeFeatureCalculator:
    """
    Calculates features for regime detection.
    """
    
    def __init__(
        self,
        lookback_days: int = 7,
    ):
        self.lookback_days = lookback_days
    
    async def calculate_features(
        self,
        markets: list[Market],
        price_history: dict[str, list[PricePoint]],
    ) -> RegimeFeatures:
        """
        Calculate regime features from current market state.
        """
        # Volatility
        volatilities = []
        for market in markets:
            prices = price_history.get(market.id, [])
            if len(prices) >= 10:
                vol = self._calculate_volatility(prices)
                volatilities.append(vol)
        
        market_volatility = np.mean(volatilities) if volatilities else 0.0
        volatility_regime = self._classify_volatility(market_volatility)
        
        # Volume
        total_volume_24h = sum(float(m.volume_24h) for m in markets)
        volume_regime = self._classify_volume(total_volume_24h)
        
        # Correlation
        correlations = []
        for i, m1 in enumerate(markets):
            for m2 in markets[i+1:]:
                corr = self._calculate_correlation(
                    price_history.get(m1.id, []),
                    price_history.get(m2.id, []),
                )
                if corr is not None:
                    correlations.append(corr)
        
        avg_correlation = np.mean(correlations) if correlations else 0.0
        correlation_regime = self._classify_correlation(avg_correlation)
        
        # Market microstructure
        spreads = []
        liquidities = []
        for market in markets:
            # Assume we can get bid-ask spread from order book
            spread = float(market.liquidity) / 10000  # Simplified
            spreads.append(spread)
            liquidities.append(float(market.liquidity))
        
        avg_bid_ask_spread = np.mean(spreads) if spreads else 0.0
        avg_liquidity = np.mean(liquidities) if liquidities else 0.0
        
        # Category distribution
        total_volume = sum(float(m.volume_24h) for m in markets)
        politics_volume = sum(
            float(m.volume_24h) for m in markets
            if m.category.lower() == 'politics'
        )
        crypto_volume = sum(
            float(m.volume_24h) for m in markets
            if m.category.lower() == 'crypto'
        )
        sports_volume = sum(
            float(m.volume_24h) for m in markets
            if m.category.lower() == 'sports'
        )
        
        politics_volume_share = politics_volume / total_volume if total_volume > 0 else 0
        crypto_volume_share = crypto_volume / total_volume if total_volume > 0 else 0
        sports_volume_share = sports_volume / total_volume if total_volume > 0 else 0
        
        # Market efficiency (inverse of spread)
        market_efficiency_score = 1.0 / (1.0 + avg_bid_ask_spread)
        
        return RegimeFeatures(
            timestamp=datetime.utcnow(),
            market_volatility=market_volatility,
            volatility_regime=volatility_regime,
            total_volume_24h=total_volume_24h,
            volume_regime=volume_regime,
            avg_correlation=avg_correlation,
            correlation_regime=correlation_regime,
            avg_bid_ask_spread=avg_bid_ask_spread,
            avg_liquidity=avg_liquidity,
            politics_volume_share=politics_volume_share,
            crypto_volume_share=crypto_volume_share,
            sports_volume_share=sports_volume_share,
            market_efficiency_score=market_efficiency_score,
            regime_signal=None,  # Will be set by regime detector
        )
    
    def _calculate_volatility(self, prices: list[PricePoint]) -> float:
        """Calculate price volatility (std dev of returns)."""
        if len(prices) < 2:
            return 0.0
        
        returns = [
            np.log(prices[i].price / prices[i-1].price)
            for i in range(1, len(prices))
        ]
        return float(np.std(returns))
    
    def _calculate_correlation(
        self,
        prices1: list[PricePoint],
        prices2: list[PricePoint],
    ) -> Optional[float]:
        """Calculate correlation between two price series."""
        if len(prices1) < 10 or len(prices2) < 10:
            return None
        
        # Align time series
        min_len = min(len(prices1), len(prices2))
        p1 = [p.price for p in prices1[-min_len:]]
        p2 = [p.price for p in prices2[-min_len:]]
        
        return np.corrcoef(p1, p2)[0, 1]
    
    def _classify_volatility(self, volatility: float) -> str:
        """Classify volatility into low/medium/high."""
        if volatility < 0.10:
            return "low"
        elif volatility < 0.25:
            return "medium"
        else:
            return "high"
    
    def _classify_volume(self, volume: float) -> str:
        """Classify volume into quiet/normal/active."""
        if volume < 50000:
            return "quiet"
        elif volume < 200000:
            return "normal"
        else:
            return "active"
    
    def _classify_correlation(self, correlation: float) -> str:
        """Classify correlation into low/medium/high."""
        if correlation < 0.3:
            return "low"
        elif correlation < 0.6:
            return "medium"
        else:
            return "high"
```

---

### 2. Hidden Markov Model Regime Detector (`HMMRegimeDetector`)

**Purpose**: Use HMM to detect latent regimes from observed features

**Implementation**:
```python
from hmmlearn import hmm
from sklearn.preprocessing import StandardScaler

class HMMRegimeDetector:
    """
    Uses Hidden Markov Model to detect market regimes.
    
    States (e.g., 3 regimes):
    - Regime 0: "Quiet / Low Activity"
    - Regime 1: "Normal / Balanced"
    - Regime 2: "Active / Volatile"
    """
    
    def __init__(
        self,
        n_regimes: int = 3,
        regime_names: Optional[list[str]] = None,
    ):
        self.n_regimes = n_regimes
        self.regime_names = regime_names or [
            f"Regime_{i}" for i in range(n_regimes)
        ]
        self.model: Optional[hmm.GaussianHMM] = None
        self.scaler = StandardScaler()
        self._is_fitted = False
    
    def fit(
        self,
        historical_features: list[RegimeFeatures],
    ):
        """
        Fit HMM on historical regime features.
        
        Args:
            historical_features: List of RegimeFeatures over time
        """
        if len(historical_features) < 100:
            raise ValueError("Need at least 100 observations to fit HMM")
        
        # Convert features to matrix
        X = self._features_to_matrix(historical_features)
        
        # Standardize
        X_scaled = self.scaler.fit_transform(X)
        
        # Fit HMM
        self.model = hmm.GaussianHMM(
            n_components=self.n_regimes,
            covariance_type="full",
            n_iter=100,
            random_state=42,
        )
        self.model.fit(X_scaled)
        
        self._is_fitted = True
        
        # Decode regimes for historical data
        predicted_regimes = self.model.predict(X_scaled)
        
        # Interpret regimes
        regime_characteristics = self._interpret_regimes(
            historical_features,
            predicted_regimes,
        )
        
        logger.info(
            "hmm_regime_detector_fitted",
            n_regimes=self.n_regimes,
            regime_characteristics=regime_characteristics,
        )
    
    def predict_current_regime(
        self,
        recent_features: list[RegimeFeatures],
    ) -> tuple[int, float]:
        """
        Predict current regime given recent features.
        
        Args:
            recent_features: Last N observations (e.g., last 7 days)
        
        Returns:
            (regime_id, probability)
        """
        if not self._is_fitted:
            raise ValueError("Model not fitted yet")
        
        # Convert to matrix
        X = self._features_to_matrix(recent_features)
        X_scaled = self.scaler.transform(X)
        
        # Predict most likely regime
        regime_probs = self.model.predict_proba(X_scaled)
        
        # Current regime = last observation
        current_regime_probs = regime_probs[-1]
        current_regime = np.argmax(current_regime_probs)
        current_prob = current_regime_probs[current_regime]
        
        return int(current_regime), float(current_prob)
    
    def _features_to_matrix(
        self,
        features: list[RegimeFeatures],
    ) -> np.ndarray:
        """Convert list of RegimeFeatures to numpy matrix."""
        return np.array([
            [
                f.market_volatility,
                f.total_volume_24h,
                f.avg_correlation,
                f.avg_bid_ask_spread,
                f.avg_liquidity,
                f.politics_volume_share,
                f.crypto_volume_share,
                f.sports_volume_share,
                f.market_efficiency_score,
            ]
            for f in features
        ])
    
    def _interpret_regimes(
        self,
        historical_features: list[RegimeFeatures],
        predicted_regimes: np.ndarray,
    ) -> dict:
        """
        Interpret what each regime represents.
        """
        characteristics = {}
        
        for regime_id in range(self.n_regimes):
            # Get features for this regime
            regime_mask = predicted_regimes == regime_id
            regime_features = [
                f for i, f in enumerate(historical_features)
                if regime_mask[i]
            ]
            
            if not regime_features:
                continue
            
            # Calculate average characteristics
            avg_volatility = np.mean([f.market_volatility for f in regime_features])
            avg_volume = np.mean([f.total_volume_24h for f in regime_features])
            avg_correlation = np.mean([f.avg_correlation for f in regime_features])
            avg_efficiency = np.mean([f.market_efficiency_score for f in regime_features])
            
            # Classify regime
            if avg_volatility > 0.25 and avg_volume > 200000:
                label = "Active/Volatile"
            elif avg_volume < 50000:
                label = "Quiet/Low Activity"
            elif avg_efficiency > 0.8:
                label = "Efficient/Bot-Dominated"
            else:
                label = "Normal/Balanced"
            
            characteristics[regime_id] = {
                "label": label,
                "avg_volatility": avg_volatility,
                "avg_volume": avg_volume,
                "avg_correlation": avg_correlation,
                "avg_efficiency": avg_efficiency,
                "occurrence_rate": regime_mask.sum() / len(predicted_regimes),
            }
        
        return characteristics
```

---

### 3. Regime-Adaptive Strategy Selector (`RegimeAdaptiveStrategySelector`)

**Purpose**: Adjust strategy selection based on current regime

**Implementation**:
```python
@dataclass
class RegimeStrategyConfig:
    """Configuration for strategy behavior in different regimes."""
    regime_id: int
    regime_name: str
    
    # Strategy adjustments
    enabled_strategies: list[str]  # Which strategies to use
    disabled_strategies: list[str]  # Which to disable
    
    # Risk adjustments
    kelly_multiplier: float  # Scale Kelly fraction (e.g., 0.5 = half Kelly)
    max_position_size_multiplier: float
    
    # Trading adjustments
    min_edge_threshold: float  # Higher threshold = more selective
    rebalance_frequency_hours: int


class RegimeAdaptiveStrategySelector:
    """
    Selects strategies and adjusts risk based on current regime.
    """
    
    def __init__(
        self,
        regime_detector: HMMRegimeDetector,
        regime_configs: dict[int, RegimeStrategyConfig],
    ):
        self.regime_detector = regime_detector
        self.regime_configs = regime_configs
        self._current_regime: Optional[int] = None
        self._regime_change_cooldown: Optional[datetime] = None
    
    async def get_active_strategies(
        self,
        recent_features: list[RegimeFeatures],
    ) -> tuple[list[str], RegimeStrategyConfig]:
        """
        Get list of strategies to use based on current regime.
        
        Returns:
            (active_strategies, regime_config)
        """
        # Predict current regime
        regime_id, regime_prob = self.regime_detector.predict_current_regime(
            recent_features
        )
        
        # Check if regime changed
        if self._current_regime is not None and regime_id != self._current_regime:
            # Regime change detected
            if self._should_switch_regime(regime_id, regime_prob):
                logger.warning(
                    "regime_change_detected",
                    old_regime=self._current_regime,
                    new_regime=regime_id,
                    probability=regime_prob,
                )
                self._current_regime = regime_id
                self._regime_change_cooldown = datetime.utcnow()
            else:
                # In cooldown, don't switch yet
                regime_id = self._current_regime
        else:
            self._current_regime = regime_id
        
        # Get config for current regime
        config = self.regime_configs.get(regime_id)
        
        if config is None:
            logger.warning(
                "regime_config_missing",
                regime_id=regime_id,
                message="Using default config",
            )
            config = self._get_default_config()
        
        # Build active strategy list
        all_strategies = self._get_all_registered_strategies()
        active_strategies = [
            s for s in all_strategies
            if s in config.enabled_strategies and s not in config.disabled_strategies
        ]
        
        logger.info(
            "regime_adaptive_strategy_selection",
            regime_id=regime_id,
            regime_name=config.regime_name,
            active_strategies=active_strategies,
            kelly_multiplier=config.kelly_multiplier,
        )
        
        return active_strategies, config
    
    def _should_switch_regime(
        self,
        new_regime_id: int,
        regime_prob: float,
    ) -> bool:
        """
        Decide if we should switch regimes.
        
        Rules:
        1. Must be 24+ hours since last regime change (cooldown)
        2. Regime probability must be >70% (confident)
        """
        # Rule 1: Cooldown
        if self._regime_change_cooldown is not None:
            hours_since_change = (
                datetime.utcnow() - self._regime_change_cooldown
            ).total_seconds() / 3600
            
            if hours_since_change < 24:
                logger.debug(
                    "regime_change_cooldown",
                    hours_since_change=hours_since_change,
                )
                return False
        
        # Rule 2: Confidence
        if regime_prob < 0.70:
            logger.debug(
                "regime_change_low_confidence",
                regime_prob=regime_prob,
            )
            return False
        
        return True
    
    def _get_default_config(self) -> RegimeStrategyConfig:
        """Default config if regime unknown."""
        return RegimeStrategyConfig(
            regime_id=-1,
            regime_name="Unknown",
            enabled_strategies=[],  # All enabled
            disabled_strategies=[],
            kelly_multiplier=1.0,
            max_position_size_multiplier=1.0,
            min_edge_threshold=0.05,
            rebalance_frequency_hours=24,
        )


# Example regime configs
REGIME_CONFIGS = {
    0: RegimeStrategyConfig(  # Quiet regime
        regime_id=0,
        regime_name="Quiet/Low Activity",
        enabled_strategies=[],  # All enabled
        disabled_strategies=["arbitrage", "momentum"],  # Disable fast strategies
        kelly_multiplier=0.75,  # More conservative
        max_position_size_multiplier=0.75,
        min_edge_threshold=0.08,  # Higher threshold (more selective)
        rebalance_frequency_hours=48,  # Less frequent
    ),
    
    1: RegimeStrategyConfig(  # Normal regime
        regime_id=1,
        regime_name="Normal/Balanced",
        enabled_strategies=[],  # All enabled
        disabled_strategies=[],
        kelly_multiplier=1.0,  # Full Kelly
        max_position_size_multiplier=1.0,
        min_edge_threshold=0.05,
        rebalance_frequency_hours=24,
    ),
    
    2: RegimeStrategyConfig(  # Active regime
        regime_id=2,
        regime_name="Active/Volatile",
        enabled_strategies=["momentum", "volatility_arb"],  # Favor momentum
        disabled_strategies=["mean_reversion"],  # Disable in trending regime
        kelly_multiplier=0.50,  # More conservative (high volatility)
        max_position_size_multiplier=0.75,
        min_edge_threshold=0.05,
        rebalance_frequency_hours=12,  # More frequent
    ),
}
```

---

### 4. Regime Performance Tracker (`RegimePerformanceTracker`)

**Purpose**: Track strategy performance by regime to validate regime detection

**Implementation**:
```python
@dataclass
class RegimePerformance:
    """Performance metrics for a regime."""
    regime_id: int
    regime_name: str
    
    # Overall metrics
    num_trades: int
    total_pnl: Decimal
    avg_return: float
    sharpe_ratio: float
    win_rate: float
    
    # By strategy
    strategy_performance: dict[str, StrategyPerformanceInRegime]


@dataclass
class StrategyPerformanceInRegime:
    """Performance of a strategy in a specific regime."""
    strategy_name: str
    regime_id: int
    num_trades: int
    win_rate: float
    avg_return: float
    sharpe_ratio: float


class RegimePerformanceTracker:
    """
    Tracks performance by regime to validate regime detection.
    """
    
    def __init__(
        self,
        trade_outcome_store: TradeOutcomeStore,
    ):
        self.outcome_store = trade_outcome_store
    
    async def analyze_performance_by_regime(
        self,
        regime_history: list[tuple[datetime, int]],  # (timestamp, regime_id)
        trades: list[TradeOutcome],
    ) -> dict[int, RegimePerformance]:
        """
        Analyze how strategies performed in each regime.
        
        This validates whether regime detection is useful.
        """
        # Group trades by regime
        trades_by_regime = defaultdict(list)
        
        for trade in trades:
            # Find regime at trade time
            regime_id = self._find_regime_at_time(
                trade.entry_timestamp,
                regime_history,
            )
            if regime_id is not None:
                trades_by_regime[regime_id].append(trade)
        
        # Calculate performance for each regime
        performance_by_regime = {}
        
        for regime_id, regime_trades in trades_by_regime.items():
            # Overall metrics
            num_trades = len(regime_trades)
            total_pnl = sum(t.pnl for t in regime_trades)
            returns = [t.return_pct for t in regime_trades]
            avg_return = np.mean(returns)
            sharpe_ratio = self._calculate_sharpe(returns)
            win_rate = sum(1 for t in regime_trades if t.pnl > 0) / num_trades
            
            # By strategy
            trades_by_strategy = defaultdict(list)
            for trade in regime_trades:
                trades_by_strategy[trade.strategy_name].append(trade)
            
            strategy_performance = {}
            for strategy_name, strategy_trades in trades_by_strategy.items():
                strategy_returns = [t.return_pct for t in strategy_trades]
                strategy_performance[strategy_name] = StrategyPerformanceInRegime(
                    strategy_name=strategy_name,
                    regime_id=regime_id,
                    num_trades=len(strategy_trades),
                    win_rate=sum(1 for t in strategy_trades if t.pnl > 0) / len(strategy_trades),
                    avg_return=np.mean(strategy_returns),
                    sharpe_ratio=self._calculate_sharpe(strategy_returns),
                )
            
            performance_by_regime[regime_id] = RegimePerformance(
                regime_id=regime_id,
                regime_name=f"Regime_{regime_id}",
                num_trades=num_trades,
                total_pnl=Decimal(str(total_pnl)),
                avg_return=avg_return,
                sharpe_ratio=sharpe_ratio,
                win_rate=win_rate,
                strategy_performance=strategy_performance,
            )
        
        # Log insights
        self._log_regime_insights(performance_by_regime)
        
        return performance_by_regime
    
    def _find_regime_at_time(
        self,
        timestamp: datetime,
        regime_history: list[tuple[datetime, int]],
    ) -> Optional[int]:
        """Find which regime was active at a given time."""
        for i, (regime_time, regime_id) in enumerate(regime_history):
            if regime_time > timestamp:
                if i > 0:
                    return regime_history[i-1][1]
                else:
                    return None
        
        # If timestamp is after all regime changes, use last regime
        return regime_history[-1][1] if regime_history else None
    
    def _calculate_sharpe(self, returns: list[float]) -> float:
        """Calculate Sharpe ratio."""
        if not returns or np.std(returns) == 0:
            return 0.0
        return (np.mean(returns) / np.std(returns)) * np.sqrt(252)
    
    def _log_regime_insights(
        self,
        performance_by_regime: dict[int, RegimePerformance],
    ):
        """Log insights about regime performance."""
        logger.info("=" * 80)
        logger.info("REGIME PERFORMANCE ANALYSIS")
        logger.info("=" * 80)
        
        for regime_id, perf in performance_by_regime.items():
            logger.info(f"Regime {regime_id}: {perf.regime_name}")
            logger.info(f"  Trades: {perf.num_trades}")
            logger.info(f"  Win Rate: {perf.win_rate:.1%}")
            logger.info(f"  Sharpe: {perf.sharpe_ratio:.2f}")
            logger.info(f"  Avg Return: {perf.avg_return:.2%}")
            logger.info("")
        
        # Identify best/worst regimes
        best_regime = max(performance_by_regime.values(), key=lambda p: p.sharpe_ratio)
        worst_regime = min(performance_by_regime.values(), key=lambda p: p.sharpe_ratio)
        
        logger.info(f"Best Regime: {best_regime.regime_name} (Sharpe: {best_regime.sharpe_ratio:.2f})")
        logger.info(f"Worst Regime: {worst_regime.regime_name} (Sharpe: {worst_regime.sharpe_ratio:.2f})")
```

---

## Integration Points

### Strategy Selection with Regime Awareness
```python
class TradePlanner:
    async def plan_trades(self, ...):
        # 1. Calculate recent regime features
        recent_features = []
        for i in range(7):  # Last 7 days
            date = datetime.utcnow() - timedelta(days=i)
            features = await self.regime_calculator.calculate_features(
                markets=markets,
                price_history=price_history,
            )
            recent_features.append(features)
        
        # 2. Get active strategies based on regime
        active_strategies, regime_config = await self.regime_selector.get_active_strategies(
            recent_features=recent_features
        )
        
        # 3. Adjust Kelly fraction based on regime
        kelly_fraction = base_kelly * regime_config.kelly_multiplier
        
        # 4. Generate signals only for active strategies
        signals = await self.signal_engine.generate_signals(
            markets=markets,
            strategies=[s for s in all_strategies if s.name in active_strategies],
            ...
        )
```

---

## Success Metrics

### Tier 1: Validation (Week 1-2)
✅ Regime detection identifies 2-3 interpretable regimes  
✅ Regime transitions are stable (not daily flips)  
✅ Strategy performance differs significantly by regime  
✅ Best regime Sharpe > 2x worst regime Sharpe

### Tier 2: Adaptive Trading (Week 3-4)
✅ Regime-adaptive strategy selection improves Sharpe by 10%+  
✅ Risk adjustments (Kelly multiplier) improve drawdown  
✅ Trading pauses during unfavorable regimes

### Tier 3: Continuous Monitoring (Week 5+)
✅ Daily regime detection runs automatically  
✅ Regime changes logged and monitored  
✅ Performance by regime tracked over time

---

## Decision Criteria: Should You Build This?

### Build if:
✅ You have 2+ years of Polymarket data  
✅ You observe clear regime changes (visual inspection)  
✅ Strategy performance varies wildly over time  
✅ You have bandwidth for 1-2 week exploratory project

### Don't build if:
❌ You have <1 year of data  
❌ Market conditions seem stable  
❌ Strategy performance is consistent over time  
❌ You have more critical priorities (Agents 11-13)

---

## Configuration

```yaml
# config/regime_detection.yaml
regime_detection:
  # HMM settings
  n_regimes: 3
  regime_names:
    - "Quiet/Low Activity"
    - "Normal/Balanced"
    - "Active/Volatile"
  
  # Feature calculation
  lookback_days: 7
  min_observations: 100  # Need 100+ days to fit HMM
  
  # Regime switching
  cooldown_hours: 24  # Don't switch regimes more than once per day
  min_confidence: 0.70  # Must be 70%+ confident to switch
  
  # Monitoring
  update_interval_hours: 6  # Update regime every 6 hours
  track_performance: true
```

---

## Files to Create

```
src/polytrader/analytics/regime/
├── __init__.py
├── feature_calculator.py            # RegimeFeatureCalculator
├── hmm_detector.py                  # HMMRegimeDetector
├── adaptive_selector.py             # RegimeAdaptiveStrategySelector
└── performance_tracker.py           # RegimePerformanceTracker

tests/unit/analytics/regime/
├── test_feature_calculator.py
├── test_hmm_detector.py
└── test_performance_tracker.py

config/
└── regime_detection.yaml
```

---

## Summary

**What You're Building:**
A regime detection system that:
1. Calculates market regime features (volatility, volume, correlation)
2. Uses HMM to detect latent regimes
3. Adapts strategy selection based on current regime
4. Tracks performance by regime to validate effectiveness

**Why This Might (Not) Matter:**
- **Pro**: Adapt to changing market conditions, improve risk-adjusted returns
- **Con**: May not be useful if regimes aren't stable or meaningful

**When to Build:**
- ONLY after observing clear regime changes in your data
- After Agents 11-13 are deployed
- When you have 2+ years of historical data
- Treat as exploratory research

**Next Steps:**
1. Collect 100+ days of regime features
2. Fit HMM and inspect regimes (are they interpretable?)
3. Backtest: Does performance differ by regime?
4. If yes → integrate adaptive strategy selection
5. If no → shelve this and focus elsewhere

---

**Questions Before You Start:**
1. Do you see clear regime changes in your historical data? (manual inspection first)
2. How does strategy performance vary over time? (stable or volatile?)
3. Do you have 100+ days of continuous market data?
4. Is this exploratory or production-critical? (should be exploratory)
