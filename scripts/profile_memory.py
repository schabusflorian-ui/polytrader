#!/usr/bin/env python3
"""
Memory profiling script for long-running operations.

Uses tracemalloc to identify memory usage patterns and potential leaks.
"""

import tracemalloc
import sys
from pathlib import Path

# Add src to path
sys.path.insert(0, str(Path(__file__).parent.parent / "src"))


def profile_operation(operation_name: str, operation_func):
    """Profile memory usage of an operation.
    
    Args:
        operation_name: Name of the operation.
        operation_func: Function to profile.
    """
    print(f"\nProfiling: {operation_name}")
    print("=" * 80)
    
    # Start tracing
    tracemalloc.start()
    
    # Run operation
    try:
        operation_func()
    except Exception as e:
        print(f"Error during operation: {e}")
    
    # Get snapshot
    snapshot = tracemalloc.take_snapshot()
    top_stats = snapshot.statistics('lineno')
    
    print(f"\nTop 10 memory allocations:")
    for stat in top_stats[:10]:
        print(stat)
    
    # Stop tracing
    tracemalloc.stop()


def main():
    """Run memory profiling."""
    print("Memory Profiling")
    print("=" * 80)
    
    # Example: Profile database operations
    def test_database():
        from polytrader.data.storage import get_database
        db = get_database()
        with db.session() as session:
            # Example query
            from polytrader.data.storage.models import MarketModel
            markets = session.query(MarketModel).limit(100).all()
            print(f"Loaded {len(markets)} markets")
    
    profile_operation("Database Query", test_database)
    
    print("\n" + "=" * 80)
    print("Memory profiling complete!")
    print("=" * 80)


if __name__ == "__main__":
    main()
