"""PolyTrader - Prediction market trading platform."""

from polytrader.core import (
    Balance,
    Market,
    Order,
    OrderBook,
    OrderSide,
    OrderStatus,
    OrderType,
    Position,
    Quote,
    Signal,
    Trade,
)
from polytrader.exchanges import Exchange, PaperExchange, PolymarketExchange
from polytrader.orchestrator import Orchestrator, OrchestratorConfig
from polytrader.risk import RiskLimits, RiskManager
from polytrader.strategies import (
    MeanReversionStrategy,
    MomentumStrategy,
    Strategy,
)
from polytrader.backtest import BacktestConfig, BacktestEngine, BacktestResult
from polytrader.data import SQLiteRepository

__version__ = "0.1.0"

__all__ = [
    # Version
    "__version__",
    # Core models
    "Balance",
    "Market",
    "Order",
    "OrderBook",
    "OrderSide",
    "OrderStatus",
    "OrderType",
    "Position",
    "Quote",
    "Signal",
    "Trade",
    # Exchanges
    "Exchange",
    "PaperExchange",
    "PolymarketExchange",
    # Orchestrator
    "Orchestrator",
    "OrchestratorConfig",
    # Risk
    "RiskLimits",
    "RiskManager",
    # Strategies
    "MeanReversionStrategy",
    "MomentumStrategy",
    "Strategy",
    # Backtest
    "BacktestConfig",
    "BacktestEngine",
    "BacktestResult",
    # Data
    "SQLiteRepository",
]
