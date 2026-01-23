#!/usr/bin/env python3
"""Analyze blockers for Agent 01 strategies."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent / "src"))

from polytrader.data.storage import get_database
from polytrader.data.storage.models import MarketModel, OutcomeModel
from sqlalchemy.orm import joinedload

db = get_database()
with db.session() as session:
    # Check liquidity distribution
    markets = session.query(MarketModel).filter(MarketModel.status == 'open').limit(50).all()
    
    liquidity_values = [float(m.liquidity) if m.liquidity else 0 for m in markets]
    non_zero = [l for l in liquidity_values if l > 0]
    
    print('=' * 80)
    print('LIQUIDITY ANALYSIS')
    print('=' * 80)
    print(f'Total markets: {len(markets)}')
    print(f'Markets with liquidity > 0: {len(non_zero)} ({len(non_zero)/len(markets)*100:.1f}%)')
    print(f'Markets with liquidity >= 500: {sum(1 for l in liquidity_values if l >= 500)} ({sum(1 for l in liquidity_values if l >= 500)/len(markets)*100:.1f}%)')
    print(f'Markets with liquidity >= 100: {sum(1 for l in liquidity_values if l >= 100)} ({sum(1 for l in liquidity_values if l >= 100)/len(markets)*100:.1f}%)')
    print(f'Markets with liquidity >= 50: {sum(1 for l in liquidity_values if l >= 50)} ({sum(1 for l in liquidity_values if l >= 50)/len(markets)*100:.1f}%)')
    if non_zero:
        print(f'Min liquidity: ${min(non_zero):.2f}')
        print(f'Max liquidity: ${max(non_zero):.2f}')
        print(f'Avg liquidity: ${sum(non_zero)/len(non_zero):.2f}')
        print(f'Median liquidity: ${sorted(non_zero)[len(non_zero)//2]:.2f}')
    
    # Check price distribution
    print()
    print('=' * 80)
    print('PRICE ANALYSIS')
    print('=' * 80)
    
    # Get outcomes for these markets
    market_ids = [m.id for m in markets]
    outcomes = session.query(OutcomeModel).filter(OutcomeModel.market_id.in_(market_ids)).all()
    
    prices = []
    for o in outcomes:
        if o.price is not None:
            try:
                prices.append(float(o.price))
            except (ValueError, TypeError):
                pass
    
    valid_prices = [p for p in prices if 0 < p < 1]
    invalid_prices = [p for p in prices if p <= 0 or p >= 1]
    null_prices_count = len([o for o in outcomes if o.price is None])
    
    print(f'Total outcomes: {len(outcomes)}')
    print(f'Valid prices (0 < price < 1): {len(valid_prices)} ({len(valid_prices)/len(prices)*100:.1f}% of non-null)')
    print(f'Invalid prices (<= 0 or >= 1): {len(invalid_prices)} ({len(invalid_prices)/len(prices)*100:.1f}% of non-null)')
    print(f'Null prices: {null_prices_count} ({null_prices_count/len(outcomes)*100:.1f}%)')
    
    if invalid_prices:
        print(f'\nInvalid price examples: {invalid_prices[:10]}')
        print(f'  Count of prices = 0: {sum(1 for p in invalid_prices if p == 0)}')
        print(f'  Count of prices = 1: {sum(1 for p in invalid_prices if p == 1)}')
        print(f'  Count of prices > 1: {sum(1 for p in invalid_prices if p > 1)}')
        print(f'  Count of prices < 0: {sum(1 for p in invalid_prices if p < 0)}')
    
    if valid_prices:
        print(f'\nValid price range: {min(valid_prices):.4f} - {max(valid_prices):.4f}')
        print(f'Valid price median: {sorted(valid_prices)[len(valid_prices)//2]:.4f}')
    
    # Check markets with both valid prices and liquidity
    print()
    print('=' * 80)
    print('MARKET QUALITY ANALYSIS')
    print('=' * 80)
    
    markets_with_data = 0
    for market in markets:
        has_liquidity = market.liquidity and float(market.liquidity) >= 100
        market_outcomes = [o for o in outcomes if o.market_id == market.id]
        has_valid_price = any(o.price and 0 < float(o.price) < 1 for o in market_outcomes)
        
        if has_liquidity and has_valid_price:
            markets_with_data += 1
    
    print(f'Markets with liquidity >= $100 AND valid prices: {markets_with_data}/{len(markets)} ({markets_with_data/len(markets)*100:.1f}%)')
