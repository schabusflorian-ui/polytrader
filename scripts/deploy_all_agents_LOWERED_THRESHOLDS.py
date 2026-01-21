# Quick wrapper to lower thresholds for testing
import sys
import os

# Set environment variables to override strategy thresholds before importing
os.environ['STAT_ARB_MIN_LIQUIDITY'] = '100'  # Lower to $100
os.environ['ORDERFLOW_MIN_LIQUIDITY'] = '100'
os.environ['SPREAD_CAPTURE_MIN_LIQUIDITY'] = '100'
os.environ['BONDING_MIN_LIQUIDITY'] = '100'

# Now run the actual script
exec(open('scripts/deploy_all_agents_paper_trading.py').read())
