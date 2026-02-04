"""
Polygon blockchain data integration.

Provides:
- Real-time event subscription via Alchemy WebSocket
- Trade detection from CTF Exchange contracts
"""

from polytrader.data.polygon.event_subscriber import (
    PolygonEventSubscriber,
    ParsedTrade,
)

__all__ = [
    "PolygonEventSubscriber",
    "ParsedTrade",
]
