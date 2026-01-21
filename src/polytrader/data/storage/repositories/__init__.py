"""
Repository implementations for database operations.

This package provides repository classes organized by domain:
- Market/Outcome: MarketRepository, OutcomeRepository, OrderbookSnapshotRepository
- OHLCV: OHLCVBarRepository
- Trading: OrderRepository, PositionRepository, TradeRepository
- Signals: SignalRepository
- Strategy: StrategyPerformanceRepository, StrategyHealthRepository, etc.
- Account: AccountRepository, AccountTransactionRepository
"""

from polytrader.data.storage.repositories.account_repository import (
    AccountRepository,
    AccountTransactionRepository,
)
from polytrader.data.storage.repositories.market_repository import (
    MarketRepository,
    OutcomeRepository,
    OrderbookSnapshotRepository,
)
from polytrader.data.storage.repositories.ohlcv_repository import OHLCVBarRepository
from polytrader.data.storage.repositories.order_repository import OrderRepository
from polytrader.data.storage.repositories.position_repository import PositionRepository
from polytrader.data.storage.repositories.signal_repository import SignalRepository
from polytrader.data.storage.repositories.strategy_repository import (
    StrategyExecutionRepository,
    StrategyHealthRepository,
    StrategyPerformanceRepository,
    StrategyResultRepository,
    StrategyStateRepository,
)
from polytrader.data.storage.repositories.trade_repository import TradeRepository
from polytrader.data.storage.repositories.risk_control_repository import RiskControlRepository

# Import UMA repositories from repositories.py where they're defined
import sys
import importlib
_repositories_module = importlib.import_module("polytrader.data.storage.repositories.repositories")
UMADisputeRepository = getattr(_repositories_module, "UMADisputeRepository", None)
UMAVoterRepository = getattr(_repositories_module, "UMAVoterRepository", None)
ResolutionRiskRepository = getattr(_repositories_module, "ResolutionRiskRepository", None)

__all__ = [
    # Market/Outcome
    "MarketRepository",
    "OutcomeRepository",
    "OrderbookSnapshotRepository",
    # OHLCV
    "OHLCVBarRepository",
    # Trading
    "OrderRepository",
    "PositionRepository",
    "TradeRepository",
    # Signals
    "SignalRepository",
    # Strategy
    "StrategyPerformanceRepository",
    "StrategyHealthRepository",
    "StrategyResultRepository",
    "StrategyExecutionRepository",
    "StrategyStateRepository",
    # Account
    "AccountRepository",
    "AccountTransactionRepository",
    # Risk
    "RiskControlRepository",
    # UMA Resolution
    "UMADisputeRepository",
    "UMAVoterRepository",
    "ResolutionRiskRepository",
]
