"""
Configuration management for polytrader.

Uses Pydantic Settings to load configuration from environment variables
with validation and sensible defaults for development.
"""

from __future__ import annotations

from decimal import Decimal
from typing import Literal

from pydantic import Field, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

from polytrader.core.exceptions import ConfigurationError


class Settings(BaseSettings):
    """Application settings loaded from environment variables.

    All settings can be overridden via environment variables.
    Use uppercase with underscores (e.g., DATABASE_URL, LOG_LEVEL).

    Example:
        ```python
        from polytrader.core.config import get_settings

        settings = get_settings()
        print(settings.database_url)
        ```
    """

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",  # Ignore extra env vars
    )

    # Database Configuration
    database_url: str = Field(
        default="postgresql://user:password@localhost:5432/polytrader",
        description="Database connection URL",
    )

    # Broker API Configuration
    broker_api_key: str = Field(
        default="",
        description="Broker API key",
    )
    broker_api_secret: str = Field(
        default="",
        description="Broker API secret",
    )
    broker_api_url: str = Field(
        default="",
        description="Broker API base URL",
    )

    # Data Provider Configuration
    data_provider_api_key: str = Field(
        default="",
        description="Data provider API key",
    )
    data_provider_api_url: str = Field(
        default="",
        description="Data provider API base URL",
    )

    # Application Settings
    log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"] = Field(
        default="INFO",
        description="Logging level",
    )
    environment: Literal["development", "staging", "production"] = Field(
        default="development",
        description="Application environment",
    )

    # Risk Management Settings
    max_position_size: Decimal = Field(
        default=Decimal("100000"),
        description="Maximum position size in base currency",
    )
    max_leverage: Decimal = Field(
        default=Decimal("1.0"),
        description="Maximum leverage (1.0 = no leverage)",
    )
    risk_per_trade: Decimal = Field(
        default=Decimal("0.02"),
        description="Risk per trade as decimal (0.02 = 2%)",
    )
    max_drawdown: Decimal = Field(
        default=Decimal("0.20"),
        description="Maximum drawdown threshold (0.20 = 20%)",
    )

    # Trading Settings
    default_timeframe: str = Field(
        default="1h",
        description="Default timeframe for data and signals",
    )
    enable_live_trading: bool = Field(
        default=False,
        description="Enable live trading (must be explicitly enabled)",
    )
    paper_trading: bool = Field(
        default=True,
        description="Use paper trading mode (simulated execution)",
    )

    # Performance Settings
    data_cache_enabled: bool = Field(
        default=True,
        description="Enable data caching",
    )
    cache_ttl_seconds: int = Field(
        default=300,
        description="Cache TTL in seconds",
    )

    # API Settings
    api_host: str = Field(
        default="127.0.0.1",
        description="API server host",
    )
    api_port: int = Field(
        default=8000,
        description="API server port",
    )
    api_reload: bool = Field(
        default=True,
        description="Enable auto-reload in development",
    )

    @field_validator("risk_per_trade", "max_drawdown")
    @classmethod
    def validate_risk_percentage(cls, v: Decimal) -> Decimal:
        """Validate risk percentages are in valid range [0, 1].

        Args:
            v: Risk percentage as decimal.

        Returns:
            Validated decimal.

        Raises:
            ConfigurationError: If value is outside [0, 1] range.
        """
        if v < Decimal("0") or v > Decimal("1"):
            raise ConfigurationError(
                f"Risk percentage must be between 0 and 1, got {v}",
                context={"field": "risk_per_trade", "value": str(v)},
            )
        return v

    @field_validator("max_leverage")
    @classmethod
    def validate_leverage(cls, v: Decimal) -> Decimal:
        """Validate leverage is >= 1.0.

        Args:
            v: Leverage value.

        Returns:
            Validated decimal.

        Raises:
            ConfigurationError: If leverage < 1.0.
        """
        if v < Decimal("1.0"):
            raise ConfigurationError(
                f"Leverage must be >= 1.0, got {v}",
                context={"field": "max_leverage", "value": str(v)},
            )
        return v

    @field_validator("max_position_size")
    @classmethod
    def validate_position_size(cls, v: Decimal) -> Decimal:
        """Validate position size is positive.

        Args:
            v: Position size.

        Returns:
            Validated decimal.

        Raises:
            ConfigurationError: If position size <= 0.
        """
        if v <= Decimal("0"):
            raise ConfigurationError(
                f"Max position size must be > 0, got {v}",
                context={"field": "max_position_size", "value": str(v)},
            )
        return v

    @field_validator("broker_api_key", "broker_api_secret")
    @classmethod
    def validate_broker_credentials(cls, v: str, info) -> str:
        """Validate broker credentials are provided when live trading is enabled.

        Note: This validation only runs if enable_live_trading is True.
        We can't check other fields in field_validator, so we do this in model_validator.
        """
        return v

    @model_validator(mode="after")
    def validate_settings(self) -> "Settings":
        """Validate settings after initialization."""
        # Validate broker credentials if live trading is enabled
        if self.enable_live_trading and not self.paper_trading:
            if not self.broker_api_key:
                raise ConfigurationError(
                    "broker_api_key is required when enable_live_trading=True and paper_trading=False",
                )
            if not self.broker_api_secret:
                raise ConfigurationError(
                    "broker_api_secret is required when enable_live_trading=True and paper_trading=False",
                )
            if not self.broker_api_url:
                raise ConfigurationError(
                    "broker_api_url is required when enable_live_trading=True and paper_trading=False",
                )

        return self

    def is_development(self) -> bool:
        """Check if running in development environment.

        Returns:
            True if environment is development.
        """
        return self.environment == "development"

    def is_production(self) -> bool:
        """Check if running in production environment.

        Returns:
            True if environment is production.
        """
        return self.environment == "production"

    def is_live_trading_enabled(self) -> bool:
        """Check if live trading is enabled.

        Returns:
            True if live trading is enabled and not in paper trading mode.
        """
        return self.enable_live_trading and not self.paper_trading

    def get_database_url_safe(self) -> str:
        """Get database URL with credentials masked for logging.

        Returns:
            Database URL with password masked.
        """
        # Simple masking: replace password in connection string
        if "@" in self.database_url and ":" in self.database_url.split("@")[0]:
            parts = self.database_url.split("@")
            if len(parts) == 2:
                user_pass = parts[0].split("://")[-1]
                if ":" in user_pass:
                    user = user_pass.split(":")[0]
                    masked = f"{self.database_url.split('://')[0]}://{user}:***@{parts[1]}"
                    return masked
        return self.database_url


# Global settings instance (lazy-loaded)
_settings: Settings | None = None


def get_settings() -> Settings:
    """Get or create the global settings instance.

    Settings are loaded once and cached. Subsequent calls return the same instance.

    Returns:
        Settings instance.

    Example:
        ```python
        from polytrader.core.config import get_settings

        settings = get_settings()
        if settings.is_development():
            print("Running in development mode")
        ```
    """
    global _settings
    if _settings is None:
        _settings = Settings()
    return _settings


def reload_settings() -> Settings:
    """Reload settings from environment (useful for testing).

    Returns:
        New Settings instance.
    """
    global _settings
    _settings = Settings()
    return _settings
