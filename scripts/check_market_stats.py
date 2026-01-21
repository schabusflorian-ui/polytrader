#!/usr/bin/env python3
"""Quick script to check market statistics."""

from polytrader.data.storage import get_database
from sqlalchemy import text

db = get_database()
with db.session() as session:
    # Check volume distribution
    result = session.execute(text('''
        SELECT 
            COUNT(*) as total,
            COUNT(CASE WHEN volume_total > 0 THEN 1 END) as with_volume,
            COUNT(CASE WHEN volume_total > 100 THEN 1 END) as over_100,
            COUNT(CASE WHEN volume_total > 1000 THEN 1 END) as over_1000,
            AVG(volume_total) as avg_volume,
            MAX(volume_total) as max_volume,
            COUNT(CASE WHEN created_at < NOW() - INTERVAL '7 days' THEN 1 END) as older_than_7d,
            COUNT(CASE WHEN volume_total > 100 AND created_at < NOW() - INTERVAL '7 days' THEN 1 END) as meets_both
        FROM markets
    ''')).fetchone()
    
    print(f'\n📊 Market Statistics:')
    print(f'=' * 50)
    print(f'Total markets: {result.total:,}')
    print(f'Markets with ANY volume: {result.with_volume:,}')
    print(f'Markets with volume > $100: {result.over_100:,}')
    print(f'Markets with volume > $1000: {result.over_1000:,}')
    print(f'Average volume: ${result.avg_volume:,.2f}' if result.avg_volume else 'N/A')
    print(f'Max volume: ${result.max_volume:,.2f}' if result.max_volume else 'N/A')
    print(f'Markets older than 7 days: {result.older_than_7d:,}')
    print(f'Markets meeting BOTH criteria: {result.meets_both:,}')
    print(f'=' * 50)
