# 📊 Polytrader Real-Time Dashboard

Professional-grade monitoring dashboard for the Polytrader quantitative trading system.

## Features

### 📊 Overview
- Real-time system metrics
- Data accumulation status
- Whale trader distribution
- Market status visualization

### 🤖 Agents
- All 6 agent profiles
- Strategy listings
- Data readiness indicators
- Performance metrics (coming soon)

### 📈 Markets
- Market analysis
- Volume and liquidity tracking
- Market list with details

### 🐋 Whale Tracker
- Top trader profiles
- Win rate distribution
- P&L analytics
- Quality score rankings

### 📊 OHLCV Data
- Bar count statistics
- Data accumulation progress
- Timeline tracking for Agent 05 readiness

### 🏥 System Health
- Connection status
- Performance metrics
- Recent optimizations
- System benchmarks

## Installation

```bash
# Install dashboard dependencies
pip install -r dashboard/requirements.txt
```

## Usage

### Start Dashboard

```bash
# From project root
streamlit run dashboard/app.py
```

The dashboard will open at `http://localhost:8501`

### Configuration

- **Auto-refresh:** Toggle in sidebar
- **Refresh interval:** Adjust slider (5-60 seconds)
- **Views:** Select from sidebar menu

## Dashboard Views

### Overview
Main dashboard showing:
- Key system metrics (OHLCV bars, whale traders, markets)
- Data accumulation progress
- Whale trader tier distribution
- Market status breakdown

### Agents
Agent performance monitoring:
- Agent profiles with capital
- Strategy listings
- Data readiness status
- Active/inactive indicators

### Markets
Market analysis:
- Total markets and volume
- Market list with details
- Liquidity metrics

### Whale Tracker
Whale trader analytics:
- Top trader rankings
- Win rate distribution
- P&L vs trade count scatter plot
- Quality score rankings

### OHLCV Data
OHLCV accumulation tracking:
- Total bar count
- Markets with data
- Progress toward Agent 05 readiness (8 hours)
- Timeline visualization

### System Health
System monitoring:
- Connection status checks
- Performance metrics (cycle time, queries, cache)
- Recent optimization impact
- Benchmarking data

## Development

### Adding New Views

1. Create view function:
```python
def show_my_view(db):
    st.header("My View")
    # Your view code
```

2. Add to sidebar menu:
```python
view = st.radio(
    "Select View",
    ["Overview", "My View", ...]
)
```

3. Route to view:
```python
elif view == "My View":
    show_my_view(db)
```

### Adding New Metrics

Use Streamlit metrics:
```python
st.metric(
    label="Metric Name",
    value="123",
    delta="10%",
    help="Description"
)
```

### Adding Charts

Use Plotly for interactive charts:
```python
import plotly.express as px

fig = px.bar(data, x='x', y='y')
st.plotly_chart(fig, use_container_width=True)
```

## Performance

- **Auto-refresh:** Configurable (5-60s)
- **Database caching:** Streamlit `@st.cache_resource`
- **Lazy loading:** Data loaded only for active view
- **Responsive:** Works on mobile and desktop

## Screenshots

(Add screenshots here after running)

## Roadmap

### Phase 1 (Current)
- [x] Basic dashboard structure
- [x] Overview metrics
- [x] Agent profiles
- [x] Whale tracker
- [x] OHLCV monitoring
- [x] System health

### Phase 2 (Next)
- [ ] Live signal feed
- [ ] Real-time P&L tracking
- [ ] Strategy performance charts
- [ ] Alert notifications
- [ ] Historical data analysis

### Phase 3 (Future)
- [ ] Agent performance comparison
- [ ] Backtesting integration
- [ ] Risk analytics dashboard
- [ ] Custom strategy builder
- [ ] Export reports (PDF/CSV)

## Troubleshooting

### Dashboard won't start

```bash
# Check Streamlit installation
pip show streamlit

# Reinstall if needed
pip install --upgrade streamlit
```

### Database connection errors

```bash
# Check database URL in .env
DATABASE_URL=postgresql://polytrader:password@localhost:5432/polytrader
```

### No data showing

- Run `discover_whales.py` to collect whale data
- Run `start_realtime_collection.py` for OHLCV data
- Run paper trading to generate signals

## Support

For issues or feature requests, check the main project README or open an issue.

---

**Built for professional quant traders. Ship fast, trade smart.** 🚀
