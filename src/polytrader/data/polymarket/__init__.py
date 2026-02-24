"""
Polymarket API clients and data integration.

This package provides clients for Polymarket's APIs:
- Gamma API: Market discovery and metadata
- CLOB API: Trading and orderbook operations
- Data API: User-specific data
- WebSocket: Real-time updates
"""

from polytrader.data.polymarket.clob_client import CLOBClient
from polytrader.data.polymarket.data_client import DataClient
from polytrader.data.polymarket.gamma_client import GammaClient
from polytrader.data.polymarket.websocket_client import WebSocketClient, get_websocket_stats

__all__ = [
    "GammaClient",
    "CLOBClient",
    "DataClient",
    "WebSocketClient",
    "get_websocket_stats",
]
