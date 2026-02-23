"""
Tests for configuration management.
"""

from __future__ import annotations

import os
from decimal import Decimal

import pytest

from polytrader.core.config import Settings, get_settings, reload_settings
from polytrader.core.exceptions import ConfigurationError


class TestSettings:
    """Tests for Settings class."""

    def test_default_settings(self) -> None:
        """Test default settings values."""
        # Clear environment to test defaults
        original_env = os.environ.copy()
        os.environ.clear()

        settings = reload_settings()

        assert settings.environment == "development"
        assert settings.log_level == "INFO"
        assert settings.paper_trading is True
        assert settings.enable_live_trading is False
        assert settings.fallback_to_paper_on_error is False
        assert settings.max_position_size == Decimal("100000")
        assert settings.risk_per_trade == Decimal("0.02")

        # Restore environment
        os.environ.clear()
        os.environ.update(original_env)
        reload_settings()

    def test_load_from_environment(self, test_settings: Settings) -> None:
        """Test loading settings from environment variables."""
        assert test_settings.environment == "development"
        assert test_settings.log_level == "DEBUG"
        assert test_settings.database_url == "postgresql://test:test@localhost:5432/test_db"

    def test_risk_percentage_validation(self) -> None:
        """Test risk percentage validation."""
        # Valid range
        settings = Settings(risk_per_trade=Decimal("0.02"))
        assert settings.risk_per_trade == Decimal("0.02")

        # Invalid: > 1.0
        with pytest.raises(ConfigurationError, match="Risk percentage must be between 0 and 1"):
            Settings(risk_per_trade=Decimal("1.5"))

        # Invalid: < 0
        with pytest.raises(ConfigurationError, match="Risk percentage must be between 0 and 1"):
            Settings(risk_per_trade=Decimal("-0.1"))

    def test_leverage_validation(self) -> None:
        """Test leverage validation."""
        # Valid leverage
        settings = Settings(max_leverage=Decimal("2.0"))
        assert settings.max_leverage == Decimal("2.0")

        # Invalid: < 1.0
        with pytest.raises(ConfigurationError, match="Leverage must be >= 1.0"):
            Settings(max_leverage=Decimal("0.5"))

    def test_position_size_validation(self) -> None:
        """Test position size validation."""
        # Valid size
        settings = Settings(max_position_size=Decimal("100000"))
        assert settings.max_position_size == Decimal("100000")

        # Invalid: <= 0
        with pytest.raises(ConfigurationError, match="Max position size must be > 0"):
            Settings(max_position_size=Decimal("0"))

        with pytest.raises(ConfigurationError, match="Max position size must be > 0"):
            Settings(max_position_size=Decimal("-1000"))

    def test_broker_credentials_required_for_live_trading(self) -> None:
        """Test that broker credentials are required for live trading."""
        # Should fail: live trading enabled but no credentials
        with pytest.raises(ConfigurationError, match="broker_api_key is required"):
            Settings(
                enable_live_trading=True,
                paper_trading=False,
                broker_api_key="",  # Missing
            )

        with pytest.raises(ConfigurationError, match="broker_api_secret is required"):
            Settings(
                enable_live_trading=True,
                paper_trading=False,
                broker_api_key="key",
                broker_api_secret="",  # Missing
            )

        # Should pass: paper trading enabled
        settings = Settings(
            enable_live_trading=True,
            paper_trading=True,  # Paper trading doesn't need credentials
        )
        assert settings.paper_trading is True

    def test_is_development(self) -> None:
        """Test is_development method."""
        settings = Settings(environment="development")
        assert settings.is_development()
        assert not settings.is_production()

    def test_is_production(self) -> None:
        """Test is_production method."""
        settings = Settings(environment="production")
        assert settings.is_production()
        assert not settings.is_development()

    def test_is_live_trading_enabled(self) -> None:
        """Test is_live_trading_enabled method."""
        # Live trading enabled
        settings = Settings(
            enable_live_trading=True,
            paper_trading=False,
            broker_api_key="key",
            broker_api_secret="secret",
            broker_api_url="https://api.example.com",
        )
        assert settings.is_live_trading_enabled()

        # Paper trading
        settings = Settings(
            enable_live_trading=True,
            paper_trading=True,
        )
        assert not settings.is_live_trading_enabled()

        # Live trading disabled
        settings = Settings(enable_live_trading=False)
        assert not settings.is_live_trading_enabled()

    def test_get_database_url_safe(self) -> None:
        """Test database URL masking for logging."""
        settings = Settings(
            database_url="postgresql://user:password@localhost:5432/db",
        )
        safe_url = settings.get_database_url_safe()
        assert "password" not in safe_url
        assert "user" in safe_url
        assert "***" in safe_url

    def test_fallback_to_paper_on_error_default_disallow(self) -> None:
        """POLYTRADER_ALLOW_PAPER_FALLBACK defaults to disallow (False)."""
        settings = Settings()
        assert settings.fallback_to_paper_on_error is False

    def test_polytrader_allow_paper_fallback_env_allow(self) -> None:
        """POLYTRADER_ALLOW_PAPER_FALLBACK=true enables paper fallback on CLOB failure."""
        original = os.environ.pop("POLYTRADER_ALLOW_PAPER_FALLBACK", None)
        try:
            os.environ["POLYTRADER_ALLOW_PAPER_FALLBACK"] = "true"
            settings = reload_settings()
            assert settings.fallback_to_paper_on_error is True
        finally:
            if "POLYTRADER_ALLOW_PAPER_FALLBACK" in os.environ:
                del os.environ["POLYTRADER_ALLOW_PAPER_FALLBACK"]
            if original is not None:
                os.environ["POLYTRADER_ALLOW_PAPER_FALLBACK"] = original
            reload_settings()

    def test_polytrader_allow_paper_fallback_env_disallow(self) -> None:
        """POLYTRADER_ALLOW_PAPER_FALLBACK=false keeps paper fallback disabled."""
        original = os.environ.pop("POLYTRADER_ALLOW_PAPER_FALLBACK", None)
        try:
            os.environ["POLYTRADER_ALLOW_PAPER_FALLBACK"] = "false"
            settings = reload_settings()
            assert settings.fallback_to_paper_on_error is False
        finally:
            if "POLYTRADER_ALLOW_PAPER_FALLBACK" in os.environ:
                del os.environ["POLYTRADER_ALLOW_PAPER_FALLBACK"]
            if original is not None:
                os.environ["POLYTRADER_ALLOW_PAPER_FALLBACK"] = original
            reload_settings()


class TestSettingsSingleton:
    """Tests for settings singleton pattern."""

    def test_get_settings_returns_same_instance(self) -> None:
        """Test that get_settings returns the same instance."""
        settings1 = get_settings()
        settings2 = get_settings()
        assert settings1 is settings2

    def test_reload_settings_creates_new_instance(self) -> None:
        """Test that reload_settings creates a new instance."""
        settings1 = get_settings()
        settings2 = reload_settings()
        assert settings1 is not settings2

        # New instance should be returned by get_settings
        settings3 = get_settings()
        assert settings3 is settings2
