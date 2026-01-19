"""
Category-specific IC threshold configurations.

Different market categories (crypto, politics, sports) have different
baseline IC levels due to:
- Market efficiency
- Information asymmetry
- Trader sophistication
- Volatility characteristics

This module provides category-specific thresholds for strategy selection.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Optional

from polytrader.core.logging import get_logger

logger = get_logger(__name__)


@dataclass
class CategoryICConfig:
    """IC thresholds and requirements per market category."""
    
    category: str
    """Category name (e.g., 'crypto', 'politics', 'sports')."""
    
    min_ic: float
    """Minimum IC for strategy to be active."""
    
    min_icir: float
    """Minimum IC Information Ratio (IC stability)."""
    
    min_sharpe: float
    """Minimum Sharpe ratio."""
    
    min_win_rate: float
    """Minimum win rate (e.g., 0.48 = 48%)."""
    
    min_combined_score: float = 0.04
    """Minimum combined IC + MI score."""
    
    description: Optional[str] = None
    """Description of category characteristics."""


# Default category configurations
# Based on market characteristics and empirical observations
CATEGORY_CONFIGS = {
    "crypto": CategoryICConfig(
        category="crypto",
        min_ic=0.04,
        min_icir=0.35,
        min_sharpe=0.5,
        min_win_rate=0.48,
        min_combined_score=0.045,
        description=(
            "Crypto markets: High volatility, 24/7 trading, fast-moving narratives. "
            "Easier to predict due to inefficiencies, but requires faster adaptation."
        ),
    ),
    "politics": CategoryICConfig(
        category="politics",
        min_ic=0.03,
        min_icir=0.40,
        min_sharpe=0.6,
        min_win_rate=0.50,
        min_combined_score=0.04,
        description=(
            "Politics markets: Lower IC baseline, requires stability. "
            "News-driven, polling data, expert analysis. "
            "Compensate lower IC with higher risk-adjusted returns."
        ),
    ),
    "sports": CategoryICConfig(
        category="sports",
        min_ic=0.05,
        min_icir=0.45,
        min_sharpe=0.7,
        min_win_rate=0.52,
        min_combined_score=0.05,
        description=(
            "Sports markets: More efficient due to professional betting. "
            "Should have higher IC threshold. Statistical models, team data."
        ),
    ),
    "entertainment": CategoryICConfig(
        category="entertainment",
        min_ic=0.03,
        min_icir=0.35,
        min_sharpe=0.5,
        min_win_rate=0.48,
        min_combined_score=0.04,
        description=(
            "Entertainment markets: Award shows, reality TV, pop culture. "
            "Similar to politics - narrative-driven, news-based."
        ),
    ),
    "business": CategoryICConfig(
        category="business",
        min_ic=0.04,
        min_icir=0.40,
        min_sharpe=0.6,
        min_win_rate=0.50,
        min_combined_score=0.045,
        description=(
            "Business markets: Earnings, M&A, regulatory decisions. "
            "Moderate efficiency, fundamental analysis."
        ),
    ),
    "default": CategoryICConfig(
        category="default",
        min_ic=0.03,
        min_icir=0.40,
        min_sharpe=0.5,
        min_win_rate=0.48,
        min_combined_score=0.04,
        description="Default fallback for uncategorized markets.",
    ),
}


def get_category_config(market_category: str) -> CategoryICConfig:
    """Get IC thresholds for a market category.
    
    Args:
        market_category: Market category (e.g., 'crypto', 'politics').
    
    Returns:
        CategoryICConfig with thresholds for this category.
    """
    category_key = market_category.lower() if market_category else "default"
    
    config = CATEGORY_CONFIGS.get(category_key, CATEGORY_CONFIGS["default"])
    
    logger.debug(
        "category_config_retrieved",
        category=market_category,
        resolved_to=config.category,
        min_ic=config.min_ic,
        min_icir=config.min_icir,
    )
    
    return config


def list_available_categories() -> list[str]:
    """List all available category configurations.
    
    Returns:
        List of category names.
    """
    return list(CATEGORY_CONFIGS.keys())


def get_category_summary() -> str:
    """Generate a summary of all category configurations.
    
    Returns:
        Human-readable summary.
    """
    lines = ["=" * 80]
    lines.append("CATEGORY-SPECIFIC IC THRESHOLDS")
    lines.append("=" * 80)
    lines.append("")
    
    for category_name in sorted(CATEGORY_CONFIGS.keys()):
        if category_name == "default":
            continue  # Show default last
        
        config = CATEGORY_CONFIGS[category_name]
        lines.append(f"Category: {config.category.upper()}")
        lines.append(f"  Min IC:             {config.min_ic:.3f}")
        lines.append(f"  Min ICIR:           {config.min_icir:.2f}")
        lines.append(f"  Min Sharpe:         {config.min_sharpe:.2f}")
        lines.append(f"  Min Win Rate:       {config.min_win_rate:.1%}")
        lines.append(f"  Min Combined Score: {config.min_combined_score:.3f}")
        if config.description:
            lines.append(f"  Description: {config.description}")
        lines.append("")
    
    # Show default last
    config = CATEGORY_CONFIGS["default"]
    lines.append(f"Category: {config.category.upper()}")
    lines.append(f"  Min IC:             {config.min_ic:.3f}")
    lines.append(f"  Min ICIR:           {config.min_icir:.2f}")
    lines.append(f"  Min Sharpe:         {config.min_sharpe:.2f}")
    lines.append(f"  Min Win Rate:       {config.min_win_rate:.1%}")
    lines.append(f"  Min Combined Score: {config.min_combined_score:.3f}")
    if config.description:
        lines.append(f"  Description: {config.description}")
    
    return "\n".join(lines)


def update_category_config(
    category: str,
    config: CategoryICConfig,
) -> None:
    """Update configuration for a category.
    
    Allows runtime customization of category thresholds.
    
    Args:
        category: Category name.
        config: New configuration.
    """
    CATEGORY_CONFIGS[category.lower()] = config
    
    logger.info(
        "category_config_updated",
        category=category,
        min_ic=config.min_ic,
        min_icir=config.min_icir,
    )
