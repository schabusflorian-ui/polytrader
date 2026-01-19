# Strategy Portfolio Context - Integration Guide

**Feature**: Portfolio State Awareness & Allocation Feedback for Strategies  
**Status**: ✅ Implemented  
**Date**: 2026-01-17

---

## Overview

This enhancement allows strategies to:
1. **See portfolio state** when generating signals
2. **Self-regulate** based on category exposure
3. **Get feedback** about how their signals were allocated
4. **Adapt thresholds** based on allocation patterns

---

## Key Components

### 1. `PortfolioState`

Provides strategies with visibility into current portfolio:

```python
from polytrader.portfolio import PortfolioState, get_portfolio_state_from_positions

# Get current portfolio state
portfolio_state = get_portfolio_state_from_positions(
    positions=current_positions,
    category_limits={'politics': 0.40, 'crypto': 0.35},
)

# Check category status
if portfolio_state.is_category_near_limit('politics', threshold=0.9):
    # Politics at 90% of limit, be careful
    pass

# Get available room
room = portfolio_state.category_room_available('crypto')  # e.g., 0.15 (15%)
```

### 2. `AllocationFeedback`

Tracks how signals were allocated (HRP vs Kelly constraints):

```python
from polytrader.portfolio import AllocationFeedback

# Feedback shows:
# - Was signal allocated?
# - How much was reduced?
# - Was HRP the constraint? Or Kelly?
# - Why was it constrained?
```

### 3. `StrategyFeedbackManager`

Aggregates feedback and enables adaptive behavior:

```python
from polytrader.portfolio import feedback_manager

# Get feedback for strategy
feedback = feedback_manager.get_strategy_feedback('momentum_strategy')

# Shows:
# - allocation_rate: What % of signals get allocated?
# - hrp_constraint_rate: How often HRP constrains?
# - kelly_constraint_rate: How often Kelly constrains?
# - category_allocation_rates: Which categories get allocated?
# - top_constraint_reasons: Why signals rejected?
```

---

## How Strategies Use This

### Pattern 1: Portfolio-Aware Signal Generation

```python
class PortfolioAwareStrategy:
    def generate_signal(self, market, context, portfolio_state=None):
        # Check portfolio state before generating signal
        if portfolio_state:
            # Skip if category near limit
            if portfolio_state.is_category_near_limit(market.category, 0.90):
                return None  # Don't waste compute
            
            # Adjust confidence based on exposure
            base_confidence = 0.75
            exposure = portfolio_state.category_exposure.get(market.category, 0.0)
            
            if exposure > 0.30:
                # High exposure, reduce confidence
                confidence = base_confidence * 0.85
            else:
                # Low exposure, maintain confidence
                confidence = base_confidence
        
        # Generate signal with adjusted confidence
        return Signal(confidence=confidence, ...)
```

### Pattern 2: Adaptive Threshold Adjustment

```python
class AdaptiveStrategy:
    def __init__(self):
        self.base_threshold = 0.6
        self.threshold = 0.6
    
    def update_from_feedback(self):
        """Called daily to adapt strategy."""
        feedback = feedback_manager.get_strategy_feedback(self.name)
        
        # If most signals rejected by HRP (crowded categories)
        if feedback['hrp_constraint_rate'] > 0.70:
            # Increase threshold (be more selective)
            self.threshold = self.base_threshold * 1.2
            logger.info("increased_selectivity_due_to_hrp_constraints")
        
        # If most signals accepted
        elif feedback['allocation_rate'] > 0.80:
            # Decrease threshold (can be more aggressive)
            self.threshold = self.base_threshold * 0.9
            logger.info("decreased_selectivity_high_allocation_rate")
```

### Pattern 3: Category-Specific Adaptation

```python
class CategoryAdaptiveStrategy:
    def __init__(self):
        self.category_thresholds = {
            'politics': 0.6,
            'crypto': 0.6,
            'sports': 0.6,
        }
    
    def update_from_feedback(self):
        feedback = feedback_manager.get_strategy_feedback(self.name)
        
        # Adjust per category
        for category, rate in feedback['category_allocation_rates'].items():
            if rate < 0.30:
                # Low allocation in this category (crowded)
                self.category_thresholds[category] *= 1.3  # Be more selective
            elif rate > 0.80:
                # High allocation in this category (uncrowded)
                self.category_thresholds[category] *= 0.9  # Be more aggressive
```

---

## Integration with Trade Planner

The HRP Trade Planner automatically provides portfolio state to strategies:

```python
# In HRPTradePlanner (already implemented)
portfolio_state = get_portfolio_state_from_positions(
    positions=current_positions,
    category_limits=self.category_filter.max_category_exposure,
)

# Pass to signal generator
signals = signal_generator.generate_signals(
    markets=markets,
    portfolio_state=portfolio_state,  # Strategies can use this
)

# After allocation, record feedback
for signal, allocation in zip(signals, allocations):
    feedback_manager.record_allocation(
        strategy_name=signal.strategy_name,
        signal=signal,
        allocation=allocation,
        constraint_reason=determine_constraint_reason(signal, allocation),
    )
```

---

## Benefits

### 1. Self-Regulation
Strategies automatically avoid generating signals in crowded categories, saving compute time.

### 2. Adaptive Behavior
Strategies learn which types of signals get allocated and adapt accordingly.

### 3. Better Resource Allocation
Don't waste time analyzing markets that won't be traded.

### 4. Improved Portfolio Balance
Strategies naturally diversify across categories to get more allocation.

### 5. Continuous Improvement
System self-optimizes over time without manual tuning.

---

## Example: Complete Flow

```python
# Day 1: Strategy generates signals
strategy = AdaptiveMomentumStrategy()
portfolio_state = get_portfolio_state_from_positions(positions)

signal = strategy.generate_signal(
    market=market,
    context=context,
    portfolio_state=portfolio_state,  # Strategy sees portfolio
)

# If politics at 38% (near 40% limit), strategy:
# - Reduces confidence for politics signals
# - Or skips politics markets entirely

# HRP allocates
allocation = hrp_planner.optimize_portfolio(signals)

# Record feedback
feedback_manager.record_allocation(
    strategy_name='adaptive_momentum',
    signal=signal,
    allocation=allocation,
    constraint_reason='hrp_politics_category_limit',
)

# Day 2: Strategy adapts (called daily)
strategy.update_from_feedback()

# Sees: "Politics signals constrained 80% of time"
# Adapts: "Increase threshold for politics by 30%"
#         "Decrease threshold for uncrowded categories by 10%"

# Day 3+: Strategy naturally shifts to uncrowded opportunities
# Result: Better allocation rate, better capital efficiency
```

---

## Configuration

Enable portfolio context in strategies:

```python
# In strategy implementation
class MyStrategy:
    def __init__(self, use_portfolio_context=True):
        self.use_portfolio_context = use_portfolio_context
    
    def generate_signal(self, market, context, portfolio_state=None):
        if self.use_portfolio_context and portfolio_state:
            # Use portfolio awareness
            pass
        else:
            # Original behavior (backward compatible)
            pass
```

---

## Monitoring

Track strategy adaptation:

```python
# Daily metrics
for strategy in active_strategies:
    feedback = feedback_manager.get_strategy_feedback(strategy.name)
    
    metrics.gauge(
        'strategy.allocation_rate',
        feedback['allocation_rate'],
        tags={'strategy': strategy.name},
    )
    
    metrics.gauge(
        'strategy.hrp_constraint_rate',
        feedback['hrp_constraint_rate'],
        tags={'strategy': strategy.name},
    )
```

---

## Summary

**What**: Strategies get portfolio visibility and allocation feedback  
**Why**: Enable adaptive behavior and self-regulation  
**How**: `PortfolioState` + `StrategyFeedbackManager`  
**Result**: Strategies naturally find uncrowded opportunities  

**Status**: ✅ Implemented and ready to use

**Example**: See `examples/adaptive_strategy_example.py`

---

**This completes the strategy-portfolio integration!**
