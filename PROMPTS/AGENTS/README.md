# Competitive Agent System

## Overview

10 specialized trading agents compete in a performance-based competition. Each agent develops multiple substrategies, backtests on historical data, and competes for capital allocation based on risk-adjusted returns.

## Competition Framework

See `COMPETITION_FRAMEWORK.md` for complete rules, metrics, and rewards.

## The 10 Agents

### Agent 01: Value Hunter
**Specialization**: Value-based trading strategies
**Substrategies**:
- Value-Based Market Selection
- Clear Win Detection
- Value Research
- Sharp Betting
- Small Bankroll Optimization

**Key Edge**: Fundamental mispricing, research-based alpha
**Best For**: Markets with researchable fundamentals

### Agent 02: Sentiment Trader
**Specialization**: Sentiment-based trading
**Substrategies**:
- Sentiment-Based Trading
- Contrarian Reversal
- Mean Reversion/Reversal
- Volatility Mispricing

**Key Edge**: Crowd psychology, sentiment extremes
**Best For**: Sentiment-driven markets, high volatility

### Agent 03: Arbitrage Specialist
**Specialization**: All arbitrage types
**Substrategies**:
- Statistical Arbitrage
- Cross-Market Arbitrage
- Temporal Arbitrage
- Oracle Arbitrage
- Semantic Arbitrage

**Key Edge**: Risk-free/low-risk profits, market inefficiencies
**Best For**: Markets with price discrepancies

### Agent 04: Information Edge
**Specialization**: Information asymmetry
**Substrategies**:
- Information Asymmetry Detection
- Whale Following
- Information Flow Analysis
- Predictive Order Flow

**Key Edge**: Early information detection, order flow alpha
**Best For**: Markets with information asymmetry

### Agent 05: Timing Master
**Specialization**: Event-driven and timing
**Substrategies**:
- Event-Driven/Time-Decay
- Temporal Pattern Recognition
- Time-Based Entry/Exit

**Key Edge**: Optimal timing, time-decay exploitation
**Best For**: Markets approaching resolution

### Agent 06: Market Maker
**Specialization**: Liquidity provision and market making
**Substrategies**:
- High-Frequency Market Making
- Liquidity Farming
- Bonding Strategy
- Order Flow Alpha

**Key Edge**: Spread capture, liquidity provision
**Best For**: High volume, tight spreads

### Agent 07: ML Strategist
**Specialization**: Machine learning and AI
**Substrategies**:
- Distribution-Based Forecasting
- Ensemble Learning
- Semantic Market Clustering
- Temporal Pattern Recognition (ML)

**Key Edge**: Pattern recognition, adaptive learning
**Best For**: Markets with historical patterns

### Agent 08: Universa Tail Risk
**Specialization**: Tail risk and optionality (Spitznagel/Taleb)
**Substrategies**:
- Tail Risk Optionality
- Black Swan Capture
- Anti-Fragility Trading
- Tail Hedging
- Barbell Strategy
- Volatility Exploitation

**Key Edge**: Asymmetric payoffs, tail risk protection
**Best For**: Markets with high tail risk

### Agent 09: Systematic Portfolio
**Specialization**: Portfolio-level strategies
**Substrategies**:
- Systematic Risk Parity
- Online Portfolio Selection
- Regime-Adaptive Strategy
- Thorp Quantitative

**Key Edge**: Diversification, systematic approach
**Best For**: Diversified portfolios, multiple markets

### Agent 10: Technical Execution
**Specialization**: Technical edge and execution
**Substrategies**:
- High-Frequency Technical
- Low Latency Execution
- Technical Pattern Recognition
- Infrastructure Advantage

**Key Edge**: Speed, technical infrastructure
**Best For**: High-frequency opportunities

## Performance Metrics

All agents evaluated on:
- **Sharpe Ratio** (40% weight)
- **Maximum Drawdown** (20% weight)
- **Alpha** (20% weight)
- **Win Rate** (10% weight)
- **Profit Factor** (10% weight)

## Reward Structure

- **Top 3**: 30% capital allocation
- **Rank 4-6**: 20% capital allocation
- **Rank 7-9**: 10% capital allocation
- **Bottom 1**: 5% capital allocation + elimination risk

## Key Features

### Evolutionary Selection
- All strategies backtested on historical data
- Underperformers eliminated or revised
- Top performers get more capital
- Continuous improvement cycle

### Substrategy Development
- Each agent can develop multiple substrategies
- A/B test different approaches
- Eliminate weak substrategies
- Focus on winners

### Competition
- Agents compete for capital allocation
- Performance determines rewards
- Transparent metrics
- Fair competition rules

## Getting Started

1. Read `COMPETITION_FRAMEWORK.md` for rules
2. Read your agent's specific prompt
3. Develop and backtest substrategies
4. Compete for top performance
5. Evolve based on results

## Agent Prompts

- `AGENT_01_value_hunter.md`
- `AGENT_02_sentiment_trader.md`
- `AGENT_03_arbitrage_specialist.md`
- `AGENT_04_information_edge.md`
- `AGENT_05_timing_master.md`
- `AGENT_06_market_maker.md`
- `AGENT_07_ml_strategist.md`
- `AGENT_08_universa_tail_risk.md`
- `AGENT_09_systematic_portfolio.md`
- `AGENT_10_technical_execution.md`

## Reference Documentation

- Competition Framework: `COMPETITION_FRAMEWORK.md`
- Strategy Development: `../AGENT_STRATEGY_DEVELOPMENT.md`
- Backtesting Guide: `../../docs/BACKTEST_CLI_USAGE.md`
