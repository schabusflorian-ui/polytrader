#!/usr/bin/env python3
"""
Fetch Historical Data from DeltaBase.

DeltaBase provides free historical data for Kalshi and Polymarket.
- Website: https://www.deltabase.tech
- BigQuery Dataset: deltabase-public

This script helps you download CSVs or query the BigQuery dataset.

Usage:
    # Download CSV data
    python scripts/fetch_deltabase_data.py --download --output data/deltabase/
    
    # Query via BigQuery (requires credentials)
    python scripts/fetch_deltabase_data.py --query
"""

import sys
from pathlib import Path
import argparse

print("""
================================================================================
📊 DeltaBase Historical Data Fetcher
================================================================================

DeltaBase provides FREE historical data for Kalshi & Polymarket!

🌐 Access Options:

1. 📥 CSV Downloads (No auth required)
   → Visit: https://www.deltabase.tech
   → Download daily market data and trades
   → Free beta includes last 7 days

2. 🔍 BigQuery Public Dataset (Free tier available)
   → Dataset: deltabase-public
   → SQL queries for markets & trades
   → Requires Google Cloud account (free tier: 1TB/month)

3. 💼 Pro Access (Paid)
   → Full historical archives
   → Real-time updates
   → API access

================================================================================

📖 Setup Instructions:

1. For CSV downloads:
   - Visit https://www.deltabase.tech
   - Click "Download Data"
   - Select date range and platform (Kalshi/Polymarket)

2. For BigQuery access:
   a. Create Google Cloud account (free tier available)
   b. Install: pip install google-cloud-bigquery
   c. Run: gcloud auth application-default login
   d. Query the public dataset: deltabase-public

Example BigQuery query:
```sql
SELECT 
    market_id,
    market_title,
    trade_timestamp,
    price,
    volume
FROM `deltabase-public.kalshi.trades`
WHERE DATE(trade_timestamp) >= DATE_SUB(CURRENT_DATE(), INTERVAL 7 DAY)
ORDER BY trade_timestamp DESC
LIMIT 1000
```

================================================================================

Would you like me to:
1. Create a BigQuery setup script?
2. Create a CSV import script for downloaded data?
3. Build a database schema for storing DeltaBase data?

Let me know and I'll help you get set up!
""")


def main():
    parser = argparse.ArgumentParser(description="Fetch data from DeltaBase")
    parser.add_argument('--download', action='store_true', help='Show CSV download instructions')
    parser.add_argument('--query', action='store_true', help='Show BigQuery instructions')
    parser.add_argument('--setup-bigquery', action='store_true', help='Setup BigQuery client')
    
    args = parser.parse_args()
    
    if args.download:
        print("\n📥 CSV Download Steps:")
        print("1. Visit: https://www.deltabase.tech")
        print("2. Navigate to 'Data' or 'Downloads' section")
        print("3. Select platform: Kalshi")
        print("4. Choose date range (free tier: last 7 days)")
        print("5. Download CSV files")
        print("6. Place in: data/deltabase/")
        print("\nThen run our import script to load into database!")
    
    elif args.query:
        print("\n🔍 BigQuery Query Example:")
        print("""
from google.cloud import bigquery

client = bigquery.Client()

query = '''
SELECT 
    market_id,
    market_title,
    trade_timestamp,
    price,
    volume
FROM `deltabase-public.kalshi.trades`
WHERE DATE(trade_timestamp) >= DATE_SUB(CURRENT_DATE(), INTERVAL 7 DAY)
ORDER BY trade_timestamp DESC
LIMIT 1000
'''

results = client.query(query).result()
for row in results:
    print(f"{row.market_id}: ${row.price} at {row.trade_timestamp}")
""")
    
    elif args.setup_bigquery:
        print("\n⚙️  BigQuery Setup Steps:")
        print("1. Install: pip install google-cloud-bigquery")
        print("2. Authenticate: gcloud auth application-default login")
        print("3. Run queries against: deltabase-public")
    
    else:
        print("\n💡 Run with --download, --query, or --setup-bigquery for specific instructions")


if __name__ == '__main__':
    main()
