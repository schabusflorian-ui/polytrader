# Agent 13: Portfolio Construction & Hierarchical Risk Parity

**Mission**: Build a portfolio optimizer that constructs diversified portfolios using Hierarchical Risk Parity (HRP), reducing concentration risk and improving risk-adjusted returns.

**Type**: Portfolio Optimization  
**Complexity**: Medium  
**Estimated Effort**: 1 week  
**Dependencies**: Correlation Manager (Agent 11), Position sizing

---

## Why This Matters

**The Problem:**
- Current system: Independent position sizing per signal
- Result: Concentrated portfolios (e.g., 80% in politics, 20% in crypto)
- Traditional Markowitz mean-variance optimization is unstable (tiny input changes → huge weight changes)

**Real Scenario:**
```
Current Approach (Independent Kelly):
  - Trump wins: $3,000 (30%)
  - Republicans win House: $2,500 (25%)
  - Bitcoin > $100k: $2,000 (20%)
  - Ethereum > $4k: $1,500 (15%)
  - NFL Giants win: $1,000 (10%)

Issues:
  - 75% in politics (correlated)
  - 35% in crypto (correlated)
  - High concentration risk

Better Approach (HRP):
  - Trump wins: $2,000 (20%)
  - Republicans win House: $1,500 (15%)
  - Bitcoin > $100k: $1,800 (18%)
  - Ethereum > $4k: $1,200 (12%)
  - NFL Giants win: $1,500 (15%)
  - + Add 2 more uncorrelated markets
  
  - Better diversification
  - Lower portfolio variance
  - Same expected return, less risk
```

**What We Need:**
- **Hierarchical Risk Parity**: Tree-based allocation that respects correlation structure
- **Constraint integration**: Respect min/max position sizes, Kelly limits
- **Category diversification**: Limit exposure per category
- **Rebalancing logic**: When to rebalance (weekly? variance threshold?)

---

## Practitioner Philosophy

### What Works (Do This)
✅ **Hierarchical Risk Parity (HRP)**: More stable than Markowitz  
✅ **Simple constraints**: Max 40% per category, max 25% per position  
✅ **Weekly rebalancing**: Don't overtrade  
✅ **Risk parity starting point**: Equal risk contribution per position  
✅ **Correlation-based clustering**: Group similar markets automatically

### What Doesn't Work (Avoid This)
❌ **Markowitz mean-variance**: Extremely unstable, requires perfect inputs  
❌ **Black-Litterman**: Too complex, requires "views" (subjective)  
❌ **Daily rebalancing**: Too much turnover and fees  
❌ **Unconstrained optimization**: Results in extreme weights (90% one position)  
❌ **Factor models**: Fama-French doesn't apply to Polymarket

---

## What is Hierarchical Risk Parity (HRP)?

**Intuition:**
Traditional portfolio optimization tries to find "optimal" weights by solving a quadratic program. This is unstable: tiny changes in expected returns → completely different weights.

HRP instead:
1. **Clusters assets** by correlation (similar assets grouped together)
2. **Builds a tree** (dendrogram) showing relationships
3. **Allocates risk equally** across tree branches (not across assets)
4. **Top-down allocation**: First split capital between clusters, then within clusters

**Why It's Better:**
- Stable: Small input changes → small weight changes
- Diversified: Automatically reduces concentration
- Robust: Works even with estimation errors in correlation matrix
- Interpretable: Clear tree structure shows why weights are what they are

**Example:**
```
Portfolio of 6 markets:

Tree structure (by correlation):
                    [Root]
                   /      \
            [Politics]    [Other]
             /    \        /    \
        [Trump] [House] [Crypto] [Sports]
          /\      /\      /\       /\
       T1 T2   H1 H2   BTC ETH  NFL NBA

HRP Allocation:
1. Split 50/50 between Politics and Other
2. Within Politics: 25% Trump cluster, 25% House cluster
3. Within Trump cluster: 12.5% T1, 12.5% T2
... and so on

Result: Diversified by correlation structure, not by arbitrary rules
```

---

## Core Components

### 1. Hierarchical Risk Parity Engine (`HRPEngine`)

**Purpose**: Compute HRP portfolio weights

**Implementation**:
```python
import numpy as np
from scipy.cluster.hierarchy import linkage, dendrogram
from scipy.spatial.distance import squareform

class HRPEngine:
    """
    Hierarchical Risk Parity portfolio optimizer.
    
    Based on:
    "Building Diversified Portfolios that Outperform Out-of-Sample"
    by Marcos López de Prado (2016)
    """
    
    def __init__(self):
        pass
    
    def calculate_weights(
        self,
        expected_returns: np.ndarray,  # Not used in pure HRP, but kept for compatibility
        covariance_matrix: np.ndarray,
        constraints: Optional[PortfolioConstraints] = None,
    ) -> np.ndarray:
        """
        Calculate HRP portfolio weights.
        
        Args:
            expected_returns: Expected return for each asset (not used in HRP)
            covariance_matrix: Covariance matrix (n_assets x n_assets)
            constraints: Optional constraints (min/max weights)
        
        Returns:
            weights: Portfolio weights (sums to 1.0)
        """
        n_assets = covariance_matrix.shape[0]
        
        # Step 1: Compute correlation matrix
        correlation_matrix = self._cov_to_corr(covariance_matrix)
        
        # Step 2: Compute distance matrix (1 - correlation)
        distance_matrix = np.sqrt(0.5 * (1 - correlation_matrix))
        
        # Step 3: Hierarchical clustering
        linkage_matrix = linkage(squareform(distance_matrix), method='single')
        
        # Step 4: Get sorted asset order (quasi-diagonalization)
        sorted_indices = self._get_quasi_diag_order(linkage_matrix)
        
        # Step 5: Recursive bisection to get weights
        weights = self._recursive_bisection(
            covariance_matrix,
            sorted_indices,
        )
        
        # Step 6: Apply constraints if provided
        if constraints:
            weights = self._apply_constraints(weights, constraints)
        
        return weights
    
    def _cov_to_corr(self, cov_matrix: np.ndarray) -> np.ndarray:
        """Convert covariance matrix to correlation matrix."""
        std_devs = np.sqrt(np.diag(cov_matrix))
        corr_matrix = cov_matrix / np.outer(std_devs, std_devs)
        return corr_matrix
    
    def _get_quasi_diag_order(self, linkage_matrix: np.ndarray) -> list[int]:
        """
        Get asset ordering from hierarchical clustering.
        
        This orders assets so that similar assets are adjacent.
        """
        from scipy.cluster.hierarchy import dendrogram
        
        dendro = dendrogram(linkage_matrix, no_plot=True)
        return dendro['leaves']
    
    def _recursive_bisection(
        self,
        cov_matrix: np.ndarray,
        sorted_indices: list[int],
    ) -> np.ndarray:
        """
        Recursively allocate weights using risk parity.
        
        Algorithm:
        1. Split assets into two clusters
        2. Allocate between clusters inversely proportional to cluster variance
        3. Recursively allocate within each cluster
        """
        n_assets = len(sorted_indices)
        weights = np.ones(n_assets)
        
        self._recursive_bisection_helper(
            cov_matrix,
            sorted_indices,
            weights,
        )
        
        # Normalize to sum to 1
        weights /= weights.sum()
        
        return weights
    
    def _recursive_bisection_helper(
        self,
        cov_matrix: np.ndarray,
        indices: list[int],
        weights: np.ndarray,
    ):
        """Recursive helper for bisection."""
        if len(indices) == 1:
            return
        
        # Split into two halves
        mid = len(indices) // 2
        left_indices = indices[:mid]
        right_indices = indices[mid:]
        
        # Calculate variance of each cluster
        left_var = self._cluster_variance(cov_matrix, left_indices)
        right_var = self._cluster_variance(cov_matrix, right_indices)
        
        # Allocate inversely proportional to variance (risk parity)
        total_var = left_var + right_var
        left_weight = 1.0 - (left_var / total_var)
        right_weight = 1.0 - (right_var / total_var)
        
        # Normalize
        total = left_weight + right_weight
        left_weight /= total
        right_weight /= total
        
        # Apply weights
        weights[left_indices] *= left_weight
        weights[right_indices] *= right_weight
        
        # Recurse
        self._recursive_bisection_helper(cov_matrix, left_indices, weights)
        self._recursive_bisection_helper(cov_matrix, right_indices, weights)
    
    def _cluster_variance(
        self,
        cov_matrix: np.ndarray,
        indices: list[int],
    ) -> float:
        """
        Calculate variance of a cluster (equal-weighted).
        """
        if len(indices) == 1:
            return cov_matrix[indices[0], indices[0]]
        
        # Equal-weighted portfolio of assets in cluster
        n = len(indices)
        cluster_cov = cov_matrix[np.ix_(indices, indices)]
        cluster_var = (cluster_cov.sum()) / (n ** 2)
        
        return cluster_var
    
    def _apply_constraints(
        self,
        weights: np.ndarray,
        constraints: PortfolioConstraints,
    ) -> np.ndarray:
        """
        Apply min/max weight constraints.
        
        Note: This is a simple heuristic, not guaranteed optimal.
        """
        adjusted_weights = weights.copy()
        
        # Apply max weight constraint
        if constraints.max_weight is not None:
            adjusted_weights = np.minimum(adjusted_weights, constraints.max_weight)
        
        # Apply min weight constraint
        if constraints.min_weight is not None:
            adjusted_weights = np.maximum(adjusted_weights, constraints.min_weight)
        
        # Renormalize
        adjusted_weights /= adjusted_weights.sum()
        
        return adjusted_weights


@dataclass
class PortfolioConstraints:
    """Constraints for portfolio optimization."""
    min_weight: Optional[float] = None  # e.g., 0.05 = 5% min
    max_weight: Optional[float] = None  # e.g., 0.25 = 25% max
    max_category_weight: Optional[dict[str, float]] = None  # e.g., {'politics': 0.40}
```

---

### 2. Portfolio Optimizer Service (`PortfolioOptimizerService`)

**Purpose**: High-level service that integrates HRP with Polytrader

**Implementation**:
```python
class PortfolioOptimizerService:
    """
    Service that optimizes portfolio allocation using HRP.
    """
    
    def __init__(
        self,
        hrp_engine: HRPEngine,
        correlation_calculator: CorrelationCalculator,
        kelly_engine: KellyEngine,
    ):
        self.hrp = hrp_engine
        self.correlation_calc = correlation_calculator
        self.kelly = kelly_engine
    
    async def optimize_portfolio(
        self,
        signals: list[Signal],
        markets: list[Market],
        current_positions: list[Position],
        bankroll: Decimal,
        price_history: dict[str, list[PricePoint]],
    ) -> PortfolioAllocation:
        """
        Optimize portfolio allocation using HRP.
        
        Process:
        1. Calculate expected returns and covariances
        2. Run HRP to get optimal weights
        3. Convert weights to dollar positions
        4. Apply Kelly adjustments
        5. Return allocation plan
        """
        # Step 1: Prepare inputs
        n_assets = len(signals)
        
        # Expected returns (from signals)
        expected_returns = np.array([
            signal.expected_value for signal in signals
        ])
        
        # Covariance matrix
        market_ids = [s.market_id for s in signals]
        correlations = await self.correlation_calc.compute_correlation_matrix(
            markets=markets,
            price_history=price_history,
        )
        
        # Convert correlations to covariance
        volatilities = self._estimate_volatilities(markets, price_history)
        cov_matrix = self._correlation_to_covariance(
            correlations,
            volatilities,
            market_ids,
        )
        
        # Step 2: Run HRP
        constraints = PortfolioConstraints(
            min_weight=0.02,  # Min 2%
            max_weight=0.25,  # Max 25%
        )
        
        weights = self.hrp.calculate_weights(
            expected_returns=expected_returns,
            covariance_matrix=cov_matrix,
            constraints=constraints,
        )
        
        # Step 3: Convert to dollar allocations
        allocations = []
        for i, signal in enumerate(signals):
            # Base allocation from HRP
            base_allocation = float(bankroll) * weights[i]
            
            # Adjust using Kelly sizing (for edge and liquidity)
            kelly_fraction = await self.kelly.calculate_kelly_fraction(
                signal=signal,
                market=markets[i],
            )
            
            # Final size = min(HRP allocation, Kelly limit)
            final_size = min(base_allocation, float(bankroll) * kelly_fraction)
            
            allocations.append(PositionAllocation(
                market_id=signal.market_id,
                signal=signal,
                size=Decimal(str(final_size)),
                hrp_weight=weights[i],
                kelly_fraction=kelly_fraction,
            ))
        
        return PortfolioAllocation(
            allocations=allocations,
            total_size=sum(a.size for a in allocations),
            hrp_weights=weights,
        )
    
    def _estimate_volatilities(
        self,
        markets: list[Market],
        price_history: dict[str, list[PricePoint]],
    ) -> dict[str, float]:
        """Estimate volatility (std dev) for each market."""
        volatilities = {}
        
        for market in markets:
            prices = price_history.get(market.id, [])
            if len(prices) < 10:
                volatilities[market.id] = 0.3  # Default
                continue
            
            returns = [
                np.log(prices[i].price / prices[i-1].price)
                for i in range(1, len(prices))
            ]
            volatilities[market.id] = float(np.std(returns))
        
        return volatilities
    
    def _correlation_to_covariance(
        self,
        correlations: dict[tuple[str, str], float],
        volatilities: dict[str, float],
        market_ids: list[str],
    ) -> np.ndarray:
        """Convert correlation dict to covariance matrix."""
        n = len(market_ids)
        cov_matrix = np.zeros((n, n))
        
        for i, market_i in enumerate(market_ids):
            for j, market_j in enumerate(market_ids):
                if i == j:
                    # Diagonal: variance
                    cov_matrix[i, j] = volatilities[market_i] ** 2
                else:
                    # Off-diagonal: covariance = corr * vol_i * vol_j
                    key = tuple(sorted([market_i, market_j]))
                    corr = correlations.get(key, 0.2)  # Default
                    cov_matrix[i, j] = corr * volatilities[market_i] * volatilities[market_j]
        
        return cov_matrix


@dataclass
class PositionAllocation:
    """Allocation for a single position."""
    market_id: str
    signal: Signal
    size: Decimal
    hrp_weight: float
    kelly_fraction: float


@dataclass
class PortfolioAllocation:
    """Complete portfolio allocation."""
    allocations: list[PositionAllocation]
    total_size: Decimal
    hrp_weights: np.ndarray
```

---

### 3. Rebalancing Manager (`RebalancingManager`)

**Purpose**: Decide when to rebalance portfolio

**Implementation**:
```python
class RebalancingManager:
    """
    Manages portfolio rebalancing logic.
    """
    
    def __init__(
        self,
        rebalance_interval_days: int = 7,
        variance_threshold: float = 0.20,  # Rebalance if variance increases by 20%
    ):
        self.rebalance_interval = rebalance_interval_days
        self.variance_threshold = variance_threshold
        self._last_rebalance: Optional[datetime] = None
        self._last_portfolio_variance: Optional[float] = None
    
    def should_rebalance(
        self,
        current_positions: list[Position],
        target_allocation: PortfolioAllocation,
        current_portfolio_variance: float,
    ) -> bool:
        """
        Determine if portfolio should be rebalanced.
        
        Triggers:
        1. Time-based: Every 7 days
        2. Variance-based: Variance increased by >20%
        3. Drift-based: Current weights differ from target by >10%
        """
        # Trigger 1: Time-based
        if self._last_rebalance is None:
            return True
        
        days_since_rebalance = (datetime.utcnow() - self._last_rebalance).days
        if days_since_rebalance >= self.rebalance_interval:
            logger.info("rebalance_trigger_time", days=days_since_rebalance)
            return True
        
        # Trigger 2: Variance-based
        if self._last_portfolio_variance is not None:
            variance_increase = (
                current_portfolio_variance - self._last_portfolio_variance
            ) / self._last_portfolio_variance
            
            if variance_increase > self.variance_threshold:
                logger.info(
                    "rebalance_trigger_variance",
                    variance_increase=variance_increase,
                )
                return True
        
        # Trigger 3: Drift-based
        drift = self._calculate_weight_drift(current_positions, target_allocation)
        if drift > 0.10:  # 10% drift
            logger.info("rebalance_trigger_drift", drift=drift)
            return True
        
        return False
    
    def _calculate_weight_drift(
        self,
        current_positions: list[Position],
        target_allocation: PortfolioAllocation,
    ) -> float:
        """
        Calculate max drift between current and target weights.
        """
        total_value = sum(p.size for p in current_positions)
        
        current_weights = {
            p.market_id: float(p.size / total_value)
            for p in current_positions
        }
        
        target_weights = {
            a.market_id: a.hrp_weight
            for a in target_allocation.allocations
        }
        
        max_drift = 0.0
        for market_id in set(current_weights.keys()) | set(target_weights.keys()):
            current_w = current_weights.get(market_id, 0.0)
            target_w = target_weights.get(market_id, 0.0)
            drift = abs(current_w - target_w)
            max_drift = max(max_drift, drift)
        
        return max_drift
    
    def record_rebalance(self, portfolio_variance: float):
        """Record that a rebalance occurred."""
        self._last_rebalance = datetime.utcnow()
        self._last_portfolio_variance = portfolio_variance
```

---

### 4. Category Diversification Filter (`CategoryDiversificationFilter`)

**Purpose**: Enforce max exposure per category

**Implementation**:
```python
class CategoryDiversificationFilter:
    """
    Ensures portfolio is diversified across categories.
    """
    
    def __init__(
        self,
        max_category_exposure: dict[str, float] = None,
        default_max_exposure: float = 0.40,
    ):
        self.max_category_exposure = max_category_exposure or {}
        self.default_max_exposure = default_max_exposure
    
    def apply_category_limits(
        self,
        allocation: PortfolioAllocation,
        markets: list[Market],
    ) -> PortfolioAllocation:
        """
        Apply category exposure limits to allocation.
        
        If a category exceeds max exposure, scale down all positions in that category.
        """
        # Group allocations by category
        allocations_by_category = defaultdict(list)
        market_lookup = {m.id: m for m in markets}
        
        for alloc in allocation.allocations:
            market = market_lookup[alloc.market_id]
            allocations_by_category[market.category].append(alloc)
        
        # Check category exposures
        adjusted_allocations = []
        total_allocation = allocation.total_size
        
        for category, cat_allocations in allocations_by_category.items():
            category_exposure = sum(a.size for a in cat_allocations) / total_allocation
            max_exposure = self.max_category_exposure.get(
                category,
                self.default_max_exposure,
            )
            
            if category_exposure > max_exposure:
                # Scale down
                scale_factor = max_exposure / category_exposure
                
                logger.warning(
                    "category_exposure_exceeded",
                    category=category,
                    current_exposure=category_exposure,
                    max_exposure=max_exposure,
                    scale_factor=scale_factor,
                )
                
                for alloc in cat_allocations:
                    alloc.size *= Decimal(str(scale_factor))
            
            adjusted_allocations.extend(cat_allocations)
        
        return PortfolioAllocation(
            allocations=adjusted_allocations,
            total_size=sum(a.size for a in adjusted_allocations),
            hrp_weights=allocation.hrp_weights,
        )
```

---

## Integration Points

### Update `TradePlanner`
```python
class TradePlanner:
    def __init__(
        self,
        ...
        portfolio_optimizer: PortfolioOptimizerService,
        rebalancing_manager: RebalancingManager,
    ):
        self.portfolio_optimizer = portfolio_optimizer
        self.rebalancing_manager = rebalancing_manager
    
    async def plan_trades(self, ...):
        # 1. Check if rebalancing needed
        should_rebalance = self.rebalancing_manager.should_rebalance(
            current_positions=portfolio.get_positions(),
            target_allocation=self._last_target_allocation,
            current_portfolio_variance=self._calculate_variance(...),
        )
        
        if not should_rebalance:
            # Skip rebalancing, use existing allocation
            return []
        
        # 2. Generate signals
        signals = await self.signal_engine.generate_signals(...)
        
        # 3. Optimize portfolio
        target_allocation = await self.portfolio_optimizer.optimize_portfolio(
            signals=signals,
            markets=markets,
            current_positions=portfolio.get_positions(),
            bankroll=portfolio.bankroll,
            price_history=price_history,
        )
        
        # 4. Generate trades to reach target allocation
        trades = self._generate_rebalancing_trades(
            current_positions=portfolio.get_positions(),
            target_allocation=target_allocation,
        )
        
        # 5. Record rebalance
        self.rebalancing_manager.record_rebalance(
            portfolio_variance=self._calculate_variance(...),
        )
        
        return trades
```

---

## Success Metrics

### Tier 1: Core Functionality (Week 1)
✅ HRP weights calculated correctly  
✅ Weights sum to 1.0 and respect constraints  
✅ Covariance matrix computed from correlations  
✅ Portfolio allocation integrates HRP with Kelly limits

### Tier 2: Risk Reduction (Backtest)
✅ Portfolio variance reduced by 20% vs independent sizing  
✅ Max drawdown reduced by 15%+  
✅ Sharpe ratio maintained or improved  
✅ No single category exceeds 40% exposure

### Tier 3: Live Performance (Week 2-4)
✅ Rebalancing triggers correctly (weekly or variance threshold)  
✅ Portfolio remains diversified across categories  
✅ Live Sharpe ratio >= backtest Sharpe

---

## Testing Strategy

### Unit Tests
```python
def test_hrp_weights_sum_to_one():
    """Test HRP weights sum to 1.0."""
    cov_matrix = np.eye(5)  # Uncorrelated assets
    weights = hrp_engine.calculate_weights(None, cov_matrix)
    assert abs(weights.sum() - 1.0) < 1e-6

def test_hrp_equal_risk():
    """Test HRP gives equal weights for identical uncorrelated assets."""
    cov_matrix = np.eye(4)  # 4 identical uncorrelated assets
    weights = hrp_engine.calculate_weights(None, cov_matrix)
    assert np.allclose(weights, 0.25)  # Should be 25% each

def test_category_limits():
    """Test category exposure limits are enforced."""
    # Create allocation with 60% in politics
    # Apply limits (max 40%)
    # Verify politics exposure reduced to 40%
    pass
```

### Integration Tests
```python
async def test_portfolio_optimization_e2e():
    """End-to-end portfolio optimization."""
    # 1. Create 10 signals with different categories
    # 2. Run portfolio optimizer
    # 3. Verify weights respect constraints
    # 4. Verify category diversification
    pass
```

---

## Configuration

```yaml
# config/portfolio_optimization.yaml
portfolio_optimization:
  hrp:
    min_weight: 0.02  # 2%
    max_weight: 0.25  # 25%
    clustering_method: "single"  # single, complete, average
  
  category_limits:
    politics: 0.40
    crypto: 0.35
    sports: 0.30
    default: 0.40
  
  rebalancing:
    interval_days: 7
    variance_threshold: 0.20  # Rebalance if variance increases by 20%
    drift_threshold: 0.10  # Rebalance if weight drifts by 10%
```

---

## Files to Create

```
src/polytrader/portfolio/
├── __init__.py
├── hrp_engine.py                    # HRPEngine
├── optimizer_service.py             # PortfolioOptimizerService
├── rebalancing_manager.py           # RebalancingManager
└── category_diversification.py      # CategoryDiversificationFilter

tests/unit/portfolio/
├── test_hrp_engine.py
├── test_optimizer_service.py
└── test_rebalancing.py

config/
└── portfolio_optimization.yaml
```

---

## Phased Rollout

### Week 1: Build Core
- Day 1-2: HRP engine + unit tests
- Day 3-4: Portfolio optimizer service
- Day 5: Rebalancing manager
- Day 6: Category diversification filter
- Day 7: Integration + testing

### Week 2: Backtest & Tune
- Run backtest with HRP vs baseline
- Compare Sharpe, drawdown, portfolio variance
- Tune constraints (min/max weights, category limits)

### Week 3: Paper Trading
- Deploy with paper trading
- Monitor rebalancing triggers
- Validate portfolio diversification

### Week 4: Live with Limits
- Go live with 25% of bankroll
- Monitor for 1 week
- Scale to 100% if metrics pass

---

## Summary

**What You're Building:**
A portfolio optimizer using Hierarchical Risk Parity to:
1. Construct diversified portfolios based on correlation structure
2. Reduce concentration risk (category exposure limits)
3. Rebalance intelligently (time/variance/drift triggers)
4. Integrate with Kelly sizing for risk management

**Why This Matters:**
- More stable than Markowitz optimization
- Reduces portfolio blow-ups from correlated bets
- Professional-grade portfolio construction
- Required for scaling beyond $50k bankroll

**Next Steps:**
1. Implement HRP engine
2. Build portfolio optimizer service
3. Add rebalancing manager
4. Backtest and tune
5. Deploy with paper trading

---

**Questions Before You Start:**
1. Do we have price history for volatility estimation? (need 7+ days)
2. Should we use same-day rebalancing or next-day execution?
3. What's the max number of simultaneous positions we expect? (affects computation)
4. Should we integrate factor models later (e.g., crypto beta, politics beta)?
