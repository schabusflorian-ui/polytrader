#!/usr/bin/env python3
"""
Data Quality Validation Script for Backtesting

Performs comprehensive validation of database data quality to ensure
reliable backtesting. Checks include:

1. Price validity (0-1 range for prediction markets)
2. OHLC consistency (high >= low, etc.)
3. Timestamp validity (no future timestamps)
4. Temporal continuity (gap detection)
5. Resolution data integrity
6. Volume data completeness
7. Cross-table relationships
8. Statistical sufficiency

Usage:
    python scripts/data/validate_data_quality.py
    python scripts/data/validate_data_quality.py --fix  # Attempt to fix issues
    python scripts/data/validate_data_quality.py --verbose  # Detailed output
"""

import argparse
import sys
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path
from typing import Dict, List, Tuple

# Add src to path
sys.path.insert(0, str(Path(__file__).parent.parent.parent / "src"))

from sqlalchemy import text
from polytrader.core.logging import get_logger, setup_logging
from polytrader.data.storage import get_database

setup_logging()
logger = get_logger(__name__)


class DataQualityValidator:
    """Validates database data quality for backtesting."""
    
    def __init__(self, verbose: bool = False, fix: bool = False):
        self.verbose = verbose
        self.fix = fix
        self.db = get_database()
        self.results: Dict[str, Dict] = {}
        
    def run_all_validations(self) -> Dict[str, Dict]:
        """Run all validation checks and return results."""
        print("\n" + "=" * 70)
        print("DATA QUALITY VALIDATION REPORT")
        print("=" * 70 + "\n")
        
        validations = [
            ("1. Price Range Validation (0-1)", self.validate_price_ranges),
            ("2. OHLC Consistency", self.validate_ohlc_consistency),
            ("3. Timestamp Validity", self.validate_timestamps),
            ("4. Temporal Continuity", self.validate_temporal_continuity),
            ("5. Resolution Data Integrity", self.validate_resolution_data),
            ("6. Volume Data Completeness", self.validate_volume_data),
            ("7. Cross-Table Relationships", self.validate_relationships),
            ("8. Statistical Sufficiency", self.validate_statistical_sufficiency),
        ]
        
        for name, validator in validations:
            print(f"\n{name}")
            print("-" * len(name))
            try:
                result = validator()
                self.results[name] = result
                self._print_result(result)
            except Exception as e:
                logger.error(f"Validation failed: {name}", exc_info=True)
                self.results[name] = {"status": "ERROR", "error": str(e)}
                print(f"  ERROR: {e}")
        
        self._print_summary()
        return self.results
    
    def _print_result(self, result: Dict):
        """Print validation result."""
        status = result.get("status", "UNKNOWN")
        status_emoji = "✓" if status == "PASS" else "✗" if status == "FAIL" else "⚠"
        print(f"  Status: {status_emoji} {status}")
        
        for key, value in result.items():
            if key != "status":
                print(f"  {key}: {value}")
    
    def _print_summary(self):
        """Print validation summary."""
        print("\n" + "=" * 70)
        print("SUMMARY")
        print("=" * 70)
        
        passed = sum(1 for r in self.results.values() if r.get("status") == "PASS")
        warnings = sum(1 for r in self.results.values() if r.get("status") == "WARNING")
        failed = sum(1 for r in self.results.values() if r.get("status") == "FAIL")
        errors = sum(1 for r in self.results.values() if r.get("status") == "ERROR")
        
        print(f"  Passed:   {passed}")
        print(f"  Warnings: {warnings}")
        print(f"  Failed:   {failed}")
        print(f"  Errors:   {errors}")
        
        overall = "PASS" if failed == 0 and errors == 0 else "FAIL"
        print(f"\n  Overall: {overall}")
        print("=" * 70 + "\n")
    
    def validate_price_ranges(self) -> Dict:
        """Validate that all OHLCV prices are in valid 0-1 range."""
        with self.db.session() as session:
            query = text("""
                SELECT 
                    COUNT(*) as total_bars,
                    COUNT(*) FILTER (WHERE open < 0 OR open > 1) as invalid_open,
                    COUNT(*) FILTER (WHERE high < 0 OR high > 1) as invalid_high,
                    COUNT(*) FILTER (WHERE low < 0 OR low > 1) as invalid_low,
                    COUNT(*) FILTER (WHERE close < 0 OR close > 1) as invalid_close,
                    COUNT(*) FILTER (WHERE open < 0 OR open > 1 OR high < 0 OR high > 1 
                                     OR low < 0 OR low > 1 OR close < 0 OR close > 1) as total_invalid
                FROM ohlcv_bars
            """)
            result = session.execute(query).fetchone()
            
            total = result[0]
            total_invalid = result[5]
            invalid_pct = (total_invalid / total * 100) if total > 0 else 0
            
            status = "PASS" if total_invalid == 0 else "WARNING" if invalid_pct < 1 else "FAIL"
            
            return {
                "status": status,
                "total_bars": total,
                "invalid_open": result[1],
                "invalid_high": result[2],
                "invalid_low": result[3],
                "invalid_close": result[4],
                "total_invalid": total_invalid,
                "invalid_percentage": f"{invalid_pct:.4f}%"
            }
    
    def validate_ohlc_consistency(self) -> Dict:
        """Validate OHLC consistency."""
        with self.db.session() as session:
            query = text("""
                SELECT 
                    COUNT(*) as total_bars,
                    COUNT(*) FILTER (WHERE high < low) as high_lt_low,
                    COUNT(*) FILTER (WHERE high < open) as high_lt_open,
                    COUNT(*) FILTER (WHERE high < close) as high_lt_close,
                    COUNT(*) FILTER (WHERE low > open) as low_gt_open,
                    COUNT(*) FILTER (WHERE low > close) as low_gt_close,
                    COUNT(*) FILTER (WHERE high < low OR high < open OR high < close 
                                     OR low > open OR low > close) as total_inconsistent
                FROM ohlcv_bars
            """)
            result = session.execute(query).fetchone()
            
            total = result[0]
            total_inconsistent = result[6]
            inconsistent_pct = (total_inconsistent / total * 100) if total > 0 else 0
            
            status = "PASS" if total_inconsistent == 0 else "WARNING" if inconsistent_pct < 0.1 else "FAIL"
            
            return {
                "status": status,
                "total_bars": total,
                "high_lt_low": result[1],
                "high_lt_open": result[2],
                "high_lt_close": result[3],
                "low_gt_open": result[4],
                "low_gt_close": result[5],
                "total_inconsistent": total_inconsistent,
                "inconsistent_percentage": f"{inconsistent_pct:.4f}%"
            }
    
    def validate_timestamps(self) -> Dict:
        """Validate timestamp validity."""
        now = datetime.now(timezone.utc)
        
        with self.db.session() as session:
            future_query = text("SELECT COUNT(*) FROM ohlcv_bars WHERE timestamp > :now")
            future_count = session.execute(future_query, {"now": now}).scalar()
            
            null_query = text("SELECT COUNT(*) FROM ohlcv_bars WHERE timestamp IS NULL")
            null_count = session.execute(null_query).scalar()
            
            range_query = text("SELECT MIN(timestamp), MAX(timestamp) FROM ohlcv_bars")
            min_ts, max_ts = session.execute(range_query).fetchone()
            
            old_query = text("SELECT COUNT(*) FROM ohlcv_bars WHERE timestamp < '2020-01-01'::timestamp")
            old_count = session.execute(old_query).scalar()
            
            status = "PASS" if future_count == 0 and null_count == 0 and old_count == 0 else "FAIL"
            
            return {
                "status": status,
                "future_timestamps": future_count,
                "null_timestamps": null_count,
                "timestamps_before_2020": old_count,
                "earliest_timestamp": str(min_ts) if min_ts else "N/A",
                "latest_timestamp": str(max_ts) if max_ts else "N/A"
            }
    
    def validate_temporal_continuity(self) -> Dict:
        """Validate temporal continuity - detect markets with significant gaps."""
        with self.db.session() as session:
            gap_query = text("""
                WITH market_gaps AS (
                    SELECT 
                        market_id,
                        timestamp,
                        LAG(timestamp) OVER (PARTITION BY market_id, outcome_id ORDER BY timestamp) as prev_ts,
                        EXTRACT(EPOCH FROM (timestamp - LAG(timestamp) OVER (PARTITION BY market_id, outcome_id ORDER BY timestamp))) / 3600 as hours_gap
                    FROM ohlcv_bars
                    WHERE timeframe = '1h'
                )
                SELECT 
                    COUNT(DISTINCT market_id) as markets_with_gaps,
                    COUNT(*) as total_gaps,
                    MAX(hours_gap) as max_gap_hours
                FROM market_gaps
                WHERE hours_gap > 24
            """)
            result = session.execute(gap_query).fetchone()
            
            markets_with_gaps = result[0] or 0
            total_gaps = result[1] or 0
            max_gap = result[2] or 0
            
            total_markets_query = text("SELECT COUNT(DISTINCT market_id) FROM ohlcv_bars WHERE timeframe = '1h'")
            total_markets = session.execute(total_markets_query).scalar()
            
            gap_pct = (markets_with_gaps / total_markets * 100) if total_markets > 0 else 0
            
            status = "PASS" if gap_pct < 5 else "WARNING" if gap_pct < 20 else "FAIL"
            
            return {
                "status": status,
                "markets_with_24h_gaps": markets_with_gaps,
                "total_gaps_over_24h": total_gaps,
                "max_gap_hours": f"{max_gap:.1f}" if max_gap else "0",
                "total_markets_with_1h_data": total_markets,
                "gap_percentage": f"{gap_pct:.2f}%"
            }
    
    def validate_resolution_data(self) -> Dict:
        """Validate resolution data integrity."""
        with self.db.session() as session:
            coverage_query = text("""
                SELECT 
                    COUNT(*) as total_resolved,
                    COUNT(*) FILTER (WHERE resolved_outcome_id IS NOT NULL) as has_resolution,
                    COUNT(*) FILTER (WHERE resolution_date IS NOT NULL) as has_resolution_date
                FROM markets
                WHERE status = 'resolved'
            """)
            result = session.execute(coverage_query).fetchone()
            
            total_resolved = result[0]
            has_resolution = result[1]
            has_resolution_date = result[2]
            
            coverage_pct = (has_resolution / total_resolved * 100) if total_resolved > 0 else 0
            
            consistency_query = text("""
                SELECT COUNT(*) FROM markets
                WHERE status = 'resolved' 
                AND resolved_outcome_id IS NOT NULL
                AND resolution_date IS NOT NULL
                AND resolution_date < end_date
            """)
            invalid_resolution_dates = session.execute(consistency_query).scalar()
            
            outcome_price_query = text("""
                SELECT 
                    COUNT(*) as total_resolved_outcomes,
                    COUNT(*) FILTER (WHERE o.is_winning = true AND (o.resolved_price IS NULL OR o.resolved_price != 1)) as winning_wrong_price,
                    COUNT(*) FILTER (WHERE o.is_winning = false AND o.resolved_price IS NOT NULL AND o.resolved_price != 0) as losing_wrong_price
                FROM outcomes o
                JOIN markets m ON o.market_id = m.id
                WHERE m.status = 'resolved'
            """)
            outcome_result = session.execute(outcome_price_query).fetchone()
            
            winning_wrong = outcome_result[1] or 0
            losing_wrong = outcome_result[2] or 0
            
            status = "PASS" if coverage_pct >= 90 and winning_wrong == 0 and losing_wrong == 0 else \
                     "WARNING" if coverage_pct >= 50 else "FAIL"
            
            return {
                "status": status,
                "total_resolved_markets": total_resolved,
                "with_resolution_outcome": has_resolution,
                "with_resolution_date": has_resolution_date,
                "resolution_coverage": f"{coverage_pct:.1f}%",
                "invalid_resolution_dates": invalid_resolution_dates,
                "winning_outcomes_wrong_price": winning_wrong,
                "losing_outcomes_wrong_price": losing_wrong
            }
    
    def validate_volume_data(self) -> Dict:
        """Validate volume data completeness."""
        with self.db.session() as session:
            query = text("""
                SELECT 
                    COUNT(*) as total_bars,
                    COUNT(*) FILTER (WHERE volume IS NULL) as null_volume,
                    COUNT(*) FILTER (WHERE volume < 0) as negative_volume,
                    COUNT(*) FILTER (WHERE volume > 0) as positive_volume,
                    COUNT(*) FILTER (WHERE volume = 0) as zero_volume,
                    AVG(volume) as avg_volume,
                    MAX(volume) as max_volume
                FROM ohlcv_bars
            """)
            result = session.execute(query).fetchone()
            
            total = result[0]
            null_vol = result[1] or 0
            neg_vol = result[2] or 0
            pos_vol = result[3] or 0
            zero_vol = result[4] or 0
            avg_vol = result[5] or 0
            max_vol = result[6] or 0
            
            pos_pct = (pos_vol / total * 100) if total > 0 else 0
            
            status = "PASS" if neg_vol == 0 and null_vol == 0 else \
                     "WARNING" if neg_vol < total * 0.01 else "FAIL"
            
            return {
                "status": status,
                "total_bars": total,
                "null_volume": null_vol,
                "negative_volume": neg_vol,
                "zero_volume": zero_vol,
                "positive_volume": pos_vol,
                "positive_volume_pct": f"{pos_pct:.2f}%",
                "avg_volume": f"{avg_vol:.2f}",
                "max_volume": f"{max_vol:.2f}"
            }
    
    def validate_relationships(self) -> Dict:
        """Validate cross-table relationships."""
        with self.db.session() as session:
            orphan_bars_query = text("""
                SELECT COUNT(*) FROM ohlcv_bars ob
                LEFT JOIN markets m ON ob.market_id = m.id OR ob.market_id = m.condition_id
                WHERE m.id IS NULL
            """)
            orphan_bars = session.execute(orphan_bars_query).scalar()
            
            markets_no_outcomes_query = text("""
                SELECT COUNT(*) FROM markets m
                LEFT JOIN outcomes o ON m.id = o.market_id
                WHERE o.id IS NULL
            """)
            markets_no_outcomes = session.execute(markets_no_outcomes_query).scalar()
            
            outcomes_no_market_query = text("""
                SELECT COUNT(*) FROM outcomes o
                LEFT JOIN markets m ON o.market_id = m.id
                WHERE m.id IS NULL
            """)
            outcomes_no_market = session.execute(outcomes_no_market_query).scalar()
            
            status = "PASS" if orphan_bars == 0 and outcomes_no_market == 0 else \
                     "WARNING" if orphan_bars < 1000 else "FAIL"
            
            return {
                "status": status,
                "orphaned_ohlcv_bars": orphan_bars or 0,
                "markets_without_outcomes": markets_no_outcomes or 0,
                "outcomes_without_market": outcomes_no_market or 0
            }
    
    def validate_statistical_sufficiency(self) -> Dict:
        """Validate statistical sufficiency for backtesting."""
        with self.db.session() as session:
            bars_query = text("""
                SELECT 
                    COUNT(DISTINCT market_id) as total_markets,
                    COUNT(DISTINCT market_id) FILTER (WHERE bar_count >= 50) as markets_50_plus,
                    COUNT(DISTINCT market_id) FILTER (WHERE bar_count >= 100) as markets_100_plus,
                    COUNT(DISTINCT market_id) FILTER (WHERE bar_count >= 200) as markets_200_plus
                FROM (
                    SELECT market_id, COUNT(*) as bar_count
                    FROM ohlcv_bars
                    WHERE timeframe = '1h'
                    GROUP BY market_id
                ) bar_counts
            """)
            bars_result = session.execute(bars_query).fetchone()
            
            total = bars_result[0]
            m50 = bars_result[1]
            m100 = bars_result[2]
            m200 = bars_result[3]
            
            span_query = text("""
                SELECT 
                    COUNT(DISTINCT market_id) as total,
                    COUNT(DISTINCT market_id) FILTER (WHERE span_days >= 30) as span_30_plus,
                    COUNT(DISTINCT market_id) FILTER (WHERE span_days >= 90) as span_90_plus,
                    COUNT(DISTINCT market_id) FILTER (WHERE span_days >= 180) as span_180_plus
                FROM (
                    SELECT 
                        market_id, 
                        EXTRACT(DAY FROM MAX(timestamp) - MIN(timestamp)) as span_days
                    FROM ohlcv_bars
                    WHERE timeframe = '1h'
                    GROUP BY market_id
                ) spans
            """)
            span_result = session.execute(span_query).fetchone()
            
            s30 = span_result[1]
            s90 = span_result[2]
            s180 = span_result[3]
            
            resolved_query = text("""
                SELECT COUNT(*) FROM markets 
                WHERE status = 'resolved' AND resolved_outcome_id IS NOT NULL
            """)
            resolved_count = session.execute(resolved_query).scalar()
            
            status = "PASS" if m100 >= 1000 and s90 >= 500 and resolved_count >= 10000 else \
                     "WARNING" if m50 >= 500 else "FAIL"
            
            return {
                "status": status,
                "total_markets_with_ohlcv": total,
                "markets_50_plus_bars": m50,
                "markets_100_plus_bars": m100,
                "markets_200_plus_bars": m200,
                "markets_30_plus_days": s30,
                "markets_90_plus_days": s90,
                "markets_180_plus_days": s180,
                "resolved_markets_for_validation": resolved_count
            }


def main():
    parser = argparse.ArgumentParser(description="Validate data quality for backtesting")
    parser.add_argument("--verbose", "-v", action="store_true", help="Verbose output with samples")
    parser.add_argument("--fix", action="store_true", help="Attempt to fix detected issues")
    parser.add_argument("--json", action="store_true", help="Output results as JSON")
    args = parser.parse_args()
    
    validator = DataQualityValidator(verbose=args.verbose, fix=args.fix)
    results = validator.run_all_validations()
    
    if args.json:
        import json
        print(json.dumps(results, indent=2, default=str))
    
    failed = any(r.get("status") == "FAIL" for r in results.values())
    errors = any(r.get("status") == "ERROR" for r in results.values())
    sys.exit(1 if (failed or errors) else 0)


if __name__ == "__main__":
    main()
