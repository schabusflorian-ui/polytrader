"""
Strategy configuration system.

Provides robust configuration management for strategies with validation,
YAML/JSON loading, and hot-reloading support.
"""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any, Optional

import yaml
from pydantic import BaseModel, Field, field_validator

from polytrader.core.logging import get_logger

logger = get_logger(__name__)


class StrategyConfig(BaseModel):
    """Base configuration model for strategies.
    
    Strategies can extend this to add their own configuration fields.
    """

    name: str = Field(..., description="Strategy name")
    version: str = Field(default="1.0.0", description="Strategy version")
    enabled: bool = Field(default=True, description="Whether strategy is enabled")
    weight: float = Field(
        default=1.0, ge=0.0, le=1.0, description="Strategy weight for aggregation"
    )

    class Config:
        """Pydantic configuration."""

        extra = "allow"  # Allow additional fields for strategy-specific configs


class StrategyConfigManager:
    """Manages strategy configurations with file loading and validation."""

    def __init__(self, config_dir: Optional[str] = None):
        """Initialize configuration manager.
        
        Args:
            config_dir: Directory containing strategy config files.
                If None, uses default location.
        """
        if config_dir is None:
            # Default to config/strategies/ directory
            config_dir = os.path.join(
                os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(__file__)))),
                "config",
                "strategies",
            )

        self.config_dir = Path(config_dir)
        self._configs: dict[str, StrategyConfig] = {}
        self._file_timestamps: dict[str, float] = {}

    def load_config(self, strategy_name: str) -> Optional[StrategyConfig]:
        """Load configuration for a strategy.
        
        Args:
            strategy_name: Strategy name.
        
        Returns:
            Strategy configuration or None if not found.
        """
        # Try YAML first, then JSON
        for ext in [".yaml", ".yml", ".json"]:
            config_path = self.config_dir / f"{strategy_name}{ext}"
            if config_path.exists():
                return self._load_config_file(config_path)

        logger.warning(
            "config_file_not_found",
            strategy_name=strategy_name,
            config_dir=str(self.config_dir),
        )
        return None

    def _load_config_file(self, config_path: Path) -> Optional[StrategyConfig]:
        """Load configuration from file.
        
        Args:
            config_path: Path to config file.
        
        Returns:
            Strategy configuration or None if invalid.
        """
        try:
            with open(config_path, "r") as f:
                if config_path.suffix in [".yaml", ".yml"]:
                    data = yaml.safe_load(f)
                else:
                    data = json.load(f)

            if not isinstance(data, dict):
                logger.error(
                    "invalid_config_format",
                    path=str(config_path),
                    error="Config must be a dictionary",
                )
                return None

            # Add name from filename if not in config
            if "name" not in data:
                data["name"] = config_path.stem

            config = StrategyConfig(**data)
            self._configs[config.name] = config
            self._file_timestamps[str(config_path)] = config_path.stat().st_mtime

            logger.debug("config_loaded", strategy_name=config.name, path=str(config_path))
            return config

        except Exception as e:
            logger.error(
                "config_load_failed",
                path=str(config_path),
                error=str(e),
            )
            return None

    def load_all_configs(self) -> dict[str, StrategyConfig]:
        """Load all strategy configurations from config directory.
        
        Returns:
            Dictionary of strategy_name -> StrategyConfig.
        """
        if not self.config_dir.exists():
            logger.warning(
                "config_directory_not_found",
                config_dir=str(self.config_dir),
            )
            return {}

        configs = {}
        for config_file in self.config_dir.glob("*.{yaml,yml,json}"):
            config = self._load_config_file(config_file)
            if config:
                configs[config.name] = config

        logger.info("configs_loaded", count=len(configs))
        return configs

    def reload_config(self, strategy_name: str) -> Optional[StrategyConfig]:
        """Reload configuration for a strategy (hot-reload).
        
        Args:
            strategy_name: Strategy name.
        
        Returns:
            Updated configuration or None if not found.
        """
        # Clear cached config
        if strategy_name in self._configs:
            del self._configs[strategy_name]

        return self.load_config(strategy_name)

    def reload_changed_configs(self) -> dict[str, StrategyConfig]:
        """Reload configurations that have changed on disk.
        
        Returns:
            Dictionary of reloaded configurations.
        """
        reloaded = {}
        
        for config_file in self.config_dir.glob("*.{yaml,yml,json}"):
            file_path = str(config_file)
            current_mtime = config_file.stat().st_mtime
            cached_mtime = self._file_timestamps.get(file_path, 0)
            
            if current_mtime > cached_mtime:
                # File changed - reload
                config = self._load_config_file(config_file)
                if config:
                    reloaded[config.name] = config
                    logger.debug("config_reloaded", strategy_name=config.name)

        return reloaded

    def get_config(self, strategy_name: str) -> Optional[StrategyConfig]:
        """Get cached configuration.
        
        Args:
            strategy_name: Strategy name.
        
        Returns:
            Cached configuration or None.
        """
        return self._configs.get(strategy_name)

    def save_config(
        self, config: StrategyConfig, format: str = "yaml"
    ) -> bool:
        """Save configuration to file.
        
        Args:
            config: Strategy configuration.
            format: File format ("yaml" or "json").
        
        Returns:
            True if saved successfully.
        """
        # Ensure config directory exists
        self.config_dir.mkdir(parents=True, exist_ok=True)

        # Determine file extension
        ext = ".yaml" if format == "yaml" else ".json"
        config_path = self.config_dir / f"{config.name}{ext}"

        try:
            with open(config_path, "w") as f:
                if format == "yaml":
                    yaml.dump(config.model_dump(), f, default_flow_style=False)
                else:
                    json.dump(config.model_dump(), f, indent=2)

            self._configs[config.name] = config
            self._file_timestamps[str(config_path)] = config_path.stat().st_mtime

            logger.info("config_saved", strategy_name=config.name, path=str(config_path))
            return True

        except Exception as e:
            logger.error(
                "config_save_failed",
                strategy_name=config.name,
                path=str(config_path),
                error=str(e),
            )
            return False
