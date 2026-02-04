"""
Epistemic safeguards for strategy development.

Provides tools to track knowledge, prevent data snooping, and ensure
proper hypothesis testing methodology.
"""

from polytrader.analytics.epistemic.hypothesis_registry import (
    HypothesisRegistry,
    Hypothesis,
    HypothesisStatus,
    TestResult,
    TestSpec,
    get_hypothesis_registry,
)

__all__ = [
    "HypothesisRegistry",
    "Hypothesis",
    "HypothesisStatus",
    "TestResult",
    "TestSpec",
    "get_hypothesis_registry",
]
