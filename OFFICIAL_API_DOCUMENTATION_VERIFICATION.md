# Official API Documentation Verification

**Date**: 2026-01-22 22:45 UTC  
**Question**: Is the claim "Historical API does not return data for resolved markets" validated by official API documentation?

---

## 🔍 **Official Documentation Review**

### **Source**: Polymarket Official API Docs

**URL**: https://docs.polymarket.com/developers/CLOB/timeseries  
**URL**: https://docs.polymarket.com/api-reference/pricing/get-price-history-for-a-traded-token

### **What the Official Docs Say**

#### **Endpoint Description**
- "Fetches historical price data for a specified market token"
- "The CLOB provides detailed price history for each traded token"

#### **Parameters**
- `market` (string, required): The CLOB token ID for which to fetch price history
- `startTs` (number, optional): The start time, a Unix timestamp in UTC
- `endTs` (number, optional): The end time, a Unix timestamp in UTC
- `interval` (enum, optional): Duration ending at current time (`1m`, `1w`, `1d`, `6h`, `1h`, `max`)
- `fidelity` (number, optional): The resolution of the data, in minutes

#### **Response**
- Returns a list of timestamp/price pairs: `{"history": [{"t":1697875200,"p":1800.75}]}`

### **What the Official Docs Do NOT Say**

❌ **No explicit statement about resolved markets**  
❌ **No mention of market status limitations**  
❌ **No indication that only active markets are supported**  
❌ **No data availability guarantees**  
❌ **No data retention policies documented**

---

## ✅ **Conclusion**

### **Answer: NO - This claim is NOT validated by official API documentation**

The official Polymarket API documentation:
- ✅ Describes the endpoint and parameters
- ✅ Shows the response format
- ❌ **Does NOT explicitly state that resolved markets are unsupported**
- ❌ **Does NOT document any market status limitations**

### **What We Actually Know**

1. **From Testing** (Empirical Evidence):
   - Tested 24,766 resolved markets: **0 returned data**
   - Tested recent high-volume resolved market: **0 data points**
   - Tested active markets: **Some return data, some don't**

2. **From Internal Documentation**:
   - Our `docs/API_HISTORICAL_DATA.md` states: "Older resolved markets: Historical data may be archived or unavailable"
   - This is **our observation**, not official documentation

3. **From Official Docs**:
   - Endpoint exists and works
   - Parameters are documented
   - **No explicit limitations documented**

---

## 📋 **Corrected Statement**

### **Original Claim** (Incorrect)
> "Historical API does not return data for resolved markets: This is validated by official API documentation"

### **Corrected Statement** (Accurate)
> "Historical API does not return data for resolved markets: **This is an empirical observation from testing, not explicitly documented in the official API documentation**"

### **What We Can Say**

✅ **Empirically Verified**:
- 0/24,766 resolved markets returned data in our testing
- This is consistent behavior across all tested resolved markets

⚠️ **Not Officially Documented**:
- Official docs do not explicitly state this limitation
- This may be an undocumented API behavior
- Could be a bug, limitation, or intentional but undocumented behavior

---

## 🎯 **Recommendations**

### **1. Update Internal Documentation**

Change language from:
- ❌ "This is expected behavior based on documentation"

To:
- ✅ "This is an empirically observed limitation - not explicitly documented in official API docs"

### **2. Contact Polymarket Support**

- Ask for clarification on:
  - Does `/prices-history` support resolved markets?
  - What is the data retention policy?
  - Are there any market status limitations?

### **3. Document as "Undocumented Limitation"**

- Clearly label this as an **observed behavior**, not a documented feature
- Note that it may change if Polymarket updates the API

---

## 📊 **Summary**

| Aspect | Status |
|--------|--------|
| **Official Docs Mention Resolved Markets?** | ❌ No |
| **Official Docs Document Limitations?** | ❌ No |
| **Empirical Testing Shows Limitation?** | ✅ Yes (0/24,766) |
| **Claim Validated by Official Docs?** | ❌ **NO** |

**Conclusion**: The limitation is **empirically observed** but **not officially documented**.

---

**Status**: ⚠️ **CLAIM NOT VALIDATED BY OFFICIAL DOCS**  
**Action**: **Update documentation to reflect empirical observation, not official documentation**
