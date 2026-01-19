"""
Example strategies demonstrating how to use the strategy framework.

These strategies serve as reference implementations and templates
for building custom strategies.
"""

from polytrader.signals.polymarket.strategies.examples.learning_strategy import (
    StatefulLearningStrategy,
)
from polytrader.signals.polymarket.strategies.examples.mean_reversion_strategy import (
    MeanReversionStrategy,
)
from polytrader.signals.polymarket.strategies.examples.trend_strategy import (
    TrendFollowingStrategy,
)

__all__ = [
    "TrendFollowingStrategy",
    "MeanReversionStrategy",
    "StatefulLearningStrategy",
]
