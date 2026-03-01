"""
Threshold configuration loader.

Loads strategy thresholds from YAML configuration file and provides
defaults for all strategies and market filters.
"""

from __future__ import annotations

import yaml
from decimal import Decimal
from pathlib import Path
from typing import Optional

from polytrader.core.logging import get_logger

logger = get_logger(__name__)

# Default thresholds (used if config file not found)
DEFAULT_THRESHOLDS = {
    "global": {
        "min_edge_threshold": 0.02,  # 2%
        "min_confidence": 0.4,  # 40%
        "min_liquidity": 1000,  # $1,000
        "min_signal_strength": 0.3,
    },
    "market_filter": {
        "min_liquidity": 1000,
        "min_volume_24h": 100,
        "max_time_to_close_hours": 720,
        "min_time_to_close_hours": 0.5,
        "min_tradeable_outcome_price": 0.005,
        "max_tradeable_outcome_price": 0.995,
    },
    "edge_calculation": {
        "min_edge_threshold": 0.01,  # 1%
        "kelly_fraction_limit": 0.25,
    },
}


class ThresholdConfig:
    """Threshold configuration manager."""

    def __init__(self, config_path: Optional[Path] = None):
        """Initialize threshold config.

        Args:
            config_path: Path to YAML config file. If None, uses default location.
        """
        if config_path is None:
            # Default to config/strategy_thresholds.yaml in project root
            # Go up from src/polytrader/core/threshold_config.py to project root
            project_root = Path(__file__).parent.parent.parent.parent
            config_path = project_root / "config" / "strategy_thresholds.yaml"

        self.config_path = config_path
        self._config: dict = {}
        self._load_config()

    def _load_config(self) -> None:
        """Load configuration from YAML file."""
        if not self.config_path.exists():
            logger.warning(
                "threshold_config_not_found",
                path=str(self.config_path),
                message="Using default thresholds",
            )
            self._config = DEFAULT_THRESHOLDS.copy()
            return

        try:
            with open(self.config_path, "r") as f:
                self._config = yaml.safe_load(f) or {}
            
            # Merge with defaults to ensure all keys exist
            for key, default_value in DEFAULT_THRESHOLDS.items():
                if key not in self._config:
                    self._config[key] = default_value.copy()
                elif isinstance(default_value, dict):
                    for subkey, subvalue in default_value.items():
                        if subkey not in self._config[key]:
                            self._config[key][subkey] = subvalue

            logger.info("threshold_config_loaded", path=str(self.config_path))
        except Exception as e:
            logger.error(
                "threshold_config_load_failed",
                path=str(self.config_path),
                error=str(e),
                message="Using default thresholds",
            )
            self._config = DEFAULT_THRESHOLDS.copy()

    def get_global(self, key: str, default: Optional[float] = None) -> float:
        """Get global threshold value.

        Args:
            key: Threshold key (e.g., 'min_edge_threshold').
            default: Default value if not found.

        Returns:
            Threshold value.
        """
        global_config = self._config.get("global", {})
        value = global_config.get(key, default)
        if value is None:
            raise ValueError(f"Threshold '{key}' not found and no default provided")
        return float(value)

    def get_strategy(self, strategy_name: str, key: str, default: Optional[float] = None) -> float:
        """Get strategy-specific threshold value.

        Falls back to global value if strategy-specific not found.

        Args:
            strategy_name: Strategy name (e.g., 'value_based_market_selection').
            key: Threshold key.
            default: Default value if not found.

        Returns:
            Threshold value.
        """
        strategies = self._config.get("strategies", {})
        strategy_config = strategies.get(strategy_name, {})
        
        # Try strategy-specific first
        if key in strategy_config:
            return float(strategy_config[key])
        
        # Fall back to global
        return self.get_global(key, default)

    def get_market_filter(self, key: str, default: Optional[float] = None) -> Decimal:
        """Get market filter threshold value.

        Args:
            key: Filter key (e.g., 'min_liquidity').
            default: Default value if not found.

        Returns:
            Threshold value as Decimal.
        """
        filter_config = self._config.get("market_filter", {})
        value = filter_config.get(key, default)
        if value is None:
            raise ValueError(f"Market filter threshold '{key}' not found and no default provided")
        return Decimal(str(value))

    def get_edge_calculation(self, key: str, default: Optional[float] = None) -> float:
        """Get edge calculation threshold value.

        Args:
            key: Threshold key (e.g., 'min_edge_threshold').
            default: Default value if not found.

        Returns:
            Threshold value.
        """
        edge_config = self._config.get("edge_calculation", {})
        value = edge_config.get(key, default)
        if value is None:
            raise ValueError(f"Edge calculation threshold '{key}' not found and no default provided")
        return float(value)

    def get_risk_limits(self, key: str, default: Optional[float] = None) -> Decimal:
        """Get risk limit value.

        Args:
            key: Risk limit key (e.g., 'max_position_size').
            default: Default value if not found.

        Returns:
            Risk limit value as Decimal.
        """
        risk_config = self._config.get("risk_limits", {})
        value = risk_config.get(key, default)
        if value is None:
            raise ValueError(f"Risk limit '{key}' not found and no default provided")
        return Decimal(str(value))


# Global instance (singleton pattern)
_threshold_config: Optional[ThresholdConfig] = None


def get_threshold_config() -> ThresholdConfig:
    """Get global threshold configuration instance.

    Returns:
        ThresholdConfig instance.
    """
    global _threshold_config
    if _threshold_config is None:
        _threshold_config = ThresholdConfig()
    return _threshold_config
