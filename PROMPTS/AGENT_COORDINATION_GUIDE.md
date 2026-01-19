# Agent Coordination Guide

## Overview

This guide explains how strategy development agents should coordinate with other agents in the system.

## Agent Types

### 1. Strategy Development Agents
- **Role**: Create and maintain trading strategies
- **Owns**: Strategy implementation, tests, documentation
- **Flags**: Data requirements, execution needs, framework enhancements

### 2. Data Engineering Agent
- **Role**: Data ingestion, storage, and availability
- **Provides**: Market data, OHLCV, orderbooks, external data integration
- **Receives**: Data requirements from strategy agents

### 3. Risk Management Agent
- **Role**: Risk limits, position sizing, exposure management
- **Provides**: Risk calculations, position size recommendations
- **Receives**: Custom risk requirements from strategy agents

### 4. Execution Agent
- **Role**: Order execution, broker integration
- **Provides**: Order placement, execution quality
- **Receives**: Special execution requirements (limit orders, TWAP, etc.)

### 5. Backtesting Agent
- **Role**: Historical strategy validation
- **Uses**: Strategies from StrategyRegistry
- **Needs**: Strategies registered with metadata

## Dependency Flagging Process

### Step 1: Identify Dependencies

Before implementing, identify:
- **Data Dependencies**: What data do you need?
- **External Services**: APIs, services, integrations
- **Framework Features**: Missing framework capabilities
- **Other Agents**: What do you need from other agents?

### Step 2: Create REQUIREMENTS.md

Create a `REQUIREMENTS.md` file in your strategy directory:

```markdown
# [Strategy Name] Requirements

## Data Requirements

### Required Data (Must Have)
- [ ] OHLCV data: 1-minute bars, 500 bars minimum
- [ ] Orderbook: Current snapshot with full depth
- [ ] All outcomes: For cross-outcome analysis

### Optional Data (Nice to Have)
- [ ] News sentiment: Real-time news sentiment scores
- [ ] Social media: Twitter/Reddit sentiment and volume
- [ ] Orderbook history: Last 20 snapshots for spread analysis

### External Data (Flag to Data Engineering Agent)
- [ ] **News API Integration**: Need real-time news sentiment for market category
  - Priority: High
  - Update frequency: Every 15 minutes
  - Format: `external_data["news_sentiment"]` with score (-1.0 to 1.0)
  - **Action**: Flag to Data Engineering Agent

- [ ] **Social Media API**: Need Twitter/Reddit sentiment
  - Priority: Medium
  - Update frequency: Real-time or every 15 minutes
  - Format: `external_data["social_sentiment"]` with score and volume
  - **Action**: Flag to Data Engineering Agent

## Framework Enhancements

### Missing Features
- [ ] **Real-time WebSocket Streaming**: Strategy needs real-time orderbook updates
  - Current: Polling-based orderbook snapshots
  - Needed: WebSocket stream for orderbook changes
  - **Action**: Flag to Framework/Infrastructure team

- [ ] **Advanced Orderbook Analysis**: Need orderbook depth metrics
  - Current: Basic orderbook snapshot
  - Needed: Depth analysis, large order detection
  - **Action**: Flag to Framework team or implement as helper utility

## Integration Requirements

### Execution Agent
- [ ] **Limit Order Support**: Strategy requires limit orders (not market orders)
  - Reason: Strategy places orders inside spread
  - **Action**: Verify Execution Agent supports limit orders

### Risk Agent
- [ ] **Custom Position Sizing**: Strategy uses custom position sizing logic
  - Reason: Strategy-specific risk calculation
  - **Action**: Coordinate with Risk Agent if needed

## Dependencies Summary

### High Priority (Blocking)
1. News API integration (Data Engineering Agent)
2. Limit order support verification (Execution Agent)

### Medium Priority (Enhancement)
1. Social media sentiment (Data Engineering Agent)
2. Real-time WebSocket streaming (Framework)

### Low Priority (Nice to Have)
1. Advanced orderbook analysis (Framework or self-implement)
```

### Step 3: Flag to Relevant Agents

**For Data Engineering Agent:**
```markdown
## Data Requirement: News Sentiment Integration

**Strategy**: [Your Strategy Name]
**Requester**: [Your Agent Name]
**Priority**: High / Medium / Low

**Requirement**:
- Real-time news sentiment scores for market categories
- Update frequency: Every 15 minutes
- Format: `market_data.external_data["news_sentiment"]`
- Score range: -1.0 (very negative) to 1.0 (very positive)

**Use Case**:
[Explain how your strategy uses this data]

**Blocking**: Yes / No
[If Yes, strategy cannot work without this data]
```

**For Execution Agent:**
```markdown
## Execution Requirement: Limit Order Support

**Strategy**: [Your Strategy Name]
**Requester**: [Your Agent Name]
**Priority**: High / Medium / Low

**Requirement**:
- Ability to place limit orders (not just market orders)
- Order cancellation and replacement
- Order status tracking

**Use Case**:
[Explain why your strategy needs this]

**Blocking**: Yes / No
```

**For Framework Team:**
```markdown
## Framework Enhancement: Real-time WebSocket Streaming

**Strategy**: [Your Strategy Name]
**Requester**: [Your Agent Name]
**Priority**: High / Medium / Low

**Enhancement**:
- Real-time orderbook updates via WebSocket
- Low-latency data streaming
- Event-driven orderbook updates

**Current Limitation**:
[What's missing now]

**Proposed Solution**:
[How this should work]

**Impact**:
[How many strategies would benefit]
```

## Communication Format

### Standard Dependency Flag

```markdown
# Dependency Flag: [Type] - [Brief Description]

**From**: [Strategy Name] Agent
**To**: [Target Agent/Team]
**Priority**: [High/Medium/Low]
**Blocking**: [Yes/No]

## Requirement
[Detailed description]

## Use Case
[How your strategy uses this]

## Current Workaround
[If any - how you're working around it now]

## Proposed Solution
[If you have ideas]

## Timeline
[When do you need this?]
```

## Dependency Tracking

### Create DEPENDENCIES.md in Project Root

Track all dependencies across agents:

```markdown
# Cross-Agent Dependencies

## Data Engineering Agent

### Pending Requests
- [ ] News sentiment API (from: Liquidity Farming Strategy)
- [ ] Social media sentiment (from: Sentiment Alpha Strategy)
- [ ] On-chain data (from: Whale Following Strategy)

## Execution Agent

### Pending Requests
- [ ] Limit order support verification (from: Liquidity Farming Strategy)
- [ ] Order cancellation API (from: Market Making Strategy)

## Framework

### Pending Enhancements
- [ ] Real-time WebSocket streaming (from: Multiple strategies)
- [ ] Advanced orderbook analysis (from: Liquidity Farming Strategy)
```

## Best Practices

### 1. Be Specific
- Don't say "I need data" - say "I need news sentiment scores updated every 15 minutes"
- Provide format specifications
- Include examples

### 2. Indicate Priority
- **High**: Strategy cannot work without this
- **Medium**: Strategy works but would be much better with this
- **Low**: Nice to have enhancement

### 3. Provide Context
- Explain why you need it
- Show how you'll use it
- Provide use cases

### 4. Propose Solutions
- If you have ideas, share them
- Suggest formats, APIs, approaches
- Help other agents understand requirements

### 5. Update Status
- Mark dependencies as resolved when done
- Update REQUIREMENTS.md as dependencies are met
- Communicate changes to dependent agents

## Example: Complete Dependency Flag

```markdown
# Dependency Flag: Data - News Sentiment Integration

**From**: Sentiment Alpha Strategy Agent
**To**: Data Engineering Agent
**Priority**: High
**Blocking**: Yes (strategy cannot function without sentiment data)

## Requirement

Real-time news sentiment scores for Polymarket markets, integrated into `MarketData.external_data["news_sentiment"]`.

**Specifications**:
- Update frequency: Every 15 minutes (or real-time if possible)
- Format: Dict with keys:
  - `score`: float (-1.0 to 1.0)
  - `volume`: int (number of articles)
  - `last_updated`: ISO 8601 timestamp
- Market-specific: Filtered by market category/keywords
- Source: News API (NewsAPI, Alpha Vantage, or similar)

## Use Case

The Sentiment Alpha Strategy:
1. Fetches news sentiment from `market_data.external_data["news_sentiment"]`
2. Compares sentiment score with market price
3. Detects mispricing when sentiment differs significantly from price
4. Generates signals based on sentiment-price divergence

**Example**:
```python
sentiment = market_data.external_data.get("news_sentiment")
if sentiment and sentiment["score"] > 0.7:
    # Positive sentiment, check if price reflects it
    if market_price < 0.6:
        # Mispricing detected - price too low
        generate_long_signal()
```

## Current Workaround

Strategy currently returns empty signals when sentiment data is unavailable. Strategy can be developed and tested with mock data, but cannot be deployed to production without real sentiment data.

## Proposed Solution

1. Integrate NewsAPI or Alpha Vantage News API
2. Create sentiment analysis pipeline (VADER, TextBlob, or ML model)
3. Store in `alt_data_cache` table (already created in migrations)
4. Load into `MarketData.external_data` in `SignalEngine._load_market_data()`

See `docs/ALT_DATA_AGENT_REQUIREMENTS.md` for complete specifications.

## Timeline

- **Desired**: Within 2 weeks
- **Blocking**: Yes - strategy cannot go to production without this
```

## Coordination Checklist

When flagging dependencies:

- [ ] Created REQUIREMENTS.md in strategy directory
- [ ] Documented all data requirements
- [ ] Flagged external data needs to Data Engineering Agent
- [ ] Flagged execution requirements to Execution Agent
- [ ] Flagged framework enhancements (if any)
- [ ] Indicated priority (High/Medium/Low)
- [ ] Specified if blocking or not
- [ ] Provided use cases and examples
- [ ] Updated project DEPENDENCIES.md (if exists)
- [ ] Communicated with relevant agents

## Getting Help

If unsure about:
- **What data is available**: Check `docs/STRATEGY_DEVELOPMENT.md`
- **How to flag dependencies**: Use this guide
- **Framework capabilities**: Check `docs/STRATEGY_FRAMEWORK_API.md`
- **Integration points**: Check `docs/STRATEGY_QUICKSTART.md`
