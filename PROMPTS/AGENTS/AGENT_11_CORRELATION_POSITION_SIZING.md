# Agent 11: Correlation-Aware Position Sizing

**Mission**: Build a correlation manager that adjusts Kelly position sizing to prevent portfolio blow-ups from correlated bets, reducing drawdowns by 30%+ while maintaining upside capture.

**Type**: Critical Risk Management Infrastructure  
**Complexity**: Medium  
**Estimated Effort**: 1 week  
**Dependencies**: Edge Estimation (Agent 10), Kelly Engine, Liquidity Tiers

---

## Why This Matters

**The Problem:**
- Current system treats each market independently
- 5 seemingly "different" markets can all be correlated (e.g., 5 Trump-related markets)
- If all move against you simultaneously = portfolio wipeout
- Kelly criterion assumes uncorrelated bets

**Real Example:**
```
Market 1: "Trump wins 2024" - 20% Kelly → $2,000
Market 2: "Republicans win House" - 20% Kelly → $2,000
Market 3: "DeSantis loses primary" - 20% Kelly → $2,000
Market 4: "Biden approval < 40%" - 20% Kelly → $2,000
Market 5: "Ukraine aid approved" - 20% Kelly → $2,000

Total exposure: $10,000 (100% Kelly equivalent)
Actual correlation: 0.7+
True risk: Equivalent to 180% Kelly on a single bet
```

**What We Need:**
- **Correlation tracking**: Measure actual price co-movements
- **Portfolio-level Kelly**: Adjust sizing based on total correlated exposure
- **Category clustering**: Auto-detect related markets
- **Dynamic adjustment**: Recompute as portfolio changes

---

## Practitioner Philosophy

### What Works (Do This)
✅ **Simple correlation measures**: Pearson correlation on price returns (last 7 days)  
✅ **Category-based clustering**: Politics markets are correlated by default  
✅ **Portfolio variance reduction**: Scale down entire portfolio if variance > threshold  
✅ **Conservative defaults**: Assume 0.5 correlation if unknown  
✅ **Real-time updates**: Recompute correlations every hour

### What Doesn't Work (Avoid This)
❌ **Complex covariance models**: Ledoit-Wolf shrinkage, DCC-GARCH (overkill)  
❌ **External correlation data**: S&P500 correlation doesn't help Polymarket  
❌ **Long lookback windows**: 30+ day correlations are stale  
❌ **Perfect correlation estimates**: We only need "high/medium/low"  
❌ **Optimization**: Don't try to find "optimal" portfolio weights

---

## Core Components

### 1. Correlation Calculator (`CorrelationCalculator`)

**Purpose**: Compute pairwise correlations between active markets

**Implementation**:
```python
class CorrelationCalculator:
    """
    Computes rolling correlation between market pairs.
    """
    
    def __init__(self, lookback_hours: int = 168):  # 7 days
        self.lookback_hours = lookback_hours
        self.min_observations = 20  # Need at least 20 price points
    
    async def compute_correlation_matrix(
        self,
        markets: list[Market],
        price_history: dict[str, list[PricePoint]],
    ) -> dict[tuple[str, str], float]:
        """
        Compute Pearson correlation between all market pairs.
        
        Returns:
            {('market1', 'market2'): 0.75, ...}
        """
        # 1. Calculate returns for each market
        returns_by_market = {}
        for market in markets:
            prices = price_history.get(market.id, [])
            if len(prices) < self.min_observations:
                continue
            returns = self._calculate_returns(prices)
            returns_by_market[market.id] = returns
        
        # 2. Compute pairwise correlations
        correlations = {}
        for m1 in returns_by_market:
            for m2 in returns_by_market:
                if m1 >= m2:
                    continue
                corr = self._pearson_correlation(
                    returns_by_market[m1],
                    returns_by_market[m2],
                )
                correlations[(m1, m2)] = corr
        
        return correlations
    
    def _calculate_returns(
        self,
        prices: list[PricePoint],
    ) -> list[float]:
        """Log returns: ln(P_t / P_{t-1})"""
        returns = []
        for i in range(1, len(prices)):
            r = math.log(prices[i].price / prices[i-1].price)
            returns.append(r)
        return returns
    
    def _pearson_correlation(
        self,
        x: list[float],
        y: list[float],
    ) -> float:
        """Standard Pearson correlation coefficient."""
        # Align time series (they may have different lengths)
        min_len = min(len(x), len(y))
        x = x[-min_len:]
        y = y[-min_len:]
        
        # Use numpy or manual calculation
        import numpy as np
        return np.corrcoef(x, y)[0, 1]
```

**Data Requirements**:
- Store last 7 days of price snapshots (hourly or per trade)
- Minimum 20 observations per market (~ 1 day of active trading)

---

### 2. Category-Based Correlation Defaults (`CategoryCorrelationDefaults`)

**Purpose**: Use category/tags to infer correlation when price history is insufficient

**Implementation**:
```python
class CategoryCorrelationDefaults:
    """
    Assigns default correlations based on market categories and tags.
    """
    
    # Category-level defaults
    CATEGORY_DEFAULTS = {
        ('politics', 'politics'): 0.6,
        ('crypto', 'crypto'): 0.5,
        ('sports', 'sports'): 0.3,
        ('politics', 'crypto'): 0.1,
        ('politics', 'sports'): 0.0,
        ('crypto', 'sports'): 0.0,
    }
    
    # Tag-based overrides (higher correlation)
    TAG_OVERRIDES = {
        ('trump', 'trump'): 0.8,
        ('election-2024', 'election-2024'): 0.7,
        ('bitcoin', 'bitcoin'): 0.6,
        ('ethereum', 'ethereum'): 0.6,
        ('nfl', 'nfl'): 0.4,
    }
    
    def estimate_correlation(
        self,
        market1: Market,
        market2: Market,
    ) -> float:
        """
        Estimate correlation using category and tags.
        """
        # 1. Check tag-based overrides first
        for tag1 in market1.tags:
            for tag2 in market2.tags:
                key = tuple(sorted([tag1.lower(), tag2.lower()]))
                if key in self.TAG_OVERRIDES:
                    return self.TAG_OVERRIDES[key]
        
        # 2. Fall back to category defaults
        cat_key = tuple(sorted([
            market1.category.lower(),
            market2.category.lower(),
        ]))
        return self.CATEGORY_DEFAULTS.get(cat_key, 0.2)  # Default: 0.2
```

**Why This Matters**:
- New markets have no price history
- Category gives us a reasonable prior
- Better than assuming 0 or 1

---

### 3. Portfolio Variance Calculator (`PortfolioVarianceCalculator`)

**Purpose**: Compute total portfolio variance given correlations

**Implementation**:
```python
class PortfolioVarianceCalculator:
    """
    Calculates portfolio variance using correlation matrix.
    """
    
    def calculate_portfolio_variance(
        self,
        positions: list[Position],
        correlations: dict[tuple[str, str], float],
        market_volatilities: dict[str, float],
    ) -> float:
        """
        Portfolio variance = Σ_i Σ_j w_i w_j σ_i σ_j ρ_ij
        
        where:
            w_i = position weight (as fraction of bankroll)
            σ_i = market volatility (std dev of returns)
            ρ_ij = correlation between markets i and j
        """
        total_bankroll = sum(p.size for p in positions)
        
        variance = 0.0
        for i, pos_i in enumerate(positions):
            for j, pos_j in enumerate(positions):
                w_i = pos_i.size / total_bankroll
                w_j = pos_j.size / total_bankroll
                
                sigma_i = market_volatilities.get(pos_i.market_id, 0.3)
                sigma_j = market_volatilities.get(pos_j.market_id, 0.3)
                
                if i == j:
                    rho_ij = 1.0
                else:
                    key = tuple(sorted([pos_i.market_id, pos_j.market_id]))
                    rho_ij = correlations.get(key, 0.2)
                
                variance += w_i * w_j * sigma_i * sigma_j * rho_ij
        
        return variance
    
    def calculate_max_variance_threshold(
        self,
        kelly_fraction: float = 0.25,
    ) -> float:
        """
        Maximum acceptable portfolio variance.
        
        Rule of thumb: variance should not exceed (kelly_fraction)^2
        """
        return kelly_fraction ** 2
```

---

### 4. Correlation-Adjusted Kelly Engine (`CorrelationAdjustedKellyEngine`)

**Purpose**: Adjust position sizes based on portfolio correlations

**Implementation**:
```python
class CorrelationAdjustedKellyEngine:
    """
    Adjusts Kelly position sizing to account for portfolio correlations.
    """
    
    def __init__(
        self,
        base_kelly_engine: KellyEngine,
        correlation_calculator: CorrelationCalculator,
        portfolio_variance_calculator: PortfolioVarianceCalculator,
        category_defaults: CategoryCorrelationDefaults,
    ):
        self.base_kelly = base_kelly_engine
        self.correlation_calc = correlation_calculator
        self.portfolio_variance = portfolio_variance_calculator
        self.category_defaults = category_defaults
    
    async def calculate_position_size(
        self,
        signal: Signal,
        market: Market,
        current_positions: list[Position],
        bankroll: Decimal,
        price_history: dict[str, list[PricePoint]],
    ) -> Decimal:
        """
        Calculate position size with correlation adjustment.
        
        Process:
        1. Calculate base Kelly size (as if independent)
        2. Get correlation with existing positions
        3. Adjust size based on portfolio variance
        4. Apply liquidity and edge-based adjustments
        """
        # Step 1: Base Kelly size (independent)
        base_size = await self.base_kelly.calculate_position_size(
            signal=signal,
            market=market,
            bankroll=bankroll,
        )
        
        if not current_positions:
            return base_size  # No correlation adjustment needed
        
        # Step 2: Get correlations
        all_markets = [p.market for p in current_positions] + [market]
        correlations = await self.correlation_calc.compute_correlation_matrix(
            markets=all_markets,
            price_history=price_history,
        )
        
        # Fill in missing correlations with category defaults
        correlations = self._fill_missing_correlations(
            correlations, all_markets
        )
        
        # Step 3: Calculate portfolio variance with proposed position
        proposed_positions = current_positions + [
            Position(market_id=market.id, size=base_size, ...)
        ]
        
        market_volatilities = self._estimate_volatilities(
            all_markets, price_history
        )
        
        portfolio_var = self.portfolio_variance.calculate_portfolio_variance(
            positions=proposed_positions,
            correlations=correlations,
            market_volatilities=market_volatilities,
        )
        
        # Step 4: Adjust size if portfolio variance too high
        max_var = self.portfolio_variance.calculate_max_variance_threshold(
            kelly_fraction=0.25,
        )
        
        if portfolio_var > max_var:
            # Scale down position to meet variance constraint
            scale_factor = math.sqrt(max_var / portfolio_var)
            adjusted_size = base_size * Decimal(str(scale_factor))
            
            logger.warning(
                "position_size_reduced_correlation",
                market_id=market.id,
                base_size=float(base_size),
                adjusted_size=float(adjusted_size),
                portfolio_variance=portfolio_var,
                max_variance=max_var,
                scale_factor=scale_factor,
            )
            
            return adjusted_size
        
        return base_size
    
    def _fill_missing_correlations(
        self,
        correlations: dict[tuple[str, str], float],
        markets: list[Market],
    ) -> dict[tuple[str, str], float]:
        """Fill missing correlations using category defaults."""
        filled = correlations.copy()
        
        for i, m1 in enumerate(markets):
            for j, m2 in enumerate(markets):
                if i >= j:
                    continue
                key = tuple(sorted([m1.id, m2.id]))
                if key not in filled:
                    default_corr = self.category_defaults.estimate_correlation(
                        m1, m2
                    )
                    filled[key] = default_corr
        
        return filled
    
    def _estimate_volatilities(
        self,
        markets: list[Market],
        price_history: dict[str, list[PricePoint]],
    ) -> dict[str, float]:
        """Estimate market volatilities (std dev of returns)."""
        volatilities = {}
        
        for market in markets:
            prices = price_history.get(market.id, [])
            if len(prices) < 10:
                volatilities[market.id] = 0.3  # Default
                continue
            
            returns = [
                math.log(prices[i].price / prices[i-1].price)
                for i in range(1, len(prices))
            ]
            
            import numpy as np
            volatilities[market.id] = float(np.std(returns))
        
        return volatilities
```

---

### 5. Correlation Monitor Service (`CorrelationMonitorService`)

**Purpose**: Background service that updates correlations every hour

**Implementation**:
```python
class CorrelationMonitorService:
    """
    Background service that maintains correlation matrix.
    """
    
    def __init__(
        self,
        correlation_calculator: CorrelationCalculator,
        price_history_store: PriceHistoryStore,
        update_interval_seconds: int = 3600,  # 1 hour
    ):
        self.correlation_calc = correlation_calculator
        self.price_store = price_history_store
        self.update_interval = update_interval_seconds
        self._correlation_cache: dict[tuple[str, str], float] = {}
        self._last_update: Optional[datetime] = None
    
    async def start(self):
        """Start background correlation updates."""
        while True:
            try:
                await self._update_correlations()
            except Exception as e:
                logger.error("correlation_update_failed", error=str(e))
            
            await asyncio.sleep(self.update_interval)
    
    async def _update_correlations(self):
        """Update correlation matrix."""
        # Get all active markets
        active_markets = await self._get_active_markets()
        
        # Get price history
        price_history = await self.price_store.get_recent_prices(
            market_ids=[m.id for m in active_markets],
            hours=168,  # 7 days
        )
        
        # Compute correlations
        correlations = await self.correlation_calc.compute_correlation_matrix(
            markets=active_markets,
            price_history=price_history,
        )
        
        # Update cache
        self._correlation_cache = correlations
        self._last_update = datetime.utcnow()
        
        logger.info(
            "correlations_updated",
            num_markets=len(active_markets),
            num_pairs=len(correlations),
        )
    
    def get_cached_correlations(self) -> dict[tuple[str, str], float]:
        """Get latest correlation matrix."""
        return self._correlation_cache.copy()
```

---

## Integration Points

### Update `KellyEngine`
Replace direct calls to `KellyEngine.calculate_position_size()` with:
```python
position_size = await correlation_adjusted_kelly.calculate_position_size(
    signal=signal,
    market=market,
    current_positions=portfolio.get_active_positions(),
    bankroll=portfolio.bankroll,
    price_history=price_history_store.get_recent_prices(...),
)
```

### Add Price History Storage
Create `PriceHistoryStore` to store hourly price snapshots:
```python
class PriceHistoryStore:
    """Stores historical prices for correlation calculation."""
    
    async def record_price(
        self,
        market_id: str,
        price: float,
        timestamp: datetime,
    ):
        """Store a price observation."""
        # Store in DB or in-memory cache
        pass
    
    async def get_recent_prices(
        self,
        market_ids: list[str],
        hours: int = 168,
    ) -> dict[str, list[PricePoint]]:
        """Retrieve recent prices for correlation calculation."""
        pass
```

---

## Success Metrics

### Tier 1: Core Functionality (Week 1)
✅ Correlation matrix computed for active positions  
✅ Portfolio variance calculated correctly  
✅ Position sizes reduced when variance exceeds threshold  
✅ Category-based defaults applied for new markets

### Tier 2: Risk Reduction (Backtest)
✅ Max drawdown reduced by 20%+ vs baseline  
✅ Portfolio Sharpe ratio maintained or improved  
✅ No "portfolio wipeout" events (>50% drawdown) in backtest  
✅ Correlation adjustment triggers on 30%+ of trades

### Tier 3: Live Performance (Week 2-4)
✅ Live portfolio variance stays below threshold  
✅ No more than 3 highly correlated positions (>0.7) simultaneously  
✅ Correlation monitor runs without errors  
✅ Position sizing adjustments logged and monitored

---

## Testing Strategy

### Unit Tests
```python
def test_correlation_calculation():
    """Test Pearson correlation is computed correctly."""
    # Perfectly correlated markets
    prices1 = [0.5, 0.6, 0.7, 0.8]
    prices2 = [0.5, 0.6, 0.7, 0.8]
    corr = calculate_correlation(prices1, prices2)
    assert abs(corr - 1.0) < 0.01

def test_portfolio_variance_independent():
    """Test portfolio variance for uncorrelated positions."""
    # Two positions, 0 correlation, equal size
    positions = [
        Position(size=1000, ...),
        Position(size=1000, ...),
    ]
    correlations = {('m1', 'm2'): 0.0}
    volatilities = {'m1': 0.3, 'm2': 0.3}
    
    var = calculate_portfolio_variance(positions, correlations, volatilities)
    # Variance should be sum of individual variances
    expected_var = 2 * (0.5 * 0.3) ** 2
    assert abs(var - expected_var) < 0.01

def test_correlation_adjustment():
    """Test position size reduced for correlated portfolio."""
    # Setup: 3 existing positions, all corr=0.8 with new market
    # Expected: New position size should be <50% of base Kelly
    pass
```

### Integration Tests
```python
async def test_correlation_adjusted_sizing_e2e():
    """End-to-end test with real market data."""
    # 1. Create 3 Trump-related positions
    # 2. Try to add 4th Trump position
    # 3. Verify size is reduced due to high correlation
    pass
```

---

## Configuration

```yaml
# config/correlation.yaml
correlation:
  lookback_hours: 168  # 7 days
  min_observations: 20
  update_interval_seconds: 3600  # Update every hour
  
  # Variance limits
  max_portfolio_variance: 0.0625  # (0.25 Kelly)^2
  max_single_market_exposure: 0.25  # 25% of bankroll
  
  # Correlation thresholds
  high_correlation_threshold: 0.7  # Warn if adding correlated position
  max_correlated_positions: 3  # Max positions with corr > 0.7
  
  # Category defaults
  default_correlation: 0.2
  same_category_default: 0.5
  same_tag_default: 0.7
```

---

## Files to Create

```
src/polytrader/risk/polymarket/correlation/
├── __init__.py
├── calculator.py                    # CorrelationCalculator
├── category_defaults.py             # CategoryCorrelationDefaults
├── portfolio_variance.py            # PortfolioVarianceCalculator
├── adjusted_kelly_engine.py         # CorrelationAdjustedKellyEngine
└── monitor_service.py               # CorrelationMonitorService

src/polytrader/data/storage/
└── price_history_store.py           # PriceHistoryStore

tests/unit/risk/correlation/
├── test_calculator.py
├── test_portfolio_variance.py
└── test_adjusted_kelly.py

config/
└── correlation.yaml
```

---

## Risk Management

### What Could Go Wrong
1. **Stale correlations**: Correlations computed on old data
   - **Mitigation**: Update every hour, flag if >2 hours stale
2. **Overfitting**: Too aggressive variance reduction
   - **Mitigation**: Backtest with multiple correlation scenarios
3. **Category errors**: Wrong category = wrong correlation
   - **Mitigation**: Manual review of category mappings monthly
4. **Insufficient data**: New markets have no price history
   - **Mitigation**: Use conservative category defaults

### Monitoring
- Alert if correlation update fails 3+ times
- Alert if portfolio variance exceeds threshold
- Daily report: Top 5 correlated position pairs
- Weekly review: Correlation adjustment effectiveness

---

## Phased Rollout

### Week 1: Build Core
- Day 1-2: Correlation calculator + unit tests
- Day 3-4: Portfolio variance calculator
- Day 5: Correlation-adjusted Kelly engine
- Day 6-7: Integration + testing

### Week 2: Backtest & Tune
- Run backtest with correlation adjustment
- Tune variance threshold and category defaults
- Compare drawdown vs baseline

### Week 3: Paper Trading
- Deploy with paper trading
- Monitor correlation updates
- Validate position sizing in real-time

### Week 4: Live with Limits
- Go live with 25% of bankroll
- Monitor for 1 week
- Scale to 100% if metrics pass

---

## Summary

**What You're Building:**
A correlation manager that prevents portfolio blow-ups by:
1. Measuring actual co-movements between markets
2. Using category/tag defaults for new markets
3. Adjusting Kelly sizing to keep portfolio variance below threshold
4. Running continuous background updates

**Why This Matters:**
- Prevents >50% drawdowns from correlated bets
- Maintains upside from uncorrelated opportunities
- Professional-grade risk management
- Required before scaling beyond $10k bankroll

**Next Steps:**
1. Create file structure
2. Implement `CorrelationCalculator`
3. Add category defaults
4. Build portfolio variance calculator
5. Integrate with Kelly engine
6. Test and deploy

---

**Questions Before You Start:**
1. Do we have hourly price snapshots stored? If not, where do we get them?
2. Should we use SQLite or in-memory cache for price history?
3. What's the maximum number of active positions we expect? (affects computation)
4. Should correlation adjustment be a hard constraint (reject trades) or soft (log warnings)?
