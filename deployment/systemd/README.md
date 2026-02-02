# Systemd Service Files for Polytrader

Production-ready systemd service files for 24/7 operation with automatic restart on failure.

## Services

| Service | Description | Port |
|---------|-------------|------|
| `polytrader-api.service` | FastAPI server | 8000 |
| `polytrader-trading.service` | Trading orchestrator | - |
| `polytrader-realtime-collection.service` | OHLCV data via WebSocket | - |
| `polytrader-orderbook-collection.service` | Orderbook snapshots | - |

## Features

- **Automatic restart** on crash (RestartSec=10-30s)
- **Rate limiting** to prevent restart loops (StartLimitBurst)
- **Resource limits** (memory and CPU caps)
- **Security hardening** (NoNewPrivileges, PrivateTmp, etc.)
- **Dependency management** (API starts before trading)
- **Journal logging** (use journalctl to view logs)

## Installation

### Quick Install

```bash
# As root
sudo ./install-services.sh
```

### Manual Install

```bash
# Copy service files
sudo cp *.service /etc/systemd/system/

# Edit paths if needed
sudo nano /etc/systemd/system/polytrader-api.service

# Reload and enable
sudo systemctl daemon-reload
sudo systemctl enable polytrader-api polytrader-trading
```

## Configuration

Services read configuration from:
- `/opt/polytrader/.env` - Environment variables
- Service file `Environment=` directives

To customize paths, edit the service files:
```ini
WorkingDirectory=/your/path/to/polytrader
Environment="PATH=/your/path/.venv/bin:..."
```

## Commands

### Start Services
```bash
# Start core services (API + trading)
sudo systemctl start polytrader-api polytrader-trading

# Start data collection
sudo systemctl start polytrader-realtime-collection polytrader-orderbook-collection
```

### Check Status
```bash
# All services
sudo systemctl status 'polytrader-*'

# Specific service
sudo systemctl status polytrader-trading
```

### View Logs
```bash
# Follow all polytrader logs
sudo journalctl -u 'polytrader-*' -f

# Last 100 lines from trading
sudo journalctl -u polytrader-trading -n 100

# Logs since boot
sudo journalctl -u polytrader-api -b
```

### Stop Services
```bash
# Stop all
sudo systemctl stop 'polytrader-*'

# Stop specific
sudo systemctl stop polytrader-trading
```

### Restart
```bash
# Restart with zero downtime
sudo systemctl reload-or-restart polytrader-api
```

## Troubleshooting

### Service won't start
```bash
# Check logs
sudo journalctl -u polytrader-api -n 50 --no-pager

# Check service status
sudo systemctl status polytrader-api -l
```

### Too many restarts
The service will stop after 3 restarts in 60 seconds. Reset with:
```bash
sudo systemctl reset-failed polytrader-api
sudo systemctl start polytrader-api
```

### Permission issues
```bash
# Fix ownership
sudo chown -R polytrader:polytrader /opt/polytrader
```

## Local Development

For local development on macOS (no systemd), use the provided scripts:
```bash
# Start with nohup (survives terminal close)
nohup python -m polytrader.orchestration.trading_loop > logs/trading.log 2>&1 &

# Or use the quick deploy script
./scripts/quick_deploy.sh
```

## Architecture

```
                    ┌─────────────────┐
                    │   PostgreSQL    │
                    └────────┬────────┘
                             │
         ┌───────────────────┼───────────────────┐
         │                   │                   │
         ▼                   ▼                   ▼
┌─────────────────┐ ┌─────────────────┐ ┌─────────────────┐
│ polytrader-api  │ │polytrader-trading│ │  Data Collection │
│   (FastAPI)     │◄┤  (Orchestrator)  │ │  (OHLCV/Book)   │
└─────────────────┘ └─────────────────┘ └─────────────────┘
         │                   │                   │
         └───────────────────┴───────────────────┘
                             │
                    ┌────────▼────────┐
                    │    Database     │
                    └─────────────────┘
```
