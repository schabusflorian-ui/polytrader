# Agent 13: Frontend Intelligence Integration

## Mission
Integrate the Intelligence Service data into the trading UI to surface whale activity, insider risk, market quality scores, and trading opportunities directly in the user interface.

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
- Competitive analysis shows best builders (Betmoar, PolyTraderPro) surface actionable intelligence in their UIs
- We have a sophisticated Intelligence Service running but it's not well-exposed to traders
- Users need to see: whale activity, insider risk, market quality, opportunities, orderbook signals

## Key Files
- `frontend/src/pages/MarketIntelligence.tsx` - Existing intelligence page
- `frontend/src/services/api.ts` - API client
- Backend: `src/polytrader/api/routes/intelligence.py` - Intelligence endpoints
- Models: `src/polytrader/data/intelligence/models.py`

## Requirements

### 1. Enhanced Market Intelligence Dashboard
- Add real-time whale activity widget showing:
  - Active whale count per market
  - Net whale flow (24h buy/sell pressure)
  - Whale direction indicator (BUY/SELL/MIXED)
  - Top whale conviction score
- Display insider risk assessment with:
  - Risk level (low/medium/high/critical)
  - Suspicious trader count
  - Pre-news positioning flags
- Show market quality metrics:
  - Tradability score (0-1)
  - Liquidity and efficiency scores
  - Spread and volatility indicators

### 2. Trading Opportunities Feed
- Create prominent "Opportunities" panel showing:
  - Opportunity type (arbitrage, mispricing, whale_following, insider_activity)
  - Confidence level with visual indicator
  - Expected edge percentage
  - Recommended side (buy/sell) and reasoning
- Add filtering by opportunity type and minimum confidence
- Enable one-click navigation to market for execution

### 3. Market Detail Integration
- When viewing a specific market, display:
  - Live whale activity summary
  - Insider risk badge if elevated
  - Market quality score badge
  - Related opportunities
- Add alerts/notifications section for:
  - New whale positions detected
  - Insider risk level changes
  - Quality score shifts

### 4. Orderbook Microstructure Visualization
- Add depth chart showing bid/ask liquidity
- Display spread metrics and imbalance ratio
- Show informed trading score and large order count
- Visualize buy/sell pressure indicators

## Design Guidelines
- Use clear visual hierarchy (traffic light colors for risk/quality)
- Make intelligence actionable (click through to trade)
- Update in real-time (WebSocket or polling)
- Mobile-responsive design
- Progressive disclosure (summary → details on click)

## Success Metrics
- Intelligence data visible on main trading interface
- Opportunity feed updates in real-time
- Traders can act on intelligence signals within 2 clicks
- Clear visual differentiation between signal types

## Out of Scope
- Backend intelligence calculation (already exists)
- New data collection (use existing endpoints)
- Strategy execution automation (handled by trading agents)

## Priority
**P0 - Critical** - This is the #1 way to differentiate from competitors and leverage our intelligence advantage.
