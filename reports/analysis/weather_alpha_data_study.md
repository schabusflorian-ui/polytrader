# Weather Forecast Alpha — Phase 0 Data Study

**Generated**: 2026-03-09T09:34:31.134119+00:00

**Decision**: **GO — avg |edge| = 11.0% (>= 5% threshold)**

## 1. Market Discovery

| Metric | Value |
|--------|-------|
| Active weather events | 54 |
| Active weather markets | 314 |
| Resolved weather events | 500 |
| Active daily temp events | 21 |
| Resolved daily temp events | 415 |

### Market Structure

Polymarket weather markets use a **binary event structure**:
- Each daily temperature forecast is an **event** with ~9 binary (Yes/No) markets
- Example: "Highest temperature in Paris on March 9?" → 9 markets:
  - "Will the highest temperature in Paris be 12°C or below on March 9?" (Yes/No)
  - "Will the highest temperature in Paris be 13°C on March 9?" (Yes/No)
  - ... one per temperature bucket
- US cities use Fahrenheit (2°F ranges), international cities use Celsius (1°C buckets)
- The "Yes" price across all buckets forms the market's probability distribution

### Active Daily Temperature Cities

| City | Events | Unit |
|------|--------|------|
| Seattle | 3 | °F |
| Paris | 2 | °C |
| Sao Paulo | 2 | °C |
| Lucknow | 2 | °C |
| London | 1 | °C |
| Buenos Aires | 1 | °C |
| Seoul | 1 | °C |
| Toronto | 1 | °C |
| NYC | 1 | °F |
| Dallas | 1 | °F |
| Atlanta | 1 | °F |
| Miami | 1 | °F |
| Chicago | 1 | °F |
| Ankara | 1 | °C |
| Wellington | 1 | °C |
| Munich | 1 | °C |

## 2. Market Structure Analysis

### Highest temperature in Seattle on February 25?
- City: Seattle, Date: 2026-02-25, Unit: °F
- Sum of Yes prices: 1.002

| Bucket | Lower | Upper | Market Price | Volume |
|--------|-------|-------|-------------|--------|
| 39°F or below | -∞ | 40 | 0.000 | $2,835 |
| between 40-41°F | 40 | 42 | 0.002 | $24,284 |
| between 42-43°F | 42 | 44 | 0.000 | $5,170 |
| between 44-45°F | 44 | 46 | 0.000 | $7,356 |
| between 46-47°F | 46 | 48 | 0.000 | $9,220 |
| between 48-49°F | 48 | 50 | 0.000 | $6,069 |
| between 50-51°F | 50 | 52 | 1.000 | $10,178 |
| between 52-53°F | 52 | 54 | 0.000 | $7,275 |
| 54°F or higher | 54 | +∞ | 0.000 | $8,929 |

### Highest temperature in Paris on March 8?
- City: Paris, Date: 2026-03-08, Unit: °C
- Sum of Yes prices: 1.002

| Bucket | Lower | Upper | Market Price | Volume |
|--------|-------|-------|-------------|--------|
| 14°C or below | -∞ | 15 | 0.000 | $38,348 |
| 15°C | 15 | 16 | 0.000 | $28,573 |
| 16°C | 16 | 17 | 1.000 | $32,687 |
| 17°C | 17 | 18 | 0.001 | $30,178 |
| 18°C | 18 | 19 | 0.001 | $51,818 |
| 19°C | 19 | 20 | 0.001 | $11,798 |
| 20°C | 20 | 21 | 0.001 | $12,137 |
| 21°C | 21 | 22 | 0.001 | $14,675 |
| 22°C or higher | 22 | +∞ | 0.001 | $11,366 |

### Highest temperature in Sao Paulo on March 8?
- City: Sao Paulo, Date: 2026-03-08, Unit: °C
- Sum of Yes prices: 1.001

| Bucket | Lower | Upper | Market Price | Volume |
|--------|-------|-------|-------------|--------|
| 24°C or below | -∞ | 25 | 0.000 | $9,654 |
| 25°C | 25 | 26 | 0.000 | $4,549 |
| 26°C | 26 | 27 | 0.000 | $4,605 |
| 27°C | 27 | 28 | 0.000 | $12,312 |
| 28°C | 28 | 29 | 1.000 | $20,283 |
| 29°C | 29 | 30 | 0.001 | $12,253 |
| 30°C | 30 | 31 | 0.001 | $11,373 |
| 31°C | 31 | 32 | 0.001 | $6,061 |
| 32°C or higher | 32 | +∞ | 0.001 | $5,196 |

### Highest temperature in Seattle on March 8?
- City: Seattle, Date: 2026-03-08, Unit: °F
- Sum of Yes prices: 1.001

| Bucket | Lower | Upper | Market Price | Volume |
|--------|-------|-------|-------------|--------|
| 43°F or below | -∞ | 44 | 0.000 | $15,368 |
| between 44-45°F | 44 | 46 | 0.000 | $14,104 |
| between 46-47°F | 46 | 48 | 0.000 | $8,775 |
| between 48-49°F | 48 | 50 | 0.000 | $49,541 |
| between 50-51°F | 50 | 52 | 0.000 | $30,682 |
| between 52-53°F | 52 | 54 | 1.000 | $27,302 |
| between 54-55°F | 54 | 56 | 0.001 | $17,992 |
| between 56-57°F | 56 | 58 | 0.001 | $18,605 |
| 58°F or higher | 58 | +∞ | 0.001 | $14,867 |

### Highest temperature in Lucknow on March 8?
- City: Lucknow, Date: 2026-03-08, Unit: °C
- Sum of Yes prices: 1.003

| Bucket | Lower | Upper | Market Price | Volume |
|--------|-------|-------|-------------|--------|
| 35°C or below | -∞ | 36 | 1.000 | $37,821 |
| 36°C | 36 | 37 | 0.001 | $9,271 |
| 37°C | 37 | 38 | 0.001 | $27,937 |
| 38°C | 38 | 39 | 0.001 | $19,394 |
| 39°C | 39 | 40 | 0.001 | $8,513 |
| 40°C | 40 | 41 | 0.001 | $19,056 |
| 41°C | 41 | 42 | 0.001 | $15,433 |
| 42°C | 42 | 43 | 0.001 | $4,720 |
| 43°C or higher | 43 | +∞ | 0.001 | $20,555 |

## 3. Ensemble vs Market Edge Analysis

- Events with forecast data: 15
- Total bucket comparisons: 135
- **Average |edge|: 10.97%**
- Median |edge|: 3.21%
- Max |edge|: 65.50%
- Tradeable (>=5%): 55/135 (40.7%)

### Per-Bucket Detail

| City | Bucket | Mkt Price | GFS | ECMWF | Combined | Edge |
|------|--------|----------|-----|-------|----------|------|
| Chicago | between 66-67°F | 0.065 | 0.548 | 0.824 | 0.720 | +0.655 ** |
| Miami | between 80-81°F | 0.046 | 0.871 | 0.549 | 0.671 | +0.625 ** |
| NYC | between 64-65°F | 0.165 | 0.742 | 0.784 | 0.768 | +0.603 ** |
| NYC | 66°F or higher | 0.781 | 0.258 | 0.137 | 0.183 | -0.599 ** |
| Buenos Aires | 23°C or below | 0.018 | 0.065 | 0.922 | 0.598 | +0.579 ** |
| Paris | 16°C | 0.080 | 0.355 | 0.824 | 0.646 | +0.566 ** |
| Seoul | 7°C | 0.992 | 0.226 | 0.608 | 0.463 | -0.529 ** |
| Ankara | 8°C | 0.345 | 0.903 | 0.804 | 0.841 | +0.496 ** |
| Miami | between 84-85°F | 0.465 | 0.000 | 0.000 | 0.000 | -0.465 ** |
| Seattle | 46°F or higher | 0.555 | 0.129 | 0.078 | 0.098 | -0.457 ** |
| Toronto | 17°C or higher | 0.455 | 0.065 | 0.020 | 0.037 | -0.418 ** |
| Toronto | 15°C | 0.155 | 0.355 | 0.686 | 0.561 | +0.406 ** |
| Chicago | between 70-71°F | 0.385 | 0.000 | 0.000 | 0.000 | -0.385 ** |
| Buenos Aires | 27°C | 0.360 | 0.000 | 0.000 | 0.000 | -0.360 ** |
| Paris | 18°C | 0.380 | 0.065 | 0.000 | 0.024 | -0.356 ** |
| Munich | 13°C | 0.165 | 0.452 | 0.549 | 0.512 | +0.347 ** |
| Ankara | 9°C | 0.385 | 0.032 | 0.059 | 0.049 | -0.336 ** |
| Dallas | between 78-79°F | 0.145 | 0.258 | 0.529 | 0.427 | +0.282 ** |
| Seattle | between 44-45°F | 0.295 | 0.645 | 0.529 | 0.573 | +0.278 ** |
| Munich | 14°C | 0.505 | 0.097 | 0.314 | 0.232 | -0.273 ** |
| Seoul | 6°C | 0.000 | 0.677 | 0.000 | 0.256 | +0.256 ** |
| Chicago | between 72-73°F | 0.240 | 0.000 | 0.000 | 0.000 | -0.240 ** |
| Seoul | 8°C | 0.008 | 0.000 | 0.392 | 0.244 | +0.236 ** |
| Dallas | between 82-83°F | 0.330 | 0.258 | 0.000 | 0.098 | -0.232 ** |
| Seattle | between 42-43°F | 0.100 | 0.226 | 0.392 | 0.329 | +0.230 ** |
| Atlanta | between 80-81°F | 0.230 | 0.000 | 0.020 | 0.012 | -0.218 ** |
| Munich | 15°C | 0.240 | 0.000 | 0.039 | 0.024 | -0.216 ** |
| Paris | 17°C | 0.405 | 0.548 | 0.000 | 0.207 | -0.198 ** |
| Buenos Aires | 26°C | 0.265 | 0.194 | 0.000 | 0.073 | -0.192 ** |
| Atlanta | between 76-77°F | 0.215 | 0.419 | 0.392 | 0.402 | +0.187 ** |
| Sao Paulo | 25°C or higher | 0.475 | 0.194 | 0.353 | 0.293 | -0.182 ** |
| London | 14°C | 0.230 | 0.290 | 0.471 | 0.402 | +0.172 ** |
| Dallas | between 84-85°F | 0.160 | 0.032 | 0.000 | 0.012 | -0.148 ** |
| Buenos Aires | 28°C | 0.145 | 0.000 | 0.000 | 0.000 | -0.145 ** |
| Ankara | 10°C | 0.140 | 0.000 | 0.000 | 0.000 | -0.140 ** |
| Dallas | between 76-77°F | 0.041 | 0.032 | 0.255 | 0.171 | +0.130 ** |
| Chicago | between 64-65°F | 0.011 | 0.129 | 0.137 | 0.134 | +0.124 ** |
| Buenos Aires | 24°C | 0.036 | 0.290 | 0.078 | 0.159 | +0.123 ** |
| Atlanta | between 74-75°F | 0.090 | 0.065 | 0.294 | 0.207 | +0.117 ** |
| Munich | 12°C | 0.042 | 0.258 | 0.098 | 0.159 | +0.117 ** |
| Paris | 15°C | 0.006 | 0.032 | 0.176 | 0.122 | +0.115 ** |
| Munich | 16°C | 0.115 | 0.000 | 0.000 | 0.000 | -0.115 ** |
| Paris | 19°C | 0.115 | 0.000 | 0.000 | 0.000 | -0.115 ** |
| London | 15°C | 0.265 | 0.452 | 0.294 | 0.354 | +0.089 ** |
| Chicago | between 68-69°F | 0.210 | 0.258 | 0.039 | 0.122 | -0.088 ** |
| London | 16°C | 0.105 | 0.000 | 0.039 | 0.024 | -0.081 ** |
| Lucknow | 36°C or below | 0.995 | 0.774 | 1.000 | 0.915 | -0.080 ** |
| Sao Paulo | 23°C | 0.205 | 0.290 | 0.275 | 0.280 | +0.075 ** |
| Lucknow | 37°C | 0.002 | 0.194 | 0.000 | 0.073 | +0.072 ** |
| London | 12°C | 0.107 | 0.065 | 0.020 | 0.037 | -0.071 ** |
| London | 11°C or below | 0.082 | 0.032 | 0.000 | 0.012 | -0.069 ** |
| Buenos Aires | 29°C | 0.069 | 0.000 | 0.000 | 0.000 | -0.069 ** |
| Chicago | between 74-75°F | 0.064 | 0.000 | 0.000 | 0.000 | -0.064 ** |
| Miami | between 86-87°F | 0.060 | 0.000 | 0.000 | 0.000 | -0.060 ** |
| Miami | between 82-83°F | 0.335 | 0.065 | 0.412 | 0.280 | -0.055 ** |
| Paris | 20°C or higher | 0.048 | 0.000 | 0.000 | 0.000 | -0.048 |
| Sao Paulo | 21°C | 0.004 | 0.065 | 0.039 | 0.049 | +0.044 |
| London | 13°C | 0.215 | 0.161 | 0.176 | 0.171 | -0.044 |
| Atlanta | 82°F or higher | 0.044 | 0.000 | 0.000 | 0.000 | -0.044 |
| Miami | between 78-79°F | 0.007 | 0.065 | 0.039 | 0.049 | +0.041 |
| Munich | 11°C | 0.022 | 0.161 | 0.000 | 0.061 | +0.039 |
| Dallas | between 86-87°F | 0.037 | 0.000 | 0.000 | 0.000 | -0.037 |
| London | 17°C | 0.037 | 0.000 | 0.000 | 0.000 | -0.037 |
| Seoul | 5°C | 0.000 | 0.097 | 0.000 | 0.037 | +0.037 |
| Buenos Aires | 25°C | 0.135 | 0.452 | 0.000 | 0.171 | +0.036 |
| Toronto | 13°C | 0.035 | 0.000 | 0.000 | 0.000 | -0.035 |
| Toronto | 16°C | 0.295 | 0.581 | 0.176 | 0.329 | +0.034 |
| Sao Paulo | 24°C | 0.285 | 0.355 | 0.294 | 0.317 | +0.032 |
| Toronto | 14°C | 0.043 | 0.000 | 0.118 | 0.073 | +0.030 |
| Atlanta | between 72-73°F | 0.051 | 0.000 | 0.039 | 0.024 | -0.027 |
| Atlanta | between 78-79°F | 0.380 | 0.516 | 0.255 | 0.354 | -0.026 |
| Miami | 88°F or higher | 0.025 | 0.000 | 0.000 | 0.000 | -0.025 |
| NYC | between 60-61°F | 0.022 | 0.000 | 0.000 | 0.000 | -0.022 |
| Ankara | 11°C | 0.022 | 0.000 | 0.000 | 0.000 | -0.022 |
| Toronto | 12°C | 0.022 | 0.000 | 0.000 | 0.000 | -0.022 |
| Chicago | between 76-77°F | 0.022 | 0.000 | 0.000 | 0.000 | -0.022 |
| Chicago | 63°F or below | 0.004 | 0.065 | 0.000 | 0.024 | +0.020 |
| Munich | 17°C | 0.017 | 0.000 | 0.000 | 0.000 | -0.017 |
| Seattle | between 40-41°F | 0.016 | 0.000 | 0.000 | 0.000 | -0.016 |
| Sao Paulo | 22°C | 0.045 | 0.097 | 0.039 | 0.061 | +0.016 |
| Ankara | 7°C | 0.095 | 0.065 | 0.137 | 0.110 | +0.015 |
| NYC | between 62-63°F | 0.035 | 0.000 | 0.078 | 0.049 | +0.014 |
| Atlanta | between 70-71°F | 0.014 | 0.000 | 0.000 | 0.000 | -0.014 |
| Ankara | 5°C | 0.013 | 0.000 | 0.000 | 0.000 | -0.013 |
| Dallas | between 74-75°F | 0.012 | 0.000 | 0.000 | 0.000 | -0.012 |
| Buenos Aires | 30°C | 0.011 | 0.000 | 0.000 | 0.000 | -0.011 |
| Chicago | 78°F or higher | 0.010 | 0.000 | 0.000 | 0.000 | -0.010 |
| Ankara | 6°C | 0.010 | 0.000 | 0.000 | 0.000 | -0.010 |
| Toronto | 11°C | 0.007 | 0.000 | 0.000 | 0.000 | -0.007 |
| Dallas | 88°F or higher | 0.007 | 0.000 | 0.000 | 0.000 | -0.007 |
| Munich | 18°C or higher | 0.007 | 0.000 | 0.000 | 0.000 | -0.007 |
| Munich | 10°C or below | 0.006 | 0.032 | 0.000 | 0.012 | +0.006 |
| Ankara | 12°C or higher | 0.005 | 0.000 | 0.000 | 0.000 | -0.005 |
| Seoul | 9°C | 0.004 | 0.000 | 0.000 | 0.000 | -0.004 |
| Paris | 14°C | 0.004 | 0.000 | 0.000 | 0.000 | -0.004 |
| Atlanta | 67°F or below | 0.004 | 0.000 | 0.000 | 0.000 | -0.004 |
| Miami | between 76-77°F | 0.004 | 0.000 | 0.000 | 0.000 | -0.004 |
| London | 18°C | 0.004 | 0.000 | 0.000 | 0.000 | -0.004 |
| Atlanta | between 68-69°F | 0.004 | 0.000 | 0.000 | 0.000 | -0.004 |
| Lucknow | 41°C | 0.004 | 0.000 | 0.000 | 0.000 | -0.004 |
| Lucknow | 38°C | 0.009 | 0.032 | 0.000 | 0.012 | +0.003 |
| Paris | 12°C or below | 0.003 | 0.000 | 0.000 | 0.000 | -0.003 |
| Buenos Aires | 31°C or higher | 0.003 | 0.000 | 0.000 | 0.000 | -0.003 |
| Toronto | 10°C | 0.003 | 0.000 | 0.000 | 0.000 | -0.003 |
| Miami | between 74-75°F | 0.003 | 0.000 | 0.000 | 0.000 | -0.003 |
| Dallas | between 80-81°F | 0.295 | 0.419 | 0.216 | 0.293 | -0.002 |
| Paris | 13°C | 0.002 | 0.000 | 0.000 | 0.000 | -0.002 |
| Lucknow | 39°C | 0.002 | 0.000 | 0.000 | 0.000 | -0.002 |
| Lucknow | 40°C | 0.002 | 0.000 | 0.000 | 0.000 | -0.002 |
| London | 19°C or higher | 0.002 | 0.000 | 0.000 | 0.000 | -0.002 |
| Seoul | 10°C | 0.002 | 0.000 | 0.000 | 0.000 | -0.002 |
| Seoul | 11°C or higher | 0.002 | 0.000 | 0.000 | 0.000 | -0.002 |
| NYC | between 58-59°F | 0.002 | 0.000 | 0.000 | 0.000 | -0.002 |
| Toronto | 9°C or below | 0.001 | 0.000 | 0.000 | 0.000 | -0.001 |
| Seattle | 31°F or below | 0.001 | 0.000 | 0.000 | 0.000 | -0.001 |
| Seattle | between 32-33°F | 0.001 | 0.000 | 0.000 | 0.000 | -0.001 |
| Seattle | between 34-35°F | 0.001 | 0.000 | 0.000 | 0.000 | -0.001 |
| Seattle | between 36-37°F | 0.001 | 0.000 | 0.000 | 0.000 | -0.001 |
| Seattle | between 38-39°F | 0.001 | 0.000 | 0.000 | 0.000 | -0.001 |
| Dallas | 73°F or below | 0.001 | 0.000 | 0.000 | 0.000 | -0.001 |
| Ankara | 4°C or below | 0.001 | 0.000 | 0.000 | 0.000 | -0.001 |
| Lucknow | 42°C | 0.001 | 0.000 | 0.000 | 0.000 | -0.001 |
| Lucknow | 43°C | 0.001 | 0.000 | 0.000 | 0.000 | -0.001 |
| Lucknow | 44°C or higher | 0.001 | 0.000 | 0.000 | 0.000 | -0.001 |
| Sao Paulo | 17°C or below | 0.000 | 0.000 | 0.000 | 0.000 | +0.000 |
| Sao Paulo | 18°C | 0.000 | 0.000 | 0.000 | 0.000 | +0.000 |
| Sao Paulo | 19°C | 0.000 | 0.000 | 0.000 | 0.000 | +0.000 |
| Sao Paulo | 20°C | 0.000 | 0.000 | 0.000 | 0.000 | +0.000 |
| Seoul | 3°C or below | 0.000 | 0.000 | 0.000 | 0.000 | +0.000 |
| Seoul | 4°C | 0.000 | 0.000 | 0.000 | 0.000 | +0.000 |
| NYC | 51°F or below | 0.000 | 0.000 | 0.000 | 0.000 | +0.000 |
| NYC | between 52-53°F | 0.000 | 0.000 | 0.000 | 0.000 | +0.000 |
| NYC | between 54-55°F | 0.000 | 0.000 | 0.000 | 0.000 | +0.000 |
| NYC | between 56-57°F | 0.000 | 0.000 | 0.000 | 0.000 | +0.000 |
| Miami | 73°F or below | 0.000 | 0.000 | 0.000 | 0.000 | +0.000 |

### Model Comparison

| Model | Avg |Edge| |
|-------|------------|
| GFS alone | 11.34% |
| ECMWF alone | 11.85% |
| **Combined** | **10.97%** |

### Per-City Edge

| City | Avg |Edge| | Buckets |
|------|-----------|---------|
| Chicago | 17.86% | 9 |
| Buenos Aires | 16.86% | 9 |
| Paris | 15.62% | 9 |
| Miami | 14.19% | 9 |
| NYC | 13.78% | 9 |
| Munich | 12.63% | 9 |
| Seoul | 11.83% | 9 |
| Ankara | 11.55% | 9 |
| Seattle | 10.93% | 9 |
| Toronto | 10.62% | 9 |
| Dallas | 9.46% | 9 |
| Atlanta | 7.13% | 9 |
| London | 6.31% | 9 |
| Sao Paulo | 3.89% | 9 |
| Lucknow | 1.82% | 9 |

## 4. GO/NO-GO Decision

**GO — avg |edge| = 11.0% (>= 5% threshold)**

- Threshold: average |model - market| >= 5%
- Rationale: At ~2% taker fee on winnings and ~60% win rate, break-even edge is ~3.3%. The 5% threshold provides ~50% margin of safety.

### Recommendation: PROCEED to Phase 1

1. Build WeatherForecastCollector for systematic data collection
2. Accumulate ensemble data over time for historical validation
3. Build EnsembleCombiner and WeatherForecastStrategy
4. Run paper trading for 2-4 weeks before live deployment