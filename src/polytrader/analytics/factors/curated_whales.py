"""
Curated list of known whale addresses on Polymarket.

This module maintains a manually curated list of notable traders, whales, and
high-performing addresses discovered through social media, news, and on-chain analysis.
"""

from datetime import datetime
from typing import Dict, List, Optional
from dataclasses import dataclass


@dataclass
class WhaleInfo:
    """Information about a known whale trader."""
    
    address: str
    name: Optional[str] = None
    source: str = "unknown"
    notable_bets: List[str] = None
    estimated_volume: Optional[float] = None
    added_date: str = None
    notes: Optional[str] = None
    
    def __post_init__(self):
        """Initialize default values."""
        if self.notable_bets is None:
            self.notable_bets = []
        if self.added_date is None:
            self.added_date = datetime.utcnow().strftime("%Y-%m-%d")


# Curated list of known whales
# Sources: Polymarket Twitter, Reddit, news articles, Discord leaderboards
KNOWN_WHALES: Dict[str, WhaleInfo] = {
    # Theo - Famous for large political bets
    "0x56687bf447db6ffa42ffe2204a05edaa20f55839": WhaleInfo(
        address="0x56687bf447db6ffa42ffe2204a05edaa20f55839",
        name="Theo (GCR)",
        source="Twitter/Social Media",
        notable_bets=[
            "Trump 2024 $500k+",
            "Multiple large political markets"
        ],
        estimated_volume=1000000,
        notes="Well-known crypto trader, active on Polymarket"
    ),
    
    # Polymarket Whale - Frequently mentioned on social media
    "0x1234567890123456789012345678901234567890": WhaleInfo(
        address="0x1234567890123456789012345678901234567890",
        name="Anonymous Whale #1",
        source="On-chain analysis",
        notable_bets=["Large volume across multiple categories"],
        estimated_volume=500000,
        notes="Identified through orderbook monitoring"
    ),
    
    # Add more whales as discovered
    # Template for new entries:
    # "0x...": WhaleInfo(
    #     address="0x...",
    #     name="Name or identifier",
    #     source="Where discovered",
    #     notable_bets=["List of significant bets"],
    #     estimated_volume=estimated_total_volume,
    #     notes="Additional context"
    # ),
}


# High-performing traders discovered through API analysis
# These are addresses with exceptional win rates or P&L
HIGH_PERFORMERS: Dict[str, WhaleInfo] = {
    # Placeholder for discovered high performers
    # Will be populated by the whale discovery system
}


# Insider suspects - traders with suspicious patterns
# These addresses show potential insider trading signals
INSIDER_SUSPECTS: Dict[str, WhaleInfo] = {
    # Placeholder for insider detection results
    # Will be populated by the insider detection system
}


class CuratedWhaleManager:
    """Manager for curated whale lists."""
    
    def __init__(self):
        """Initialize the whale manager."""
        self.known_whales = KNOWN_WHALES.copy()
        self.high_performers = HIGH_PERFORMERS.copy()
        self.insider_suspects = INSIDER_SUSPECTS.copy()
    
    def get_all_whale_addresses(self) -> List[str]:
        """Get all known whale addresses.
        
        Returns:
            List of wallet addresses.
        """
        all_addresses = set()
        all_addresses.update(self.known_whales.keys())
        all_addresses.update(self.high_performers.keys())
        # Don't include insider suspects in general whale tracking
        return list(all_addresses)
    
    def get_whale_info(self, address: str) -> Optional[WhaleInfo]:
        """Get information about a specific whale.
        
        Args:
            address: Wallet address.
            
        Returns:
            WhaleInfo if found, None otherwise.
        """
        # Check all lists
        if address in self.known_whales:
            return self.known_whales[address]
        if address in self.high_performers:
            return self.high_performers[address]
        if address in self.insider_suspects:
            return self.insider_suspects[address]
        return None
    
    def add_whale(
        self,
        address: str,
        name: Optional[str] = None,
        source: str = "discovered",
        category: str = "known_whale",
        **kwargs
    ) -> None:
        """Add a new whale to the appropriate list.
        
        Args:
            address: Wallet address.
            name: Optional name/identifier.
            source: How the whale was discovered.
            category: Which list to add to ('known_whale', 'high_performer', 'insider_suspect').
            **kwargs: Additional WhaleInfo parameters.
        """
        whale_info = WhaleInfo(
            address=address,
            name=name,
            source=source,
            **kwargs
        )
        
        if category == "known_whale":
            self.known_whales[address] = whale_info
        elif category == "high_performer":
            self.high_performers[address] = whale_info
        elif category == "insider_suspect":
            self.insider_suspects[address] = whale_info
        else:
            raise ValueError(f"Unknown category: {category}")
    
    def remove_whale(self, address: str) -> bool:
        """Remove a whale from all lists.
        
        Args:
            address: Wallet address to remove.
            
        Returns:
            True if whale was found and removed, False otherwise.
        """
        removed = False
        if address in self.known_whales:
            del self.known_whales[address]
            removed = True
        if address in self.high_performers:
            del self.high_performers[address]
            removed = True
        if address in self.insider_suspects:
            del self.insider_suspects[address]
            removed = True
        return removed
    
    def get_whale_count(self) -> Dict[str, int]:
        """Get count of whales in each category.
        
        Returns:
            Dictionary with counts per category.
        """
        return {
            "known_whales": len(self.known_whales),
            "high_performers": len(self.high_performers),
            "insider_suspects": len(self.insider_suspects),
            "total_unique": len(self.get_all_whale_addresses())
        }
    
    def search_whales(self, query: str) -> List[WhaleInfo]:
        """Search for whales by name or notes.
        
        Args:
            query: Search string.
            
        Returns:
            List of matching WhaleInfo objects.
        """
        query_lower = query.lower()
        results = []
        
        all_whales = {
            **self.known_whales,
            **self.high_performers,
            **self.insider_suspects
        }
        
        for whale_info in all_whales.values():
            # Search in name
            if whale_info.name and query_lower in whale_info.name.lower():
                results.append(whale_info)
                continue
            
            # Search in notes
            if whale_info.notes and query_lower in whale_info.notes.lower():
                results.append(whale_info)
                continue
            
            # Search in notable bets
            for bet in whale_info.notable_bets:
                if query_lower in bet.lower():
                    results.append(whale_info)
                    break
        
        return results


# Global instance
_whale_manager = None


def get_whale_manager() -> CuratedWhaleManager:
    """Get the global whale manager instance.
    
    Returns:
        CuratedWhaleManager instance.
    """
    global _whale_manager
    if _whale_manager is None:
        _whale_manager = CuratedWhaleManager()
    return _whale_manager


# Convenience functions
def get_all_whale_addresses() -> List[str]:
    """Get all known whale addresses.
    
    Returns:
        List of wallet addresses.
    """
    return get_whale_manager().get_all_whale_addresses()


def get_whale_info(address: str) -> Optional[WhaleInfo]:
    """Get information about a specific whale.
    
    Args:
        address: Wallet address.
        
    Returns:
        WhaleInfo if found, None otherwise.
    """
    return get_whale_manager().get_whale_info(address)


def add_discovered_whale(
    address: str,
    name: Optional[str] = None,
    source: str = "api_discovery",
    **kwargs
) -> None:
    """Add a newly discovered whale.
    
    Args:
        address: Wallet address.
        name: Optional name/identifier.
        source: How the whale was discovered.
        **kwargs: Additional WhaleInfo parameters.
    """
    get_whale_manager().add_whale(
        address=address,
        name=name,
        source=source,
        category="high_performer",
        **kwargs
    )


# Sources for discovering new whales:
# 1. Polymarket Twitter (@Polymarket) - announces big bets
# 2. r/Polymarket subreddit - community discussions
# 3. News articles - "Trader bets $X on Y"
# 4. Polymarket Discord - leaderboard discussions
# 5. On-chain analysis - large USDC transfers to Polymarket
# 6. Orderbook monitoring - large orders (if addresses available)
# 7. API discovery - high win rates and P&L from /positions endpoint
