# Strategy Development Agent Prompts

This directory contains prompts and guides for strategy development agents.

## Files

### Main Prompts

1. **`AGENT_STRATEGY_DEVELOPMENT.md`** - Complete prompt template for strategy development agents
   - Framework overview
   - Available data and tools
   - Development workflow
   - Best practices
   - Examples

2. **`AGENT_STRATEGY_DEVELOPMENT_TEMPLATE.md`** - Quick template to fill in for specific strategies
   - Copy and customize for each strategy
   - Includes placeholders for strategy-specific details

### Supporting Guides

3. **`AGENT_COORDINATION_GUIDE.md`** - How to coordinate with other agents
   - Dependency flagging process
   - Communication formats
   - Agent types and responsibilities
   - Examples of dependency flags

4. **`STRATEGY_AGENT_CHECKLIST.md`** - Completion checklist
   - Pre-implementation checklist
   - Implementation checklist
   - Testing checklist
   - Deployment readiness

5. **`STRATEGY_AGENT_QUICK_REFERENCE.md`** - Quick reference card
   - Essential imports
   - Code templates
   - Common patterns
   - Quick links

## Usage

### For Strategy Agents

1. **Start with**: `AGENT_STRATEGY_DEVELOPMENT.md` - Read the complete guide
2. **Customize**: `AGENT_STRATEGY_DEVELOPMENT_TEMPLATE.md` - Fill in your strategy details
3. **Reference**: `STRATEGY_AGENT_QUICK_REFERENCE.md` - Quick lookups while coding
4. **Coordinate**: `AGENT_COORDINATION_GUIDE.md` - Flag dependencies to other agents
5. **Verify**: `STRATEGY_AGENT_CHECKLIST.md` - Ensure completeness

### For Strategy Assignment

When assigning a strategy to an agent:

1. Copy `AGENT_STRATEGY_DEVELOPMENT_TEMPLATE.md`
2. Fill in strategy-specific details:
   - Strategy name and description
   - Trading approach
   - Market conditions
   - Expected edge
   - Risk profile
3. Provide the customized prompt to the agent

## Example Strategy Assignments

### Example 1: Liquidity Farming Strategy

```markdown
## Strategy Assignment

### Strategy Name
Liquidity Farming

### Strategy Description
Capture bid-ask spreads by providing liquidity in high-volume markets. Similar to market making - place limit orders inside the spread to capture the difference between bid and ask prices.

### Trading Approach
- Analyze orderbook to find markets with tight spreads and good liquidity
- Place limit orders inside the spread (buy at best_bid + small premium, sell at best_ask - small premium)
- Manage inventory to avoid excessive exposure
- Adjust orders as market moves

### Market Conditions
- High volume markets (> $100k daily volume)
- Tight spreads (< 2% spread)
- Good liquidity on both sides
- Active trading (frequent price updates)

### Expected Edge
- Capture spread difference (typically 0.5-2% per trade)
- High frequency opportunities
- Low directional risk (market neutral)

### Risk Profile
- Low to medium risk
- High frequency
- Requires active order management
```

### Example 2: Whale Following Strategy

```markdown
## Strategy Assignment

### Strategy Name
Whale Following

### Strategy Description
Track large orders and positions to identify "whale" activity and follow their trades. Assumes whales have better information or analysis.

### Trading Approach
- Monitor order flow for large orders (> threshold)
- Identify accounts with consistent profitable trading
- Follow their positions and trades
- Generate signals based on whale activity

### Market Conditions
- Markets with active large traders
- Sufficient order flow data
- Markets where insider information might exist

### Expected Edge
- Exploit information asymmetry
- Follow successful traders
- Early detection of market moves

### Risk Profile
- Medium risk
- Medium frequency
- Dependent on data availability
```

## Key Concepts

### Strategy Ownership
- Each agent **owns** their strategy end-to-end
- Responsible for implementation, testing, documentation
- Must flag dependencies to other agents
- Maintain strategy quality and performance

### Dependency Flagging
- Create `REQUIREMENTS.md` in strategy directory
- Clearly specify what's needed
- Indicate priority (High/Medium/Low)
- Flag to relevant agents (Data Engineering, Execution, etc.)

### Integration Points
- Strategies must work with `SignalEngine`
- Compatible with `SignalAggregator`
- Work with `SignalToOrderPipeline`
- Integrate with risk management

## Framework Capabilities

### Available Now
- ✅ Multi-outcome market analysis
- ✅ Extended indicator library (MACD, Stochastic, ADX, ATR, OBV, VWAP)
- ✅ Orderbook data (current and history)
- ✅ Cross-outcome analysis helpers
- ✅ State persistence for stateful strategies
- ✅ Market efficiency analysis

### Coming Soon (Flag if Needed)
- ⏳ Real-time WebSocket streaming
- ⏳ External data integration (news, social, on-chain)
- ⏳ Advanced orderbook analysis
- ⏳ Custom indicator registry

## Getting Started

1. **Read** `AGENT_STRATEGY_DEVELOPMENT.md` for complete framework understanding
2. **Customize** `AGENT_STRATEGY_DEVELOPMENT_TEMPLATE.md` with your strategy details
3. **Implement** your strategy following the template
4. **Test** using the checklist
5. **Flag** dependencies using the coordination guide
6. **Document** your strategy comprehensively

## Support

- Framework docs: `docs/STRATEGY_DEVELOPMENT.md`
- API reference: `docs/STRATEGY_FRAMEWORK_API.md`
- Quick start: `docs/STRATEGY_QUICKSTART.md`
- Examples: `src/polytrader/signals/polymarket/strategies/examples/`
