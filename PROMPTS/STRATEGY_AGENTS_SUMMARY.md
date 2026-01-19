# Strategy Development Agents - Summary

## Overview

This document summarizes the prompt system for strategy development agents working independently on trading strategies for Polymarket.

## Prompt Files Created

### 1. Main Prompt Template
**File**: `PROMPTS/AGENT_STRATEGY_DEVELOPMENT.md`

**Purpose**: Complete, comprehensive prompt for strategy development agents
- Framework overview and architecture
- Available data sources and tools
- Development workflow (5 steps)
- Best practices and patterns
- Integration requirements
- Examples and code templates

**Use When**: Assigning a strategy to an agent - provides complete context

### 2. Quick Template
**File**: `PROMPTS/AGENT_STRATEGY_DEVELOPMENT_TEMPLATE.md`

**Purpose**: Fill-in-the-blank template for specific strategies
- Placeholders for strategy description
- Quick customization guide
- Strategy-specific requirements section

**Use When**: Creating a new strategy assignment - copy and fill in details

### 3. Coordination Guide
**File**: `PROMPTS/AGENT_COORDINATION_GUIDE.md`

**Purpose**: How agents coordinate and flag dependencies
- Dependency flagging process
- Communication formats
- Agent types and responsibilities
- Examples of dependency flags

**Use When**: Agent needs to request data/features from other agents

### 4. Completion Checklist
**File**: `PROMPTS/STRATEGY_AGENT_CHECKLIST.md`

**Purpose**: Comprehensive checklist for strategy completion
- Pre-implementation checklist
- Implementation checklist
- Testing checklist
- Deployment readiness

**Use When**: Verifying strategy is complete and ready

### 5. Quick Reference
**File**: `PROMPTS/STRATEGY_AGENT_QUICK_REFERENCE.md`

**Purpose**: Quick lookup for common patterns
- Essential imports
- Code templates
- Common patterns
- Quick links

**Use When**: Quick lookups while coding

### 6. README
**File**: `PROMPTS/README.md`

**Purpose**: Index and usage guide
- File descriptions
- Usage instructions
- Example strategy assignments
- Getting started guide

## How to Use

### For Strategy Assignment

1. **Copy the template**: `AGENT_STRATEGY_DEVELOPMENT_TEMPLATE.md`
2. **Fill in strategy details**:
   - Strategy name and description
   - Trading approach
   - Market conditions
   - Expected edge
   - Risk profile
3. **Provide to agent**: Give the customized prompt to the strategy agent

### For Strategy Agents

1. **Read main prompt**: `AGENT_STRATEGY_DEVELOPMENT.md` - Understand framework
2. **Use quick reference**: `STRATEGY_AGENT_QUICK_REFERENCE.md` - While coding
3. **Flag dependencies**: `AGENT_COORDINATION_GUIDE.md` - Request data/features
4. **Verify completion**: `STRATEGY_AGENT_CHECKLIST.md` - Before handoff

## Key Features of the Prompt System

### 1. Independence
- Agents work independently
- Own their strategies end-to-end
- Clear ownership boundaries

### 2. Dependency Management
- Clear process for flagging requirements
- Standardized communication formats
- Priority indication (High/Medium/Low)
- Blocking vs non-blocking dependencies

### 3. Framework Understanding
- Complete overview of available tools
- Data sources documented
- Integration points explained
- Examples provided

### 4. Quality Assurance
- Comprehensive checklist
- Testing requirements
- Validation steps
- Documentation requirements

### 5. Coordination
- Clear agent responsibilities
- Communication formats
- Dependency tracking
- Status updates

## Framework Capabilities Documented

### Available Data
- OHLCV data (configurable timeframe/limit)
- Orderbook data (current and history)
- All outcomes (cross-outcome analysis)
- Pre-computed indicators (RSI, MACD, BB, etc.)
- Extended indicator library
- Helper utilities (margin, arbitrage, correlation)

### Integration Points
- SignalEngine (signal generation)
- SignalAggregator (signal combination)
- SignalToOrderPipeline (order creation)
- PolymarketRiskManager (risk management)
- StrategyRegistry (discovery and instantiation)

### State Management
- State persistence for stateful strategies
- StrategyStateManager for save/load
- Automatic database persistence

## Example Strategy Assignments

The prompts include examples for:
- Liquidity Farming Strategy
- Whale Following Strategy
- Volatility Trading Strategy
- Sentiment Alpha Strategy
- Clear Win Low Margin Strategy

## Success Metrics

A strategy agent is successful when:
1. ✅ Strategy implemented and working
2. ✅ Registered and discoverable
3. ✅ Tested and validated
4. ✅ Documented comprehensively
5. ✅ Dependencies flagged clearly
6. ✅ Integrated with framework
7. ✅ Ready for backtesting/deployment

## Next Steps

1. **Customize prompts** for each strategy assignment
2. **Assign to agents** with strategy descriptions
3. **Monitor progress** using checklists
4. **Coordinate dependencies** using coordination guide
5. **Review and deploy** completed strategies

## Support Resources

- Framework docs: `docs/STRATEGY_DEVELOPMENT.md`
- API reference: `docs/STRATEGY_FRAMEWORK_API.md`
- Quick start: `docs/STRATEGY_QUICKSTART.md`
- Examples: `src/polytrader/signals/polymarket/strategies/examples/`
- Alt data requirements: `docs/ALT_DATA_AGENT_REQUIREMENTS.md`
