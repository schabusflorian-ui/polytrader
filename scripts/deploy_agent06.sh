#!/bin/bash
# Agent 6 Deployment Script
# 
# This script deploys Agent 6 (Market Maker) to production.
# It starts all necessary services and monitors their health.

set -e  # Exit on error

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
WORKSPACE="$(cd "$SCRIPT_DIR/.." && pwd)"
LOG_DIR="$WORKSPACE/logs"
PID_DIR="$WORKSPACE/pids"

# Colors for output
RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
NC='\033[0m' # No Color

# Create directories
mkdir -p "$LOG_DIR"
mkdir -p "$PID_DIR"

echo "================================================================================"
echo "🚀 AGENT 6 DEPLOYMENT - MARKET MAKER"
echo "================================================================================"
echo ""
echo "Date: $(date)"
echo "Mode: ${MODE:-paper_trading}"
echo "Capital: ${CAPITAL:-10000}"
echo ""

# Configuration
MODE="${MODE:-paper_trading}"  # paper_trading or live
CAPITAL="${CAPITAL:-10000}"
DURATION="${DURATION:-168}"  # 7 days default
INTERVAL="${INTERVAL:-60}"  # 60 seconds
MAX_POSITIONS="${MAX_POSITIONS:-10}"

# Function to check if process is running
is_running() {
    local pid_file="$1"
    if [ -f "$pid_file" ]; then
        local pid=$(cat "$pid_file")
        if ps -p "$pid" > /dev/null 2>&1; then
            return 0
        fi
    fi
    return 1
}

# Function to stop service
stop_service() {
    local name="$1"
    local pid_file="$PID_DIR/${name}.pid"
    
    if is_running "$pid_file"; then
        local pid=$(cat "$pid_file")
        echo -e "${YELLOW}Stopping $name (PID: $pid)...${NC}"
        kill "$pid" 2>/dev/null || true
        sleep 2
        
        # Force kill if still running
        if ps -p "$pid" > /dev/null 2>&1; then
            kill -9 "$pid" 2>/dev/null || true
        fi
        
        rm -f "$pid_file"
        echo -e "${GREEN}✓ $name stopped${NC}"
    else
        echo -e "${YELLOW}$name not running${NC}"
    fi
}

# Function to start service
start_service() {
    local name="$1"
    local command="$2"
    local pid_file="$PID_DIR/${name}.pid"
    local log_file="$LOG_DIR/${name}.log"
    
    if is_running "$pid_file"; then
        echo -e "${YELLOW}$name already running (PID: $(cat $pid_file))${NC}"
        return 0
    fi
    
    echo -e "${GREEN}Starting $name...${NC}"
    cd "$WORKSPACE"
    eval "$command" > "$log_file" 2>&1 &
    local pid=$!
    echo "$pid" > "$pid_file"
    
    sleep 2
    
    if ps -p "$pid" > /dev/null 2>&1; then
        echo -e "${GREEN}✓ $name started (PID: $pid)${NC}"
        echo "  Log: $log_file"
        return 0
    else
        echo -e "${RED}✗ $name failed to start${NC}"
        echo "  Check log: $log_file"
        rm -f "$pid_file"
        return 1
    fi
}

# Parse command
COMMAND="${1:-start}"

case "$COMMAND" in
    start)
        echo "📊 Starting Agent 6 in $MODE mode..."
        echo ""
        
        # Start paper trading or live trading
        if [ "$MODE" = "paper_trading" ]; then
            start_service "agent06_paper_trading" \
                "python3 scripts/agent06_paper_trading.py \
                --capital $CAPITAL \
                --duration $DURATION \
                --interval $INTERVAL \
                --max-positions $MAX_POSITIONS"
        else
            echo -e "${RED}✗ Live trading not implemented yet${NC}"
            echo "  Use MODE=paper_trading for paper trading"
            exit 1
        fi
        
        echo ""
        echo "================================================================================"
        echo "✅ DEPLOYMENT COMPLETE"
        echo "================================================================================"
        echo ""
        echo "Services:"
        echo "  • Agent 6 Paper Trading: RUNNING"
        echo ""
        echo "Monitor logs:"
        echo "  tail -f $LOG_DIR/agent06_paper_trading.log"
        echo ""
        echo "Stop services:"
        echo "  ./scripts/deploy_agent06.sh stop"
        echo ""
        ;;
        
    stop)
        echo "🛑 Stopping Agent 6 services..."
        echo ""
        
        stop_service "agent06_paper_trading"
        stop_service "agent06_enhanced_collection"
        
        echo ""
        echo "================================================================================"
        echo "✅ ALL SERVICES STOPPED"
        echo "================================================================================"
        echo ""
        ;;
        
    restart)
        echo "🔄 Restarting Agent 6..."
        echo ""
        
        "$0" stop
        sleep 3
        "$0" start
        ;;
        
    status)
        echo "📊 Agent 6 Status"
        echo "================================================================================"
        echo ""
        
        if is_running "$PID_DIR/agent06_paper_trading.pid"; then
            echo -e "${GREEN}✓ Paper Trading: RUNNING${NC} (PID: $(cat $PID_DIR/agent06_paper_trading.pid))"
        else
            echo -e "${RED}✗ Paper Trading: STOPPED${NC}"
        fi
        
        if is_running "$PID_DIR/agent06_enhanced_collection.pid"; then
            echo -e "${GREEN}✓ Enhanced Collection: RUNNING${NC} (PID: $(cat $PID_DIR/agent06_enhanced_collection.pid))"
        else
            echo -e "${YELLOW}○ Enhanced Collection: STOPPED${NC}"
        fi
        
        echo ""
        echo "Logs:"
        echo "  • Paper Trading: $LOG_DIR/agent06_paper_trading.log"
        echo "  • Enhanced Collection: $LOG_DIR/agent06_enhanced_collection.log"
        echo ""
        ;;
        
    logs)
        SERVICE="${2:-agent06_paper_trading}"
        LOG_FILE="$LOG_DIR/${SERVICE}.log"
        
        if [ -f "$LOG_FILE" ]; then
            tail -f "$LOG_FILE"
        else
            echo -e "${RED}✗ Log file not found: $LOG_FILE${NC}"
            exit 1
        fi
        ;;
        
    *)
        echo "Usage: $0 {start|stop|restart|status|logs [service]}"
        echo ""
        echo "Commands:"
        echo "  start    - Start Agent 6 services"
        echo "  stop     - Stop all Agent 6 services"
        echo "  restart  - Restart Agent 6"
        echo "  status   - Check service status"
        echo "  logs     - Tail service logs"
        echo ""
        echo "Environment Variables:"
        echo "  MODE            - paper_trading or live (default: paper_trading)"
        echo "  CAPITAL         - Initial capital (default: 10000)"
        echo "  DURATION        - Duration in hours (default: 168 = 7 days)"
        echo "  INTERVAL        - Check interval in seconds (default: 60)"
        echo "  MAX_POSITIONS   - Max concurrent positions (default: 10)"
        echo ""
        echo "Examples:"
        echo "  $0 start"
        echo "  CAPITAL=50000 DURATION=24 $0 start"
        echo "  $0 status"
        echo "  $0 logs"
        echo "  $0 stop"
        echo ""
        exit 1
        ;;
esac
