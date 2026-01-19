#!/usr/bin/env python3
"""
PostgreSQL Health Check Script

Checks database connectivity, performance, and configuration.
Useful for monitoring and troubleshooting.
"""

import sys
import time
from datetime import datetime, timedelta
from decimal import Decimal

try:
    from polytrader.core.config import get_settings
    from polytrader.core.logging import setup_logging, get_logger
    from polytrader.data.storage import get_database
    from sqlalchemy import text
except ImportError:
    print("Error: polytrader package not found. Run from project root with virtualenv activated.")
    sys.exit(1)

setup_logging()
logger = get_logger(__name__)


def check_connection():
    """Check basic database connectivity."""
    print("=" * 80)
    print("1. Connection Check")
    print("=" * 80)
    
    try:
        database = get_database()
        with database.session() as session:
            result = session.execute(text("SELECT version()")).scalar()
            print(f"✓ Connected to PostgreSQL")
            print(f"  Version: {result.split(',')[0]}")
            return True
    except Exception as e:
        print(f"✗ Connection failed: {e}")
        return False


def check_timescaledb():
    """Check if TimescaleDB is installed."""
    print("\n" + "=" * 80)
    print("2. TimescaleDB Check")
    print("=" * 80)
    
    try:
        database = get_database()
        with database.session() as session:
            result = session.execute(
                text("SELECT extname, extversion FROM pg_extension WHERE extname = 'timescaledb'")
            ).fetchone()
            
            if result:
                print(f"✓ TimescaleDB installed")
                print(f"  Version: {result[1]}")
                
                # Check hypertables
                hypertables = session.execute(
                    text("""
                        SELECT hypertable_name, num_dimensions
                        FROM timescaledb_information.hypertables
                        ORDER BY hypertable_name
                    """)
                ).fetchall()
                
                if hypertables:
                    print(f"  Hypertables: {len(hypertables)}")
                    for ht in hypertables:
                        print(f"    - {ht[0]} ({ht[1]} dimensions)")
                else:
                    print("  ⚠ No hypertables found (run migration 004)")
                return True
            else:
                print("✗ TimescaleDB not installed")
                print("  Install: brew install timescaledb (macOS) or apt-get install timescaledb-2-postgresql-14 (Linux)")
                return False
    except Exception as e:
        print(f"✗ TimescaleDB check failed: {e}")
        return False


def check_tables():
    """Check if required tables exist."""
    print("\n" + "=" * 80)
    print("3. Tables Check")
    print("=" * 80)
    
    required_tables = [
        "markets",
        "outcomes",
        "ohlcv_bars",
        "orderbook_snapshots",
        "orders",
        "trades",
        "positions",
        "signals",
    ]
    
    try:
        database = get_database()
        with database.session() as session:
            existing_tables = session.execute(
                text("""
                    SELECT tablename 
                    FROM pg_tables 
                    WHERE schemaname = 'public'
                    ORDER BY tablename
                """)
            ).fetchall()
            
            existing_table_names = {t[0] for t in existing_tables}
            
            print(f"Found {len(existing_table_names)} tables")
            missing = []
            for table in required_tables:
                if table in existing_table_names:
                    print(f"  ✓ {table}")
                else:
                    print(f"  ✗ {table} (missing)")
                    missing.append(table)
            
            if missing:
                print(f"\n⚠ Missing tables: {', '.join(missing)}")
                print("  Run migrations: ./scripts/setup_postgresql.sh")
                return False
            return True
    except Exception as e:
        print(f"✗ Tables check failed: {e}")
        return False


def check_indexes():
    """Check critical indexes."""
    print("\n" + "=" * 80)
    print("4. Indexes Check")
    print("=" * 80)
    
    critical_indexes = [
        ("ohlcv_bars", "timestamp"),
        ("orderbook_snapshots", "timestamp"),
        ("trades", "timestamp"),
        ("markets", "id"),
        ("outcomes", "market_id"),
    ]
    
    try:
        database = get_database()
        with database.session() as session:
            for table, column in critical_indexes:
                indexes = session.execute(
                    text("""
                        SELECT indexname, indexdef
                        FROM pg_indexes
                        WHERE tablename = :table AND indexdef LIKE :pattern
                    """),
                    {"table": table, "pattern": f"%{column}%"}
                ).fetchall()
                
                if indexes:
                    print(f"  ✓ {table}.{column}: {len(indexes)} index(es)")
                    for idx in indexes[:2]:  # Show first 2
                        idx_type = "BRIN" if "brin" in idx[1].lower() else "B-tree"
                        print(f"      - {idx[0]} ({idx_type})")
                else:
                    print(f"  ⚠ {table}.{column}: No index found")
            
            return True
    except Exception as e:
        print(f"✗ Indexes check failed: {e}")
        return False


def check_performance():
    """Check database performance metrics."""
    print("\n" + "=" * 80)
    print("5. Performance Check")
    print("=" * 80)
    
    try:
        database = get_database()
        with database.session() as session:
            # Connection count
            connections = session.execute(
                text("SELECT count(*) FROM pg_stat_activity WHERE datname = current_database()")
            ).scalar()
            print(f"Active connections: {connections}")
            
            # Table sizes
            print("\nTable sizes:")
            sizes = session.execute(
                text("""
                    SELECT 
                        schemaname,
                        tablename,
                        pg_size_pretty(pg_total_relation_size(schemaname||'.'||tablename)) AS size,
                        pg_total_relation_size(schemaname||'.'||tablename) AS size_bytes
                    FROM pg_tables
                    WHERE schemaname = 'public'
                    ORDER BY pg_total_relation_size(schemaname||'.'||tablename) DESC
                    LIMIT 10
                """)
            ).fetchall()
            
            for size in sizes:
                print(f"  {size[1]}: {size[2]}")
            
            # Query performance test
            print("\nQuery performance test:")
            start = time.time()
            session.execute(text("SELECT 1"))
            latency = (time.time() - start) * 1000
            print(f"  Simple query latency: {latency:.2f}ms")
            
            if latency > 100:
                print("  ⚠ High latency detected (>100ms)")
            else:
                print("  ✓ Latency is acceptable")
            
            return True
    except Exception as e:
        print(f"✗ Performance check failed: {e}")
        return False


def check_configuration():
    """Check PostgreSQL configuration."""
    print("\n" + "=" * 80)
    print("6. Configuration Check")
    print("=" * 80)
    
    important_settings = [
        "max_connections",
        "shared_buffers",
        "effective_cache_size",
        "work_mem",
        "wal_buffers",
        "checkpoint_timeout",
        "autovacuum",
    ]
    
    try:
        database = get_database()
        with database.session() as session:
            for setting in important_settings:
                result = session.execute(
                    text(f"SHOW {setting}")
                ).scalar()
                print(f"  {setting}: {result}")
            
            return True
    except Exception as e:
        print(f"✗ Configuration check failed: {e}")
        return False


def main():
    """Run all health checks."""
    print("PostgreSQL Health Check")
    print(f"Time: {datetime.now().isoformat()}")
    print()
    
    results = {
        "Connection": check_connection(),
        "TimescaleDB": check_timescaledb(),
        "Tables": check_tables(),
        "Indexes": check_indexes(),
        "Performance": check_performance(),
        "Configuration": check_configuration(),
    }
    
    print("\n" + "=" * 80)
    print("Summary")
    print("=" * 80)
    
    passed = sum(1 for v in results.values() if v)
    total = len(results)
    
    for check, result in results.items():
        status = "✓ PASS" if result else "✗ FAIL"
        print(f"{status}: {check}")
    
    print(f"\nPassed: {passed}/{total}")
    
    if passed == total:
        print("✓ All checks passed!")
        return 0
    else:
        print("⚠ Some checks failed. Review output above.")
        return 1


if __name__ == "__main__":
    sys.exit(main())
