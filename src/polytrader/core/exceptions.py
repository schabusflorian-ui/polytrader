"""Domain-specific exceptions for PolyTrader."""


class PolyTraderError(Exception):
    """Base exception for all PolyTrader errors."""


class ExchangeError(PolyTraderError):
    """Error from exchange operations."""


class OrderError(PolyTraderError):
    """Error related to order operations."""


class InsufficientFundsError(OrderError):
    """Insufficient funds to place order."""


class InvalidOrderError(OrderError):
    """Order parameters are invalid."""


class OrderNotFoundError(OrderError):
    """Order not found."""


class RiskLimitError(PolyTraderError):
    """Risk limit exceeded."""


class PositionLimitError(RiskLimitError):
    """Position size limit exceeded."""


class DrawdownLimitError(RiskLimitError):
    """Maximum drawdown limit exceeded."""


class MarketError(PolyTraderError):
    """Error related to market operations."""


class MarketNotFoundError(MarketError):
    """Market not found."""


class MarketClosedError(MarketError):
    """Market is closed for trading."""


class DataError(PolyTraderError):
    """Error related to data operations."""


class ConfigError(PolyTraderError):
    """Configuration error."""
