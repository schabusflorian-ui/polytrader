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
from polytrader.data.storage.repositories.alert_repository import AlertRepository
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
from polytrader.data.storage.repositories.backtest_repository import BacktestResultRepository
from polytrader.data.storage.repositories.uma_repository import (
    UMADisputeRepository,
    UMAVoterRepository,
    ResolutionRiskRepository,
)
from polytrader.data.storage.repositories.factor_repository import FactorRepository
from polytrader.data.storage.repositories.cached_factor_repository import (
    CachedFactorRepository,
    get_factor_cache_stats,
)
from polytrader.data.storage.repositories.system_state_repository import SystemStateRepository
from polytrader.data.storage.repositories.intelligence_repository import (
    IntelligenceRepository,
    TradingOpportunityRepository,
)

__all__ = [
    # Alerts
    "AlertRepository",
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
    # System
    "SystemStateRepository",
    # UMA Resolution
    "UMADisputeRepository",
    "UMAVoterRepository",
    "ResolutionRiskRepository",
    # Backtesting
    "BacktestResultRepository",
    # Factors
    "FactorRepository",
    "CachedFactorRepository",
    "get_factor_cache_stats",
    # Intelligence
    "IntelligenceRepository",
    "TradingOpportunityRepository",
]
