"""
Alternative Data Usage Examples.

Shows how to use alternative data in:
1. Strategy agents
2. Signal fusion
3. Risk management
4. Market analysis
"""

import asyncio
from decimal import Decimal

from polytrader.core.models_polymarket import Market
from polytrader.data.alternative.alternative_data_service import get_alternative_data_service
from polytrader.signals.polymarket.alternative_data_signals import AlternativeDataSignalGenerator


# ============================================
# EXAMPLE 1: Basic Usage in Strategy Agent
# ============================================

async def example_strategy_agent_basic():
    """Show basic usage in a strategy agent."""
    print("\n" + "="*70)
    print("EXAMPLE 1: Strategy Agent - Basic Usage")
    print("="*70)
    
    # Initialize service
    alt_data = get_alternative_data_service()
    
    # Example market
    market_id = "test_market_123"
    
    # Get sentiment for decision making
    sentiment = alt_data.get_combined_sentiment(market_id, hours=24)
    
    print(f"\nMarket: {market_id}")
    print(f"Combined Sentiment: {sentiment['combined_sentiment']:+.2f}")
    print(f"Confidence: {sentiment['confidence']:.2%}")
    print(f"News Articles: {sentiment['news_count']}")
    print(f"Social Mentions: {sentiment['social_count']}")
    print(f"Breaking News: {'Yes' if sentiment['has_breaking_news'] else 'No'}")
    print(f"Trending: {'Yes' if sentiment['is_trending'] else 'No'}")
    
    # Use in trading decision
    if sentiment['combined_sentiment'] > 0.5 and sentiment['confidence'] > 0.7:
        print("\n✓ Decision: STRONG BUY signal from alternative data")
    elif sentiment['combined_sentiment'] < -0.5 and sentiment['confidence'] > 0.7:
        print("\n✓ Decision: STRONG SELL signal from alternative data")
    else:
        print("\n→ Decision: Wait for clearer signal")


# ============================================
# EXAMPLE 2: Signal Generation
# ============================================

async def example_signal_generation():
    """Show how to generate signals from alternative data."""
    print("\n" + "="*70)
    print("EXAMPLE 2: Signal Generation")
    print("="*70)
    
    # Initialize signal generator
    signal_gen = AlternativeDataSignalGenerator()
    
    # Create example market
    from datetime import datetime
    market = Market(
        id="test_market_456",
        question="Will Bitcoin reach $100k by end of 2024?",
        description="Bitcoin price prediction",
        end_date=datetime(2024, 12, 31),
        liquidity=Decimal("50000"),
        volume=Decimal("200000"),
        outcomes=[
            type('Outcome', (), {'id': 'yes_outcome', 'name': 'Yes'})(),
            type('Outcome', (), {'id': 'no_outcome', 'name': 'No'})(),
        ],
        active=True,
        closed=False,
        archived=False,
    )
    
    # Generate all signals
    signals = signal_gen.generate_all_signals(market)
    
    print(f"\nMarket: {market.question}")
    print(f"Generated {len(signals)} signal(s):")
    
    for signal in signals:
        print(f"\n  Source: {signal.source}")
        print(f"  Direction: {signal.direction}")
        print(f"  Strength: {signal.strength:.2%}")
        print(f"  Confidence: {signal.confidence:.2%}")
        print(f"  Reasoning: {signal.reasoning}")


# ============================================
# EXAMPLE 3: Signal Fusion
# ============================================

async def example_signal_fusion():
    """Show how to combine alternative data with other signals."""
    print("\n" + "="*70)
    print("EXAMPLE 3: Signal Fusion")
    print("="*70)
    
    alt_data = get_alternative_data_service()
    market_id = "test_market_789"
    
    # Get alternative data signal
    alt_signal_strength = alt_data.generate_sentiment_signal_strength(market_id, hours=24)
    
    # Simulate other signals (would come from other strategy agents)
    technical_signal = 0.6  # From technical analysis
    fundamental_signal = 0.4  # From fundamental analysis
    
    # Combine signals with weights
    weights = {
        'alternative_data': 0.25,  # 25% weight
        'technical': 0.50,         # 50% weight
        'fundamental': 0.25,       # 25% weight
    }
    
    combined_signal = (
        alt_signal_strength * weights['alternative_data'] +
        technical_signal * weights['technical'] +
        fundamental_signal * weights['fundamental']
    )
    
    print(f"\nMarket: {market_id}")
    print(f"\nIndividual Signals:")
    print(f"  Alternative Data: {alt_signal_strength:+.2f}")
    print(f"  Technical: {technical_signal:+.2f}")
    print(f"  Fundamental: {fundamental_signal:+.2f}")
    print(f"\nCombined Signal: {combined_signal:+.2f}")
    
    if combined_signal > 0.5:
        print("✓ Final Decision: BUY")
    elif combined_signal < -0.5:
        print("✓ Final Decision: SELL")
    else:
        print("→ Final Decision: HOLD")


# ============================================
# EXAMPLE 4: Risk Management
# ============================================

async def example_risk_management():
    """Show how to use alternative data for risk management."""
    print("\n" + "="*70)
    print("EXAMPLE 4: Risk Management")
    print("="*70)
    
    alt_data = get_alternative_data_service()
    market_id = "test_market_101"
    
    # Check if market should be avoided
    should_avoid, reason = alt_data.should_avoid_market(market_id)
    
    print(f"\nMarket: {market_id}")
    print(f"Risk Check: {'⚠️  AVOID' if should_avoid else '✓ OK'}")
    if should_avoid:
        print(f"Reason: {reason}")
    
    # Check for breaking news (higher risk)
    has_breaking = alt_data.has_breaking_news(market_id, hours=6)
    if has_breaking:
        print("\n⚠️  Breaking news detected - increase volatility buffer")
    
    # Check trending status (momentum risk)
    is_trending, trend_score = alt_data.is_trending(market_id)
    if is_trending:
        print(f"\n📈 Market trending (score: {trend_score:.1f}) - momentum risk")


# ============================================
# EXAMPLE 5: Arbitrage Detection
# ============================================

async def example_arbitrage():
    """Show how to detect and act on arbitrage opportunities."""
    print("\n" + "="*70)
    print("EXAMPLE 5: Arbitrage Detection")
    print("="*70)
    
    alt_data = get_alternative_data_service()
    
    # Get arbitrage opportunities
    opportunities = alt_data.get_arbitrage_opportunities(
        min_differential=0.05,  # 5% minimum
        limit=5
    )
    
    print(f"\nFound {len(opportunities)} arbitrage opportunity/ies:\n")
    
    for i, opp in enumerate(opportunities, 1):
        print(f"{i}. Market: {opp['polymarket_market_id']}")
        print(f"   Platform: {opp['platform']} ({opp['platform_ticker']})")
        print(f"   Price Differential: {opp['price_differential']:+.1%}")
        print(f"   Arbitrage Size: {opp['arbitrage_size']:.1%}")
        print(f"   Action: {'BUY Polymarket (undervalued)' if opp['price_differential'] > 0 else 'SELL Polymarket (overvalued)'}")
        print()


# ============================================
# EXAMPLE 6: Market Screening
# ============================================

async def example_market_screening():
    """Show how to screen markets using alternative data."""
    print("\n" + "="*70)
    print("EXAMPLE 6: Market Screening")
    print("="*70)
    
    alt_data = get_alternative_data_service()
    
    # Example: Screen for markets with strong signals
    test_markets = ["market_1", "market_2", "market_3"]
    
    scored_markets = []
    
    for market_id in test_markets:
        # Get combined sentiment
        sentiment = alt_data.get_combined_sentiment(market_id, hours=24)
        
        # Calculate opportunity score
        score = abs(sentiment['combined_sentiment']) * sentiment['confidence']
        
        # Boost for breaking news or trending
        if sentiment['has_breaking_news']:
            score *= 1.3
        if sentiment['is_trending']:
            score *= 1.2
        
        scored_markets.append({
            'market_id': market_id,
            'score': score,
            'sentiment': sentiment['combined_sentiment'],
            'confidence': sentiment['confidence'],
            'breaking_news': sentiment['has_breaking_news'],
            'trending': sentiment['is_trending'],
        })
    
    # Sort by score
    scored_markets.sort(key=lambda x: x['score'], reverse=True)
    
    print("\nMarkets ranked by opportunity score:\n")
    for i, m in enumerate(scored_markets, 1):
        print(f"{i}. Market: {m['market_id']}")
        print(f"   Score: {m['score']:.2f}")
        print(f"   Sentiment: {m['sentiment']:+.2f} (confidence: {m['confidence']:.2%})")
        flags = []
        if m['breaking_news']:
            flags.append("🔥 Breaking")
        if m['trending']:
            flags.append("📈 Trending")
        if flags:
            print(f"   Flags: {' | '.join(flags)}")
        print()


# ============================================
# Run All Examples
# ============================================

async def main():
    """Run all examples."""
    print("\n" + "="*70)
    print("ALTERNATIVE DATA USAGE EXAMPLES")
    print("="*70)
    
    await example_strategy_agent_basic()
    await example_signal_generation()
    await example_signal_fusion()
    await example_risk_management()
    await example_arbitrage()
    await example_market_screening()
    
    print("\n" + "="*70)
    print("All examples completed!")
    print("="*70)
    print()


if __name__ == "__main__":
    asyncio.run(main())
