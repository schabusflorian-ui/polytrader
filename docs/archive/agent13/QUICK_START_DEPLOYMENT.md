# Quick Start: Deploy Agent 13 (Week 1-2)

**5-Minute Quick Start Guide**

---

## ✅ Prerequisites

```bash
# 1. Check Python version (need 3.10+)
python3 --version

# 2. Install dependencies
pip install numpy scipy pyyaml

# 3. Verify Agent 13 exists
ls src/polytrader/portfolio/hrp_engine.py  # Should exist
ls config/portfolio_optimization.yaml  # Should exist
```

---

## 🚀 Deploy Now (One Command)

```bash
cd /Users/florianschabus/polytrader
python3 deployment/deploy.py --phase full
```

**This runs**:
- ✅ Week 1: Shadow Mode (5 HRP vs baseline comparisons)
- ✅ Week 2: Paper Trading (5 days simulated trading)
- ✅ Automated validation against success criteria
- ✅ Report: Ready for limited live deployment? (YES/NO)

**Duration**: ~10 minutes

---

## 📊 What Happens

### Week 1: Shadow Mode

Runs HRP + Baseline in parallel, compares results:

```
Comparison 1/5...
  Baseline: 8 orders, $7,200
  HRP:      7 orders, $6,800
  Diff:     -5.6%

[Analysis]
✅ READY TO PROCEED TO PAPER TRADING
```

### Week 2: Paper Trading

Simulates HRP trading with $10k paper account:

```
Day 1/5...
  Equity: $10,142
  Positions: 7

[Performance]
Return: +2.85%
Max DD: -6.2%
Sharpe: 1.38

✅ READY TO PROCEED TO LIMITED LIVE DEPLOYMENT
```

---

## 📁 Output Files

| File | Content |
|------|---------|
| `deployment/shadow_mode_results.jsonl` | Shadow comparisons |
| `deployment/paper_trading_results.jsonl` | Paper trading data |
| `deployment/deployment.log` | Logs |

---

## 🔍 Review Results

```bash
# Shadow mode analysis
python3 deployment/comparison_analyzer.py

# View results
cat deployment/shadow_mode_results.jsonl | tail -5
cat deployment/paper_trading_results.jsonl | tail -5
```

---

## ✅ If Validation Passes

**Next**: Limited Live Deployment (Week 3)

```yaml
# Update deployment/config.yaml
deployment:
  phase: "limited_live"

limited_live:
  enabled: true
  allocation_pct: 0.25  # 25% of capital
```

Deploy to production, monitor for 7 days.

---

## ❌ If Validation Fails

1. Read analysis report (shows concerns)
2. Fix issues in `config/portfolio_optimization.yaml`
3. Re-run: `python3 deployment/deploy.py --phase <failed_phase>`

---

## 📚 Documentation

- **Full Guide**: `deployment/README.md`
- **Deployment Plan**: `AGENT_13_DEPLOYMENT_GUIDE.md`
- **Complete Summary**: `WEEK_1_2_DEPLOYMENT_COMPLETE.md`

---

## 🎯 That's It!

```bash
# Run deployment
python3 deployment/deploy.py --phase full

# Wait ~10 minutes

# Read output → If passed, proceed to Week 3
```

**Status**: ✅ Ready to execute!
