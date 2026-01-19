#!/usr/bin/env python3
"""
Test runner for backtest module tests.

This script runs all backtest tests and provides a summary.
"""

import sys
from pathlib import Path

# Add src to path
sys.path.insert(0, str(Path(__file__).parent.parent.parent / "src"))

if __name__ == "__main__":
    import pytest
    
    # Run all backtest tests
    exit_code = pytest.main([
        str(Path(__file__).parent),
        "-v",
        "--tb=short",
        "-x",  # Stop on first failure
    ])
    
    sys.exit(exit_code)
