# Agent 14: Factor Analysis Framework (Exploratory)

**Mission**: Build a factor analysis system to discover common risk factors across Polymarket markets, helping to understand portfolio exposures and identify unique alpha sources.

**Type**: Exploratory Research Infrastructure  
**Complexity**: Medium-High  
**Estimated Effort**: 1-2 weeks  
**Dependencies**: Price history, Correlation manager

**Priority**: 🟢 LOW (Exploratory - only implement if you have 50+ diverse markets)

---

## Why This Matters (Maybe)

**The Question:**
Are there common "factors" driving Polymarket returns? Like stock markets have:
- Market factor (beta): Overall market movement
- Size factor: Small caps vs large caps
- Value factor: Value stocks vs growth stocks

Do we have:
- **Politics factor**: All politics markets move together?
- **Liquidity factor**: Liquid markets outperform illiquid?
- **Momentum factor**: Recent winners keep winning?
- **Volume factor**: High-volume markets have different dynamics?

**Why We Care:**
- **Risk attribution**: "My portfolio lost 5% because politics factor crashed"
- **Diversification**: Find markets with low factor exposure (unique alpha)
- **Strategy design**: Build strategies that exploit specific factors
- **Hedging**: Short politics factor to hedge politics exposure

**Reality Check:**
This is **exploratory**. Unlike stocks (100 years of data, 10,000+ securities), Polymarket has:
- Limited history (<3 years)
- Fewer markets (<1,000 active)
- Different mechanics (event-driven, not continuous)

**Recommendation**: Only build this if:
- You have 50+ diverse markets in your portfolio
- You're willing to experiment and iterate
- You don't expect immediate ROI

---

## Practitioner Philosophy

### What Works (Do This)
✅ **Simple factor definitions**: Category, liquidity, volume, time-to-close  
✅ **PCA for factor discovery**: Let data reveal factors (not impose them)  
✅ **Factor regression**: Decompose returns into factor exposures  
✅ **Portfolio factor exposure**: "My portfolio has 0.8 politics beta"  
✅ **Monthly updates**: Factors change slowly, don't overtrade

### What Doesn't Work (Avoid This)
❌ **Fama-French directly**: Size/Value/Momentum don't translate to Polymarket  
❌ **External factors**: S&P500 beta is not useful for Polymarket  
❌ **Too many factors**: 10+ factors will overfit  
❌ **Daily factor updates**: Factors are stable, weekly is enough  
❌ **Complex models**: APT, multi-factor GARCH, etc. (overkill)

---

## Core Components

### 1. Factor Calculator (`FactorCalculator`)

**Purpose**: Calculate predefined factors for each market

**Implementation**:
```python
from dataclasses import dataclass
import numpy as np

@dataclass
class MarketFactors:
    """Factor exposures for a single market."""
    market_id: str
    
    # Simple factors
    liquidity_factor: float  # Log(liquidity)
    volume_factor: float     # Log(24h volume)
    time_to_close_factor: float  # Days until close
    
    # Category factors (one-hot encoded)
    is_politics: float  # 1 if politics, 0 otherwise
    is_crypto: float
    is_sports: float
    
    # Derived factors
    momentum_factor: float  # 7-day price change
    volatility_factor: float  # 7-day price volatility


class FactorCalculator:
    """
    Calculates factor exposures for markets.
    """
    
    def __init__(self):
        pass
    
    async def calculate_factors(
        self,
        market: Market,
        price_history: list[PricePoint],
    ) -> MarketFactors:
        """
        Calculate all factors for a market.
        """
        # Simple factors
        liquidity_factor = np.log(float(market.liquidity) + 1)
        volume_factor = np.log(float(market.volume_24h) + 1)
        
        time_to_close = (market.end_date - datetime.utcnow()).days
        time_to_close_factor = np.log(max(time_to_close, 1))
        
        # Category factors (one-hot)
        is_politics = 1.0 if market.category.lower() == 'politics' else 0.0
        is_crypto = 1.0 if market.category.lower() == 'crypto' else 0.0
        is_sports = 1.0 if market.category.lower() == 'sports' else 0.0
        
        # Derived factors
        momentum_factor = self._calculate_momentum(price_history, days=7)
        volatility_factor = self._calculate_volatility(price_history, days=7)
        
        return MarketFactors(
            market_id=market.id,
            liquidity_factor=liquidity_factor,
            volume_factor=volume_factor,
            time_to_close_factor=time_to_close_factor,
            is_politics=is_politics,
            is_crypto=is_crypto,
            is_sports=is_sports,
            momentum_factor=momentum_factor,
            volatility_factor=volatility_factor,
        )
    
    def _calculate_momentum(
        self,
        price_history: list[PricePoint],
        days: int = 7,
    ) -> float:
        """Calculate price momentum (% change over last N days)."""
        if len(price_history) < 2:
            return 0.0
        
        cutoff = datetime.utcnow() - timedelta(days=days)
        recent_prices = [p for p in price_history if p.timestamp >= cutoff]
        
        if len(recent_prices) < 2:
            return 0.0
        
        first_price = recent_prices[0].price
        last_price = recent_prices[-1].price
        
        return (last_price - first_price) / first_price
    
    def _calculate_volatility(
        self,
        price_history: list[PricePoint],
        days: int = 7,
    ) -> float:
        """Calculate price volatility (std dev of returns)."""
        if len(price_history) < 3:
            return 0.0
        
        cutoff = datetime.utcnow() - timedelta(days=days)
        recent_prices = [p for p in price_history if p.timestamp >= cutoff]
        
        if len(recent_prices) < 3:
            return 0.0
        
        returns = [
            np.log(recent_prices[i].price / recent_prices[i-1].price)
            for i in range(1, len(recent_prices))
        ]
        
        return float(np.std(returns))
    
    def to_feature_vector(self, factors: MarketFactors) -> np.ndarray:
        """Convert factors to feature vector for regression."""
        return np.array([
            factors.liquidity_factor,
            factors.volume_factor,
            factors.time_to_close_factor,
            factors.is_politics,
            factors.is_crypto,
            factors.is_sports,
            factors.momentum_factor,
            factors.volatility_factor,
        ])
```

---

### 2. PCA Factor Discovery (`PCAFactorDiscovery`)

**Purpose**: Use PCA to discover latent factors in the data

**Implementation**:
```python
from sklearn.decomposition import PCA
from sklearn.preprocessing import StandardScaler

class PCAFactorDiscovery:
    """
    Discovers latent factors using Principal Component Analysis.
    """
    
    def __init__(self, n_components: int = 5):
        self.n_components = n_components
        self.pca: Optional[PCA] = None
        self.scaler: Optional[StandardScaler] = None
    
    def fit(
        self,
        market_returns: dict[str, np.ndarray],
        market_factors: dict[str, MarketFactors],
    ):
        """
        Fit PCA model to discover latent factors.
        
        Args:
            market_returns: {market_id: array of daily returns}
            market_factors: {market_id: MarketFactors}
        """
        # Align data: Create matrix of returns (markets x time)
        market_ids = list(market_returns.keys())
        return_matrix = np.array([
            market_returns[market_id]
            for market_id in market_ids
        ])  # Shape: (n_markets, n_days)
        
        # Transpose so rows are time periods
        return_matrix = return_matrix.T  # Shape: (n_days, n_markets)
        
        # Standardize
        self.scaler = StandardScaler()
        scaled_returns = self.scaler.fit_transform(return_matrix)
        
        # Fit PCA
        self.pca = PCA(n_components=self.n_components)
        self.pca.fit(scaled_returns)
        
        logger.info(
            "pca_factors_discovered",
            n_components=self.n_components,
            explained_variance=self.pca.explained_variance_ratio_.tolist(),
            total_variance_explained=self.pca.explained_variance_ratio_.sum(),
        )
    
    def get_factor_loadings(
        self,
        market_id: str,
        market_returns: dict[str, np.ndarray],
    ) -> np.ndarray:
        """
        Get factor loadings for a specific market.
        
        Returns:
            Array of loadings for each principal component.
        """
        if self.pca is None:
            raise ValueError("PCA model not fitted yet")
        
        # Find market index
        market_ids = list(market_returns.keys())
        market_idx = market_ids.index(market_id)
        
        # Get loadings (components_[i, j] = loading of market j on factor i)
        loadings = self.pca.components_[:, market_idx]
        
        return loadings
    
    def interpret_factors(self, market_factors: dict[str, MarketFactors]) -> dict:
        """
        Attempt to interpret what each PCA factor represents.
        
        Method: Correlate factor loadings with market characteristics.
        """
        if self.pca is None:
            raise ValueError("PCA model not fitted yet")
        
        market_ids = list(market_factors.keys())
        factor_calculator = FactorCalculator()
        
        # Get characteristic matrix (markets x characteristics)
        char_matrix = np.array([
            factor_calculator.to_feature_vector(market_factors[mid])
            for mid in market_ids
        ])
        
        interpretations = {}
        for i in range(self.n_components):
            # Get loadings for this factor
            loadings = self.pca.components_[i, :]
            
            # Correlate with each characteristic
            correlations = {}
            char_names = [
                'liquidity', 'volume', 'time_to_close',
                'is_politics', 'is_crypto', 'is_sports',
                'momentum', 'volatility'
            ]
            
            for j, char_name in enumerate(char_names):
                corr = np.corrcoef(loadings, char_matrix[:, j])[0, 1]
                correlations[char_name] = corr
            
            # Find strongest correlation
            strongest = max(correlations.items(), key=lambda x: abs(x[1]))
            
            interpretations[f"Factor_{i+1}"] = {
                'explained_variance': self.pca.explained_variance_ratio_[i],
                'strongest_correlation': strongest,
                'all_correlations': correlations,
            }
        
        return interpretations
```

---

### 3. Factor Regression Engine (`FactorRegressionEngine`)

**Purpose**: Regress returns on factors to get exposures and residuals

**Implementation**:
```python
from sklearn.linear_model import LinearRegression

@dataclass
class FactorExposure:
    """Factor exposure for a market or portfolio."""
    market_id: str
    factor_betas: dict[str, float]  # {factor_name: beta}
    r_squared: float
    alpha: float  # Unexplained return (alpha)


class FactorRegressionEngine:
    """
    Regresses returns on factors to estimate exposures.
    
    Model: R_i = α_i + Σ(β_ij * F_j) + ε_i
    
    Where:
        R_i = Return of market i
        α_i = Alpha (unexplained return)
        β_ij = Exposure of market i to factor j
        F_j = Return of factor j
        ε_i = Residual (idiosyncratic risk)
    """
    
    def __init__(self):
        pass
    
    async def estimate_factor_exposures(
        self,
        market_id: str,
        market_returns: np.ndarray,  # Time series of returns
        factor_returns: dict[str, np.ndarray],  # {factor_name: time series}
    ) -> FactorExposure:
        """
        Estimate factor exposures using linear regression.
        
        Args:
            market_id: Market to analyze
            market_returns: Array of market returns over time
            factor_returns: Dict of factor returns over time
        
        Returns:
            FactorExposure with betas for each factor
        """
        # Align data
        n_periods = len(market_returns)
        factor_names = list(factor_returns.keys())
        
        # Build feature matrix X (n_periods x n_factors)
        X = np.column_stack([
            factor_returns[fname][:n_periods]
            for fname in factor_names
        ])
        
        # Target variable y (market returns)
        y = market_returns[:n_periods]
        
        # Fit linear regression
        model = LinearRegression()
        model.fit(X, y)
        
        # Extract results
        alpha = model.intercept_
        betas = {
            factor_names[i]: model.coef_[i]
            for i in range(len(factor_names))
        }
        r_squared = model.score(X, y)
        
        return FactorExposure(
            market_id=market_id,
            factor_betas=betas,
            r_squared=r_squared,
            alpha=alpha,
        )
    
    async def analyze_portfolio_exposure(
        self,
        portfolio_positions: list[Position],
        market_exposures: dict[str, FactorExposure],
    ) -> FactorExposure:
        """
        Calculate portfolio-level factor exposures.
        
        Portfolio beta = Weighted average of individual betas.
        """
        total_value = sum(p.size for p in portfolio_positions)
        
        # Get all factor names
        first_exposure = next(iter(market_exposures.values()))
        factor_names = list(first_exposure.factor_betas.keys())
        
        # Calculate weighted average betas
        portfolio_betas = {}
        for fname in factor_names:
            weighted_beta = sum(
                (float(pos.size) / float(total_value)) * 
                market_exposures[pos.market_id].factor_betas[fname]
                for pos in portfolio_positions
                if pos.market_id in market_exposures
            )
            portfolio_betas[fname] = weighted_beta
        
        # Calculate weighted average alpha and R²
        portfolio_alpha = sum(
            (float(pos.size) / float(total_value)) * 
            market_exposures[pos.market_id].alpha
            for pos in portfolio_positions
            if pos.market_id in market_exposures
        )
        
        portfolio_r2 = sum(
            (float(pos.size) / float(total_value)) * 
            market_exposures[pos.market_id].r_squared
            for pos in portfolio_positions
            if pos.market_id in market_exposures
        )
        
        return FactorExposure(
            market_id="PORTFOLIO",
            factor_betas=portfolio_betas,
            r_squared=portfolio_r2,
            alpha=portfolio_alpha,
        )
```

---

### 4. Factor-Based Strategy Selector (`FactorBasedStrategySelector`)

**Purpose**: Use factor analysis to identify strategies with unique alpha

**Implementation**:
```python
class FactorBasedStrategySelector:
    """
    Selects strategies based on their factor-adjusted alpha.
    
    Goal: Find strategies that generate returns NOT explained by common factors.
    """
    
    def __init__(
        self,
        regression_engine: FactorRegressionEngine,
        min_alpha: float = 0.02,  # Min 2% alpha to keep strategy
    ):
        self.regression = regression_engine
        self.min_alpha = min_alpha
    
    async def evaluate_strategy_alpha(
        self,
        strategy_name: str,
        strategy_returns: np.ndarray,
        factor_returns: dict[str, np.ndarray],
    ) -> FactorExposure:
        """
        Estimate factor-adjusted alpha for a strategy.
        
        Returns:
            FactorExposure with alpha and factor betas
        """
        exposure = await self.regression.estimate_factor_exposures(
            market_id=strategy_name,
            market_returns=strategy_returns,
            factor_returns=factor_returns,
        )
        
        logger.info(
            "strategy_factor_analysis",
            strategy=strategy_name,
            alpha=exposure.alpha,
            r_squared=exposure.r_squared,
            betas=exposure.factor_betas,
        )
        
        return exposure
    
    def select_strategies_by_alpha(
        self,
        strategy_exposures: dict[str, FactorExposure],
    ) -> list[str]:
        """
        Select strategies with significant positive alpha.
        
        Returns list of strategy names to use.
        """
        selected = []
        
        for strategy_name, exposure in strategy_exposures.items():
            if exposure.alpha >= self.min_alpha:
                selected.append(strategy_name)
                logger.info(
                    "strategy_selected_alpha",
                    strategy=strategy_name,
                    alpha=exposure.alpha,
                )
            else:
                logger.warning(
                    "strategy_rejected_alpha",
                    strategy=strategy_name,
                    alpha=exposure.alpha,
                )
        
        return selected
```

---

### 5. Factor Monitor Service (`FactorMonitorService`)

**Purpose**: Background service that updates factors weekly

**Implementation**:
```python
class FactorMonitorService:
    """
    Background service that updates factor models.
    """
    
    def __init__(
        self,
        factor_calculator: FactorCalculator,
        pca_discovery: PCAFactorDiscovery,
        regression_engine: FactorRegressionEngine,
        update_interval_days: int = 7,
    ):
        self.factor_calc = factor_calculator
        self.pca = pca_discovery
        self.regression = regression_engine
        self.update_interval = update_interval_days
    
    async def run_weekly_factor_update(self):
        """
        Weekly task to update factor models.
        """
        logger.info("factor_update_started")
        
        # 1. Get all active markets
        markets = await self._get_active_markets()
        
        # 2. Calculate factors for each market
        market_factors = {}
        for market in markets:
            price_history = await self._get_price_history(market.id, days=30)
            factors = await self.factor_calc.calculate_factors(market, price_history)
            market_factors[market.id] = factors
        
        # 3. Get returns for PCA
        market_returns = {}
        for market in markets:
            returns = await self._calculate_returns(market.id, days=30)
            market_returns[market.id] = returns
        
        # 4. Refit PCA
        self.pca.fit(market_returns, market_factors)
        
        # 5. Interpret factors
        interpretations = self.pca.interpret_factors(market_factors)
        
        logger.info(
            "factor_update_completed",
            n_markets=len(markets),
            factor_interpretations=interpretations,
        )
```

---

## Integration Points

### Portfolio Risk Attribution
```python
# Analyze portfolio factor exposures
portfolio_exposure = await regression_engine.analyze_portfolio_exposure(
    portfolio_positions=portfolio.get_positions(),
    market_exposures=market_exposures,
)

logger.info(
    "portfolio_factor_exposure",
    betas=portfolio_exposure.factor_betas,
    alpha=portfolio_exposure.alpha,
)

# Example output:
# {
#   'liquidity_factor': 0.15,
#   'politics_factor': 0.80,  # High politics exposure!
#   'momentum_factor': 0.25,
#   'alpha': 0.03,  # 3% unexplained return
# }
```

### Strategy Selection by Alpha
```python
# Evaluate strategies by factor-adjusted alpha
strategy_exposures = {}
for strategy_name in strategies:
    returns = get_strategy_returns(strategy_name)
    exposure = await factor_selector.evaluate_strategy_alpha(
        strategy_name=strategy_name,
        strategy_returns=returns,
        factor_returns=factor_returns,
    )
    strategy_exposures[strategy_name] = exposure

# Select strategies with alpha > 2%
selected_strategies = factor_selector.select_strategies_by_alpha(
    strategy_exposures
)
```

---

## Success Metrics

### Tier 1: Core Functionality (Week 1)
✅ Factors calculated for all markets  
✅ PCA discovers 3-5 interpretable factors  
✅ Factor regression R² > 0.3 (factors explain 30%+ of variance)  
✅ Portfolio factor exposures computed correctly

### Tier 2: Research Insights (Week 2)
✅ Identify at least 1 exploitable factor (e.g., momentum, liquidity)  
✅ Find strategies with alpha > 2% (after factor adjustment)  
✅ Document factor interpretations and stability

### Tier 3: Live Usage (Optional)
✅ Weekly factor updates run automatically  
✅ Factor exposures monitored in dashboard  
✅ Strategy selection uses factor-adjusted alpha

---

## Testing Strategy

### Unit Tests
```python
def test_factor_calculation():
    """Test factors are calculated correctly."""
    market = create_test_market(liquidity=10000, category='politics')
    factors = factor_calculator.calculate_factors(market, price_history)
    
    assert factors.liquidity_factor > 0
    assert factors.is_politics == 1.0
    assert factors.is_crypto == 0.0

def test_factor_regression():
    """Test factor regression estimates betas."""
    # Create synthetic data: return = 0.5 * factor1 + 0.3 * factor2
    market_returns = 0.5 * factor1 + 0.3 * factor2 + noise
    
    exposure = estimate_factor_exposures(market_returns, factors)
    
    assert abs(exposure.factor_betas['factor1'] - 0.5) < 0.1
    assert abs(exposure.factor_betas['factor2'] - 0.3) < 0.1
```

---

## Configuration

```yaml
# config/factor_analysis.yaml
factor_analysis:
  pca:
    n_components: 5
    min_explained_variance: 0.50  # Factors should explain 50%+ of variance
  
  regression:
    lookback_days: 90
    min_observations: 30
  
  strategy_selection:
    min_alpha: 0.02  # 2% factor-adjusted alpha
    max_factor_exposure: 1.5  # Max beta for any factor
  
  monitoring:
    update_interval_days: 7
```

---

## Files to Create

```
src/polytrader/analytics/factors/
├── __init__.py
├── factor_calculator.py             # FactorCalculator
├── pca_discovery.py                 # PCAFactorDiscovery
├── regression_engine.py             # FactorRegressionEngine
├── strategy_selector.py             # FactorBasedStrategySelector
└── monitor_service.py               # FactorMonitorService

tests/unit/analytics/factors/
├── test_factor_calculator.py
├── test_pca_discovery.py
└── test_regression_engine.py

config/
└── factor_analysis.yaml
```

---

## Phased Rollout (Exploratory)

### Week 1: Build & Explore
- Day 1-2: Factor calculator
- Day 3-4: PCA factor discovery
- Day 5-6: Factor regression
- Day 7: Run analysis on historical data

### Week 2: Iterate
- Analyze PCA results: Are factors interpretable?
- Run factor regression: Do factors explain returns?
- Decide: Is this useful or academic noise?

### Decision Point
- **If useful**: Integrate into strategy selection
- **If not useful**: Shelve for now, revisit in 6 months

---

## Summary

**What You're Building:**
An exploratory factor analysis system to:
1. Discover common factors driving Polymarket returns
2. Measure portfolio factor exposures
3. Identify strategies with unique alpha (factor-adjusted)
4. Understand what drives your P&L

**Why This Might (Not) Matter:**
- **Pro**: Professional-grade risk attribution, finds unique alpha sources
- **Con**: May not be useful with <50 markets, could be academic noise

**Recommendation:**
- Build this ONLY if you have 50+ diverse markets
- Treat as research/exploration, not production-critical
- Be prepared to shelve if factors aren't interpretable or stable

**Next Steps:**
1. Build factor calculator and PCA discovery
2. Run on historical data
3. Evaluate: Are factors stable and interpretable?
4. Decide whether to integrate or shelve

---

**Questions Before You Start:**
1. How many active markets do we typically have? (need 50+ for meaningful analysis)
2. Do we have 90+ days of price history for most markets?
3. Is this exploratory or production-critical? (should be exploratory)
4. What would convince us this is useful? (define success criteria upfront)
