"""
Official Polymarket Leaderboard - Top Whales by All-Time Profit
Source: https://polymarket.com/leaderboard/overall/all/profit
Retrieved: January 20, 2026

These are the BIGGEST whales on Polymarket with verified millions in profits.
Some have visible wallet addresses, others need to be looked up.
"""

from polytrader.analytics.factors.curated_whales import WhaleInfo

# Top 20 All-Time Profit Leaders from Official Polymarket Leaderboard
POLYMARKET_OFFICIAL_WHALES = {
    # Rank 1 - THE WHALE (Theo/GCR - we already have this one!)
    "0x56687bf447db6ffa42ffe2204a05edaa20f55839": WhaleInfo(
        address="0x56687bf447db6ffa42ffe2204a05edaa20f55839",
        name="Theo4 (Official Leaderboard #1)",
        source="polymarket.com/leaderboard",
        notable_bets=[
            "Popular Vote Winner 2024: +$8.4M",
            "Presidential Election 2024: +$10.5M"
        ],
        estimated_volume=43251303,  # $43.2M volume
        notes="RANK #1 ALL-TIME. Total profit: +$22,053,934. Volume: $43.2M. Biggest wins: $8.4M and $10.5M on 2024 election."
    ),
    
    # Rank 2 - Second biggest whale
    "USERNAME_Fredi9999": WhaleInfo(
        address="LOOKUP_ADDRESS",  # Visit profile to get full address
        name="Fredi9999 (Official Leaderboard #2)",
        source="polymarket.com/leaderboard",
        notable_bets=[
            "Presidential Election 2024: +$20.2M",
            "Popular Vote 2024: +$5.3M"
        ],
        estimated_volume=76643457,  # $76.6M volume!
        notes="RANK #2 ALL-TIME. Total profit: +$16,619,507. Volume: $76.6M. Made $20M on single bet!"
    ),
    
    # Rank 3 - Multi-million whale
    "USERNAME_Len9311238": WhaleInfo(
        address="LOOKUP_ADDRESS",
        name="Len9311238 (Official Leaderboard #3)",
        source="polymarket.com/leaderboard",
        notable_bets=[
            "Popular Vote 2024: +$4.2M"
        ],
        estimated_volume=16415857,  # $16.4M volume
        notes="RANK #3 ALL-TIME. Total profit: +$8,709,973. Volume: $16.4M."
    ),
    
    # Rank 4 - Expert trader
    "USERNAME_zxgngl": WhaleInfo(
        address="LOOKUP_ADDRESS",
        name="zxgngl (Official Leaderboard #4)",
        source="polymarket.com/leaderboard",
        notable_bets=[
            "Presidential Election 2024: +$18M"
        ],
        estimated_volume=40654926,  # $40.6M volume
        notes="RANK #4 ALL-TIME. Total profit: +$7,807,266. Volume: $40.6M. $18M single win!"
    ),
    
    # Rank 5 - Political specialist
    "USERNAME_RepTrump": WhaleInfo(
        address="LOOKUP_ADDRESS",
        name="RepTrump (Official Leaderboard #5)",
        source="polymarket.com/leaderboard",
        notable_bets=[
            "Popular Vote 2024: +$3.5M"
        ],
        estimated_volume=13983245,  # $13.9M volume
        notes="RANK #5 ALL-TIME. Total profit: +$7,532,410. Volume: $13.9M. Political markets specialist."
    ),
    
    # Rank 6 - Ultra high volume
    "USERNAME_kch123": WhaleInfo(
        address="LOOKUP_ADDRESS",
        name="kch123 (Official Leaderboard #6)",
        source="polymarket.com/leaderboard",
        notable_bets=[],
        estimated_volume=194386745,  # $194M volume!!!
        notes="RANK #6 ALL-TIME. Total profit: +$6,748,106. Volume: $194.3M (HIGHEST VOLUME!)"
    ),
    
    # Rank 7 - Consistent winner
    "USERNAME_PrincessCaro": WhaleInfo(
        address="LOOKUP_ADDRESS",
        name="PrincessCaro (Official Leaderboard #7)",
        source="polymarket.com/leaderboard",
        notable_bets=[
            "Presidential Election 2024: +$9.3M"
        ],
        estimated_volume=23538735,  # $23.5M volume
        notes="RANK #7 ALL-TIME. Total profit: +$6,083,643. Volume: $23.5M. $9.3M single win!"
    ),
    
    # Rank 8 - High volume trader
    "USERNAME_walletmobile": WhaleInfo(
        address="LOOKUP_ADDRESS",
        name="walletmobile (Official Leaderboard #8)",
        source="polymarket.com/leaderboard",
        notable_bets=[
            "Presidential Election 2024: +$9.9M"
        ],
        estimated_volume=32201693,  # $32.2M volume
        notes="RANK #8 ALL-TIME. Total profit: +$5,942,685. Volume: $32.2M. $9.9M single win!"
    ),
    
    # Rank 9 - Profitable trader
    "USERNAME_BetTom42": WhaleInfo(
        address="LOOKUP_ADDRESS",
        name="BetTom42 (Official Leaderboard #9)",
        source="polymarket.com/leaderboard",
        notable_bets=[
            "Popular Vote 2024: +$1.3M"
        ],
        estimated_volume=11215652,  # $11.2M volume
        notes="RANK #9 ALL-TIME. Total profit: +$5,642,136. Volume: $11.2M."
    ),
    
    # Rank 10 - Consistent performer
    "USERNAME_mikatrade77": WhaleInfo(
        address="LOOKUP_ADDRESS",
        name="mikatrade77 (Official Leaderboard #10)",
        source="polymarket.com/leaderboard",
        notable_bets=[
            "Popular Vote 2024: +$1.4M"
        ],
        estimated_volume=10884993,  # $10.8M volume
        notes="RANK #10 ALL-TIME. Total profit: +$5,147,999. Volume: $10.8M."
    ),
    
    # Rank 12 - Address visible!
    "0x006cc834Cc092684F1B56626E23BEdB3835c16ea": WhaleInfo(
        address="0x006cc834Cc092684F1B56626E23BEdB3835c16ea",
        name="Anonymous Whale (Official Leaderboard #12)",
        source="polymarket.com/leaderboard",
        notable_bets=[],
        estimated_volume=51887642,  # $51.8M volume
        notes="RANK #12 ALL-TIME. Total profit: +$4,364,345. Volume: $51.8M. Address visible!"
    ),
    
    # Rank 15 - Mega volume trader
    "USERNAME_swisstony": WhaleInfo(
        address="LOOKUP_ADDRESS",
        name="swisstony (Official Leaderboard #15)",
        source="polymarket.com/leaderboard",
        notable_bets=[],
        estimated_volume=265664087,  # $265M volume (INSANE!)
        notes="RANK #15 ALL-TIME. Total profit: +$3,984,586. Volume: $265.6M (HIGHEST!)"
    ),
    
    # Rank 17 - Address visible!
    "0x2005d16a84ceefa912d4e380cd32e7ff827875ea": WhaleInfo(
        address="0x2005d16a84ceefa912d4e380cd32e7ff827875ea",
        name="RN1 (Official Leaderboard #17)",
        source="polymarket.com/leaderboard",
        notable_bets=[],
        estimated_volume=144362534,  # $144.3M volume
        notes="RANK #17 ALL-TIME. Total profit: +$3,757,409. Volume: $144.3M. Address visible!"
    ),
    
    # Rank 20 - Ultra high volume
    "USERNAME_gmanas": WhaleInfo(
        address="LOOKUP_ADDRESS",
        name="gmanas (Official Leaderboard #20)",
        source="polymarket.com/leaderboard",
        notable_bets=[],
        estimated_volume=302040875,  # $302M volume (HIGHEST!)
        notes="RANK #20 ALL-TIME. Total profit: +$3,119,454. Volume: $302M (RECORD!)"
    ),
}


# KEY INSIGHTS FROM OFFICIAL LEADERBOARD:
#
# TOP 5 BY PROFIT (ALL-TIME):
# 1. Theo4 - $22.0M profit ($43M volume) ⭐⭐⭐
# 2. Fredi9999 - $16.6M profit ($76M volume)
# 3. Len9311238 - $8.7M profit ($16M volume)
# 4. zxgngl - $7.8M profit ($40M volume)
# 5. RepTrump - $7.5M profit ($13M volume)
#
# TOP 3 BY VOLUME (ULTRA-WHALES):
# 1. gmanas - $302M volume ($3.1M profit)
# 2. swisstony - $265M volume ($3.9M profit)
# 3. kch123 - $194M volume ($6.7M profit)
#
# BIGGEST SINGLE WINS:
# - Fredi9999: $20.2M on Presidential Election
# - zxgngl: $18M on Presidential Election  
# - PrincessCaro: $9.3M on Presidential Election
#
# ADDRESSES WE HAVE:
# ✅ 0x56687bf447db6ffa42ffe2204a05edaa20f55839 (Theo4)
# ✅ 0x006cc834Cc092684F1B56626E23BEdB3835c16ea (Rank #12)
# ✅ 0x2005d16a84ceefa912d4e380cd32e7ff827875ea (RN1)
#
# COMPARISON: Polywhaler vs Official
# - Polywhaler shows smaller traders ($50k-$300k range)
# - Official shows mega-whales ($3M-$22M range)
# - BOTH are valuable: Polywhaler for active traders, Official for proven winners
#
# RECOMMENDATION:
# - Track TOP 10 from Official (proven multi-million winners)
# - Track TOP 10 from Polywhaler (active high-performers)
# - Total: 20 high-quality whales


def get_official_whale_addresses() -> list[str]:
    """Get list of official Polymarket leaderboard whale addresses.
    
    Returns:
        List of wallet addresses (some need lookup)
    """
    return [addr for addr in POLYMARKET_OFFICIAL_WHALES.keys() if addr.startswith("0x")]


# NEXT STEPS:
# 1. Visit https://polymarket.com/leaderboard/overall/all/profit
# 2. Click on each username to view their profile page
# 3. Copy their wallet address from the profile
# 4. Replace "LOOKUP_ADDRESS" above with real addresses
# 5. Import into curated_whales.py
# 6. Run: python3 scripts/collect_whale_data.py
#
# NOTE: We already have 3 addresses (Theo4 + 2 anonymous)!
