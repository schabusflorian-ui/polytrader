"""Quick diagnostic: Check market liquidity distribution in Railway database."""

from polytrader.data.storage import get_database
from datetime import datetime, timedelta, timezone
from sqlalchemy import text

def main():
    db = get_database()

    with db.session() as session:
        # Check total markets and liquidity distribution
        result = session.execute(text("""
            SELECT
                COUNT(*) as total_markets,
                COUNT(CASE WHEN status = 'open' THEN 1 END) as open_markets,
                COUNT(CASE WHEN liquidity >= 50000 THEN 1 END) as high_tier,
                COUNT(CASE WHEN liquidity >= 5000 AND liquidity < 50000 THEN 1 END) as medium_tier,
                COUNT(CASE WHEN liquidity >= 500 AND liquidity < 5000 THEN 1 END) as low_tier,
                COUNT(CASE WHEN liquidity < 500 THEN 1 END) as filter_tier,
                AVG(liquidity) as avg_liquidity,
                MAX(liquidity) as max_liquidity,
                MIN(end_date) as earliest_close,
                MAX(end_date) as latest_close
            FROM markets
        """))

        row = result.fetchone()

        print("=" * 60)
        print("MARKET LIQUIDITY DIAGNOSTIC")
        print("=" * 60)
        print(f"Total markets:         {row[0]:,}")
        print(f"Open markets:          {row[1]:,}")
        print()
        print("LIQUIDITY TIER DISTRIBUTION:")
        print(f"  HIGH (>=$50k):       {row[2]:,} markets")
        print(f"  MEDIUM ($5k-$50k):   {row[3]:,} markets")
        print(f"  LOW ($500-$5k):      {row[4]:,} markets")
        print(f"  FILTER (<$500):      {row[5]:,} markets")
        print()
        print(f"Average liquidity:     ${row[6]:,.2f}" if row[6] else "Average liquidity:     N/A")
        print(f"Max liquidity:         ${row[7]:,.2f}" if row[7] else "Max liquidity:         N/A")
        print()
        print(f"Earliest close date:   {row[8]}")
        print(f"Latest close date:     {row[9]}")
        print()

        # Check how many markets would pass the current filter
        now = datetime.now(timezone.utc)
        one_week_later = now + timedelta(hours=168)
        one_hour_later = now + timedelta(hours=1)

        result2 = session.execute(text(f"""
            SELECT COUNT(*)
            FROM markets
            WHERE status = 'open'
              AND liquidity >= 500
              AND end_date > '{one_hour_later.isoformat()}'
              AND end_date < '{one_week_later.isoformat()}'
        """))

        passing = result2.fetchone()[0]
        print(f"Markets passing current filter: {passing:,}")
        print(f"  (status=open, liquidity>=500, closes in 1hr-168hr)")
        print("=" * 60)

if __name__ == "__main__":
    main()
