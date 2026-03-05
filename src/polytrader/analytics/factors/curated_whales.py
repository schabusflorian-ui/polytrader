"""
Curated list of known whale addresses on Polymarket.

This module maintains a manually curated list of notable traders, whales, and
high-performing addresses discovered through social media, news, and on-chain analysis.
"""

from datetime import datetime, timezone
from typing import Any, Dict, List, Optional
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
            self.added_date = datetime.now(timezone.utc).strftime("%Y-%m-%d")


# Curated list of known whales
# Sources: Official Polymarket Leaderboard, Polywhaler.com, Twitter, Reddit
# Updated: February 19, 2026
KNOWN_WHALES: Dict[str, WhaleInfo] = {
    # ============================================================
    # OFFICIAL POLYMARKET LEADERBOARD (All-Time Top Performers)
    # Source: https://polymarket.com/leaderboard/overall/all/profit
    # ============================================================
    
    # RANK #1 - THE WHALE 🐋
    "0x56687bf447db6ffa42ffe2204a05edaa20f55839": WhaleInfo(
        address="0x56687bf447db6ffa42ffe2204a05edaa20f55839",
        name="Theo4 (GCR) - RANK #1 ALL-TIME",
        source="polymarket.com/leaderboard",
        notable_bets=[
            "Presidential Election 2024: +$10.5M",
            "Popular Vote Winner 2024: +$8.4M",
            "Multiple $1M+ positions"
        ],
        estimated_volume=43251303,  # $43.2M
        notes="🏆 #1 ALL-TIME. Total P&L: +$22,053,934. Volume: $43.2M. The most successful Polymarket trader in history. Well-known crypto trader (GigaChad/GCR). Specializes in political markets with massive conviction bets."
    ),
    
    # RANK #12 - High Volume Whale
    "0x006cc834Cc092684F1B56626E23BEdB3835c16ea": WhaleInfo(
        address="0x006cc834Cc092684F1B56626E23BEdB3835c16ea",
        name="Anonymous Mega-Whale - RANK #12",
        source="polymarket.com/leaderboard",
        notable_bets=[
            "Multiple large positions",
            "$50M+ trading volume"
        ],
        estimated_volume=51887642,  # $51.8M
        notes="RANK #12. Total P&L: +$4,364,345. Volume: $51.8M. High-volume sophisticated trader with consistent profitability."
    ),
    
    # RANK #17 - Ultra High Volume
    "0x2005d16a84ceefa912d4e380cd32e7ff827875ea": WhaleInfo(
        address="0x2005d16a84ceefa912d4e380cd32e7ff827875ea",
        name="RN1 - RANK #17",
        source="polymarket.com/leaderboard",
        notable_bets=[
            "$144M trading volume",
            "Ultra-high frequency trader"
        ],
        estimated_volume=144362534,  # $144.3M
        notes="RANK #17. Total P&L: +$3,757,409. Volume: $144.3M. One of the highest volume traders on Polymarket. Sophisticated market maker or high-frequency trader."
    ),
    
    # RANK #2 - Second Highest Profit
    "0x1f2dd6d473f3e824cd2f8a89d9c69fb96f6ad0cf": WhaleInfo(
        address="0x1f2dd6d473f3e824cd2f8a89d9c69fb96f6ad0cf",
        name="Fredi9999 (Rank #2)",
        source="polymarket.com/leaderboard",
        notable_bets=[
            "Rank #2 all-time",
            "+$16.6M profit",
            "$76M volume"
        ],
        estimated_volume=76000000,
        notes="RANK #2. Total P&L: +$16,600,000. Volume: $76M. Second highest profit trader on Polymarket."
    ),
    
    # RANK #3 - Top Performer
    "0x78b9ac44a6d7d7a076c14e0ad518b301b63c6b76": WhaleInfo(
        address="0x78b9ac44a6d7d7a076c14e0ad518b301b63c6b76",
        name="Len9311238 (Rank #3)",
        source="polymarket.com/leaderboard",
        notable_bets=[
            "Rank #3 all-time",
            "+$8.7M profit"
        ],
        estimated_volume=16000000,
        notes="RANK #3. Total P&L: +$8,700,000. Volume: $16M. Elite top 3 performer."
    ),
    
    # RANK #4 - Elite Whale
    "0xd235973291b2b75ff4070e9c0b01728c520b0f29": WhaleInfo(
        address="0xd235973291b2b75ff4070e9c0b01728c520b0f29",
        name="zxgngl (Rank #4)",
        source="polymarket.com/leaderboard",
        notable_bets=[
            "Rank #4 all-time",
            "+$7.8M profit",
            "$40M volume"
        ],
        estimated_volume=40000000,
        notes="RANK #4. Total P&L: +$7,800,000. Volume: $40M. Elite whale with high volume."
    ),
    
    # RANK #5 - Political Specialist
    "0x98f7207b2461aaa89f89945ddc1f0bee628fb3e4": WhaleInfo(
        address="0x98f7207b2461aaa89f89945ddc1f0bee628fb3e4",
        name="RepTrump (Rank #5)",
        source="polymarket.com/leaderboard",
        notable_bets=[
            "Rank #5 all-time",
            "+$7.5M profit",
            "Political markets specialist"
        ],
        estimated_volume=13000000,
        notes="RANK #5. Total P&L: +$7,500,000. Volume: $13M. Political markets specialist."
    ),
    
    # RANK #6 - Ultra High Volume
    "0x863134d00841b2e200492805a01e1e2f5defaa53": WhaleInfo(
        address="0x863134d00841b2e200492805a01e1e2f5defaa53",
        name="kch123 (Rank #6)",
        source="polymarket.com/leaderboard",
        notable_bets=[
            "Rank #6 all-time",
            "+$6.7M profit",
            "$194M volume - High frequency trader"
        ],
        estimated_volume=194000000,
        notes="RANK #6. Total P&L: +$6,700,000. Volume: $194M. Ultra-high volume, critical for flow analysis."
    ),
    
    # RANK #7 - Consistent Performer
    "0x6a72f61820b26b1fe4d956e17b6dc2a1ea3033ee": WhaleInfo(
        address="0x6a72f61820b26b1fe4d956e17b6dc2a1ea3033ee",
        name="PrincessCaro (Rank #7)",
        source="polymarket.com/leaderboard",
        notable_bets=[
            "Rank #7 all-time",
            "+$6.0M profit",
            "$23M volume"
        ],
        estimated_volume=23000000,
        notes="RANK #7. Total P&L: +$6,000,000. Volume: $23M. Consistent high performer."
    ),
    
    # RANK #8 - Strong Whale
    "0x8119010a6e589062aa03583bb3f39ca632d9f887": WhaleInfo(
        address="0x8119010a6e589062aa03583bb3f39ca632d9f887",
        name="walletmobile (Rank #8)",
        source="polymarket.com/leaderboard",
        notable_bets=[
            "Rank #8 all-time",
            "+$5.9M profit",
            "$32M volume"
        ],
        estimated_volume=32000000,
        notes="RANK #8. Total P&L: +$5,900,000. Volume: $32M. Strong whale trader."
    ),
    
    # RANK #9 - Top 10 Performer
    "0x885783760858e1bd5dd09a3c3f916cfa251ac270": WhaleInfo(
        address="0x885783760858e1bd5dd09a3c3f916cfa251ac270",
        name="BetTom42 (Rank #9)",
        source="polymarket.com/leaderboard",
        notable_bets=[
            "Rank #9 all-time",
            "+$5.6M profit"
        ],
        estimated_volume=11000000,
        notes="RANK #9. Total P&L: +$5,600,000. Volume: $11M. Top 10 performer."
    ),
    
    # RANK #10 - Top 10 Finisher
    "0x23786fdad0073692157c6d7dc81f281843a35fcb": WhaleInfo(
        address="0x23786fdad0073692157c6d7dc81f281843a35fcb",
        name="mikatrade77 (Rank #10)",
        source="polymarket.com/leaderboard",
        notable_bets=[
            "Rank #10 all-time",
            "+$5.1M profit"
        ],
        estimated_volume=10000000,
        notes="RANK #10. Total P&L: +$5,100,000. Volume: $10M. Top 10 finisher."
    ),
    
    # RANK #15 - Volume King
    "0xd0c042c08f755ff940249f62745e82d356345565": WhaleInfo(
        address="0xd0c042c08f755ff940249f62745e82d356345565",
        name="swisstony (Rank #15)",
        source="polymarket.com/leaderboard",
        notable_bets=[
            "Rank #15 all-time",
            "+$3.9M profit",
            "$265M volume - MEGA VOLUME!"
        ],
        estimated_volume=265000000,
        notes="RANK #15. Total P&L: +$3,900,000. Volume: $265M. Second highest volume trader, critical for flow analysis."
    ),
    
    # RANK #20 - Highest Volume Trader
    "0x94a428cfa4f84b264e01f70d93d02bc96cb36356": WhaleInfo(
        address="0x94a428cfa4f84b264e01f70d93d02bc96cb36356",
        name="gmanas (Rank #20)",
        source="polymarket.com/leaderboard",
        notable_bets=[
            "Rank #20 all-time",
            "+$3.1M profit",
            "$302M volume - HIGHEST VOLUME EVER!"
        ],
        estimated_volume=302000000,
        notes="RANK #20. Total P&L: +$3,100,000. Volume: $302M. HIGHEST VOLUME TRADER! Critical for order flow analysis."
    ),
    
    # Additional High Volume Whales
    "0x16f91db2592924cfed6e03b7e5cb5bb1e32299e3": WhaleInfo(
        address="0x16f91db2592924cfed6e03b7e5cb5bb1e32299e3",
        name="High Volume Trader #13",
        source="polymarket.com/leaderboard",
        notable_bets=[
            "Significant trading activity",
            "High volume trader"
        ],
        estimated_volume=50000000,
        notes="High-volume trader. Important for order flow and whale tracking signals."
    ),
    
    "0xdc876e6873772d38716fda7f2452a78d426d7ab6": WhaleInfo(
        address="0xdc876e6873772d38716fda7f2452a78d426d7ab6",
        name="Whale Trader #14",
        source="polymarket.com/leaderboard",
        notable_bets=[
            "Active whale trader",
            "Large positions"
        ],
        estimated_volume=40000000,
        notes="Active whale with substantial positions. Valuable for whale following signals."
    ),
    
    "0x1af1dfc2c523af1d7551597c985277cd11b30f7b": WhaleInfo(
        address="0x1af1dfc2c523af1d7551597c985277cd11b30f7b",
        name="Professional Trader #15",
        source="polymarket.com/leaderboard",
        notable_bets=[
            "Professional-grade trading",
            "Consistent activity"
        ],
        estimated_volume=35000000,
        notes="Professional trader with consistent activity. Rounds out the elite 15 whale tracking list."
    ),

    # ============================================================
    # NEW WHALES - Added February 19, 2026 (from leaderboard analysis)
    # Source: Polymarket 30-day and 7-day leaderboards
    # ============================================================

    # HIGH PRIORITY - 30d RANK #1 - Anonymous Hot Streak
    "0x492442eab586f242b53bda933fd5de859c8a3782": WhaleInfo(
        address="0x492442eab586f242b53bda933fd5de859c8a3782",
        name="Anonymous (30d Rank #1)",
        source="polymarket.com/leaderboard",
        notable_bets=[
            "30-day Rank #1",
            "+$2.98M profit in 30 days",
            "$37.9M volume",
            "8% ROI"
        ],
        estimated_volume=37909102,
        notes="30d RANK #1. P&L: +$2,982,742 (30d). Volume: $37.9M. Anonymous top monthly performer."
    ),

    # HIGH PRIORITY - 7d RANK #1 / 30d RANK #2 - blackwall (VERY HOT)
    "0xac44cb78be973ec7d91b69678c4bdfa7009afbd7": WhaleInfo(
        address="0xac44cb78be973ec7d91b69678c4bdfa7009afbd7",
        name="blackwall (7d #1, 30d #2)",
        source="polymarket.com/leaderboard",
        notable_bets=[
            "7-day Rank #1: +$3.97M",
            "30-day Rank #2: +$2.31M",
            "29% ROI - strong alpha",
            "Consistent top performer"
        ],
        estimated_volume=13673878,
        notes="7d RANK #1, 30d RANK #2. P&L: +$3.97M (7d), +$2.31M (30d). Volume: $13.7M. 29% ROI - VERY HOT performer."
    ),

    # HIGH PRIORITY - 7d RANK #2 / 30d RANK #5 - KeyTransporter
    "0x94f199fb7789f1aef7fff6b758d6b375100f4c7a": WhaleInfo(
        address="0x94f199fb7789f1aef7fff6b758d6b375100f4c7a",
        name="KeyTransporter (7d #2, 30d #5)",
        source="polymarket.com/leaderboard",
        notable_bets=[
            "7-day Rank #2: +$2.02M",
            "30-day Rank #5: +$1.79M",
            "28% ROI - strong alpha",
            "Consistent across timeframes"
        ],
        estimated_volume=6337237,
        notes="7d RANK #2, 30d RANK #5. P&L: +$2.02M (7d), +$1.79M (30d). Volume: $6.3M. 28% ROI - consistent performer."
    ),

    # HIGH PRIORITY - SMART MONEY FLAG - FeatherLeather (50% ROI!)
    "0xd25c72ac0928385610611c8148803dc717334d20": WhaleInfo(
        address="0xd25c72ac0928385610611c8148803dc717334d20",
        name="FeatherLeather (30d #6) ⚠️ SMART MONEY",
        source="polymarket.com/leaderboard",
        notable_bets=[
            "30-day Rank #6: +$1.76M",
            "50% ROI - EXCEPTIONAL",
            "Only $3.5M volume for $1.76M profit",
            "⚠️ Potential insider or exceptional skill"
        ],
        estimated_volume=3542324,
        notes="30d RANK #6. P&L: +$1,756,584. Volume: $3.5M. 50% ROI - EXTREMELY HIGH. Flag for insider monitoring. Either exceptional skill or inside information."
    ),

    # MEDIUM PRIORITY - 30d RANK #10 - everton4life
    "0x23796015f5159c76921dc869b7f95a7c57e2bf16": WhaleInfo(
        address="0x23796015f5159c76921dc869b7f95a7c57e2bf16",
        name="everton4life (30d #10)",
        source="polymarket.com/leaderboard",
        notable_bets=[
            "30-day Rank #10: +$880K",
            "7-day Rank #4: +$373K",
            "23% ROI",
            "Consistent recent performer"
        ],
        estimated_volume=3813358,
        notes="30d RANK #10. P&L: +$880,354 (30d), +$373,441 (7d). Volume: $3.8M. 23% ROI - solid performer."
    ),

    # MEDIUM PRIORITY - 30d RANK #8 - weflyhigh
    "0x03e8a544e97eeff5753bc1e90d46e5ef22af1697": WhaleInfo(
        address="0x03e8a544e97eeff5753bc1e90d46e5ef22af1697",
        name="weflyhigh (30d #8)",
        source="polymarket.com/leaderboard",
        notable_bets=[
            "30-day Rank #8: +$1.45M",
            "12% ROI",
            "Moderate volume, consistent profit"
        ],
        estimated_volume=11625214,
        notes="30d RANK #8. P&L: +$1,447,405. Volume: $11.6M. 12% ROI - consistent performer."
    ),

    # MEDIUM PRIORITY - 30d RANK #9 / All-time #19 - gmpm
    "0x14964aefa2cd7caff7878b3820a690a03c5aa429": WhaleInfo(
        address="0x14964aefa2cd7caff7878b3820a690a03c5aa429",
        name="gmpm (30d #9, All-time #19)",
        source="polymarket.com/leaderboard",
        notable_bets=[
            "30-day Rank #9: +$1.21M",
            "All-time Rank #19: +$3.58M",
            "High volume: $82M",
            "Long-term profitable"
        ],
        estimated_volume=82104414,
        notes="30d RANK #9, All-time RANK #19. P&L: +$1.21M (30d), +$3.58M (all-time). Volume: $82M. 4% ROI - long-term profitable."
    ),

    # BOT/MARKET MAKER - 0x8dxd (Flow tracking only)
    "0x63ce342161250d705dc0b16df89036c8e5f9ba9a": WhaleInfo(
        address="0x63ce342161250d705dc0b16df89036c8e5f9ba9a",
        name="0x8dxd (BOT/MM) - Flow Only",
        source="polymarket.com/leaderboard",
        notable_bets=[
            "30-day Rank #14: +$746K",
            "HIGH VOLUME: $52.7M",
            "LOW ROI: 1.4%",
            "Likely bot or market maker"
        ],
        estimated_volume=52688260,
        notes="30d RANK #14. P&L: +$745,552. Volume: $52.7M. 1.4% ROI - high volume, thin margin. Likely bot/market maker. Useful for flow tracking only, not alpha signals."
    ),

    # ============================================================
    # INSTRUCTIONS TO GET REAL ADDRESSES:
    # ============================================================
    # 1. Visit: https://polymarket.com/leaderboard/overall/all/profit
    # 2. Click on each trader name above
    # 3. Copy their wallet address from the profile URL or page
    # 4. Replace "GET_ADDRESS_FROM_LEADERBOARD_Name" with the real address
    # 5. Update both the key and the address field
    # 6. Run: python3 scripts/collect_whale_data.py
    # ============================================================
    
    # TEMPLATE FOR OFFICIAL LEADERBOARD WHALES:
    # "0xFULL_ADDRESS_HERE": WhaleInfo(
    #     address="0xFULL_ADDRESS_HERE",
    #     name="USERNAME (Rank #X)",
    #     source="polymarket.com/leaderboard",
    #     notable_bets=["Notable trades if shown"],
    #     estimated_volume=VOLUME_NUMBER,
    #     notes="RANK #X. Total P&L: +$XXX. Volume: $XXX."
    # ),
}


# High-performing traders discovered through API analysis
# These are addresses with exceptional win rates or P&L
# Source: Polywhaler.com leaderboard (active recent performers)
HIGH_PERFORMERS: Dict[str, WhaleInfo] = {
    # ============================================================
    # POLYWHALER LEADERBOARD (Active High Performers)
    # Source: https://www.polywhaler.com/leaderboard
    # These are traders with exceptional recent performance (smart money score)
    # ============================================================
    
    # TO ADD: Visit https://www.polywhaler.com/leaderboard and click on these traders
    # to get their full wallet addresses, then add them here:
    #
    # TOP 10 POLYWHALER TRADERS:
    # 1. jokerfucker: 100% WR, +$341k profit, score: 76/15 ⭐⭐⭐
    # 2. LucasMeow: 100% WR, +$47k profit, score: 69/12
    # 5. hgfhff: 100% WR, +$24k profit, score: 67/39
    # 12. limosine: 88.5% WR, +$50k profit, score: 65/15
    # 16. Trump2028: 94.1% WR, +$50k profit, score: 64/11
    # 22. ForesightOracle: 100% WR, +$48k profit, score: 63/16
    # 27. zhudid: 45.8% WR, +$115k profit, score: 63/30 (HIGH VOLUME!)
    # 31. bioo: 56.3% WR, +$323k profit, score: 62/20 (HIGHEST PROFIT!)
    # 45. testfinney: 100% WR, +$54k profit, score: 59/20
    # 49. johnnyapple: 80% WR, +$77k profit, score: 58/20
    #
    # TEMPLATE FOR POLYWHALER TRADERS:
    # "0xFULL_ADDRESS_HERE": WhaleInfo(
    #     address="0xFULL_ADDRESS_HERE",
    #     name="USERNAME (Polywhaler Rank #X)",
    #     source="polywhaler.com/leaderboard",
    #     notable_bets=["Win rate: XX%", "Recent P&L: +$XXk"],
    #     estimated_volume=PNL_AMOUNT,
    #     notes="Polywhaler Rank #X. Win Rate: XX%. Smart Money Score: XX/XX. Active recent performer."
    # ),
    #
    # HOW TO ADD:
    # 1. Visit https://www.polywhaler.com/leaderboard
    # 2. Click on each trader name to view profile
    # 3. Copy their wallet address
    # 4. Add using the template above
    # ============================================================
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


async def persist_discovered_whale(
    session: Any,
    address: str,
    name: Optional[str] = None,
    source: str = "api_discovery",
    estimated_volume: Optional[float] = None,
    metadata: Optional[dict] = None,
) -> None:
    """Persist a discovered whale to the discovered_whales table (async upsert).

    Call this alongside add_discovered_whale() at every discovery site so that
    whales survive service restarts.  Failures are logged but never propagate —
    the in-memory add is the primary path; DB is a durability layer.

    Args:
        session: Async SQLAlchemy session.
        address: Lowercase wallet address.
        name: Human-readable label.
        source: Discovery method (leaderboard_discovery / api_discovery / new_trader_detector).
        estimated_volume: Approximate USD volume.
        metadata: Any extra data to store (e.g. notable_bets list).
    """
    from sqlalchemy import text as sa_text
    import structlog
    _log = structlog.get_logger(__name__)
    try:
        import json as _json
        meta_str = _json.dumps(metadata) if metadata else None
        await session.execute(sa_text("""
            INSERT INTO discovered_whales (address, name, source, estimated_volume, metadata, discovered_at, updated_at)
            VALUES (:address, :name, :source, :estimated_volume, CAST(:metadata AS jsonb), NOW(), NOW())
            ON CONFLICT (address) DO UPDATE SET
                name = EXCLUDED.name,
                source = EXCLUDED.source,
                estimated_volume = EXCLUDED.estimated_volume,
                metadata = EXCLUDED.metadata,
                updated_at = NOW()
        """), {
            "address": address.lower(),
            "name": name,
            "source": source,
            "estimated_volume": estimated_volume,
            "metadata": meta_str,
        })
        await session.commit()
    except Exception as e:
        _log.warning("persist_discovered_whale_failed", address=address[:10], error=str(e))
        try:
            await session.rollback()
        except Exception:
            pass


def load_discovered_whales_from_db(session: Any) -> int:
    """Load persisted discovered whales from DB into the in-memory manager (sync).

    Call once at service startup after DB is available. Returns the number of
    whales loaded.  Failures are logged but never raise.

    Args:
        session: Sync SQLAlchemy session.

    Returns:
        Number of whales loaded into memory.
    """
    from sqlalchemy import text as sa_text
    import structlog
    _log = structlog.get_logger(__name__)
    try:
        rows = session.execute(sa_text(
            "SELECT address, name, source, estimated_volume, metadata FROM discovered_whales"
        )).fetchall()
        count = 0
        for row in rows:
            add_discovered_whale(
                address=row.address,
                name=row.name,
                source=row.source or "unknown",
                estimated_volume=row.estimated_volume,
            )
            count += 1
        _log.info("discovered_whales_loaded_from_db", count=count)
        return count
    except Exception as e:
        _log.warning("load_discovered_whales_from_db_failed", error=str(e))
        return 0


async def async_load_discovered_whales_from_db(session: Any) -> int:
    """Async variant of load_discovered_whales_from_db for use with AsyncSession.

    Identical semantics to the sync version — reads discovered_whales table,
    populates the in-memory CuratedWhaleManager.  Use this inside async startup
    hooks (e.g. WhaleActivityTracker.initialize_curated_whales).

    Args:
        session: Async SQLAlchemy session.

    Returns:
        Number of whales loaded into memory.
    """
    from sqlalchemy import text as sa_text
    import structlog
    _log = structlog.get_logger(__name__)
    try:
        result = await session.execute(sa_text(
            "SELECT address, name, source, estimated_volume FROM discovered_whales"
        ))
        rows = result.fetchall()
        count = 0
        for row in rows:
            add_discovered_whale(
                address=row.address,
                name=row.name,
                source=row.source or "unknown",
                estimated_volume=row.estimated_volume,
            )
            count += 1
        _log.info("discovered_whales_loaded_from_db", count=count, mode="async")
        return count
    except Exception as e:
        _log.warning("load_discovered_whales_from_db_failed", error=str(e), mode="async")
        return 0


# Sources for discovering new whales:
# 1. Polymarket Twitter (@Polymarket) - announces big bets
# 2. r/Polymarket subreddit - community discussions
# 3. News articles - "Trader bets $X on Y"
# 4. Polymarket Discord - leaderboard discussions
# 5. On-chain analysis - large USDC transfers to Polymarket
# 6. Orderbook monitoring - large orders (if addresses available)
# 7. API discovery - high win rates and P&L from /positions endpoint
