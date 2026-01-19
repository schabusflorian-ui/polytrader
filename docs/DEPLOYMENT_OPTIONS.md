# Data Collector Deployment Options

## Overview

The data collector is currently running as a **local background process** on your laptop. This document explains what happens in different scenarios and how to set up 24/7 collection.

---

## Current Setup (Local Process)

**Status**: Running as `nohup python3 -m polytrader.data.collectors.cross_platform_data_collector 60 &`

### What Survives

| Event | Collector Continues? | Why |
|-------|---------------------|-----|
| Close Cursor | ✅ YES | Separate system process |
| Close Terminal | ✅ YES | Running with `nohup` |
| Close Browser | ✅ YES | Not browser-dependent |
| Log out & back in | ✅ YES | Process owned by user |
| **Laptop Sleep** | ❌ **NO** | All processes pause |
| **Laptop Restart** | ❌ **NO** | Process not auto-started |
| **Close Lid** | ❌ **NO** | Triggers sleep |
| Power Loss | ❌ NO | Obvious |

### Check Status Anytime

```bash
# Is it running?
./scripts/check_collector_status.sh

# View logs
tail -f /tmp/data_collector.log

# Check data collected
psql $DATABASE_URL -c "SELECT COUNT(*) FROM cross_platform_prices;"
```

---

## Option 1: Keep Laptop Awake (Quick Fix)

**Best for**: Development, testing, short-term collection (1-7 days)

### macOS

```bash
# Prevent sleep while plugged in (terminal stays open)
caffeinate -s

# Or prevent sleep for specific duration
caffeinate -t 86400  # 24 hours

# Or run caffeinate in background
caffeinate -s &

# System Preferences (permanent):
# System Preferences → Battery → Power Adapter → 
#   ☑ Prevent automatic sleeping when display is off
```

### Linux

```bash
# Ubuntu/Debian
sudo systemctl mask sleep.target suspend.target hibernate.target

# Or use caffeine tool
sudo apt install caffeine
caffeine
```

### Pros & Cons

✅ **Pros**:
- Works immediately
- No deployment needed
- Free

❌ **Cons**:
- Laptop must stay on
- Wastes energy (~$5-10/month electricity)
- Data collection stops if you travel
- Risk of interruption

---

## Option 2: Cloud Server (Recommended for Production)

**Best for**: 24/7 collection, production use, long-term deployment

### Quick Comparison

| Provider | Instance | Cost/Month | Setup Time |
|----------|----------|------------|------------|
| **DigitalOcean** | Droplet (1GB) | $6 | 10 min |
| **Linode** | Nanode | $5 | 10 min |
| **AWS** | t3.micro | ~$7 | 15 min |
| **Hetzner** | CX11 | €4 (~$4.50) | 10 min |
| **Your own server** | - | $0 | Varies |

### Setup Steps (DigitalOcean Example)

#### 1. Create Droplet

```bash
# Via CLI (optional)
doctl compute droplet create polytrader-collector \
  --image ubuntu-22-04-x64 \
  --size s-1vcpu-1gb \
  --region nyc1
```

Or use their web UI: https://cloud.digitalocean.com/droplets/new

#### 2. Initial Server Setup

```bash
# SSH into server
ssh root@your-server-ip

# Update system
apt update && apt upgrade -y

# Install dependencies
apt install -y python3 python3-pip postgresql-client git

# Create user
adduser polytrader
usermod -aG sudo polytrader
su - polytrader
```

#### 3. Deploy Code

```bash
# Clone repo
cd ~
git clone <your-repo-url> polytrader
cd polytrader

# Install Python dependencies
pip3 install -r requirements.txt

# Set up environment
cp .env.example .env
nano .env  # Add your DATABASE_URL, API keys, etc.
```

#### 4. Create Systemd Service

```bash
sudo nano /etc/systemd/system/polytrader-collector.service
```

```ini
[Unit]
Description=Polytrader Cross-Platform Data Collector
After=network.target
Wants=network-online.target

[Service]
Type=simple
User=polytrader
WorkingDirectory=/home/polytrader/polytrader
Environment="PYTHONPATH=/home/polytrader/polytrader/src"
EnvironmentFile=/home/polytrader/polytrader/.env
ExecStart=/usr/bin/python3 -m polytrader.data.collectors.cross_platform_data_collector 60
Restart=always
RestartSec=10
StandardOutput=journal
StandardError=journal

# Resource limits (optional)
MemoryLimit=512M
CPUQuota=50%

[Install]
WantedBy=multi-user.target
```

#### 5. Enable and Start

```bash
# Reload systemd
sudo systemctl daemon-reload

# Enable (start on boot)
sudo systemctl enable polytrader-collector

# Start now
sudo systemctl start polytrader-collector

# Check status
sudo systemctl status polytrader-collector

# View logs
sudo journalctl -u polytrader-collector -f

# View recent logs
sudo journalctl -u polytrader-collector --since "1 hour ago"
```

#### 6. Management Commands

```bash
# Restart after code update
sudo systemctl restart polytrader-collector

# Stop
sudo systemctl stop polytrader-collector

# Check if running
sudo systemctl is-active polytrader-collector

# View resource usage
systemctl status polytrader-collector
```

### Database Options

**Option A: Remote Database (Recommended)**
- Use managed PostgreSQL (DigitalOcean, AWS RDS, Supabase)
- Survives server restarts
- Easy backups
- Can access from multiple servers

**Option B: Database on Same Server**
- Install PostgreSQL on server
- Cheaper (one server instead of two)
- Lower latency
- Need to handle backups manually

### Pros & Cons

✅ **Pros**:
- True 24/7 uptime (>99.9%)
- Auto-restart on crashes
- Professional logging (journald)
- Can deploy multiple collectors
- Survives laptop issues
- Low cost ($5-10/month)

❌ **Cons**:
- Requires basic server knowledge
- Monthly cost
- Need to manage updates
- Slightly more complex setup

---

## Option 3: Docker Container

**Best for**: Teams, scalability, consistency across environments

### Docker Compose Setup

```yaml
# docker-compose.yml
version: '3.8'

services:
  data-collector:
    build:
      context: .
      dockerfile: Dockerfile
    container_name: polytrader-collector
    environment:
      - DATABASE_URL=${DATABASE_URL}
      - PYTHONPATH=/app/src
      - KALSHI_API_KEY=${KALSHI_API_KEY}
    command: python -m polytrader.data.collectors.cross_platform_data_collector 60
    restart: unless-stopped
    logging:
      driver: "json-file"
      options:
        max-size: "10m"
        max-file: "3"
    networks:
      - polytrader-net

  # Optional: Add database
  postgres:
    image: postgres:15
    environment:
      POSTGRES_DB: polytrader
      POSTGRES_USER: polytrader
      POSTGRES_PASSWORD: ${DB_PASSWORD}
    volumes:
      - postgres-data:/var/lib/postgresql/data
    networks:
      - polytrader-net

networks:
  polytrader-net:

volumes:
  postgres-data:
```

```dockerfile
# Dockerfile
FROM python:3.11-slim

WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY . .

ENV PYTHONPATH=/app/src

CMD ["python", "-m", "polytrader.data.collectors.cross_platform_data_collector", "60"]
```

### Usage

```bash
# Start
docker-compose up -d data-collector

# View logs
docker-compose logs -f data-collector

# Restart
docker-compose restart data-collector

# Stop
docker-compose down

# Update after code changes
docker-compose build data-collector
docker-compose up -d data-collector
```

### Pros & Cons

✅ **Pros**:
- Consistent environment
- Easy to scale (multiple collectors)
- Works on any OS
- Easy updates (rebuild image)
- Can run on Kubernetes later

❌ **Cons**:
- Requires Docker knowledge
- Slightly more overhead
- More complex initial setup

---

## Option 4: Cron Job (Batch Collection)

**Best for**: Intermittent collection, limited resources, backup strategy

### Setup

```bash
# Edit crontab
crontab -e

# Run every hour for 55 minutes (allows 5 min gap for restart)
0 * * * * cd /path/to/polytrader && timeout 3300 python3 -m polytrader.data.collectors.cross_platform_data_collector 3300 >> /var/log/polytrader-collector.log 2>&1

# Or every 15 minutes
*/15 * * * * cd /path/to/polytrader && timeout 840 python3 -m polytrader.data.collectors.cross_platform_data_collector 840 >> /var/log/polytrader-collector.log 2>&1
```

### Pros & Cons

✅ **Pros**:
- Simple setup
- Auto-restarts on errors
- Works on any Unix system
- No persistent process

❌ **Cons**:
- Gaps in data collection
- Not truly continuous
- Less efficient (restart overhead)

---

## Option 5: Serverless (Advanced)

**Best for**: Cost optimization, occasional collection, AWS-heavy infrastructure

### AWS Lambda + EventBridge

```python
# lambda_function.py
import asyncio
from polytrader.data.collectors.cross_platform_data_collector import CrossPlatformDataCollector

def lambda_handler(event, context):
    """Run one collection cycle."""
    async def collect():
        collector = CrossPlatformDataCollector(collection_interval=60)
        await collector._collect_cycle()
        stats = await collector.get_collection_stats()
        return stats
    
    return asyncio.run(collect())
```

```yaml
# EventBridge rule: every 1 minute
rate(1 minute)
```

### Pros & Cons

✅ **Pros**:
- Pay per execution (~$0.20/month)
- Scales automatically
- No server management

❌ **Cons**:
- Cold starts (slower)
- 15-minute max runtime
- Complex setup
- Requires VPC for database access

---

## Monitoring & Alerts

### Basic Monitoring (All Options)

```bash
# Create monitoring script
cat > /usr/local/bin/check-collector << 'EOF'
#!/bin/bash
if ! systemctl is-active --quiet polytrader-collector; then
    echo "Collector is down!" | mail -s "Collector Alert" you@example.com
    systemctl restart polytrader-collector
fi
EOF

chmod +x /usr/local/bin/check-collector

# Run every 5 minutes
echo "*/5 * * * * /usr/local/bin/check-collector" | crontab -
```

### Advanced Monitoring

- **Prometheus + Grafana**: Metrics and dashboards
- **Sentry**: Error tracking
- **UptimeRobot**: External uptime monitoring (free)
- **CloudWatch**: AWS metrics and logs
- **DataDog**: Full observability (paid)

---

## Recommendations by Use Case

### Development/Testing (Now)
→ **Option 1: Keep laptop awake with `caffeinate`**
- Run for 1-7 days to collect initial data
- Test and debug locally

### Production (Soon)
→ **Option 2: Cloud server with systemd**
- Deploy to $5-10/month VPS
- True 24/7 uptime
- Professional logging

### Team/Enterprise
→ **Option 3: Docker + Kubernetes**
- Multiple collectors
- Auto-scaling
- Multi-region deployment

### Budget/Intermittent
→ **Option 4: Cron job**
- Run on existing server
- No persistent process
- Acceptable data gaps

---

## Quick Start Commands

### Restart Collector (Local)

```bash
# Stop
pkill -f cross_platform_data_collector

# Keep Mac awake
caffeinate -s &

# Restart
cd /Users/florianschabus/polytrader
export PYTHONPATH="/Users/florianschabus/polytrader/src"
export DATABASE_URL="postgresql://..."
nohup python3 -m polytrader.data.collectors.cross_platform_data_collector 60 > /tmp/data_collector.log 2>&1 &

# Check
./scripts/check_collector_status.sh
```

### Deploy to Server

```bash
# Quick deploy script
ssh polytrader@your-server << 'EOF'
cd ~/polytrader
git pull
sudo systemctl restart polytrader-collector
sudo systemctl status polytrader-collector
EOF
```

---

## Summary

| Option | Cost | Uptime | Complexity | Best For |
|--------|------|--------|------------|----------|
| Laptop + caffeinate | $0 | ~90% | ⭐ Easy | Development |
| Cloud Server | $5-10 | 99.9% | ⭐⭐ Medium | Production |
| Docker | $5-10 | 99.9% | ⭐⭐⭐ Medium | Teams |
| Cron | $0 | ~95% | ⭐ Easy | Backup |
| Serverless | <$1 | 99.9% | ⭐⭐⭐⭐ Hard | AWS-heavy |

**Recommended Path**:
1. **Now**: Use `caffeinate` for 1-7 days
2. **This week**: Deploy to cloud server with systemd
3. **Later**: Consider Docker if scaling up

---

**Created**: January 19, 2026  
**Updated**: January 19, 2026
