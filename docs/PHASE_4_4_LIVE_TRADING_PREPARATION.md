# Phase 4.4: Live Trading Preparation

**Status:** 🔄 In Progress
**Estimated Duration:** 2-3 days
**Start Date:** 2026-02-08

---

## Overview

Phase 4.4 focuses on final preparations for live trading deployment. This includes safety controls, pre-trade compliance checks, audit trail logging, and a comprehensive pre-go-live checklist.

**Goal:** Ensure the system is safe, compliant, and ready for live trading with real money.

---

## Tasks

### 4.4.1 Safety Controls (1 day)

**Objective:** Implement critical safety mechanisms to prevent catastrophic losses

**Safety Mechanisms:**

1. **Kill Switch** - Manual emergency stop
   - Immediately halt all trading operations
   - Cancel all pending orders
   - Prevent new signal generation
   - Log kill switch activation with reason
   - Require manual intervention to restart

2. **Position Limits** - Prevent overexposure
   - Per-market position limits (e.g., max $100 per market)
   - Total portfolio exposure limit (e.g., max $10,000 total)
   - Per-category limits (e.g., max 30% in Politics)
   - Concentration limits (e.g., no single position > 10% of portfolio)

3. **Drawdown Circuit Breaker** - Halt trading on excessive losses
   - Daily drawdown limit (e.g., halt at -5% daily loss)
   - Weekly drawdown limit (e.g., halt at -10% weekly loss)
   - Maximum drawdown limit (e.g., halt at -20% from peak)
   - Automatic re-enable after time period or manual approval

4. **Order Rate Limiting** - Prevent runaway orders
   - Max orders per minute (e.g., 10 orders/min)
   - Max orders per hour (e.g., 100 orders/hour)
   - Max order size (e.g., no single order > $500)
   - Cooldown period after rapid fire (e.g., 5 min pause after 50 orders)

**Implementation:**

```python
# src/polytrader/safety/safety_controls.py

class SafetyControls:
    """Centralized safety control system."""

    def __init__(self, config: SafetyConfig):
        self.config = config
        self.kill_switch_active = False
        self.circuit_breaker_tripped = False
        self.order_rate_limiter = OrderRateLimiter(config)
        self.position_limits = PositionLimits(config)
        self.drawdown_monitor = DrawdownMonitor(config)

    def check_pre_trade_safety(
        self,
        signal: Signal,
        current_positions: list[Position],
        portfolio_value: float,
    ) -> tuple[bool, str]:
        """Run all safety checks before placing order.

        Returns:
            (allowed, reason) - True if safe to trade, False with reason if not.
        """
        # Check kill switch
        if self.kill_switch_active:
            return False, "Kill switch is active"

        # Check circuit breaker
        if self.circuit_breaker_tripped:
            return False, "Circuit breaker tripped due to drawdown"

        # Check position limits
        allowed, reason = self.position_limits.check(signal, current_positions, portfolio_value)
        if not allowed:
            return False, reason

        # Check order rate limit
        allowed, reason = self.order_rate_limiter.check()
        if not allowed:
            return False, reason

        # Check drawdown
        allowed, reason = self.drawdown_monitor.check(portfolio_value)
        if not allowed:
            self.circuit_breaker_tripped = True
            return False, reason

        return True, "All safety checks passed"

    def activate_kill_switch(self, reason: str) -> None:
        """Activate emergency kill switch."""
        self.kill_switch_active = True
        logger.critical(
            "kill_switch_activated",
            reason=reason,
            timestamp=datetime.now(timezone.utc).isoformat(),
        )

    def deactivate_kill_switch(self, authorized_by: str) -> None:
        """Deactivate kill switch (requires authorization)."""
        self.kill_switch_active = False
        logger.info(
            "kill_switch_deactivated",
            authorized_by=authorized_by,
            timestamp=datetime.now(timezone.utc).isoformat(),
        )
```

**Files to Create:**
- `src/polytrader/safety/__init__.py`
- `src/polytrader/safety/safety_controls.py` (main implementation)
- `src/polytrader/safety/position_limits.py`
- `src/polytrader/safety/drawdown_monitor.py`
- `src/polytrader/safety/order_rate_limiter.py`
- `src/polytrader/safety/config.py`

**Success Metrics:**
- [ ] Kill switch can halt trading immediately
- [ ] Position limits enforced on every trade
- [ ] Circuit breaker trips at configured drawdown
- [ ] Order rate limiter prevents rapid fire
- [ ] All safety violations logged

---

### 4.4.2 Pre-Trade Compliance Checks (0.5 days)

**Objective:** Validate market conditions before placing orders

**Compliance Checks:**

1. **Market Resolution Status**
   - Only trade on unresolved markets
   - Don't place orders on markets past end date
   - Check resolution status from API (not stale cache)

2. **Minimum Liquidity Requirements**
   - Require minimum liquidity for entry (e.g., $1,000 market liquidity)
   - Require minimum bid/ask volume (e.g., 100 shares on book)
   - Reject illiquid markets (spreads > 5%)

3. **Time-to-Close Constraints**
   - Don't enter positions within X hours of close (e.g., 4 hours)
   - Flag markets closing soon for early exit
   - Adjust position sizing based on time remaining

4. **Market Quality Filters**
   - Minimum 24h volume (e.g., $100 traded)
   - Reasonable probability range (e.g., 5% < p < 95%)
   - No extreme mispricing (sanity checks)

**Implementation:**

```python
# src/polytrader/safety/compliance_checks.py

class ComplianceChecker:
    """Pre-trade compliance validation."""

    def check_market_eligibility(
        self,
        market: Market,
        signal: Signal,
    ) -> tuple[bool, str]:
        """Check if market is eligible for trading.

        Returns:
            (eligible, reason) - True if eligible, False with reason if not.
        """
        # Check resolution status
        if market.status not in ("open", "active"):
            return False, f"Market status is {market.status}"

        # Check end date
        if market.end_date:
            time_to_close = (market.end_date - datetime.now(timezone.utc)).total_seconds()
            if time_to_close < self.config.min_time_to_close_seconds:
                return False, f"Market closes in {time_to_close/3600:.1f} hours (min: {self.config.min_time_to_close_seconds/3600})"

        # Check liquidity
        if market.liquidity < self.config.min_liquidity:
            return False, f"Market liquidity ${market.liquidity:.2f} below minimum ${self.config.min_liquidity}"

        # Check volume
        if market.volume_24h < self.config.min_volume_24h:
            return False, f"24h volume ${market.volume_24h:.2f} below minimum ${self.config.min_volume_24h}"

        # Check probability range
        outcome = market.get_outcome(signal.outcome_id)
        if outcome.price < self.config.min_probability or outcome.price > self.config.max_probability:
            return False, f"Probability {outcome.price:.2%} outside allowed range [{self.config.min_probability:.2%}, {self.config.max_probability:.2%}]"

        return True, "Market is eligible"
```

**Files to Create:**
- `src/polytrader/safety/compliance_checks.py`

**Success Metrics:**
- [ ] All ineligible markets rejected
- [ ] Compliance violations logged
- [ ] No trades on resolved markets
- [ ] No trades on illiquid markets

---

### 4.4.3 Audit Trail Logging (0.5 days)

**Objective:** Comprehensive logging of all trading decisions for compliance and debugging

**Audit Requirements:**

1. **Trade Decision Audit**
   - Log every signal generated (even if not acted on)
   - Log trade decision (why order was placed or rejected)
   - Log position sizing calculation (Kelly fraction, risk limits)
   - Log order execution (submitted, filled, failed)

2. **Safety Event Audit**
   - Log all safety check results (pass/fail with reasons)
   - Log kill switch activations/deactivations
   - Log circuit breaker trips
   - Log position limit violations

3. **System Event Audit**
   - Log degradation mode changes
   - Log API failures and fallbacks
   - Log data validation failures
   - Log unexpected errors

4. **Compliance Audit**
   - Log compliance check results
   - Log rejected trades with reasons
   - Log configuration changes
   - Log manual interventions

**Implementation:**

```python
# src/polytrader/safety/audit_logger.py

class AuditLogger:
    """Structured audit trail logging."""

    def log_signal_generated(
        self,
        signal: Signal,
        market: Market,
        strategy: str,
    ) -> None:
        """Log signal generation."""
        logger.info(
            "signal_generated",
            signal_id=signal.id,
            market_id=market.id,
            outcome_id=signal.outcome_id,
            strategy=strategy,
            direction=signal.direction,
            strength=signal.strength,
            confidence=signal.confidence,
            timestamp=signal.timestamp.isoformat(),
        )

    def log_trade_decision(
        self,
        signal: Signal,
        decision: str,  # "execute" | "reject"
        reason: str,
        safety_checks: dict[str, bool],
        compliance_checks: dict[str, bool],
    ) -> None:
        """Log trade decision with full context."""
        logger.info(
            "trade_decision",
            signal_id=signal.id,
            market_id=signal.market_id,
            decision=decision,
            reason=reason,
            safety_checks=safety_checks,
            compliance_checks=compliance_checks,
            timestamp=datetime.now(timezone.utc).isoformat(),
        )

    def log_order_submitted(
        self,
        order: Order,
        position_size: float,
        kelly_fraction: float,
    ) -> None:
        """Log order submission."""
        logger.info(
            "order_submitted",
            order_id=order.id,
            market_id=order.market_id,
            outcome_id=order.outcome_id,
            side=order.side,
            quantity=order.quantity,
            price=order.price,
            position_size=position_size,
            kelly_fraction=kelly_fraction,
            timestamp=datetime.now(timezone.utc).isoformat(),
        )

    def log_safety_violation(
        self,
        violation_type: str,  # "position_limit" | "rate_limit" | "drawdown"
        details: dict[str, Any],
    ) -> None:
        """Log safety control violation."""
        logger.warning(
            "safety_violation",
            violation_type=violation_type,
            details=details,
            timestamp=datetime.now(timezone.utc).isoformat(),
        )

    def log_kill_switch_activation(
        self,
        reason: str,
        triggered_by: str,  # "manual" | "automated"
    ) -> None:
        """Log kill switch activation (CRITICAL)."""
        logger.critical(
            "kill_switch_activated",
            reason=reason,
            triggered_by=triggered_by,
            timestamp=datetime.now(timezone.utc).isoformat(),
        )
```

**Files to Create:**
- `src/polytrader/safety/audit_logger.py`

**Success Metrics:**
- [ ] Every signal generation logged
- [ ] Every trade decision logged
- [ ] All safety events logged
- [ ] Audit log queryable for compliance

---

### 4.4.4 Pre-Go-Live Checklist (0.5 days)

**Objective:** Verify system readiness for live trading

**Checklist Categories:**

#### 1. Configuration Review

- [ ] **Environment Variables**
  - All required env vars set (API keys, database URL, etc.)
  - Correct environment (production vs staging)
  - Railway secrets configured

- [ ] **Safety Limits**
  - Position limits appropriate for capital ($100/market, $10k total)
  - Drawdown limits conservative (-5% daily, -10% weekly, -20% max)
  - Order rate limits prevent runaway (10/min, 100/hour)

- [ ] **Trading Parameters**
  - Kelly fraction conservative (0.25)
  - Minimum liquidity requirements set ($1,000)
  - Time-to-close constraint active (4 hours)

#### 2. Secrets Management

- [ ] **API Keys**
  - Polymarket API key stored in Railway secrets (not in code)
  - Database credentials in Railway secrets
  - No hardcoded secrets in repository

- [ ] **Key Rotation**
  - Documented procedure for key rotation
  - Test key rotation process
  - Emergency key revocation plan

#### 3. Monitoring & Alerts

- [ ] **Critical Alerts**
  - Kill switch activation → PagerDuty
  - Circuit breaker trip → PagerDuty
  - Drawdown > 10% → Slack + Email
  - API failures > 5 consecutive → Slack
  - Position sync errors → Email

- [ ] **Operational Alerts**
  - Daily PnL summary → Slack
  - Low balance warning → Email
  - Data staleness > 10 min → Slack
  - No trades in 24h → Email (may indicate issue)

#### 4. Operational Procedures

- [ ] **Incident Response Playbook**
  - Kill switch activation procedure
  - Circuit breaker manual override
  - Position reconciliation process
  - API outage response

- [ ] **Runbooks**
  - Starting/stopping services
  - Deploying updates
  - Rolling back deployments
  - Database migrations

- [ ] **On-Call Rotation**
  - Define on-call responsibilities
  - Document escalation path
  - Test paging system

#### 5. Testing Validation

- [ ] **Integration Tests**
  - All 26 edge case tests passing
  - Chaos tests pass (after integration)
  - Load tests pass (stable memory)

- [ ] **Paper Trading Validation**
  - 7+ days of paper trading logs reviewed
  - No unexpected behavior
  - PnL calculations verified
  - Position sync verified

- [ ] **Safety Controls Validation**
  - Kill switch tested (halts trading)
  - Position limits tested (rejects over-limit)
  - Circuit breaker tested (trips at threshold)
  - Rate limiter tested (blocks rapid fire)

#### 6. Compliance & Legal

- [ ] **Terms of Service**
  - Polymarket ToS reviewed and accepted
  - Trading restrictions understood
  - Geographic restrictions complied with

- [ ] **Risk Disclosures**
  - Understand risk of total capital loss
  - No guarantee of profits
  - Software may have bugs

- [ ] **Capital Allocation**
  - Only risk capital allocated (can afford to lose 100%)
  - Position sizes appropriate for account
  - Diversification across markets

#### 7. Deployment Readiness

- [ ] **Code Quality**
  - All tests passing (unit, integration, edge cases)
  - No critical TODO comments
  - Code reviewed
  - Documentation up to date

- [ ] **Infrastructure**
  - Railway services healthy
  - Database backups enabled
  - Monitoring dashboards accessible
  - Logs aggregated and searchable

- [ ] **Rollback Plan**
  - Previous stable version identified
  - Rollback procedure documented
  - Database migrations reversible
  - Downtime estimate documented

**Files to Create:**
- `docs/PRE_GO_LIVE_CHECKLIST.md` (comprehensive checklist)
- `docs/INCIDENT_RESPONSE_PLAYBOOK.md`
- `docs/OPERATIONAL_RUNBOOKS.md`

**Success Metrics:**
- [ ] All checklist items reviewed
- [ ] Critical items verified (safety, secrets, monitoring)
- [ ] Sign-off obtained (if applicable)

---

## Implementation Order

### Day 1:
1. **Morning:** Safety controls infrastructure (4.4.1)
   - Create safety controls module
   - Implement kill switch
   - Implement position limits
   - Implement circuit breaker

2. **Afternoon:** Safety controls continued (4.4.1)
   - Implement order rate limiter
   - Create safety configuration
   - Add integration points (placeholder)

### Day 2:
1. **Morning:** Compliance checks + audit logging (4.4.2 + 4.4.3)
   - Create compliance checker
   - Create audit logger
   - Add structured logging

2. **Afternoon:** Pre-go-live checklist (4.4.4)
   - Create comprehensive checklist
   - Write incident response playbook
   - Write operational runbooks

---

## Success Criteria

### Safety Controls:
- [ ] Kill switch can halt trading immediately
- [ ] Position limits enforced on all trades
- [ ] Circuit breaker trips at configured drawdown
- [ ] Order rate limiter prevents rapid fire
- [ ] All safety violations logged and alerted

### Compliance:
- [ ] All ineligible markets rejected
- [ ] No trades on resolved/expired markets
- [ ] Minimum liquidity enforced
- [ ] Time-to-close constraints enforced

### Audit Trail:
- [ ] Every signal logged
- [ ] Every trade decision logged with reasoning
- [ ] All safety events logged
- [ ] Audit log queryable for compliance

### Pre-Go-Live:
- [ ] All checklist items reviewed
- [ ] Critical alerts configured
- [ ] Incident response plan documented
- [ ] Paper trading validated (7+ days)

---

## Deliverables

1. **Code:**
   - SafetyControls module (kill switch, limits, circuit breaker)
   - ComplianceChecker module
   - AuditLogger module
   - Configuration classes

2. **Documentation:**
   - Pre-go-live checklist
   - Incident response playbook
   - Operational runbooks
   - Safety controls guide

3. **Tests:**
   - Safety controls unit tests
   - Compliance checks tests
   - Integration tests

---

## Risks & Mitigations

### Risk: False positives from safety controls
**Mitigation:**
- Start with conservative limits
- Tune based on paper trading data
- Allow manual override with logging

### Risk: Kill switch not reachable in emergency
**Mitigation:**
- Multiple activation methods (API, CLI, database flag)
- Document clearly in runbook
- Test regularly

### Risk: Audit logs too verbose
**Mitigation:**
- Use structured logging (JSON)
- Configure log levels appropriately
- Use log aggregation service (Railway logs)

### Risk: Pre-go-live checklist incomplete
**Mitigation:**
- Review with experienced trader/developer
- Compare with industry best practices
- Update based on incidents

---

## Next Phase

After Phase 4.4 completion, proceed to **Phase 4.5: Documentation & Runbooks** which focuses on comprehensive operational documentation, troubleshooting guides, and knowledge transfer.
