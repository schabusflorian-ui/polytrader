#!/usr/bin/env python3
"""
Check which current markets (2024+) have historical data available.

Tests markets with different intervals and strategies to identify which ones have data.
"""

import sys
import time
from datetime import datetime, timedelta, timezone

# Add src to path
sys.path.insert(0, "src")

from polytrader.data.polymarket import CLOBClient
from polytrader.data.storage import get_database, MarketRepository, OutcomeRepository
from polytrader.core.logging import setup_logging, get_logger

setup_logging()
logger = get_logger(__name__)


def check_market_data(market_id: str, outcomes: list, clob_client: CLOBClient) -> dict:
    """Check if a market has historical data available.
    
    Tests different intervals and strategies to find data.
    
    Args:
        market_id: Market ID
        outcomes: List of outcomes with clob_token_id
        clob_client: CLOB API client
        
    Returns:
        Dictionary with market data availability info
    """
    result = {
        'market_id': market_id,
        'outcomes_checked': 0,
        'outcomes_with_data': 0,
        'data_found': False,
        'interval_used': None,
        'total_bars': 0,
        'strategies_tried': []
    }
    
    if not outcomes or not outcomes[0].clob_token_id:
        return result
    
    # Try different strategies in order of likelihood to work
    strategies = [
        {'interval': 'max', 'days': None, 'name': 'max interval (no date range)'},
        {'interval': '1d', 'days': 30, 'name': '1d interval (30 days)'},
        {'interval': '1d', 'days': 7, 'name': '1d interval (7 days)'},
        {'interval': '1h', 'days': 7, 'name': '1h interval (7 days)'},
    ]
    
    for strategy in strategies:
        try:
            outcome = outcomes[0]  # Check first outcome
            clob_token_id = outcome.clob_token_id
            
            params = {
                'token_id': clob_token_id,
                'market_id': market_id,
                'interval': strategy['interval']
            }
            
            if strategy['days']:
                end_date = datetime.now(timezone.utc)
                start_date = end_date - timedelta(days=strategy['days'])
                params['start_ts'] = int(start_date.timestamp())
                params['end_ts'] = int(end_date.timestamp())
            
            history = clob_client.get_price_history(**params)
            
            result['strategies_tried'].append({
                'strategy': strategy['name'],
                'bars_found': len(history) if history else 0,
                'success': bool(history and len(history) > 0)
            })
            
            if history and len(history) > 0:
                result['data_found'] = True
                result['interval_used'] = strategy['interval']
                result['total_bars'] = len(history)
                result['outcomes_checked'] = 1
                result['outcomes_with_data'] = 1
                # Found data, no need to try other strategies
                break
                
        except Exception as e:
            result['strategies_tried'].append({
                'strategy': strategy['name'],
                'error': str(e)[:100]
            })
            continue
    
    return result


def main():
    """Check which current markets have data."""
    db = get_database()
    clob_client = CLOBClient()
    
    print("=" * 80)
    print("Checking Current Markets (2024+) for Historical Data")
    print("=" * 80)
    print()
    
    # Get current markets (2024+)
    with db.session() as session:
        m_repo = MarketRepository(session)
        o_repo = OutcomeRepository(session)
        
        all_markets = m_repo.list_open(limit=10000)
        current_markets = []
        
        for market in all_markets:
            if market.end_date and market.end_date >= datetime(2024, 1, 1):
                outcomes = o_repo.get_by_market(market.id)
                if outcomes and outcomes[0].clob_token_id:
                    current_markets.append({
                        'id': market.id,
                        'question': market.question,
                        'end_date': market.end_date,
                        'outcomes': outcomes
                    })
        
        print(f"Found {len(current_markets)} current markets (2024+) with valid outcomes")
        print(f"Checking first 50 markets for data availability...\n")
        
        markets_with_data = []
        markets_without_data = []
        
        for i, market_data in enumerate(current_markets[:50], 1):
            market_id = market_data['id']
            question = market_data['question'][:60]
            
            print(f"[{i}/50] Checking {market_id}: {question}...")
            
            result = check_market_data(
                market_id=market_id,
                outcomes=market_data['outcomes'],
                clob_client=clob_client
            )
            
            if result['data_found']:
                markets_with_data.append({
                    'market_id': market_id,
                    'question': question,
                    'total_bars': result['total_bars'],
                    'interval': result['interval_used']
                })
                print(f"  ✓ Found {result['total_bars']} bars (interval: {result['interval_used']})")
            else:
                markets_without_data.append({
                    'market_id': market_id,
                    'question': question
                })
                print(f"  ✗ No data")
            
            time.sleep(0.3)  # Rate limiting
        
        print()
        print("=" * 80)
        print("RESULTS")
        print("=" * 80)
        print(f"Markets WITH data: {len(markets_with_data)}")
        print(f"Markets WITHOUT data: {len(markets_without_data)}")
        print()
        
        if markets_with_data:
            print("Markets with data (first 20):")
            for m in markets_with_data[:20]:
                print(f"  {m['market_id']}: {m['total_bars']} bars ({m['interval']}) - {m['question']}...")
        
        # Save results for backfill script
        if markets_with_data:
            market_ids = [m['market_id'] for m in markets_with_data]
            print()
            print(f"Market IDs with data (for backfill):")
            print(f"  {', '.join(market_ids[:20])}")
        
        print()
        print("=" * 80)
    
    clob_client.close()


if __name__ == "__main__":
    main()
