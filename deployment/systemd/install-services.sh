#!/bin/bash
# Install Polytrader systemd services
# Run as root: sudo ./install-services.sh

set -e

# Configuration
POLYTRADER_USER="${POLYTRADER_USER:-polytrader}"
POLYTRADER_DIR="${POLYTRADER_DIR:-/opt/polytrader}"
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

echo "=========================================="
echo "Polytrader Systemd Service Installer"
echo "=========================================="
echo ""
echo "Configuration:"
echo "  User: $POLYTRADER_USER"
echo "  Directory: $POLYTRADER_DIR"
echo ""

# Check if running as root
if [ "$EUID" -ne 0 ]; then
    echo "Error: Please run as root (sudo ./install-services.sh)"
    exit 1
fi

# Create polytrader user if it doesn't exist
if ! id "$POLYTRADER_USER" &>/dev/null; then
    echo "Creating user: $POLYTRADER_USER"
    useradd --system --home-dir "$POLYTRADER_DIR" --shell /bin/false "$POLYTRADER_USER"
fi

# Create directories
echo "Creating directories..."
mkdir -p "$POLYTRADER_DIR/logs"
mkdir -p "$POLYTRADER_DIR/data"
chown -R "$POLYTRADER_USER:$POLYTRADER_USER" "$POLYTRADER_DIR"

# Copy service files
echo "Installing systemd service files..."
for service in polytrader-api.service polytrader-trading.service polytrader-realtime-collection.service polytrader-orderbook-collection.service polytrader-unified-collection.service; do
    if [ -f "$SCRIPT_DIR/$service" ]; then
        # Update paths in service file based on POLYTRADER_DIR
        sed "s|/opt/polytrader|$POLYTRADER_DIR|g" "$SCRIPT_DIR/$service" > "/etc/systemd/system/$service"
        echo "  Installed: $service"
    else
        echo "  Warning: $service not found"
    fi
done

# Reload systemd
echo "Reloading systemd daemon..."
systemctl daemon-reload

# Enable services
echo "Enabling services..."
systemctl enable polytrader-api.service
systemctl enable polytrader-trading.service
# Note: Enable either unified OR individual collection services, not both
# systemctl enable polytrader-realtime-collection.service
# systemctl enable polytrader-orderbook-collection.service
systemctl enable polytrader-unified-collection.service

echo ""
echo "=========================================="
echo "Installation Complete!"
echo "=========================================="
echo ""
echo "Services installed but NOT started."
echo ""
echo "Before starting, ensure:"
echo "  1. PostgreSQL is running"
echo "  2. .env file exists at $POLYTRADER_DIR/.env"
echo "  3. Virtual environment exists at $POLYTRADER_DIR/.venv"
echo ""
echo "Commands:"
echo "  Start all:    sudo systemctl start polytrader-api polytrader-trading"
echo "  Start data:   sudo systemctl start polytrader-realtime-collection polytrader-orderbook-collection"
echo "  Status:       sudo systemctl status 'polytrader-*'"
echo "  Logs:         sudo journalctl -u polytrader-api -f"
echo "  Stop all:     sudo systemctl stop 'polytrader-*'"
echo ""
