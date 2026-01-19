# Agent 10: Edge Estimation & Calibration System

**Role**: Build a practical, robust edge estimation system for Kelly bet sizing  
**Priority**: 🔴 CRITICAL - Kelly sizing is only as good as edge estimation  
**Estimated Effort**: 1-2 weeks  
**Approach**: Practitioner-first (not academic theory)

## Context

**The Problem**: Kelly criterion is extremely sensitive to edge estimation errors. Overestimating edge by even 2-3% can lead to catastrophic overbetting and drawdowns. Our current system uses simple `edge = strategy_probability - market_price`, which is mathematically correct but practically insufficient.

**Research Findings**:
- Professional traders use **fractional Kelly** (25-50% of full Kelly) specifically because edge estimates are noisy
- **Simple methods often outperform complex ones** in live trading
- **Costs eat edges** - spread, slippage, fees often eliminate theoretical edges
- **Regime-dependent edge** - edges vary dramatically by market conditions
- **Bayesian shrinkage** for small samples prevents overconfidence
- **External data is optional** - market prices already contain most information

**Key Insight from Practitioners**: "Better to have a rough estimate of the right thing than a precise estimate of the wrong thing." - Focus on robustness over sophistication.

## Your Mission

Build a practical edge estimation system that produces **conservative, robust estimates** suitable for Kelly bet sizing, with built-in safety margins and continuous validation.

## Deliverables

### 1. Enhanced Edge Estimation Module

**UPGRADE EXISTING**: `src/polytrader/risk/polymarket/edge_calculator.py`

```python
class EnhancedEdgeCalculator:
    """
    Practical edge estimation with uncertainty quantification.
    
    Philosophy: Conservative estimates > Optimistic estimates
    Better to undersize with real edge than oversize with imaginary edge.
    """
    
    def estimate_edge_with_uncertainty(
        self,
        strategy_name: str,
        strategy_probability: float,
        market_price: Decimal,
        context: EdgeContext,
    ) -> EdgeEstimate:
        """
        Estimate edge with confidence intervals and adjustments.
        
        Steps:
        1. Calculate raw edge (strategy_prob - market_price)
        2. Adjust for historical performance (Bayesian calibration)
        3. Adjust for costs (spread, fees, slippage)
        4. Adjust for regime (liquidity tier, volatility, time to close)
        5. Quantify uncertainty (confidence intervals)
        6. Apply safety haircut (conservative estimate)
        
        Returns edge with lower bound, mean, upper bound.
        """
    
    def estimate_costs(
        self,
        market: Market,
        order_size: Decimal,
        liquidity_tier: LiquidityTier,
    ) -> CostEstimate:
        """
        Estimate total execution costs.
        
        Components:
        - Bid-ask spread cost (based on current spread)
        - Slippage (based on order size vs liquidity)
        - Fees (Polymarket: ~2% on profits)
        - Opportunity cost (time to execution)
        
        Use historical data where available, conservative assumptions otherwise.
        """
    
    def adjust_for_regime(
        self,
        raw_edge: float,
        market: Market,
        regime: MarketRegime,
    ) -> float:
        """
        Adjust edge based on market regime.
        
        Regimes matter:
        - HIGH liquidity + stable: edge is more reliable
        - LOW liquidity + volatile: edge is less reliable, reduce estimate
        - Near expiry: edge accelerates (or collapses)
        - High bot activity: edge likely overstated
        
        Return adjusted edge (typically lower than raw).
        """
    
    def calculate_sample_adjusted_edge(
        self,
        strategy_name: str,
        raw_edge: float,
        historical_performance: StrategyPerformance,
    ) -> Tuple[float, float]:
        """
        Adjust edge based on sample size (Bayesian shrinkage).
        
        Small samples: Shrink toward prior (e.g., zero edge or market average)
        Large samples: Trust observed edge more
        
        Use Beta-Binomial or empirical Bayes approach.
        
        Returns: (adjusted_edge, confidence_interval_width)
        """
```

### 2. Cost Modeling System

**NEW COMPONENT**: `src/polytrader/risk/polymarket/cost_model.py`

```python
class ExecutionCostModel:
    """
    Model all costs that reduce realized edge.
    
    Key principle: Costs are NOT theoretical - measure them!
    """
    
    def estimate_spread_cost(self, market: Market) -> Decimal:
        """
        Current bid-ask spread as % of price.
        
        For Polymarket:
        - Use current orderbook if available
        - Otherwise estimate from liquidity tier:
          * HIGH: 0.2-0.5%
          * MEDIUM: 0.5-2%
          * LOW: 2-5%
        """
    
    def estimate_slippage(
        self,
        market: Market,
        order_size: Decimal,
        liquidity_tier: LiquidityTier,
    ) -> Decimal:
        """
        Price impact from order size.
        
        Simple model: slippage = order_size / available_liquidity * impact_factor
        
        Impact factors (conservative):
        - HIGH: 0.1 (1% slippage per 10% of liquidity)
        - MEDIUM: 0.2
        - LOW: 0.5
        """
    
    def estimate_total_cost(
        self,
        market: Market,
        order_size: Decimal,
        holding_time: timedelta,
    ) -> CostBreakdown:
        """
        Total cost = spread + slippage + fees + opportunity_cost.
        
        Returns breakdown so we can see what's eating our edge.
        """
```

### 3. Historical Performance Tracker

**ENHANCE EXISTING**: `src/polytrader/signals/polymarket/strategy_performance.py`

Add methods for:

```python
def get_performance_by_regime(
    self,
    strategy_name: str,
    regime_filter: dict,
) -> StrategyPerformance:
    """
    Performance filtered by conditions.
    
    Examples:
    - HIGH liquidity markets only
    - Markets closing in 6-24 hours
    - Crypto category only
    - Low bot activity
    
    Reveals where strategy actually has edge vs where it doesn't.
    """

def get_edge_decay_rate(
    self,
    strategy_name: str,
    window_days: int = 90,
) -> float:
    """
    How fast is edge decaying?
    
    Compare recent performance (last 30 days) vs 
    longer-term (last 90 days).
    
    If edge decaying >50% = warning signal.
    """

def calculate_confidence_intervals(
    self,
    strategy_name: str,
    metric: str = "win_rate",
) -> Tuple[float, float, float]:
    """
    Bootstrap confidence intervals for key metrics.
    
    Returns (lower_5th, median, upper_95th).
    Use conservative estimate (lower bound) for bet sizing.
    """
```

### 4. Practical Bayesian Calibration

**NEW COMPONENT**: `src/polytrader/risk/polymarket/bayesian_edge_calibration.py`

```python
class BayesianEdgeCalibrator:
    """
    Bayesian shrinkage for edge estimates.
    
    Prevents overconfidence in strategies with limited track record.
    """
    
    def calibrate_with_prior(
        self,
        observed_edge: float,
        sample_size: int,
        prior_edge: float = 0.0,
        prior_strength: float = 20.0,
    ) -> CalibratedEdge:
        """
        Shrink observed edge toward prior.
        
        Formula: 
        calibrated = (observed * n + prior * strength) / (n + strength)
        
        Where:
        - n = sample_size (number of trades)
        - strength = prior_strength (equivalent sample size of prior)
        
        Example:
        - Observed edge: 8% after 10 trades
        - Prior edge: 0% with strength 20
        - Calibrated: (0.08*10 + 0*20)/(10+20) = 2.67%
        
        This prevents betting big on lucky streaks!
        """
    
    def estimate_uncertainty(
        self,
        sample_size: int,
        win_rate: float,
    ) -> float:
        """
        Estimate uncertainty in edge estimate.
        
        Use Wilson score interval or Beta distribution.
        
        Small samples = high uncertainty = reduce Kelly fraction.
        """
```

### 5. Data Requirements Analysis

**CRITICAL DECISION**: Do we need external data or is Polymarket data sufficient?

**Research Answer**: 
- **Market data is usually sufficient** for short-term trading (hours to days)
- **External data CAN help** but only if it provides marginal value AFTER costs
- **Keep it simple first** - most successful traders start with market data only

**Recommendation**:

```
TIER 1 (Essential - Polymarket data only):
├─ Current prices (bid/ask/mid)
├─ Order book depth
├─ Trading volume (24h)
├─ Historical prices
├─ Market metadata (category, time to close)
└─ Our strategy's historical performance

TIER 2 (Optional - Worth testing):
├─ Order flow imbalances (buy pressure vs sell pressure)
├─ Trade size distribution (are whales active?)
├─ Price momentum/volatility (short-term)
├─ Cross-market correlations (similar events)
└─ Liquidity changes over time

TIER 3 (Nice to have - Only if Tier 1+2 insufficient):
├─ News/social media sentiment (beware false signals)
├─ Polls/forecasts (already priced in?)
├─ Expert predictions (often no better than market)
└─ Fundamental data (elections, sports stats)

START WITH TIER 1 ONLY!
Add Tier 2/3 ONLY if you can prove marginal value in backtests.
```

**Key Insight**: "The market price IS the aggregated external data." Don't add complexity unless you can prove it helps.

### 6. Integration with Kelly Engine

**UPDATE**: `src/polytrader/risk/polymarket/kelly/engine.py`

Replace simple edge calculation with:

```python
# OLD (too simple):
edge = strategy_probability - market_price

# NEW (robust):
edge_estimate = self.edge_calculator.estimate_edge_with_uncertainty(
    strategy_name=strategy_name,
    strategy_probability=strategy_probability,
    market_price=market_price,
    context=EdgeContext(
        market=market,
        liquidity_tier=liquidity_tier,
        historical_performance=performance,
        regime=current_regime,
    ),
)

# Use conservative estimate (lower bound)
edge_conservative = edge_estimate.lower_bound_95pct

# Adjust Kelly for uncertainty
uncertainty_penalty = edge_estimate.confidence_width / edge_estimate.mean
kelly_fraction = kelly_fraction * (1 - uncertainty_penalty * 0.5)
```

## Technical Specifications

### Data Models

```python
@dataclass
class EdgeEstimate:
    """Edge estimate with uncertainty quantification."""
    
    # Point estimates
    raw_edge: float  # Before adjustments
    adjusted_edge: float  # After all adjustments
    
    # Uncertainty bounds (95% confidence interval)
    lower_bound_95pct: float
    upper_bound_95pct: float
    confidence_width: float  # upper - lower
    
    # Components
    cost_adjustment: Decimal  # How much costs reduce edge
    regime_adjustment: float  # How regime affects edge
    sample_adjustment: float  # Bayesian shrinkage factor
    
    # Metadata
    sample_size: int
    confidence_score: float  # 0.0 to 1.0
    warnings: list[str]

@dataclass
class CostBreakdown:
    """Breakdown of all execution costs."""
    
    spread_cost: Decimal  # Bid-ask spread
    slippage_cost: Decimal  # Price impact
    fee_cost: Decimal  # Platform fees
    opportunity_cost: Decimal  # Time cost
    total_cost: Decimal  # Sum of all
    
    cost_as_pct_of_edge: float  # Warning if >50%

@dataclass
class EdgeContext:
    """Context for edge estimation."""
    
    market: Market
    liquidity_tier: LiquidityTier
    historical_performance: Optional[StrategyPerformance]
    regime: MarketRegime
    recent_bot_activity: float  # 0.0 to 1.0
    time_to_close_hours: float
```

## Implementation Priority

**Phase 1 (Week 1): Core Robustness**
```
Day 1-2: Cost modeling (spread, slippage, fees)
Day 3-4: Bayesian calibration (shrinkage for small samples)
Day 5-6: Confidence intervals (uncertainty quantification)
Day 7: Integration with Kelly engine
```

**Phase 2 (Week 2): Regime & Monitoring**
```
Day 1-2: Regime-dependent edge estimation
Day 3-4: Historical performance by regime
Day 5-6: Edge decay detection
Day 7: Testing and validation
```

## What to AVOID (Too Academic / Not Practical)

**DON'T BUILD** (wastes time, doesn't improve results):

❌ **Complex ML models for probability estimation** - market prices already aggregate information; ML adds complexity without clear marginal value

❌ **Sophisticated time-series models (GARCH, HAR)** - useful for volatility forecasting in options, but prediction markets are different; overkill for our use case

❌ **Multi-factor regression models** - too many parameters = overfitting; simple is better

❌ **Elaborate Bayesian hierarchical models** - simple Beta-Binomial is sufficient; don't over-engineer

❌ **Real-time news sentiment analysis** - expensive, noisy, often already priced in; only consider if Tier 1 data proves insufficient

❌ **Cross-validation with 10+ folds** - walk-forward is sufficient and more realistic

**Key Principle**: "Complexity is the enemy of execution." - Keep it simple, make it robust, ship it fast.

## What to BUILD (Practical, High ROI)

✅ **Cost modeling** - costs are REAL and measurable; huge impact on realized edge

✅ **Bayesian shrinkage for small samples** - prevents catastrophic overbetting on lucky streaks

✅ **Fractional Kelly with uncertainty adjustment** - simple, effective, used by all pros

✅ **Regime-dependent edge** - edges vary by conditions; acknowledge this reality

✅ **Walk-forward testing** - simple, realistic, catches overfitting

✅ **Continuous monitoring** - markets change; adapt or die

✅ **Conservative estimates** - better to underbet real edge than overbet fake edge

## Success Metrics

### Validation Metrics:

1. **Calibration Score**: Do our edge estimates match realized results?
   - Track: estimated_edge vs realized_edge by strategy
   - Target: Within 20% on average (edges are noisy)

2. **Cost Accuracy**: Are our cost estimates realistic?
   - Track: estimated_costs vs actual_costs
   - Target: Within 10% (costs are more predictable)

3. **Drawdown Prevention**: Does conservative estimation prevent blowups?
   - Track: max_drawdown with new system vs old system
   - Target: 30%+ reduction in max drawdown

4. **Sharpe Improvement**: Better sizing = better risk-adjusted returns
   - Track: Sharpe ratio with new edge estimation
   - Target: 15%+ improvement (from better sizing, not more edge)

5. **False Positive Rate**: How often do we trade when we shouldn't?
   - Track: Trades where realized_edge < 0
   - Target: <30% (some losers are inevitable)

### Live Performance:

- Monitor edge estimation accuracy weekly
- Alert if calibration degrades (estimated vs realized diverges)
- Alert if costs exceed estimates by >20%
- Alert if edge decay rate >50%

## Key Decisions

**Q1: External data or Polymarket only?**
**A**: START with Polymarket data only (prices, volume, orderbook). This is 90% of the signal. Only add external data if you can prove marginal value in backtests. Most successful prediction market traders use market data only.

**Q2: How conservative should estimates be?**
**A**: Use lower bound of 95% confidence interval for bet sizing. Better to undersize with real edge than oversize with uncertain edge. Fractional Kelly (25-50%) provides additional buffer.

**Q3: How to handle strategies with <50 trades?**
**A**: Strong Bayesian shrinkage toward zero edge. Prior strength = 20 trades. Don't trust small samples. Use minimal Kelly fractions (<10%) until proven.

**Q4: What about regime changes?**
**A**: Track edge by regime (liquidity tier, time to close, category). Use regime-specific estimates. Don't assume edge is constant across all conditions.

**Q5: How often to recalibrate?**
**A**: Daily for cost estimates (orderbook changes). Weekly for strategy performance. Monthly for regime adjustments. Continuous for monitoring.

## Notes

**From Professional Traders**:
- "I'd rather have 80% confidence in a 3% edge than 50% confidence in a 10% edge." - Fractional Kelly with conservative estimates wins.
- "Costs kill more strategies than bad signals." - Obsess over execution costs.
- "Markets are smarter than you think." - Respect market prices; don't assume you have edge without proof.
- "Small edges + good sizing > big edges + bad sizing." - Sizing matters more than signal quality (within reason).

**From Options Traders**:
- "Implied volatility usually overstates realized, but not always." - Regime matters.
- "One tail event can wipe out years of premium collection." - Conservative sizing is survival.

**From Sports Bettors**:
- "The vig eats your lunch." - Costs are real; account for them.
- "Past performance predicts future performance, but with a big error bar." - Bayesian shrinkage.

**From Hedge Funds**:
- "We use quarter-Kelly, max." - Even with sophisticated models, they don't trust full Kelly.
- "When in doubt, size down." - Survival > optimization.

## Acceptance Criteria

- [ ] Enhanced EdgeCalculator with uncertainty quantification
- [ ] Cost modeling for all execution costs
- [ ] Bayesian calibration for small samples
- [ ] Regime-dependent edge estimation
- [ ] Integration with Kelly engine (use conservative estimates)
- [ ] Historical performance tracking by regime
- [ ] Edge decay detection
- [ ] Walk-forward backtests showing improved risk-adjusted returns
- [ ] Tests passing (unit + integration)
- [ ] Documentation complete
- [ ] Monitoring dashboards for edge calibration

**Priority**: Start immediately - edge estimation is foundational to everything else. Bad edge estimates = bad bet sizing = blown account.

---

## Appendix: Why Simple Often Beats Complex

**Example from Research**:

A study compared complex ML models vs simple "implied vol > realized vol" for options trading:
- Complex model: 58% win rate, but unpredictable costs, overfit to past
- Simple model: 54% win rate, but stable, robust to regime changes
- **Simple model outperformed in live trading** due to lower costs and consistency

**Lesson**: Sophistication ≠ Profitability. Robust simplicity > fragile complexity.

**For Polytrader**: Start simple, measure everything, add complexity ONLY when you can prove it helps. Most likely, simple will be sufficient.
