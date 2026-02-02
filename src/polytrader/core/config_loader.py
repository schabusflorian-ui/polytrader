"""
Unified Configuration Loader.

Provides a standardized pattern for loading YAML configuration files.
This complements the Pydantic Settings (get_settings()) for environment variables.

Usage Pattern:
    # For environment variables (credentials, runtime config):
    from polytrader.core.config import get_settings
    settings = get_settings()

    # For YAML config files (strategy thresholds, tuning params):
    from polytrader.core.config_loader import ConfigLoader
    config = ConfigLoader.load("strategy_thresholds.yaml")

Design Principles:
    1. Single source of truth for each config type
    2. Graceful fallback to defaults when files missing
    3. Validation via Pydantic models (optional)
    4. Caching for performance
    5. Hot-reload support (optional)
"""

from __future__ import annotations

import yaml
from pathlib import Path
from typing import Any, Dict, Optional, Type, TypeVar
from pydantic import BaseModel

from polytrader.core.logging import get_logger

logger = get_logger(__name__)

T = TypeVar("T", bound=BaseModel)

# Global cache for loaded configs
_config_cache: Dict[str, Any] = {}

# Project root detection
_project_root: Optional[Path] = None


def get_project_root() -> Path:
    """Get the project root directory.
    
    Returns:
        Path to project root (directory containing config/).
    """
    global _project_root
    if _project_root is None:
        # Go up from src/polytrader/core/config_loader.py to project root
        _project_root = Path(__file__).parent.parent.parent.parent
    return _project_root


def get_config_path(filename: str) -> Path:
    """Get full path to a config file.
    
    Args:
        filename: Config filename (e.g., "strategy_thresholds.yaml").
        
    Returns:
        Full path to config file.
    """
    return get_project_root() / "config" / filename


class ConfigLoader:
    """Unified configuration loader for YAML files.
    
    Provides standardized loading, caching, and validation for YAML configs.
    
    Example:
        # Load raw YAML
        config = ConfigLoader.load("strategy_thresholds.yaml")
        
        # Load with Pydantic validation
        from myapp.models import StrategyConfig
        config = ConfigLoader.load_validated("strategy_thresholds.yaml", StrategyConfig)
        
        # Load with defaults
        config = ConfigLoader.load_with_defaults(
            "strategy_thresholds.yaml",
            defaults={"min_edge": 0.02}
        )
    """
    
    @staticmethod
    def load(
        filename: str,
        use_cache: bool = True,
        config_dir: Optional[Path] = None,
    ) -> Dict[str, Any]:
        """Load a YAML configuration file.
        
        Args:
            filename: Config filename (e.g., "strategy_thresholds.yaml").
            use_cache: Whether to use cached config.
            config_dir: Optional custom config directory.
            
        Returns:
            Configuration dictionary.
            
        Raises:
            FileNotFoundError: If file doesn't exist and no defaults available.
        """
        cache_key = str(config_dir or "") + filename
        
        # Return cached if available
        if use_cache and cache_key in _config_cache:
            return _config_cache[cache_key]
        
        # Determine config path
        if config_dir:
            config_path = config_dir / filename
        else:
            config_path = get_config_path(filename)
        
        # Load config
        if not config_path.exists():
            logger.warning(
                "config_file_not_found",
                path=str(config_path),
                filename=filename,
            )
            raise FileNotFoundError(f"Config file not found: {config_path}")
        
        try:
            with open(config_path, "r") as f:
                config = yaml.safe_load(f) or {}
            
            logger.debug("config_loaded", path=str(config_path), keys=list(config.keys()))
            
            # Cache it
            if use_cache:
                _config_cache[cache_key] = config
            
            return config
            
        except yaml.YAMLError as e:
            logger.error(
                "config_yaml_parse_error",
                path=str(config_path),
                error=str(e),
            )
            raise ValueError(f"Failed to parse YAML config: {config_path}") from e
    
    @staticmethod
    def load_with_defaults(
        filename: str,
        defaults: Dict[str, Any],
        use_cache: bool = True,
        deep_merge: bool = True,
    ) -> Dict[str, Any]:
        """Load a YAML config with default values.
        
        If file doesn't exist, returns defaults.
        If file exists, merges with defaults (config overrides defaults).
        
        Args:
            filename: Config filename.
            defaults: Default configuration.
            use_cache: Whether to use cached config.
            deep_merge: Whether to deep merge nested dicts.
            
        Returns:
            Merged configuration dictionary.
        """
        try:
            config = ConfigLoader.load(filename, use_cache=use_cache)
        except FileNotFoundError:
            logger.info(
                "config_using_defaults",
                filename=filename,
                reason="file_not_found",
            )
            return defaults.copy()
        
        # Merge config into defaults
        if deep_merge:
            return ConfigLoader._deep_merge(defaults, config)
        else:
            result = defaults.copy()
            result.update(config)
            return result
    
    @staticmethod
    def load_validated(
        filename: str,
        model: Type[T],
        use_cache: bool = True,
    ) -> T:
        """Load a YAML config and validate with Pydantic model.
        
        Args:
            filename: Config filename.
            model: Pydantic model class for validation.
            use_cache: Whether to use cached config.
            
        Returns:
            Validated Pydantic model instance.
            
        Raises:
            ValidationError: If config doesn't match model.
        """
        config = ConfigLoader.load(filename, use_cache=use_cache)
        return model(**config)
    
    @staticmethod
    def clear_cache(filename: Optional[str] = None) -> None:
        """Clear config cache.
        
        Args:
            filename: Specific file to clear, or None to clear all.
        """
        global _config_cache
        if filename:
            keys_to_remove = [k for k in _config_cache.keys() if k.endswith(filename)]
            for key in keys_to_remove:
                del _config_cache[key]
        else:
            _config_cache.clear()
        
        logger.debug("config_cache_cleared", filename=filename)
    
    @staticmethod
    def reload(filename: str) -> Dict[str, Any]:
        """Reload a config file (clears cache and reloads).
        
        Args:
            filename: Config filename to reload.
            
        Returns:
            Reloaded configuration.
        """
        ConfigLoader.clear_cache(filename)
        return ConfigLoader.load(filename, use_cache=True)
    
    @staticmethod
    def _deep_merge(base: Dict, override: Dict) -> Dict:
        """Deep merge two dictionaries.
        
        Override values take precedence over base values.
        
        Args:
            base: Base dictionary.
            override: Override dictionary.
            
        Returns:
            Merged dictionary.
        """
        result = base.copy()
        
        for key, value in override.items():
            if (
                key in result
                and isinstance(result[key], dict)
                and isinstance(value, dict)
            ):
                result[key] = ConfigLoader._deep_merge(result[key], value)
            else:
                result[key] = value
        
        return result


# Convenience functions for common configs

def load_strategy_thresholds() -> Dict[str, Any]:
    """Load strategy thresholds configuration.
    
    Returns:
        Strategy thresholds dictionary.
    """
    from polytrader.core.threshold_config import DEFAULT_THRESHOLDS
    return ConfigLoader.load_with_defaults(
        "strategy_thresholds.yaml",
        defaults=DEFAULT_THRESHOLDS,
    )


def load_portfolio_optimization() -> Dict[str, Any]:
    """Load portfolio optimization configuration.
    
    Returns:
        Portfolio optimization dictionary.
    """
    defaults = {
        "hrp": {
            "linkage_method": "ward",
            "distance_metric": "euclidean",
            "min_cluster_size": 2,
        },
        "constraints": {
            "max_position_weight": 0.25,
            "min_position_weight": 0.01,
        },
    }
    return ConfigLoader.load_with_defaults(
        "portfolio_optimization.yaml",
        defaults=defaults,
    )


def load_deployment_config() -> Dict[str, Any]:
    """Load deployment configuration.
    
    Returns:
        Deployment configuration dictionary.
    """
    defaults = {
        "phases": ["shadow", "paper", "limited_live", "full_live"],
        "current_phase": "paper",
        "success_criteria": {
            "min_win_rate": 0.55,
            "max_drawdown": 0.15,
        },
    }
    return ConfigLoader.load_with_defaults(
        "deployment/config.yaml",
        defaults=defaults,
    )
