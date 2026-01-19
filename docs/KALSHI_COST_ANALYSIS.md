# Why Is Kalshi Arbitrage So Expensive?

Complete analysis of cost structure and comparison with Polymarket.

---

## TL;DR

**Kalshi charges 7% in fees (5% trading + 2% settlement) because they're a CFTC-regulated exchange in the US, while Polymarket charges 0% because they're a crypto protocol.**

---

## The Core Problem: Kalshi's 7% Fee Structure

### 1. Kalshi Trading Fee: 5% 💸

**What it is:**
- Charged when you **open** a position
- 5% of the notional value (contract price × quantity)
- Example: Buy $1,000 worth → pay $50 fee

**Why so high?**
- **Regulatory Compliance**: CFTC oversight is expensive
  - Legal team
  - Compliance officers
  - Regulatory reporting
  - Audit requirements
  
- **Operational Costs**: Running a US-based financial exchange
  - Banking relationships (expensive for prediction markets)
  - KYC/AML infrastructure
  - Customer support
  - Infrastructure costs
  
- **Market Making**: Kalshi provides liquidity
  - They run internal market makers
  - Take on inventory risk
  - Need to profit from spreads + fees

**Can you avoid it?**
- ❌ No. It's mandatory on every trade.
- ❌ No volume discounts (yet)
- ❌ No market maker exemptions for retail

### 2. Kalshi Settlement Fee: 2% 💸

**What it is:**
- Charged when your position **wins**
- 2% of the winning payout
- Example: Win $1,000 → pay $20 fee

**Why do they charge this?**
- **Resolution Costs**: Manual event resolution
  - Research team to determine outcomes
  - Legal review for disputed markets
  - Settlement infrastructure
  
- **Risk Management**: Insurance against incorrect resolutions
  - They guarantee payouts even if they mess up
  - Need reserves for disputes

**Can you avoid it?**
- ❌ No. Built into every winning position.
- You pay this even on arbitrage (guaranteed win)!

---

## Platform Comparison

### Polymarket vs Kalshi Fee Structure

| Fee Type | Polymarket | Kalshi | Difference |
|----------|------------|--------|------------|
| **Trading Fee** | 0% | 5% | +5% |
| **Settlement Fee** | 0% | 2% | +2% |
| **Market Making** | 0% | Included in fees | - |
| **Gas Costs** | ~$0.50-$2 (Polygon) | $0 (custodial) | ~Equal |
| **Withdrawal** | Gas only | Free | ~Equal |
| **Total Fees** | **~0%** | **~7%** | **+7%** |

### Why is Polymarket Free?

**1. Decentralized Protocol**
- No central company to pay salaries
- No CFTC compliance costs
- Smart contracts handle everything automatically

**2. Crypto-Native**
- Users custody their own funds (no banking needed)
- Settlement is automatic via smart contracts
- No manual resolution team needed (uses UMA oracles)

**3. Revenue Model**
- Currently 0% fees (subsidized by VCs)
- Future: May add small fees (0.1-0.5%)
- Market makers compete freely (no internal MM needed)

**4. Lower Legal Risk**
- Offshore entity (not subject to CFTC)
- Crypto makes geographic restrictions harder to enforce
- Regulatory gray area (for now)

---

## Cost Breakdown by Trade Size

### How Costs Scale

```
Trade Size    Kalshi Fees   Slippage   Other   Total    % of Trade
─────────────────────────────────────────────────────────────────────
$500          $35 (7%)      $13 (2.6%) $7      $55      11.0%
$1,000        $70 (7%)      $25 (2.5%) $10     $105     10.5%
$2,500        $175 (7%)     $63 (2.5%) $25     $263     10.5%
$5,000        $350 (7%)     $127 (2.5%)$50     $527     10.5%
$10,000       $700 (7%)     $507 (5.1%)$100    $1,307   13.1% ← Worse!
$25,000       $1,750 (7%)   $2,121 (8.5%)$250  $4,121   16.5% ← Much worse!
```

**Key Insight**: The 7% Kalshi fee is **fixed**, but slippage increases with size. This makes large trades even more expensive.

---

## Why Slippage is Also High on Kalshi

### Orderbook Depth Comparison

**Polymarket** (typical market):
- Bid: 0.50 (10,000 shares available)
- Ask: 0.51 (10,000 shares available)
- Spread: 1% (0.01 / 0.505)
- Depth: Good liquidity

**Kalshi** (typical market):
- Bid: 0.48 (2,000 shares available)
- Ask: 0.52 (2,000 shares available)  
- Spread: 4% (0.04 / 0.50)
- Depth: Lower liquidity

**Why is Kalshi liquidity worse?**

1. **High fees deter market makers**
   - 7% fee means MMs need wider spreads to profit
   - Less competition → worse prices

2. **Smaller user base**
   - Polymarket: ~50k active users
   - Kalshi: ~10k active users
   - Less volume → less liquidity

3. **Regulatory friction**
   - KYC required → harder to onboard
   - US-only → smaller addressable market
   - Banking issues → capital deployment is hard

4. **Internal market making**
   - Kalshi runs their own MM (conflict of interest?)
   - Less aggressive than competitive MMs
   - Wider spreads to protect their inventory

---

## The Arbitrage Opportunity Paradox

### Why Opportunities Exist

If Kalshi is so expensive, why do arbitrage opportunities exist at all?

**1. Information Asymmetry**
- Crypto users on Polymarket
- Traditional traders on Kalshi
- Different information sources
- Different demographics = different views

**2. Geographic Restrictions**
- Kalshi: US-only
- Polymarket: Global (but technically US-blocked)
- Capital can't flow freely between platforms

**3. User Sophistication**
- Polymarket users are crypto-savvy (better pricing)
- Kalshi users are more retail (worse pricing)
- Smart money can't easily arb due to fees

**4. Capital Lock-Up**
- Funds locked until market resolves
- Most traders won't tie up capital for 7% gain over 30-90 days
- 7% return over 90 days = ~28% APY (not bad, but illiquid)

**5. Regulatory Risk**
- Fear of crackdowns on cross-platform arb
- Tax implications are complex
- Most traders avoid the hassle

---

## Breaking Even: The Math

### What Differential Do You Need?

For a $5,000 trade with 11% total costs:

```
Gross Differential Needed = Total Costs / Trade Size
                          = $549 / $5,000
                          = 11.0%

Example:
  Polymarket: 0.40 (40% probability)
  Kalshi:     0.51 (51% probability)
  Differential: 11%
  
  Gross profit: $5,000 × 0.11 = $550
  Net profit:   $550 - $549 = $1 (break even!)
```

**For Actual Profit:**
- 12% differential → 1% net profit ($50)
- 15% differential → 4% net profit ($200)
- 20% differential → 9% net profit ($450)

### Time-Adjusted Returns

If market resolves in 30 days:

| Differential | Net Profit | ROI | Annualized ROI |
|--------------|------------|-----|----------------|
| 11% | $0 | 0% | 0% |
| 12% | $50 | 1% | **12% APY** |
| 15% | $200 | 4% | **48% APY** |
| 20% | $450 | 9% | **108% APY** |

**Insight**: Even a "small" 15% differential = 48% APY! The high costs are worth it IF you can find good opportunities.

---

## How to Minimize Costs

### What You CAN Control

1. **✅ Avoid Bridge Costs ($5)**
   - Keep capital on both platforms
   - Only bridge once initially
   - Saves: 0.1% per trade

2. **✅ Target Deep Markets**
   - High volume = tight spreads
   - Saves: 1-2% in slippage
   - Look for >$50k daily volume

3. **✅ Fast Execution**
   - Less time = less opportunity cost
   - Target <5 minute execution
   - Saves: 0.1-0.2%

4. **✅ Short-Duration Markets**
   - 7 days instead of 90 days
   - Reduces opportunity cost by 75%
   - Saves: 0.3% → 0.075%

5. **✅ Optimal Position Sizing**
   - $1k-$5k sweet spot
   - Avoid >$10k (slippage explodes)
   - Maximizes % returns

### What You CANNOT Control

1. **❌ Kalshi Trading Fee (5%)**
   - Fixed, non-negotiable
   - No volume discounts
   - Can't be avoided

2. **❌ Kalshi Settlement Fee (2%)**
   - Fixed, non-negotiable  
   - Paid on all winning positions
   - Can't be avoided

3. **❌ Regulatory Structure**
   - CFTC oversight is expensive
   - Won't change unless regulation changes
   - Out of our control

---

## Alternative: Polymarket-Only Arbitrage

### The Cheaper Option

**Polymarket Internal Arbitrage** (different markets, same outcome):
- Trading Fee: 0%
- Settlement Fee: 0%
- Slippage: ~1% (both sides)
- Gas: $1
- Bridge: $0 (already on platform)
- Opportunity Cost: ~0.3%

**Total: ~1.3%** (vs 11% for Kalshi!)

**Example:**
```
Market A: "Trump wins 2024" at 0.45
Market B: "Republicans win 2024" at 0.50

If Trump is the nominee:
  Differential: 5%
  Costs: 1.3%
  Net profit: 3.7%
  
Much better than Kalshi arb!
```

**Opportunities:**
- Correlated events
- Same outcome, different framing
- Regional vs national markets
- Primary vs general election

---

## The Bottom Line

### Why Kalshi Is Expensive

1. **Regulatory Compliance**: CFTC oversight = high costs
2. **Operational Overhead**: US financial exchange is expensive to run
3. **Fee Revenue Model**: They need 7% to be profitable
4. **Market Making**: Internal MM needs to profit too
5. **Lower Competition**: Less arb pressure = prices stay inefficient

### Is It Still Worth It?

**YES, IF:**
- ✅ You find 15%+ differentials (fairly common)
- ✅ You size positions correctly ($1k-$5k)
- ✅ You target high-liquidity markets
- ✅ You execute quickly (<10 minutes)
- ✅ You prefer short-duration markets

**NO, IF:**
- ❌ Differentials <12% (unprofitable)
- ❌ Low liquidity markets (slippage kills you)
- ❌ Very large positions (>$10k, slippage explodes)
- ❌ You need daily liquidity (capital is locked)

### Expected Performance

**Realistic Expectations:**
- Opportunities: 5-10 per day (market dependent)
- Hit rate: 30-50% (many opportunities disappear)
- Avg net profit: 2-4% per executed trade
- Capital efficiency: 30-90 days locked per trade
- Annualized return: 30-50% APY (if executed well)

**Not bad for low-risk, market-neutral trading!**

---

## Conclusion

Kalshi arbitrage is expensive because:
1. **Kalshi's 7% fees** (5% trading + 2% settlement)
2. **Lower liquidity** → wider spreads
3. **Slippage on both sides**
4. **Capital lock-up costs**

But it's **still profitable** when you find 15%+ differentials, which happen regularly due to:
- Information asymmetry
- Geographic restrictions  
- User sophistication differences
- Capital friction between platforms

**Strategy**: Be selective. Only trade when differential >15%, liquidity is good, and market duration is short. The high costs are worth it for the right opportunities.

---

**Key Takeaway**: The 7% Kalshi fee is a regulatory tax for operating a legal prediction market in the US. It's expensive, but the inefficiencies it creates are exactly what make arbitrage profitable!
