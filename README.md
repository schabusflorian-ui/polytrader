# PolyTrader

Prediction market trading platform supporting Polymarket and other prediction market exchanges.

## Features

- **Multi-Exchange Support**: Unified interface for Polymarket and other prediction markets
- **Paper Trading**: Test strategies without risking real capital
- **Backtesting**: Historical simulation with realistic order fills
- **Risk Management**: Position limits, drawdown controls, and exposure management
- **Async Architecture**: Efficient handling of multiple markets and data feeds

## Installation

```bash
pip install -e ".[dev]"
```

## Quick Start

```python
import asyncio
from polytrader import Orchestrator, PaperExchange
from polytrader.strategies import MomentumStrategy

async def main():
    exchange = PaperExchange(initial_balance=10000)
    strategy = MomentumStrategy()
    orchestrator = Orchestrator(exchange=exchange, strategies=[strategy])
    await orchestrator.run()

asyncio.run(main())
```

## Documentation

- [CLAUDE.md](CLAUDE.md) - Working instructions
- [ARCHITECTURE.md](ARCHITECTURE.md) - Architecture decisions
- [CONVENTIONS.md](CONVENTIONS.md) - Code conventions

## License

MIT
