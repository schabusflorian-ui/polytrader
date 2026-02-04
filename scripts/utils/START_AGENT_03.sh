#!/bin/bash

# Agent 03: Live Trading Launcher
# Starts Agent 03 in live trading mode with proper monitoring

cat << "EOF"
╔══════════════════════════════════════════════════════════════════════╗
║                                                                      ║
║                  🤖 AGENT 03: LIVE TRADING MODE 🤖                   ║
║                                                                      ║
║                    Arbitrage Specialist                              ║
║                                                                      ║
╚══════════════════════════════════════════════════════════════════════╝

⚠️  WARNING: You are about to start LIVE TRADING
    
    Agent 03 will:
    ✅ Continuously monitor markets
    ✅ Generate BUY/SELL signals
    ✅ Apply risk controls automatically
    
    Risk Controls:
    🔒 Stop Loss: -5%
    🔒 Take Profit: +10%
    🔒 Max Position: 10% of capital
    🔒 Max Drawdown: -20%

EOF

# Prompt for confirmation
read -p "Continue? (yes/no): " confirm

if [ "$confirm" != "yes" ]; then
    echo ""
    echo "❌ Cancelled by user"
    echo ""
    exit 0
fi

echo ""
echo "🚀 Starting Agent 03..."
echo ""

# Start Agent 03
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$SCRIPT_DIR/.." || exit 1
python3 scripts/agent_03_live.py

# Exit code
exit_code=$?

if [ $exit_code -eq 0 ]; then
    echo ""
    echo "✅ Agent 03 stopped cleanly"
    echo ""
else
    echo ""
    echo "⚠️  Agent 03 exited with code: $exit_code"
    echo ""
fi

exit $exit_code
