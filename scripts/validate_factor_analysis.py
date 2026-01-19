#!/usr/bin/env python3
"""
Factor Analysis Validation Script

Tests and validates the factor analysis implementation with real database data.
"""

import asyncio
import sys
from datetime import datetime, timedelta
from pathlib import Path
from decimal import Decimal

# Add project root to path
sys.path.insert(0, str(Path(__file__).parent.parent))

from sqlalchemy import select, text
from polytrader.analytics.factors import FactorCalculator, MarketFactors
from polytrader.data.storage import get_database
from polytrader.data.storage.models import MarketModel, OutcomeModel, OHLCVBarModel
from polytrader.core.logging import get_logger
import numpy as np

logger = get_logger(__name__)


class FactorAnalysisValidator:
    """Validates factor analysis implementation."""
    
    def __init__(self):
        self.tests_passed = 0
        self.tests_failed = 0
        self.warnings = []
    
    def test(self, name: str, condition: bool, message: str = ""):
        """Record test result."""
        if condition:
            print(f"   ✅ {name}")
            self.tests_passed += 1
        else:
            print(f"   ❌ {name}")
            if message:
                print(f"      → {message}")
            self.tests_failed += 1
    
    def warn(self, message: str):
        """Record warning."""
        print(f"   ⚠️  {message}")
        self.warnings.append(message)
    
    async def validate_database_schema(self):
        """Validate that all required tables exist."""
        print("\n1️⃣  Validating Database Schema...")
        
        db = get_database()
        async with db.async_session() as session:
            tables_to_check = [
                'market_factor_scores',
                'daily_factor_returns',
                'portfolio_factor_exposures',
                'market_factor_exposures',
            ]
            
            for table in tables_to_check:
                query = text(f"""
                    SELECT EXISTS (
                        SELECT FROM information_schema.tables 
                        WHERE table_name = '{table}'
                    )
                """)
                result = await session.execute(query)
                exists = result.scalar()
                self.test(f"Table {table} exists", exists)
    
    async def validate_factor_calculation(self):
        """Validate factor calculation on real markets."""
        print("\n2️⃣  Validating Factor Calculation...")
        
        db = get_database()
        async with db.async_session() as session:
            calculator = FactorCalculator(session)
            
            # Get a sample market with data
            query = text("""
                SELECT DISTINCT m.id, m.liquidity, m.volume_24h, m.end_date, m.category
                FROM markets m
                JOIN ohlcv_bars o ON m.id = o.market_id
                WHERE m.liquidity > 0
                LIMIT 1
            """)
            result = await session.execute(query)
            market_data = result.fetchone()
            
            if not market_data:
                self.warn("No markets with OHLCV data found for testing")
                return
            
            # Get market object with eagerly loaded outcomes
            from sqlalchemy.orm import selectinload
            query = select(MarketModel).where(MarketModel.id == market_data.id).options(selectinload(MarketModel.outcomes))
            result = await session.execute(query)
            market = result.scalar_one()
            
            # Get outcome
            if not market.outcomes or len(market.outcomes) == 0:
                self.warn(f"Market {market.id} has no outcomes")
                return
            
            outcome_id = market.outcomes[0].id
            
            # Calculate factors
            try:
                factors = await calculator.calculate_factors(
                    market,
                    outcome_id,
                    datetime.utcnow(),
                )
                
                self.test("Factor calculation succeeded", factors is not None)
                self.test("Market ID set", factors.market_id == market.id)
                self.test(
                    "Liquidity factor calculated",
                    factors.liquidity_factor is not None and factors.liquidity_factor > 0,
                    f"Got: {factors.liquidity_factor}"
                )
                self.test(
                    "Volume factor calculated",
                    factors.volume_factor is not None and factors.volume_factor > 0,
                    f"Got: {factors.volume_factor}"
                )
                
                # Check category assignment
                category = market.category.lower() if market.category else ""
                expected_politics = 1.0 if "polit" in category else 0.0
                self.test(
                    "Category factor correct",
                    factors.is_politics == expected_politics,
                    f"Category: {market.category}, Politics flag: {factors.is_politics}"
                )
                
            except Exception as e:
                self.test("Factor calculation", False, str(e))
    
    async def validate_percentile_ranking(self):
        """Validate percentile ranking calculation."""
        print("\n3️⃣  Validating Percentile Ranking...")
        
        db = get_database()
        async with db.async_session() as session:
            calculator = FactorCalculator(session)
            
            # Calculate factors for multiple markets
            try:
                factors_dict = await calculator.calculate_all_factors(
                    min_liquidity=0.0,  # Include all markets
                )
                
                self.test(
                    "Calculated factors for multiple markets",
                    len(factors_dict) > 0,
                    f"Calculated for {len(factors_dict)} markets"
                )
                
                if len(factors_dict) >= 2:
                    # Check percentile rankings exist
                    has_percentiles = any(
                        f.liquidity_percentile is not None
                        for f in factors_dict.values()
                    )
                    self.test("Percentile rankings calculated", has_percentiles)
                    
                    # Check percentile range
                    percentiles = [
                        f.liquidity_percentile
                        for f in factors_dict.values()
                        if f.liquidity_percentile is not None
                    ]
                    
                    if percentiles:
                        min_pct = min(percentiles)
                        max_pct = max(percentiles)
                        self.test(
                            "Percentiles in valid range [0, 100]",
                            min_pct >= 0 and max_pct <= 100,
                            f"Range: {min_pct:.1f} to {max_pct:.1f}"
                        )
                        
                        # Check for spread
                        spread = max_pct - min_pct
                        self.test(
                            "Percentiles show spread",
                            spread > 10,
                            f"Spread: {spread:.1f}"
                        )
                
            except Exception as e:
                self.test("Percentile ranking", False, str(e))
    
    async def validate_database_storage(self):
        """Validate storing factors in database."""
        print("\n4️⃣  Validating Database Storage...")
        
        db = get_database()
        async with db.async_session() as session:
            calculator = FactorCalculator(session)
            
            try:
                # Calculate factors
                factors_dict = await calculator.calculate_all_factors(min_liquidity=0.0)
                
                if len(factors_dict) == 0:
                    self.warn("No factors to store")
                    return
                
                # Store in database
                reference_date = datetime.utcnow()
                stored_count = await calculator.store_factors(factors_dict, reference_date)
                
                self.test(
                    "Stored factors in database",
                    stored_count > 0,
                    f"Stored {stored_count} records"
                )
                
                # Verify stored data
                query = text("""
                    SELECT COUNT(*) FROM market_factor_scores
                    WHERE score_date >= :date
                """)
                result = await session.execute(
                    query,
                    {"date": reference_date - timedelta(minutes=1)}
                )
                count = result.scalar()
                
                self.test(
                    "Data retrievable from database",
                    count >= stored_count,
                    f"Found {count} records"
                )
                
            except Exception as e:
                self.test("Database storage", False, str(e))
    
    async def validate_api_readiness(self):
        """Validate API integration."""
        print("\n5️⃣  Validating API Readiness...")
        
        try:
            from polytrader.api.main import app
            from polytrader.api.routes import analytics
            
            self.test("API module imports", True)
            self.test("Analytics router exists", analytics.router is not None)
            
            # Check router is registered
            routes = [route.path for route in app.routes]
            factor_routes = [r for r in routes if '/analytics/factors' in r]
            
            self.test(
                "Analytics routes registered",
                len(factor_routes) > 0,
                f"Found {len(factor_routes)} factor routes"
            )
            
        except Exception as e:
            self.test("API integration", False, str(e))
    
    async def validate_data_sufficiency(self):
        """Check if we have sufficient data for all factor types."""
        print("\n6️⃣  Validating Data Sufficiency...")
        
        db = get_database()
        async with db.async_session() as session:
            query = text("""
                SELECT 
                    COUNT(DISTINCT market_id) as markets_with_bars,
                    COUNT(DISTINCT DATE(timestamp)) as distinct_dates
                FROM ohlcv_bars
            """)
            result = await session.execute(query)
            stats = result.fetchone()
            
            self.test(
                "Markets for basic factors",
                stats.markets_with_bars >= 1,
                f"Have {stats.markets_with_bars} markets"
            )
            
            if stats.distinct_dates < 7:
                self.warn(
                    f"Only {stats.distinct_dates} day(s) of data. "
                    f"Need 7+ for momentum/volatility factors"
                )
            else:
                self.test(
                    "Days for momentum/volatility",
                    stats.distinct_dates >= 7,
                    f"Have {stats.distinct_dates} days"
                )
            
            if stats.distinct_dates < 30:
                self.warn(
                    f"Only {stats.distinct_dates} day(s) of data. "
                    f"Need 30+ for factor regression"
                )
            else:
                self.test(
                    "Days for regression",
                    stats.distinct_dates >= 30,
                    f"Have {stats.distinct_dates} days"
                )
            
            if stats.markets_with_bars < 50:
                self.warn(
                    f"Only {stats.markets_with_bars} markets with bars. "
                    f"Need 50+ for PCA analysis"
                )
            else:
                self.test(
                    "Markets for PCA",
                    stats.markets_with_bars >= 50,
                    f"Have {stats.markets_with_bars} markets"
                )
    
    async def validate_mathematical_correctness(self):
        """Validate mathematical correctness of calculations."""
        print("\n7️⃣  Validating Mathematical Correctness...")
        
        async with get_session() as session:
            calculator = FactorCalculator(session)
            
            # Test percentile ranking with known values
            values = [10.0, 20.0, 30.0, 40.0, 50.0]
            percentiles = calculator._rank_percentile(values, higher_is_better=True)
            
            self.test(
                "Percentile: lowest value gets 0",
                percentiles[0] == 0.0
            )
            self.test(
                "Percentile: highest value gets 100",
                percentiles[4] == 100.0
            )
            self.test(
                "Percentile: middle value gets 50",
                percentiles[2] == 50.0
            )
            
            # Test with NaN
            values_with_nan = [10.0, np.nan, 30.0]
            percentiles_nan = calculator._rank_percentile(values_with_nan, higher_is_better=True)
            
            self.test(
                "Percentile: handles NaN correctly",
                percentiles_nan[1] is None
            )
    
    def print_summary(self):
        """Print validation summary."""
        print("\n" + "="*80)
        print("📊 Validation Summary")
        print("="*80)
        
        total = self.tests_passed + self.tests_failed
        success_rate = (self.tests_passed / total * 100) if total > 0 else 0
        
        print(f"   Tests passed: {self.tests_passed}/{total} ({success_rate:.1f}%)")
        print(f"   Tests failed: {self.tests_failed}")
        print(f"   Warnings: {len(self.warnings)}")
        
        if self.tests_failed == 0:
            print(f"\n   ✅ All tests passed!")
        else:
            print(f"\n   ❌ Some tests failed. Review output above.")
        
        if self.warnings:
            print(f"\n   ⚠️  Warnings (not failures):")
            for warning in self.warnings:
                print(f"      - {warning}")


async def main():
    """Run all validations."""
    print("="*80)
    print("  Factor Analysis Validation")
    print("="*80)
    
    validator = FactorAnalysisValidator()
    
    await validator.validate_database_schema()
    await validator.validate_factor_calculation()
    await validator.validate_percentile_ranking()
    await validator.validate_database_storage()
    await validator.validate_api_readiness()
    await validator.validate_data_sufficiency()
    await validator.validate_mathematical_correctness()
    
    validator.print_summary()
    
    # Return exit code
    sys.exit(0 if validator.tests_failed == 0 else 1)


if __name__ == "__main__":
    from datetime import timedelta
    asyncio.run(main())
