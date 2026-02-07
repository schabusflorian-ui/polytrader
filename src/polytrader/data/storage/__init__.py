"""
Database storage layer for polytrader.

Provides SQLAlchemy models and repository pattern for database operations.
"""

from polytrader.data.storage.database import Database, get_database
from polytrader.data.storage.models import (
    AccountModel,
    AccountTransactionModel,
    AlertModel,
    MarketModel,
    OHLCVBarModel,
    OrderModel,
    OrderbookSnapshotModel,
    OutcomeModel,
    PositionModel,
    SignalModel,
    StrategyExecutionModel,
    StrategyHealthModel,
    StrategyPerformanceModel,
    StrategyResultModel,
    StrategyStateModel,
    TradeModel,
)
from polytrader.data.storage.trader_models import (
    CrossMarketCorrelationModel,
    MarketFlowMetricsModel,
    MarketSuccessMetricsModel,
    TraderMarketActivityModel,
    TraderProfileModel,
    WhaleAlertModel,
)
from polytrader.data.storage.factor_models import (
    DailyFactorReturnModel,
    MarketFactorExposureModel,
    MarketFactorScoreModel,
    PortfolioFactorExposureModel,
)
from polytrader.data.storage.ic_models import (
    StrategyICDecayModel,
    StrategyICMetricModel,
)
from polytrader.data.storage.backtest_models import (
    BacktestResultModel,
    BacktestResultTradeModel,
)
from polytrader.data.storage.models import RiskControlModel, StrategyMarketAffinityModel
# OutcomeStore import removed to avoid circular dependency
# Import directly from outcome_store module where needed:
# from polytrader.data.storage.outcome_store import OutcomeStore
from polytrader.data.storage.repositories import (
    AccountRepository,
    AccountTransactionRepository,
    BacktestResultRepository,
    MarketRepository,
    OHLCVBarRepository,
    OrderRepository,
    OrderbookSnapshotRepository,
    OutcomeRepository,
    PositionRepository,
    ResolutionRiskRepository,
    RiskControlRepository,
    SignalRepository,
    StrategyExecutionRepository,
    StrategyHealthRepository,
    StrategyPerformanceRepository,
    StrategyResultRepository,
    StrategyStateRepository,
    TradeRepository,
    UMADisputeRepository,
    UMAVoterRepository,
)
from polytrader.data.storage.repositories.trader_repository import TraderRepository
from polytrader.data.storage.repositories.factor_repository import FactorRepository
from polytrader.data.storage.repositories.ic_repository import ICRepository

__all__ = [
    # Core
    "Database",
    "get_database",
    # Models - Core
    "AccountModel",
    "AccountTransactionModel",
    "AlertModel",
    "MarketModel",
    "OutcomeModel",
    "OrderbookSnapshotModel",
    "OHLCVBarModel",
    "OrderModel",
    "PositionModel",
    "TradeModel",
    "SignalModel",
    "StrategyPerformanceModel",
    "StrategyHealthModel",
    "StrategyResultModel",
    "StrategyExecutionModel",
    "StrategyStateModel",
    "RiskControlModel",
    "StrategyMarketAffinityModel",
    # Models - Trader Analysis
    "TraderProfileModel",
    "TraderMarketActivityModel",
    "MarketSuccessMetricsModel",
    "MarketFlowMetricsModel",
    "CrossMarketCorrelationModel",
    "WhaleAlertModel",
    # Models - Factor Analysis
    "MarketFactorScoreModel",
    "DailyFactorReturnModel",
    "PortfolioFactorExposureModel",
    "MarketFactorExposureModel",
    # Models - IC Metrics
    "StrategyICMetricModel",
    "StrategyICDecayModel",
    # Models - Backtest
    "BacktestResultModel",
    "BacktestResultTradeModel",
    # Repositories - Core
    "AccountRepository",
    "AccountTransactionRepository",
    "RiskControlRepository",
    "MarketRepository",
    "OutcomeRepository",
    "OrderbookSnapshotRepository",
    "OHLCVBarRepository",
    "OrderRepository",
    "PositionRepository",
    "TradeRepository",
    "SignalRepository",
    "StrategyPerformanceRepository",
    "StrategyHealthRepository",
    "StrategyResultRepository",
    "StrategyExecutionRepository",
    "StrategyStateRepository",
    # Repositories - Analysis
    "TraderRepository",
    "FactorRepository",
    "ICRepository",
    # Repositories - Backtest
    "BacktestResultRepository",
    # Repositories - UMA
    "UMADisputeRepository",
    "UMAVoterRepository",
    "ResolutionRiskRepository",
]
