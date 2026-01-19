# Agent 18: UMA Resolution Intelligence Agent

## Mission
Build intelligence layer for UMA oracle dispute resolution to predict resolution outcomes, detect resolution risk, and generate signals around disputed markets. This is a critical competitive gap - only Betmoar has basic UMA integration.

## ⚠️ CRITICAL REQUIREMENT: Risk Controls

**ALL strategies MUST implement automated risk controls.**

### Quick Start (3 Steps)

1. **Read**: `docs/RISK_CONTROLS_FOR_FUTURE_AGENTS.md` (5-minute read)
2. **Copy**: Template for your strategy type from the guide
3. **Paste**: Into your strategy's `get_risk_controls_for_signal()` method

**For VALUE strategies, recommended risk profile:**
- **Stop-loss**: -15% (only exit if thesis invalidated)
- **Take-profit**: +50% to +100% (wait for value realization)
- **Time exit**: None (hold to resolution - value takes time)
- **Trailing stop**: Optional (can add after 25%+ profit)

**Rationale**: Value investing requires patience. Don't get shaken out by short-term noise. Only exit if fundamental thesis breaks.

**Choose your own values based on:**
- ✅ Your strategy's expected hold time
- ✅ Typical volatility of your target markets
- ✅ How quickly you expect moves to happen
- ✅ Your win rate and risk/reward profile

See `docs/STRATEGY_RISK_CONTROL_GUIDE.md` for full implementation examples.


## Context
- UMA (Universal Market Access) oracle resolves Polymarket outcomes
- Disputed markets can have surprise resolutions that cause major P&L swings
- Large UMA token holders can sway dispute votes
- Resolution criteria can be ambiguous
- Early detection of dispute risk = major edge

## Key Files
- New: `src/polytrader/data/uma/` - UMA oracle integration
- `src/polytrader/data/intelligence/analyzer.py` - Add UMA risk assessment
- `src/polytrader/data/intelligence/models.py` - Extend with UMA models

## Requirements

### 1. UMA Data Collection

**Dispute Monitoring:**
- Track all Polymarket markets using UMA oracle
- Monitor dispute proposals (when someone challenges outcome)
- Collect vote activity (voters, amounts, direction)
- Track unrevealed votes (large voters who haven't revealed yet)
- Monitor dispute bond amounts and incentives

**Data Sources:**
- UMA Protocol contracts on Polygon/Ethereum
- UMA Snapshot voting data
- Polymarket resolution announcements
- UMA Discord/forums for context

Implementation: `src/polytrader/data/uma/dispute_monitor.py`

### 2. UMA Data Models

```python
@dataclass
class UMADispute:
    dispute_id: str
    market_id: str
    disputed_at: datetime
    disputer_address: str
    original_outcome: str
    disputed_outcome: str
    bond_amount: Decimal
    
    status: str  # "active", "voting", "resolved"
    voting_ends_at: Optional[datetime]
    
    total_votes_for: Decimal
    total_votes_against: Decimal
    votes_revealed: int
    votes_unrevealed: int
    
    large_unrevealed_voters: List[str]  # Addresses with >10% voting power
    
    metadata: Dict[str, Any]

@dataclass
class UMAVoter:
    voter_address: str
    uma_token_balance: Decimal
    voting_power: float  # As percentage of total
    vote_history: List[VoteRecord]
    
    # Behavioral patterns
    avg_time_to_vote: timedelta
    reveal_rate: float  # % of votes they reveal
    alignment_with_majority: float  # How often they vote with majority
    
    # Categories
    is_whale: bool
    is_delegate: bool
    likely_polymarket_affiliated: bool

@dataclass
class ResolutionRiskAssessment:
    market_id: str
    assessed_at: datetime
    
    dispute_probability: float  # 0-1, likelihood of dispute
    ambiguity_score: float  # 0-1, how ambiguous the criteria are
    controversy_level: str  # "low", "medium", "high"
    
    # If disputed
    current_dispute: Optional[UMADispute]
    predicted_outcome: Optional[str]
    outcome_confidence: float  # 0-1
    
    # Risk factors
    risk_factors: List[str]  # ["ambiguous_criteria", "large_unrevealed_votes"]
    protective_actions: List[str]  # ["reduce_position", "wait_for_resolution"]
```

### 3. Resolution Risk Detection

Detect markets likely to be disputed:
```python
class ResolutionRiskDetector:
    """Detect markets at risk of dispute or surprise resolution."""
    
    def assess_resolution_risk(
        self,
        market_id: str
    ) -> ResolutionRiskAssessment:
        """Assess risk of problematic resolution.
        
        Risk factors:
        - Ambiguous resolution criteria
        - Subjective outcome measurement
        - Lack of objective data source
        - History of disputes in similar markets
        - Large opposing positions (incentive to dispute)
        - Recent controversial resolutions
        """
        
    def analyze_resolution_criteria(
        self,
        market_description: str
    ) -> Dict[str, float]:
        """Analyze resolution criteria for ambiguity.
        
        Returns:
        - objectivity_score: How objective is the criteria?
        - measurability_score: Can outcome be clearly measured?
        - data_availability_score: Is data source specified?
        - precedent_score: Have similar markets resolved cleanly?
        """
        
    def detect_dispute_incentives(
        self,
        market_id: str
    ) -> float:
        """Calculate incentive for large holders to dispute.
        
        Factors:
        - Size of losing positions
        - Cost of dispute bond vs potential gain
        - Ambiguity of criteria (higher = more disputable)
        """
```

### 4. Dispute Outcome Prediction

Predict dispute resolution:
```python
class DisputeOutcomePredictor:
    """Predict how UMA disputes will resolve."""
    
    async def predict_dispute_outcome(
        self,
        dispute: UMADispute
    ) -> Dict[str, float]:
        """Predict dispute outcome probabilities.
        
        Factors:
        - Current vote tally (revealed votes)
        - Unrevealed voter patterns (how they typically vote)
        - Evidence quality for each side
        - Similar historical disputes
        - Voter coordination signals (Discord, forums)
        
        Returns:
        - probabilities: Dict[outcome, probability]
        - confidence: How confident (based on unrevealed votes)
        """
        
    async def model_unrevealed_votes(
        self,
        dispute: UMADispute
    ) -> Dict[str, Decimal]:
        """Estimate unrevealed votes based on voter history.
        
        For each large unrevealed voter:
        - Check their historical voting patterns
        - Analyze their other Polymarket positions (conflicts?)
        - Estimate likely vote direction and amount
        """
        
    async def track_evidence_quality(
        self,
        dispute: UMADispute
    ) -> Dict[str, float]:
        """Score evidence quality for each side.
        
        - Objectivity of data sources
        - Credibility of sources
        - Clarity of argument
        - Precedent alignment
        """
```

### 5. Voter Analysis

Profile UMA voters:
```python
class UMAVoterAnalyzer:
    """Analyze UMA voter behavior and influence."""
    
    async def profile_voter(
        self,
        voter_address: str
    ) -> UMAVoter:
        """Build comprehensive voter profile."""
        
    async def identify_whale_voters(
        self,
        min_voting_power: float = 0.05  # 5%
    ) -> List[UMAVoter]:
        """Identify voters with significant influence."""
        
    async def detect_voter_coordination(
        self,
        dispute_id: str
    ) -> Optional[CoordinationSignal]:
        """Detect if voters are coordinating.
        
        Signals:
        - Simultaneous votes from related addresses
        - Discussion in public channels
        - Wallet funding patterns
        """
        
    async def predict_voter_behavior(
        self,
        voter: UMAVoter,
        dispute: UMADispute
    ) -> VotePrediction:
        """Predict how voter will vote based on history."""
```

### 6. Trading Signals from UMA Intelligence

Generate signals around disputes:
```python
class UMASignalGenerator:
    """Generate trading signals from UMA intelligence."""
    
    def generate_pre_dispute_signals(
        self,
        market_id: str,
        risk_assessment: ResolutionRiskAssessment
    ) -> List[TradingSignal]:
        """Signals before dispute occurs.
        
        - If high dispute risk and holding losing side: reduce position
        - If ambiguous criteria: avoid position or reduce size
        - If controversial: wait for resolution
        """
        
    def generate_active_dispute_signals(
        self,
        dispute: UMADispute,
        prediction: Dict[str, float]
    ) -> List[TradingSignal]:
        """Signals during active dispute.
        
        - If predicted outcome differs from current price: arbitrage
        - If large unrevealed voters likely to swing: wait
        - If evidence strongly favors one side: take position
        """
        
    def generate_post_resolution_signals(
        self,
        market_id: str,
        resolution_outcome: str
    ) -> List[TradingSignal]:
        """Signals after resolution (learn for future).
        
        - Update risk models with actual outcome
        - Identify which factors were predictive
        - Adjust voter reliability scores
        """
```

### 7. Database Schema

```sql
CREATE TABLE uma_disputes (
    dispute_id UUID PRIMARY KEY,
    market_id TEXT NOT NULL,
    disputed_at TIMESTAMPTZ NOT NULL,
    resolved_at TIMESTAMPTZ,
    
    disputer_address TEXT,
    original_outcome TEXT,
    disputed_outcome TEXT,
    final_outcome TEXT,
    bond_amount NUMERIC,
    
    status TEXT NOT NULL,
    voting_ends_at TIMESTAMPTZ,
    
    total_votes_for NUMERIC,
    total_votes_against NUMERIC,
    votes_revealed INTEGER,
    votes_unrevealed INTEGER,
    
    metadata JSONB
);

CREATE TABLE uma_votes (
    vote_id UUID PRIMARY KEY,
    dispute_id UUID REFERENCES uma_disputes(dispute_id),
    voter_address TEXT NOT NULL,
    voted_at TIMESTAMPTZ NOT NULL,
    revealed_at TIMESTAMPTZ,
    
    vote_direction TEXT,  -- "for", "against"
    vote_amount NUMERIC,
    is_revealed BOOLEAN DEFAULT false
);

CREATE TABLE uma_voters (
    voter_address TEXT PRIMARY KEY,
    uma_token_balance NUMERIC,
    voting_power FLOAT,
    
    total_votes_cast INTEGER,
    total_votes_revealed INTEGER,
    alignment_with_majority FLOAT,
    
    is_whale BOOLEAN,
    is_delegate BOOLEAN,
    
    last_updated TIMESTAMPTZ NOT NULL
);

CREATE TABLE resolution_risk_assessments (
    id UUID PRIMARY KEY,
    market_id TEXT NOT NULL,
    assessed_at TIMESTAMPTZ NOT NULL,
    
    dispute_probability FLOAT,
    ambiguity_score FLOAT,
    controversy_level TEXT,
    
    risk_factors TEXT[],
    protective_actions TEXT[],
    
    metadata JSONB
);

CREATE INDEX idx_uma_disputes_market ON uma_disputes(market_id);
CREATE INDEX idx_uma_disputes_status ON uma_disputes(status);
CREATE INDEX idx_uma_votes_dispute ON uma_votes(dispute_id);
```

## Integration Points

- Add to `IntelligenceAnalyzer._assess_resolution_risk()`
- Surface in frontend with warning badges
- Include in unified signal generation
- Factor into position sizing (reduce size in high-risk markets)

## API Endpoints

```python
GET /api/uma/disputes/active
  → Active disputes

GET /api/uma/disputes/{dispute_id}
  → Dispute details and prediction

GET /api/uma/markets/{market_id}/resolution-risk
  → Resolution risk assessment

GET /api/uma/voters/whales
  → Influential UMA voters

POST /api/uma/predict-outcome
  → Predict dispute outcome given current state
```

## Success Metrics

- Dispute outcome prediction accuracy > 70%
- Risk detection: Flag 80%+ of disputed markets before dispute
- Voter behavior prediction accuracy > 65%
- Resolution risk score correlates with actual disputes (AUC > 0.75)

## Priority

**P2 - Medium** - High value but lower priority than core risk management and signal fusion. Betmoar is only competitor with UMA intelligence.

## Data Sources

- UMA Protocol contracts (Polygon: 0x...)
- UMA Snapshot space (snapshot.org)
- UMA Oracle DVM events
- Polymarket resolution announcements
- UMA Community Discord/Forums

## Challenges & Risks

- **Data availability**: Not all UMA data easily accessible
- **Voter privacy**: Some votes are private until revealed
- **Coordination detection**: Hard to prove coordination
- **Precedent**: Limited historical dispute data
- **Subjectivity**: Some disputes inherently unpredictable

## Phase 1 (MVP)
- Basic dispute monitoring
- Resolution risk scoring
- Simple outcome prediction

## Phase 2 (Full)
- Detailed voter profiling
- Unrevealed vote prediction
- Evidence quality analysis
- Trading signal generation
