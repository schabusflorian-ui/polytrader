#!/usr/bin/env python3
"""
Fix ActiveBet schema mismatches in test files.

ActiveBet uses current_fraction [0,1] not size (absolute dollar amount).
"""

import re
import sys

def fix_test_file(filepath):
    """Fix ActiveBet instantiations in test file."""
    with open(filepath, 'r') as f:
        content = f.read()
    
    # Replace size=Decimal("...") with current_fraction=0.1
    content = re.sub(
        r'size=Decimal\("[0-9.]+"\),',
        'current_fraction=0.1,  # 10% of bankroll',
        content
    )
    
    # Remove bankroll parameter from calculate_portfolio_variance calls
    content = re.sub(
        r'\s+bankroll=\d+\.?\d*,\s*\n',
        '\n',
        content
    )
    
    # Fix test expectations that reference 100/1000
    content = content.replace('(100 / 1000)', '0.1')
    content = content.replace('100 / 1000', '0.1')
    
    with open(filepath, 'w') as f:
        f.write(content)
    
    print(f"Fixed {filepath}")

if __name__ == '__main__':
    fix_test_file('tests/unit/risk/kelly/test_portfolio_variance.py')
    print("Test file fixed!")
