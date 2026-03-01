# Blue-Green Deployment for Polytrader

This directory contains the infrastructure for zero-downtime blue-green deployments.

## Overview

Blue-green deployment maintains two identical production environments:
- **Blue**: One production environment
- **Green**: Second production environment

At any time, only one environment serves live traffic. New versions are deployed
to the inactive environment, tested, and then traffic is switched over.

## Benefits

- **Zero downtime**: Traffic switches instantly between environments
- **Easy rollback**: Previous version remains ready to serve traffic
- **Safe testing**: New version can be tested in production before going live
- **Atomic deployments**: Either the entire deployment succeeds or fails

## Architecture

```
                    ┌─────────────┐
                    │   nginx     │
                    │  (router)   │
                    └──────┬──────┘
                           │
           ┌───────────────┴───────────────┐
           │                               │
    ┌──────▼──────┐                 ┌──────▼──────┐
    │  API Blue   │                 │  API Green  │
    │  (v1.0.0)   │                 │  (v1.1.0)   │
    └──────┬──────┘                 └──────┬──────┘
           │                               │
    ┌──────▼──────┐                 ┌──────▼──────┐
    │Trading Blue │                 │Trading Green│
    │  (v1.0.0)   │                 │  (v1.1.0)   │
    └─────────────┘                 └─────────────┘
           │                               │
           └───────────────┬───────────────┘
                           │
                    ┌──────▼──────┐
                    │  Postgres   │
                    │   (shared)  │
                    └─────────────┘
```

## Quick Start

### Initial Deployment

```bash
# Set required environment variables
export POSTGRES_PASSWORD=your_secure_password
export ACTIVE_SLOT=blue

# Start blue environment
docker-compose -f docker-compose.blue-green.yml --profile blue up -d
```

### Deploy New Version

```bash
# 1. Build new image
docker build -t polytrader:v1.1.0 ../..

# 2. Deploy to green (inactive)
export POLYTRADER_IMAGE_GREEN=polytrader:v1.1.0
docker-compose -f docker-compose.blue-green.yml --profile green up -d

# 3. Wait for health checks
curl http://localhost:8001/health/live  # Green runs on 8001 internally

# 4. Run smoke tests
./run_smoke_tests.sh green

# 5. Switch traffic to green
export ACTIVE_SLOT=green
docker-compose -f docker-compose.blue-green.yml up -d nginx

# 6. Stop blue (optional, for resource savings)
docker-compose -f docker-compose.blue-green.yml --profile blue stop
```

### Rollback

```bash
# Switch back to blue
export ACTIVE_SLOT=blue
docker-compose -f docker-compose.blue-green.yml up -d nginx

# Restart blue if it was stopped
docker-compose -f docker-compose.blue-green.yml --profile blue up -d
```

## Using the Deploy Script

A Python script is provided for automated deployments:

```bash
# Deploy new version
python deploy.py deploy --image polytrader:v1.1.0

# Rollback
python deploy.py rollback

# Check status
python deploy.py status
```

## Configuration Files

| File | Purpose |
|------|---------|
| `docker-compose.blue-green.yml` | Main compose file with blue/green services |
| `nginx-blue.conf` | Nginx config when blue is active |
| `nginx-green.conf` | Nginx config when green is active |
| `deploy.py` | Deployment automation script |
| `.deployment_state.json` | Current deployment state (auto-generated) |

## Environment Variables

| Variable | Description | Default |
|----------|-------------|---------|
| `ACTIVE_SLOT` | Currently active slot (blue/green) | blue |
| `POLYTRADER_IMAGE_BLUE` | Docker image for blue | polytrader:latest |
| `POLYTRADER_IMAGE_GREEN` | Docker image for green | polytrader:latest |
| `POSTGRES_PASSWORD` | Database password | (required) |

## Database Migrations

**IMPORTANT**: Database migrations must be backward compatible when using blue-green:

1. **Adding columns**: Add as nullable first, deploy, then make required
2. **Removing columns**: Stop using column, deploy both slots, then remove
3. **Renaming columns**: Create new, copy data, deploy, remove old

This ensures both versions can work with the same database schema.

## Health Checks

Both environments expose health checks:
- Blue: `http://api-blue:8000/health/live`
- Green: `http://api-green:8000/health/live`

The deploy script waits for health checks before switching traffic.

## Monitoring

During deployment:
1. Watch the new environment's health: `/health/`
2. Monitor error rates in Grafana
3. Check trading metrics for anomalies
4. Watch database connection pool utilization

## Troubleshooting

### New version won't start
```bash
# Check logs
docker-compose -f docker-compose.blue-green.yml logs api-green
docker-compose -f docker-compose.blue-green.yml logs trading-green
```

### Traffic not switching
```bash
# Verify nginx config
docker exec polytrader-nginx nginx -t

# Reload nginx
docker exec polytrader-nginx nginx -s reload
```

### Rollback stuck
```bash
# Force restart blue
docker-compose -f docker-compose.blue-green.yml --profile blue up -d --force-recreate
```

## Leader Election

When running multiple trading instances, only one should execute trades.
Use the leader election system:

```python
from polytrader.orchestration.leader_election import LeaderElection

leader = LeaderElection(service_name="trading-loop")  # docker-compose service name (Railway service: `paper-trading`)
async with leader:
    if leader.is_leader:
        await execute_trades()
```

This ensures no duplicate trades during deployments.
