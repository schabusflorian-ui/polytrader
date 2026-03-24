# Examples

Working code examples demonstrating polytrader's capabilities.

## Strategy & Signals

| Example | Description |
|---------|-------------|
| [signal_strategy_simple_demo.py](signal_strategy_simple_demo.py) | Basic signal generation and strategy setup |
| [signal_strategy_demo.py](signal_strategy_demo.py) | Advanced signal-to-strategy pipeline |
| [adaptive_strategy_example.py](adaptive_strategy_example.py) | Adaptive strategy with regime detection |
| [edge_estimation_examples.py](edge_estimation_examples.py) | Edge estimation and calibration |

## Portfolio & Risk

| Example | Description |
|---------|-------------|
| [portfolio_hrp_example.py](portfolio_hrp_example.py) | Hierarchical Risk Parity portfolio optimization |
| [arbitrage_cost_demo.py](arbitrage_cost_demo.py) | Arbitrage cost analysis |
| [cross_platform_arbitrage_demo.py](cross_platform_arbitrage_demo.py) | Cross-platform arbitrage detection |

## Data & Market Analysis

| Example | Description |
|---------|-------------|
| [historical_data_access.py](historical_data_access.py) | Accessing historical market data |
| [view_sample_data.py](view_sample_data.py) | Viewing market data samples |
| [microstructure_example.py](microstructure_example.py) | Market microstructure analysis |
| [keyword_extraction_demo.py](keyword_extraction_demo.py) | Market keyword extraction |

## Agent System

| Example | Description |
|---------|-------------|
| [create_and_monitor_agent.py](create_and_monitor_agent.py) | Creating and monitoring a trading agent |
| [agent12_ic_analysis_integration.py](agent12_ic_analysis_integration.py) | Information coefficient analysis |

## Alternative Data

| Example | Description |
|---------|-------------|
| [alternative_data_usage_examples.py](alternative_data_usage_examples.py) | Alternative data source integration |
| [demo_quality_system.py](demo_quality_system.py) | Data quality scoring system |

## Running Examples

```bash
# Ensure you have the package installed
pip install -e ".[dev]"

# Set up environment variables
cp .env.example .env

# Run an example
python examples/signal_strategy_simple_demo.py
```
