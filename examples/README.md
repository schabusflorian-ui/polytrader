# Examples

Working code examples demonstrating polytrader's capabilities. Each example is self-contained and can be run independently after installation.

## Strategy & Signals

| Example | What It Demonstrates |
|---------|---------------------|
| [signal_strategy_simple_demo.py](signal_strategy_simple_demo.py) | Three cross-platform arbitrage approaches — signal-only, hybrid, and true arbitrage — showing how to detect price discrepancies between Polymarket and Kalshi |
| [signal_strategy_demo.py](signal_strategy_demo.py) | Full signal-to-strategy pipeline using Kalshi signal detection and enhanced arbitrage signals with position sizing |
| [adaptive_strategy_example.py](adaptive_strategy_example.py) | How strategies adapt dynamically based on portfolio state feedback, allocation constraints, and regime changes |
| [edge_estimation_examples.py](edge_estimation_examples.py) | Edge estimation system for Kelly bet sizing — calculating expected edge with uncertainty bounds and calibration |

## Portfolio & Risk

| Example | What It Demonstrates |
|---------|---------------------|
| [portfolio_hrp_example.py](portfolio_hrp_example.py) | Hierarchical Risk Parity portfolio optimizer integrated with Kelly engine and risk management for diversified construction |
| [arbitrage_cost_demo.py](arbitrage_cost_demo.py) | Calculating arbitrage execution costs, profit requirements, and break-even analysis without full system dependencies |
| [cross_platform_arbitrage_demo.py](cross_platform_arbitrage_demo.py) | End-to-end cross-platform arbitrage — match markets between Polymarket and Kalshi, detect opportunities, generate signals |

## Data & Market Analysis

| Example | What It Demonstrates |
|---------|---------------------|
| [historical_data_access.py](historical_data_access.py) | Query and analyze 190K+ OHLCV bars across 11K+ markets — calculating indicators, filtering by time range, aggregating |
| [view_sample_data.py](view_sample_data.py) | Query and display alternative data from the database — news events, social sentiment, and market metadata |
| [microstructure_example.py](microstructure_example.py) | Orderbook microstructure strategies — imbalance reversion and informed flow following with real orderbook data |
| [keyword_extraction_demo.py](keyword_extraction_demo.py) | Extract keywords from market questions and match them to relevant news articles and social media content |

## Agent System

| Example | What It Demonstrates |
|---------|---------------------|
| [create_and_monitor_agent.py](create_and_monitor_agent.py) | Complete agent lifecycle — create an agent, register strategies, run in competition, monitor P&L, track promotion |
| [agent12_ic_analysis_integration.py](agent12_ic_analysis_integration.py) | Information Coefficient (IC) analysis integrated into trading loop — measure signal quality and dynamically select strategies |

## Alternative Data

| Example | What It Demonstrates |
|---------|---------------------|
| [alternative_data_usage_examples.py](alternative_data_usage_examples.py) | Using alternative data (news, social, on-chain) in strategy agents, signal fusion, risk management, and market analysis |
| [demo_quality_system.py](demo_quality_system.py) | Alternative data quality system — entity disambiguation, source credibility scoring, and data freshness gates |

## Running Examples

```bash
# Ensure you have the package installed
pip install -e ".[dev]"

# Set up environment variables (database URL, API keys)
cp .env.example .env

# Run any example
python examples/signal_strategy_simple_demo.py
```

Most examples require a running PostgreSQL database with market data. See [docs/guides/POSTGRESQL_SETUP.md](../docs/guides/POSTGRESQL_SETUP.md) for database setup and [docs/data/HISTORICAL_DATA_ACCESS_GUIDE.md](../docs/data/HISTORICAL_DATA_ACCESS_GUIDE.md) for data loading.
