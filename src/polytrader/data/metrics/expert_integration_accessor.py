"""
Helper module for accessing ExpertMetricsIntegration singleton.

This module provides a global instance of ExpertMetricsIntegration to avoid
circular imports and simplify integration across the codebase.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from polytrader.data.metrics.expert_integration import ExpertMetricsIntegration

_integration_instance: ExpertMetricsIntegration | None = None


def get_expert_metrics_integration(session) -> ExpertMetricsIntegration:
    """Get or create the global ExpertMetricsIntegration instance.
    
    Args:
        session: Database session to use.
    
    Returns:
        ExpertMetricsIntegration instance.
    """
    global _integration_instance
    
    # Always create a new instance with the provided session
    # to avoid session lifecycle issues
    from polytrader.data.metrics.expert_integration import ExpertMetricsIntegration
    return ExpertMetricsIntegration(session)
