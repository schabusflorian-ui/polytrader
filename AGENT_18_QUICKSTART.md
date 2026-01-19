# UMA Resolution Intelligence - Quick Start Guide

## Overview

The UMA Resolution Intelligence system predicts dispute outcomes, assesses resolution risk, and generates trading signals around disputed Polymarket markets.

**Competitive Advantage**: Only Betmoar has basic UMA integration. Our comprehensive system provides significant edge.

---

## Getting Started

### 1. Run Database Migration

```bash
# Apply UMA intelligence tables
psql -U polytrader -d polytrader_db -f migrations/028_add_uma_intelligence_tables.sql
```

This creates:
- `uma_disputes` - Dispute tracking
- `uma_votes` - Vote records
- `uma_voters` - Voter profiles
- `resolution_risk_assessments` - Risk assessments
- And more...

### 2. Enable UMA Intelligence

Add to `config/settings.yaml`:

```yaml
uma_risk_detection_enabled: true

uma:
  enabled: true
  min_confidence: 0.6
  high_risk_threshold: 0.7
  whale_threshold: 0.05
```

### 3. Start the API

```bash
# API will include UMA endpoints
python -m polytrader.api.main
```

### 4. Access Frontend

Visit: `http://localhost:3000/uma`

---

## API Usage

### Get Active Disputes

```bash
curl http://localhost:8000/api/uma/disputes/active
```

**Response:**
```json
[
  {
    "dispute_id": "dispute_123",
    "market_id": "market_456",
    "status": "voting",
    "disputed_at": "2026-01-19T10:00:00Z",
    "original_outcome": "YES",
    "disputed_outcome": "NO",
    "total_votes_for": 1000000,
    "total_votes_against": 500000,
    "current_vote_ratio": 0.667,
    "votes_revealed": 25,
    "votes_unrevealed": 15
  }
]
```

### Get Market Resolution Risk

```bash
curl http://localhost:8000/api/uma/markets/{market_id}/resolution-risk
```

**Response:**
```json
{
  "market_id": "market_456",
  "assessed_at": "2026-01-19T12:00:00Z",
  "dispute_probability": 0.75,
  "ambiguity_score": 0.82,
  "controversy_level": "high",
  "risk_factors": [
    "subjective_resolution_criteria",
    "unclear_data_source"
  ],
  "protective_actions": [
    "reduce_position_size",
    "wait_for_resolution_clarity"
  ],
  "has_active_dispute": true
}
```

### Get Whale Voters

```bash
curl http://localhost:8000/api/uma/voters/whales?min_voting_power=0.05
```

**Response:**
```json
[
  {
    "voter_address": "0x1234...5678",
    "uma_token_balance": 5000000,
    "voting_power": 0.08,
    "total_votes_cast": 150,
    "total_votes_won": 135,
    "reveal_rate": 0.95,
    "alignment_with_majority": 0.90,
    "is_whale": true,
    "is_delegate": true
  }
]
```

### Predict Dispute Outcome

```bash
curl http://localhost:8000/api/uma/disputes/{dispute_id}/prediction
```

**Response:**
```json
{
  "dispute_id": "dispute_123",
  "predicted_at": "2026-01-19T12:00:00Z",
  "outcome_probabilities": {
    "NO": 0.72,
    "YES": 0.28
  },
  "confidence": 0.85,
  "revealed_vote_ratio": 0.625,
  "unrevealed_voting_power": 0.375,
  "key_factors": [
    "High vote revelation: 62.5%",
    "Clear evidence advantage: 0.45"
  ],
  "risks": [],
  "evidence_quality_for": 0.75,
  "evidence_quality_against": 0.30
}
```

---

## Python Usage

### Assess Resolution Risk

```python
from polytrader.data.uma.dispute_monitor import DisputeMonitor
from polytrader.data.uma.resolution_risk_detector import ResolutionRiskDetector
from polytrader.core.models_polymarket import Market

# Initialize
dispute_monitor = DisputeMonitor()
risk_detector = ResolutionRiskDetector(dispute_monitor)

# Assess a market
market = Market(id="market_123", description="Will Trump win 2024?", ...)
assessment = risk_detector.assess_resolution_risk(market)

print(f"Dispute Probability: {assessment.dispute_probability:.1%}")
print(f"Ambiguity Score: {assessment.ambiguity_score:.1%}")
print(f"Risk Factors: {assessment.risk_factors}")
print(f"Actions: {assessment.protective_actions}")
```

### Monitor Active Disputes

```python
from polytrader.data.uma.dispute_monitor import DisputeMonitor

monitor = DisputeMonitor()

# Get active disputes
disputes = monitor.get_active_disputes()

for dispute in disputes:
    print(f"Dispute: {dispute.dispute_id}")
    print(f"  Market: {dispute.market_id}")
    print(f"  Status: {dispute.status}")
    print(f"  Vote Ratio: {dispute.current_vote_ratio():.1%}")
    print(f"  Revealed: {dispute.votes_revealed}")
    print(f"  Unrevealed: {dispute.votes_unrevealed}")
```

### Predict Dispute Outcome

```python
from polytrader.data.uma.dispute_predictor import DisputeOutcomePredictor

predictor = DisputeOutcomePredictor(dispute_monitor)

# Get prediction
prediction = await predictor.predict_dispute_outcome(dispute)

print(f"Predicted Outcome: {prediction.outcome_probabilities}")
print(f"Confidence: {prediction.confidence:.1%}")
print(f"Key Factors: {prediction.key_factors}")
```

### Generate Trading Signals

```python
from polytrader.data.uma.signal_generator import UMASignalGenerator
from decimal import Decimal

signal_gen = UMASignalGenerator()

# Pre-dispute risk signal
signals = signal_gen.generate_pre_dispute_signals(
    market_id="market_123",
    outcome_id="outcome_456",
    risk_assessment=assessment,
    current_position=Decimal("100")
)

# Active dispute arbitrage signal
signals = signal_gen.generate_active_dispute_signals(
    dispute=dispute,
    prediction=prediction,
    current_price=Decimal("0.55"),
    outcome_id="outcome_456"
)

for signal in signals:
    print(f"Signal: {signal.direction.value}")
    print(f"  Confidence: {signal.confidence:.1%}")
    print(f"  Reasoning: {signal.reasoning}")
```

---

## Frontend Integration

### Add Risk Indicator to Market Card

```tsx
import UMARiskIndicator from '../components/UMARiskIndicator'

function MarketCard({ market }) {
  return (
    <div className="market-card">
      <h3>{market.question}</h3>
      
      {/* Add UMA risk indicator */}
      <UMARiskIndicator marketId={market.id} />
      
      <div className="market-details">
        {/* ... rest of card ... */}
      </div>
    </div>
  )
}
```

The indicator will:
- Auto-hide for low-risk markets
- Show warning badge for medium/high risk
- Display risk factors and recommended actions
- Highlight disputed markets

---

## Signal Integration

### Add to Signal Engine

```python
from polytrader.data.uma.signal_generator import UMASignalService
from polytrader.signals.polymarket.signal_engine import SignalEngine

# Initialize UMA signal service
uma_service = UMASignalService(signal_generator)

# Generate UMA signals
uma_signals = uma_service.generate_signals_for_risk_assessment(
    market_id=market.id,
    outcome_id=outcome.id,
    risk_assessment=assessment,
    current_position=position
)

# Add to unified signal list
all_signals.extend(uma_signals)
```

### Signal Types

**Pre-Dispute (Risk Avoidance):**
- Strategy: `uma_pre_dispute_risk`
- Direction: `SELL` (reduce position)
- Triggers: High dispute probability or ambiguity

**Active Dispute (Arbitrage):**
- Strategy: `uma_dispute_arbitrage`
- Direction: `LONG` or `SHORT`
- Triggers: 10%+ edge between prediction and price
- Requirements: >60% confidence, <50% unrevealed power

---

## Risk Scoring

### How Risk is Calculated

**Ambiguity Score** (0-1):
```
ambiguity = 1.0 - (
    objectivity_score * 0.4 +
    measurability_score * 0.3 +
    data_availability_score * 0.3
)
```

**Dispute Probability** (0-1):
```
dispute_prob = (
    ambiguity_score * 0.4 +
    dispute_incentive * 0.3 +
    similar_disputes * 0.3
)
```

**Controversy Level**:
- High: ambiguity > 0.7 OR dispute_prob > 0.7
- Medium: ambiguity > 0.4 OR dispute_prob > 0.4
- Low: Otherwise

### Objectivity Scoring

**Positive Indicators** (increase objectivity):
- "officially announced", "according to", "certified by"
- Mentions of reliable sources (Reuters, AP, Bloomberg, etc.)
- Specific dates, numbers, thresholds

**Negative Indicators** (decrease objectivity):
- "generally considered", "consensus", "deemed"
- Subjective language
- Ambiguous criteria

---

## Data Integration (TODO)

The system is designed to integrate with:

### 1. UMA Protocol Contracts

```python
# Implement in DisputeDataProvider
async def fetch_active_disputes(self):
    # Query Optimistic Oracle V3 on Polygon
    # Parse DisputeProposed events
    # Build UMADispute objects
    pass
```

**Contract Addresses:**
- Polygon: `0x...` (Optimistic Oracle V3)
- Events: `DisputeProposed`, `VoteCommitted`, `VoteRevealed`

### 2. UMA Snapshot

```python
async def fetch_voter_info(self, voter_address):
    # Query snapshot.org for uma.eth space
    # Get voter history and voting power
    # Calculate behavioral metrics
    pass
```

### 3. Social Signals

```python
async def detect_coordination(self, dispute_id):
    # Monitor UMA Discord/forums
    # Analyze discussion sentiment
    # Detect coordination attempts
    pass
```

---

## Performance Targets

From the spec (AGENT_18_UMA_RESOLUTION_INTELLIGENCE.md):

| Metric | Target | Status |
|--------|--------|--------|
| Dispute outcome prediction accuracy | >70% | Framework ready |
| Risk detection (flag before dispute) | >80% | Risk scoring implemented |
| Voter behavior prediction accuracy | >65% | Voter history analysis ready |
| Resolution risk AUC | >0.75 | Scoring system in place |

**Next Step**: Collect ground truth data to measure actual performance.

---

## Monitoring

### Key Metrics to Track

```sql
-- Active disputes
SELECT COUNT(*) FROM uma_disputes WHERE status IN ('active', 'voting');

-- Risk assessments today
SELECT COUNT(*) FROM resolution_risk_assessments 
WHERE assessed_at > NOW() - INTERVAL '1 day';

-- High-risk markets
SELECT COUNT(*) FROM resolution_risk_assessments 
WHERE dispute_probability > 0.7 OR ambiguity_score > 0.7;

-- Whale voters
SELECT COUNT(*) FROM uma_voters WHERE is_whale = true;

-- Prediction accuracy (requires outcomes)
SELECT 
    AVG(CASE 
        WHEN predicted_outcome = final_outcome THEN 1.0 
        ELSE 0.0 
    END) as accuracy
FROM uma_dispute_predictions p
JOIN uma_disputes d ON p.dispute_id = d.dispute_id
WHERE d.status = 'resolved';
```

### Health Checks

```bash
# Check API health
curl http://localhost:8000/api/uma/health

# Check dispute monitoring
curl http://localhost:8000/api/uma/disputes/stats

# Check high-risk markets
curl http://localhost:8000/api/uma/markets/high-risk
```

---

## Troubleshooting

### Issue: No risk assessments available

**Cause**: Markets not yet analyzed by intelligence service

**Solution**:
```python
# Manually trigger risk assessment
from polytrader.data.uma.resolution_risk_detector import ResolutionRiskMonitor

monitor = ResolutionRiskMonitor(risk_detector)
monitor.update_all_assessments(markets)
```

### Issue: Empty whale voters list

**Cause**: No voter data populated

**Solution**:
```python
# Register voters manually
from polytrader.data.uma.models import UMAVoter

voter = UMAVoter(
    voter_address="0x...",
    uma_token_balance=Decimal("1000000"),
    voting_power=0.08,
    is_whale=True
)
dispute_monitor.register_voter(voter)
```

### Issue: Predictions fail with low confidence

**Cause**: Insufficient vote data

**Explanation**: Normal during early voting. Wait for more reveals or reduce min_confidence threshold.

---

## Best Practices

### 1. Risk Assessment
- Run risk assessment on market discovery
- Update periodically (daily or on market updates)
- Cache results to avoid redundant computation
- Re-assess if dispute filed

### 2. Dispute Monitoring
- Poll for new disputes every 1-5 minutes
- Track vote reveals in real-time if possible
- Update predictions as votes revealed
- Alert on large unrevealed whale voters

### 3. Signal Generation
- Only generate signals for high-confidence predictions
- Require minimum edge (10%+)
- Avoid trading with >50% unrevealed power
- Size down for high-risk markets

### 4. Voter Profiling
- Update voter profiles after each vote
- Track behavioral changes over time
- Identify new whales (token transfers)
- Monitor coordination signals

---

## Future Enhancements

### Phase 1: Data Integration (High Priority)
- [ ] Implement UMA contract event listeners
- [ ] Integrate Snapshot API for voter data
- [ ] Set up real-time dispute monitoring
- [ ] Backfill historical dispute data

### Phase 2: Advanced Analytics (Medium Priority)
- [ ] NLP for evidence quality analysis
- [ ] Social graph analysis for coordination
- [ ] Machine learning for voter prediction
- [ ] Sentiment analysis from Discord/forums

### Phase 3: Automation (Low Priority)
- [ ] Auto-reduce positions on high risk
- [ ] Auto-trade dispute arbitrage
- [ ] Auto-follow whale voters
- [ ] Auto-alert on coordination

---

## Support & Documentation

- **Full Implementation**: `AGENT_18_UMA_IMPLEMENTATION_SUMMARY.md`
- **Agent Spec**: `PROMPTS/AGENTS/AGENT_18_UMA_RESOLUTION_INTELLIGENCE.md`
- **API Reference**: `http://localhost:8000/docs` (FastAPI auto-docs)
- **Database Schema**: `migrations/028_add_uma_intelligence_tables.sql`

---

## Quick Reference

**Enable UMA**:
```yaml
# config/settings.yaml
uma_risk_detection_enabled: true
```

**API Base**: `http://localhost:8000/api/uma`

**Frontend**: `http://localhost:3000/uma`

**Key Classes**:
- `DisputeMonitor` - Track disputes
- `ResolutionRiskDetector` - Assess risk
- `DisputeOutcomePredictor` - Predict outcomes
- `UMAVoterAnalyzer` - Profile voters
- `UMASignalGenerator` - Generate signals

**Quick Test**:
```bash
# Check health
curl http://localhost:8000/api/uma/health

# Get stats
curl http://localhost:8000/api/uma/disputes/stats
```

---

**Ready to trade smarter with UMA intelligence! 🎯**
