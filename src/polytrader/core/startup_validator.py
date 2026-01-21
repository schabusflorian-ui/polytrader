"""
Startup configuration validation.

Validates system configuration on startup to catch issues early.
"""

from __future__ import annotations

import os
from decimal import Decimal
from pathlib import Path
from typing import Optional

from polytrader.core.config import get_settings
from polytrader.core.logging import get_logger

logger = get_logger(__name__)


class StartupValidator:
    """Validates system configuration on startup.
    
    Performs comprehensive checks to ensure the system is properly
    configured before starting.
    
    Example:
        ```python
        validator = StartupValidator()
        errors = await validator.validate_all()
        if errors:
            logger.error("startup_validation_failed", errors=errors)
            sys.exit(1)
        ```
    """

    def __init__(self):
        """Initialize startup validator."""
        self.settings = get_settings()
        self.errors: list[str] = []
        self.warnings: list[str] = []

    async def validate_all(self) -> list[str]:
        """Run all validation checks.

        Returns:
            List of error messages (empty if all checks pass).
        """
        logger.info("startup_validation_begin")
        
        self._validate_database()
        self._validate_api_credentials()
        self._validate_risk_limits()
        self._validate_file_system()
        self._validate_environment()
        
        if self.warnings:
            logger.warning("startup_validation_warnings", warnings=self.warnings)
        
        if self.errors:
            logger.error("startup_validation_failed", errors=self.errors)
        else:
            logger.info("startup_validation_passed")
        
        return self.errors

    def _validate_database(self) -> None:
        """Validate database configuration."""
        if not self.settings.database_url:
            self.errors.append("DATABASE_URL not set")
            return
        
        # Check database URL format
        url_lower = self.settings.database_url.lower()
        if not any(db in url_lower for db in ["postgresql", "postgres", "sqlite"]):
            self.errors.append(
                f"DATABASE_URL appears invalid: {self.settings.database_url}"
            )
        
        # Warn on SQLite for production
        if "sqlite" in url_lower and self.settings.environment == "production":
            self.warnings.append(
                "Using SQLite in production - consider PostgreSQL for better performance"
            )

    def _validate_api_credentials(self) -> None:
        """Validate API credentials."""
        # Only require credentials for live trading
        if not self.settings.enable_live_trading:
            return
        
        if not self.settings.broker_api_key:
            self.errors.append("BROKER_API_KEY required for live trading")
        
        if not self.settings.broker_api_secret:
            self.errors.append("BROKER_API_SECRET required for live trading")
        
        if not self.settings.broker_api_passphrase:
            self.errors.append("BROKER_API_PASSPHRASE required for live trading")

    def _validate_risk_limits(self) -> None:
        """Validate risk management configuration."""
        # Check leverage
        if self.settings.max_leverage > Decimal("10"):
            self.warnings.append(
                f"Max leverage is high: {self.settings.max_leverage} "
                "(consider lower for safety)"
            )
        
        # Check position size
        if self.settings.max_position_size > Decimal("100000"):
            self.warnings.append(
                f"Max position size is high: ${self.settings.max_position_size} "
                "(consider lower for testing)"
            )
        
        # Check risk per trade
        if self.settings.risk_per_trade > Decimal("0.05"):
            self.warnings.append(
                f"Risk per trade is high: {self.settings.risk_per_trade * 100}% "
                "(consider lower value)"
            )
        
        # Check drawdown limits
        if self.settings.portfolio_max_drawdown_pct > 0.50:
            self.warnings.append(
                f"Portfolio max drawdown is high: {self.settings.portfolio_max_drawdown_pct * 100}%"
            )

    def _validate_file_system(self) -> None:
        """Validate file system access."""
        # Check required directories exist or can be created
        directories = []
        
        # Add common directories (these may not be in settings)
        for dir_path in ["logs", "data", ".cache"]:
            if not os.path.exists(dir_path):
                try:
                    os.makedirs(dir_path, exist_ok=True)
                    logger.info("created_directory", path=dir_path)
                except Exception as e:
                    self.errors.append(f"Cannot create directory {dir_path}: {e}")

    def _validate_environment(self) -> None:
        """Validate environment configuration."""
        # Warn about production environment
        if self.settings.environment == "production":
            self.warnings.append(
                "Running in PRODUCTION environment - ensure this is intentional"
            )
        
        # Check log level
        if self.settings.log_level == "DEBUG" and self.settings.environment == "production":
            self.warnings.append(
                "DEBUG logging enabled in production - may impact performance"
            )
        
        # Check if paper trading with live trading enabled
        if self.settings.enable_live_trading and self.settings.use_paper_trading:
            self.warnings.append(
                "Live trading enabled with paper trading - orders will be simulated"
            )


async def validate_startup() -> list[str]:
    """Convenience function to run startup validation.

    Returns:
        List of error messages (empty if validation passes).
    """
    validator = StartupValidator()
    return await validator.validate_all()
