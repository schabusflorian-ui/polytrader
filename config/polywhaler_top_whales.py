"""
Top Whale Addresses from Polywhaler Leaderboard
Source: https://www.polywhaler.com/leaderboard
Retrieved: January 20, 2026

Format: (username, address_suffix, win_rate, pnl, score1, score2)
Note: Addresses are truncated - you need to visit Polywhaler to get full addresses
"""

from polytrader.analytics.factors.curated_whales import WhaleInfo

# Top performers from Polywhaler leaderboard
# To get full addresses: Visit https://www.polywhaler.com/leaderboard and click on each trader
POLYWHALER_TOP_WHALES = {
    # Rank 1 - Exceptional performer
    "0x68469a...39b797": WhaleInfo(
        address="0x68469a...39b797",  # REPLACE WITH FULL ADDRESS from Polywhaler
        name="jokerfucker (Polywhaler #1)",
        source="polywhaler.com/leaderboard",
        notable_bets=["100% win rate", "Top Polywhaler performer"],
        estimated_volume=341752,  # +$341,752.35 P&L
        notes="Rank #1 on Polywhaler. 100% win rate, $341k+ profit, score: 76/15"
    ),
    
    # Rank 2 - Strong performer
    "0x7f3c89...f05613": WhaleInfo(
        address="0x7f3c89...f05613",  # REPLACE WITH FULL ADDRESS
        name="LucasMeow (Polywhaler #2)",
        source="polywhaler.com/leaderboard",
        notable_bets=["100% win rate"],
        estimated_volume=47895,  # +$47,895.84 P&L
        notes="Rank #2 on Polywhaler. 100% win rate, $47k+ profit, score: 69/12"
    ),
    
    # Rank 5 - Consistent winner
    "0x92a542...4f9631": WhaleInfo(
        address="0x92a542...4f9631",  # REPLACE WITH FULL ADDRESS
        name="hgfhff (Polywhaler #5)",
        source="polywhaler.com/leaderboard",
        notable_bets=["100% win rate"],
        estimated_volume=24089,  # +$24,089.08 P&L
        notes="Rank #5 on Polywhaler. 100% win rate, $24k+ profit, score: 67/39"
    ),
    
    # Rank 12 - High profit
    "0x0ababd...87eea1": WhaleInfo(
        address="0x0ababd...87eea1",  # REPLACE WITH FULL ADDRESS
        name="limosine (Polywhaler #12)",
        source="polywhaler.com/leaderboard",
        notable_bets=["88.5% win rate"],
        estimated_volume=50347,  # +$50,347.47 P&L
        notes="Rank #12 on Polywhaler. 88.5% win rate, $50k+ profit, score: 65/15"
    ),
    
    # Rank 16 - Political trader
    "0x2e0b70...d48070": WhaleInfo(
        address="0x2e0b70...d48070",  # REPLACE WITH FULL ADDRESS
        name="Trump2028 (Polywhaler #16)",
        source="polywhaler.com/leaderboard",
        notable_bets=["94.1% win rate", "Political markets"],
        estimated_volume=50458,  # +$50,458.83 P&L
        notes="Rank #16 on Polywhaler. 94.1% win rate, $50k+ profit, score: 64/11"
    ),
    
    # Rank 22 - Verified performer
    "0x7072dd...a53413": WhaleInfo(
        address="0x7072dd...a53413",  # REPLACE WITH FULL ADDRESS
        name="ForesightOracle (Polywhaler #22)",
        source="polywhaler.com/leaderboard",
        notable_bets=["100% win rate"],
        estimated_volume=48117,  # +$48,117.74 P&L
        notes="Rank #22 on Polywhaler. 100% win rate, $48k+ profit, score: 63/16"
    ),
    
    # Rank 27 - High volume
    "0xf2f026...d7a7b7": WhaleInfo(
        address="0xf2f026...d7a7b7",  # REPLACE WITH FULL ADDRESS
        name="zhudid (Polywhaler #27)",
        source="polywhaler.com/leaderboard",
        notable_bets=["$115k+ profit"],
        estimated_volume=115979,  # +$115,979.33 P&L
        notes="Rank #27 on Polywhaler. 45.8% win rate but massive $115k+ profit, score: 63/30"
    ),
    
    # Rank 31 - Top earner
    "0xdd5453...c8b245": WhaleInfo(
        address="0xdd5453...c8b245",  # REPLACE WITH FULL ADDRESS
        name="bioo (Polywhaler #31)",
        source="polywhaler.com/leaderboard",
        notable_bets=["$323k+ profit", "Highest profit on list"],
        estimated_volume=323168,  # +$323,168.56 P&L
        notes="Rank #31 on Polywhaler. 56.3% win rate but HIGHEST profit: $323k+, score: 62/20"
    ),
    
    # Rank 45 - Solid performer
    "0x59cd67...9e92d2": WhaleInfo(
        address="0x59cd67...9e92d2",  # REPLACE WITH FULL ADDRESS
        name="testfinney (Polywhaler #45)",
        source="polywhaler.com/leaderboard",
        notable_bets=["100% win rate"],
        estimated_volume=54539,  # +$54,539.50 P&L
        notes="Rank #45 on Polywhaler. 100% win rate, $54k+ profit, score: 59/20"
    ),
    
    # Rank 49 - Consistent profit
    "0xe1a0aa...9afad0": WhaleInfo(
        address="0xe1a0aa...9afad0",  # REPLACE WITH FULL ADDRESS
        name="johnnyapple (Polywhaler #49)",
        source="polywhaler.com/leaderboard",
        notable_bets=["80% win rate"],
        estimated_volume=77514,  # +$77,514.69 P&L
        notes="Rank #49 on Polywhaler. 80% win rate, $77k+ profit, score: 58/20"
    ),
}


# Key insights from Polywhaler leaderboard:
# 
# TOP 3 WHALES BY PROFIT:
# 1. jokerfucker - $341k (100% win rate) ⭐⭐⭐
# 2. bioo - $323k (56.3% win rate but huge volume)
# 3. zhudid - $115k (45.8% win rate but massive bets)
#
# TOP 5 BY WIN RATE (100%):
# 1. jokerfucker - $341k
# 2. LucasMeow - $47k
# 3. hgfhff - $24k
# 4. ForesightOracle - $48k
# 5. testfinney - $54k
#
# RECOMMENDED STARTER SET (Top 5):
# - jokerfucker (best overall)
# - bioo (highest profit)
# - LucasMeow (consistent winner)
# - Trump2028 (political specialist)
# - ForesightOracle (named oracle!)


def get_polywhaler_addresses() -> list[str]:
    """Get list of Polywhaler whale addresses for tracking.
    
    Returns:
        List of wallet addresses (need to be completed with full addresses)
    """
    return list(POLYWHALER_TOP_WHALES.keys())


# NEXT STEPS:
# 1. Visit https://www.polywhaler.com/leaderboard
# 2. Click on each trader name to get their FULL wallet address
# 3. Replace the truncated addresses above with full addresses
# 4. Import into curated_whales.py or use directly
# 5. Run: python3 scripts/collect_whale_data.py
