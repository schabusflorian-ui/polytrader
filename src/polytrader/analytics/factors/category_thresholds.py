"""
Category-specific thresholds for insider detection.

Loads per-category thresholds from config/insider_detection_category_thresholds.yaml
and provides a simple lookup interface for the detection layer.
"""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
from pathlib import Path
from typing import Optional

import yaml

from polytrader.core.logging import get_logger

logger = get_logger(__name__)

# Path to config file (relative to project root)
_CONFIG_PATH = Path(__file__).parents[4] / "config" / "insider_detection_category_thresholds.yaml"


@dataclass(frozen=True)
class InsiderThresholds:
    """Threshold values for insider detection in a specific category."""

    large_position_usd: int
    micro_position_usd: int
    very_large_position_usd: int
    prenews_window_hours: int
    prenews_window_hours_short: int
    niche_market_volume_usd: Decimal
    exceptional_win_rate: float
    moderate_win_rate: float
    high_category_accuracy: float
    min_liquidity_usd: int


# Hardcoded defaults (match current class constants in insider_detector.py)
_DEFAULTS = InsiderThresholds(
    large_position_usd=3000,
    micro_position_usd=1000,
    very_large_position_usd=15000,
    prenews_window_hours=168,
    prenews_window_hours_short=48,
    niche_market_volume_usd=Decimal("75000"),
    exceptional_win_rate=0.72,
    moderate_win_rate=0.68,
    high_category_accuracy=0.80,
    min_liquidity_usd=10000,
)

# Module-level cache
_cache: dict[str, InsiderThresholds] = {}
_loaded: bool = False


def _load_config() -> None:
    """Load YAML config into module cache. Called once on first access."""
    global _loaded
    if _loaded:
        return

    if not _CONFIG_PATH.exists():
        logger.warning(
            "category_thresholds_config_not_found",
            path=str(_CONFIG_PATH),
        )
        _loaded = True
        return

    try:
        with open(_CONFIG_PATH) as f:
            raw = yaml.safe_load(f)

        if not isinstance(raw, dict):
            logger.warning("category_thresholds_config_invalid", detail="expected dict")
            _loaded = True
            return

        for category, values in raw.items():
            if not isinstance(values, dict):
                continue
            _cache[category] = InsiderThresholds(
                large_position_usd=values.get("large_position_usd", _DEFAULTS.large_position_usd),
                micro_position_usd=values.get("micro_position_usd", _DEFAULTS.micro_position_usd),
                very_large_position_usd=values.get("very_large_position_usd", _DEFAULTS.very_large_position_usd),
                prenews_window_hours=values.get("prenews_window_hours", _DEFAULTS.prenews_window_hours),
                prenews_window_hours_short=values.get("prenews_window_hours_short", _DEFAULTS.prenews_window_hours_short),
                niche_market_volume_usd=Decimal(str(values.get("niche_market_volume_usd", _DEFAULTS.niche_market_volume_usd))),
                exceptional_win_rate=values.get("exceptional_win_rate", _DEFAULTS.exceptional_win_rate),
                moderate_win_rate=values.get("moderate_win_rate", _DEFAULTS.moderate_win_rate),
                high_category_accuracy=values.get("high_category_accuracy", _DEFAULTS.high_category_accuracy),
                min_liquidity_usd=values.get("min_liquidity_usd", _DEFAULTS.min_liquidity_usd),
            )

        logger.info(
            "category_thresholds_loaded",
            categories=list(_cache.keys()),
        )
    except Exception as e:
        logger.error("category_thresholds_load_error", error=str(e))

    _loaded = True


def get_thresholds(category: Optional[str] = None) -> InsiderThresholds:
    """Get insider detection thresholds for a category.

    Args:
        category: Market category (e.g. 'politics', 'sports').
                  None or unknown category returns defaults.

    Returns:
        InsiderThresholds for the requested category.
    """
    _load_config()

    if category:
        key = category.lower()
        if key in _cache:
            return _cache[key]

    # Fall back to "default" from config, then hardcoded defaults
    return _cache.get("default", _DEFAULTS)


def reload_config() -> None:
    """Force reload of config file. Useful for testing."""
    global _loaded
    _cache.clear()
    _loaded = False
    _load_config()
