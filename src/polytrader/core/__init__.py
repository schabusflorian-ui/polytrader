"""
Core domain models and shared types.

This package provides the fundamental building blocks for the polytrader system:
- Types and enumerations (OrderSide, OrderStatus, etc.)
- Exception hierarchy
- Domain models (OHLCVBar, Order, Position, Trade, Signal, Account)
"""

from polytrader.core.config import Settings, get_settings, reload_settings
from polytrader.core.logging import (
    get_logger,
    log_external_api_call,
    log_state_change,
    log_trading_decision,
    setup_logging,
)
from polytrader.core.exceptions import (
    BrokerConnectionError,
    BrokerTimeoutError,
    ConfigurationError,
    DataError,
    DataNotFoundError,
    DataQualityError,
    ExecutionError,
    InsufficientEquityError,
    OrderRejectedError,
    PolytraderError,
    RiskError,
    RiskLimitExceededError,
    SignalError,
    ValidationError,
)
from polytrader.core.models import (
    Account,
    OHLCVBar,
    Order,
    Position,
    Signal,
    Trade,
)
from polytrader.core.types import (
    OrderSide,
    OrderStatus,
    OrderType,
    PositionDirection,
    SignalDirection,
    Symbol,
    Timeframe,
)

__all__ = [
    # Configuration
    "Settings",
    "get_settings",
    "reload_settings",
    # Logging
    "setup_logging",
    "get_logger",
    "log_external_api_call",
    "log_trading_decision",
    "log_state_change",
    # Types
    "Symbol",
    "OrderSide",
    "OrderType",
    "OrderStatus",
    "PositionDirection",
    "SignalDirection",
    "Timeframe",
    # Exceptions
    "PolytraderError",
    "DataError",
    "DataNotFoundError",
    "DataQualityError",
    "SignalError",
    "RiskError",
    "RiskLimitExceededError",
    "InsufficientEquityError",
    "ExecutionError",
    "OrderRejectedError",
    "BrokerConnectionError",
    "BrokerTimeoutError",
    "ConfigurationError",
    "ValidationError",
    # Models
    "OHLCVBar",
    "Order",
    "Position",
    "Trade",
    "Signal",
    "Account",
]
