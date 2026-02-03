// Use environment variable for API URL, fallback to /api for local development
const API_BASE_URL = import.meta.env.VITE_API_URL || '/api'

async function fetchAPI<T>(endpoint: string, options?: RequestInit): Promise<T> {
  const response = await fetch(`${API_BASE_URL}${endpoint}`, {
    ...options,
    headers: {
      'Content-Type': 'application/json',
      ...options?.headers,
    },
  })

  if (!response.ok) {
    const error = await response.json().catch(() => ({ detail: response.statusText }))
    throw new Error(error.detail || `HTTP error! status: ${response.status}`)
  }

  return response.json()
}

export const api = {
  // Health
  getHealth: () => fetchAPI<any>('/health'),

  // Strategies
  getStrategies: () => fetchAPI<any[]>('/strategies'),
  getStrategy: (name: string) => fetchAPI<any>(`/strategies/${name}`),
  validateStrategy: (name: string) =>
    fetchAPI<any>(`/strategies/${name}/validate`, { method: 'POST' }),
  getStrategyPerformance: (name: string) =>
    fetchAPI<any>(`/strategies/${name}/performance`),
  getStrategyHealth: (name: string) => fetchAPI<any>(`/strategies/${name}/health`),

  // Strategy Analytics
  getStrategyPerformanceHistory: (
    name: string,
    params?: {
      interval?: 'hour' | 'day' | 'week'
      days_back?: number
      metric?: 'win_rate' | 'pnl' | 'sharpe'
    }
  ) => {
    const query = new URLSearchParams()
    if (params?.interval) query.append('interval', params.interval)
    if (params?.days_back) query.append('days_back', params.days_back.toString())
    if (params?.metric) query.append('metric', params.metric)
    return fetchAPI<any[]>(`/strategy-analytics/${name}/performance-history?${query.toString()}`)
  },
  getStrategyExecutionTimeline: (name: string, params?: { days_back?: number; include_errors?: boolean }) => {
    const query = new URLSearchParams()
    if (params?.days_back) query.append('days_back', params.days_back.toString())
    if (params?.include_errors !== undefined) query.append('include_errors', params.include_errors.toString())
    return fetchAPI<any[]>(`/strategy-analytics/${name}/execution-timeline?${query.toString()}`)
  },
  getStrategyRegimePerformance: (name: string) =>
    fetchAPI<any[]>(`/strategy-analytics/${name}/market-regime-performance`),
  getStrategySignalLifecycle: (name: string, params?: { days_back?: number; limit?: number }) => {
    const query = new URLSearchParams()
    if (params?.days_back) query.append('days_back', params.days_back.toString())
    if (params?.limit) query.append('limit', params.limit.toString())
    return fetchAPI<any[]>(`/strategy-analytics/${name}/signals/lifecycle?${query.toString()}`)
  },
  getStrategySignalQuality: (name: string) =>
    fetchAPI<any>(`/strategy-analytics/${name}/signals/quality-metrics`),
  getStrategyLiveStatus: (name: string) =>
    fetchAPI<any>(`/strategy-analytics/${name}/live-status`),
  compareStrategies: (strategyNames: string[], params?: { days_back?: number }) => {
    const query = new URLSearchParams()
    query.append('strategy_names', strategyNames.join(','))
    if (params?.days_back) query.append('days_back', params.days_back.toString())
    return fetchAPI<any[]>(`/strategy-analytics/compare?${query.toString()}`)
  },

  // Strategy Control
  enableStrategy: (name: string, reason?: string) =>
    fetchAPI<any>(`/strategy-control/${name}/enable`, {
      method: 'POST',
      body: JSON.stringify({ reason }),
    }),
  disableStrategy: (name: string, reason: string) =>
    fetchAPI<any>(`/strategy-control/${name}/disable`, {
      method: 'POST',
      body: JSON.stringify({ reason }),
    }),
  updateStrategyParameters: (name: string, parameters: any, validationMode: 'strict' | 'lenient' = 'strict') =>
    fetchAPI<any>(`/strategy-control/${name}/parameters`, {
      method: 'PUT',
      body: JSON.stringify({ parameters, validation_mode: validationMode }),
    }),
  setStrategyRiskLimits: (name: string, limits: any) =>
    fetchAPI<any>(`/strategy-control/${name}/risk-limits`, {
      method: 'PUT',
      body: JSON.stringify(limits),
    }),
  getStrategyRiskLimits: (name: string) =>
    fetchAPI<any>(`/strategy-control/${name}/risk-limits`),
  resetCircuitBreaker: (name: string) =>
    fetchAPI<any>(`/strategy-control/${name}/circuit-breaker/reset`, {
      method: 'POST',
    }),
  getStrategyControlStatus: (name: string) =>
    fetchAPI<any>(`/strategy-control/${name}/status`),

  // Data
  getMarkets: (params?: { status?: string; category?: string; limit?: number }) => {
    const query = new URLSearchParams()
    if (params?.status) query.append('status', params.status)
    if (params?.category) query.append('category', params.category)
    if (params?.limit) query.append('limit', params.limit.toString())
    return fetchAPI<any[]>(`/data/markets?${query.toString()}`)
  },
  getMarket: (id: string) => fetchAPI<any>(`/data/markets/${id}`),
  getOrderbook: (marketId: string) => fetchAPI<any>(`/analytics/orderbook/${marketId}`),
  getSignals: (params?: {
    market_id?: string
    source?: string
    limit?: number
    since?: string
  }) => {
    const query = new URLSearchParams()
    if (params?.market_id) query.append('market_id', params.market_id)
    if (params?.source) query.append('source', params.source)
    if (params?.limit) query.append('limit', params.limit.toString())
    if (params?.since) query.append('since', params.since)
    return fetchAPI<any[]>(`/data/signals?${query.toString()}`)
  },
  getOrders: (params?: { market_id?: string; status?: string; limit?: number }) => {
    const query = new URLSearchParams()
    if (params?.market_id) query.append('market_id', params.market_id)
    if (params?.status) query.append('status', params.status)
    if (params?.limit) query.append('limit', params.limit.toString())
    return fetchAPI<any[]>(`/data/orders?${query.toString()}`)
  },
  getTrades: (params?: { market_id?: string; limit?: number; since?: string }) => {
    const query = new URLSearchParams()
    if (params?.market_id) query.append('market_id', params.market_id)
    if (params?.limit) query.append('limit', params.limit.toString())
    if (params?.since) query.append('since', params.since)
    return fetchAPI<any[]>(`/data/trades?${query.toString()}`)
  },
  getPositions: () => fetchAPI<any[]>('/data/positions'),
  getPosition: (id: string) => fetchAPI<any>(`/data/positions/${id}`),

  // Performance
  getStrategyPerformanceList: () => fetchAPI<any[]>('/performance/strategies'),
  getStrategyPerformanceByName: (name: string) =>
    fetchAPI<any>(`/performance/strategies/${name}`),
  getStrategyHealthList: () => fetchAPI<any[]>('/performance/health'),
  getStrategyHealthByName: (name: string) => fetchAPI<any>(`/performance/health/${name}`),
  getStrategyResults: (params?: {
    strategy_name?: string
    market_id?: string
    limit?: number
    since?: string
  }) => {
    const query = new URLSearchParams()
    if (params?.strategy_name) query.append('strategy_name', params.strategy_name)
    if (params?.market_id) query.append('market_id', params.market_id)
    if (params?.limit) query.append('limit', params.limit.toString())
    if (params?.since) query.append('since', params.since)
    return fetchAPI<any[]>(`/performance/results?${query.toString()}`)
  },
  
  // Risk Performance
  getRiskPerformanceStrategy: (strategyId: string) => fetchAPI<any>(`/risk/performance/strategy/${strategyId}`),
  getRiskPerformancePortfolio: () => fetchAPI<any>('/risk/performance/portfolio'),
  getRiskHeatmap: (dimension?: string) => {
    const query = dimension ? `?dimension=${dimension}` : ''
    return fetchAPI<any>(`/risk/heatmap${query}`)
  },

  // Testing
  testStrategy: (data: { strategy_name: string; market_id: string; config?: any }) =>
    fetchAPI<any>('/testing/strategy', {
      method: 'POST',
      body: JSON.stringify(data),
    }),
  testSignalGeneration: (data: {
    market_ids: string[]
    strategy_names: string[]
    config?: any
  }) =>
    fetchAPI<any>('/testing/signal-generation', {
      method: 'POST',
      body: JSON.stringify(data),
    }),
  testTradePlanning: (data: {
    account_equity: number
    max_trades?: number
    min_signal_strength?: number
    market_filters?: any
  }) =>
    fetchAPI<any>('/testing/trade-planning', {
      method: 'POST',
      body: JSON.stringify(data),
    }),

  // Alerts
  getAlerts: (params?: {
    severity?: string
    strategy_name?: string
    component?: string
    resolved?: boolean
    limit?: number
  }) => {
    const query = new URLSearchParams()
    if (params?.severity) query.append('severity', params.severity)
    if (params?.strategy_name) query.append('strategy_name', params.strategy_name)
    if (params?.component) query.append('component', params.component)
    if (params?.resolved !== undefined) query.append('resolved', params.resolved.toString())
    if (params?.limit) query.append('limit', params.limit.toString())
    return fetchAPI<any[]>(`/alerts?${query.toString()}`)
  },
  getActiveAlerts: (params?: {
    severity?: string
    strategy_name?: string
    component?: string
    limit?: number
  }) => {
    const query = new URLSearchParams()
    if (params?.severity) query.append('severity', params.severity)
    if (params?.strategy_name) query.append('strategy_name', params.strategy_name)
    if (params?.component) query.append('component', params.component)
    if (params?.limit) query.append('limit', params.limit.toString())
    return fetchAPI<any[]>(`/alerts/active?${query.toString()}`)
  },
  getAlertsSummary: () => fetchAPI<any>('/alerts/summary'),
  acknowledgeAlert: (id: number) =>
    fetchAPI<any>(`/alerts/${id}/acknowledge`, { method: 'POST' }),
  resolveAlert: (id: number) => fetchAPI<any>(`/alerts/${id}/resolve`, { method: 'POST' }),

  // Accounts
  getAccounts: () => fetchAPI<any[]>('/accounts'),
  getAccount: (accountId: string) => fetchAPI<any>(`/accounts/${accountId}`),
  createAccount: (data: { account_id: string; initial_cash: number }) =>
    fetchAPI<any>('/accounts', {
      method: 'POST',
      body: JSON.stringify(data),
    }),
  updateAccount: (accountId: string, data: {
    equity?: number
    cash?: number
    margin_used?: number
    margin_available?: number
    unrealized_pnl?: number
    realized_pnl?: number
  }) =>
    fetchAPI<any>(`/accounts/${accountId}`, {
      method: 'PUT',
      body: JSON.stringify(data),
    }),
  updateAccountCash: (accountId: string, delta: number) =>
    fetchAPI<any>(`/accounts/${accountId}/update-cash`, {
      method: 'POST',
      body: JSON.stringify({ delta }),
    }),
  updateAccountEquity: (accountId: string, equity: number) =>
    fetchAPI<any>(`/accounts/${accountId}/update-equity`, {
      method: 'POST',
      body: JSON.stringify({ equity }),
    }),

  // Strategy State
  getStrategyState: (strategyName: string, version?: string) => {
    const query = version ? `?version=${version}` : ''
    return fetchAPI<any>(`/strategy-state/${strategyName}${query}`)
  },
  getStrategyStateVersion: (strategyName: string, version: string) =>
    fetchAPI<any>(`/strategy-state/${strategyName}/${version}`),
  saveStrategyState: (strategyName: string, data: {
    strategy_version: string
    state_data: any
    state_version?: string
  }) =>
    fetchAPI<any>(`/strategy-state/${strategyName}`, {
      method: 'POST',
      body: JSON.stringify(data),
    }),
  deleteStrategyState: (strategyName: string, version: string) =>
    fetchAPI<any>(`/strategy-state/${strategyName}/${version}`, { method: 'DELETE' }),
  listStrategyStates: (strategyName?: string) => {
    const query = strategyName ? `?strategy_name=${strategyName}` : ''
    return fetchAPI<any[]>(`/strategy-state${query}`)
  },

  // Risk Management
  getRiskStatus: () => fetchAPI<any>('/risk/status'),
  getRiskLimits: () => fetchAPI<any>('/risk/limits'),
  getRiskExposure: () => fetchAPI<any>('/risk/exposure'),
  getRiskDrawdown: () => fetchAPI<any>('/risk/drawdown'),
  getRiskViolations: (limit?: number) => {
    const query = limit ? `?limit=${limit}` : ''
    return fetchAPI<any>(`/risk/violations${query}`)
  },
  getRiskCompliance: () => fetchAPI<any>('/risk/compliance'),
  getRiskAuditReport: (format?: string) => {
    const query = format ? `?format=${format}` : ''
    return fetchAPI<any>(`/risk/audit${query}`)
  },

  // Market Intelligence (Data Exploration - Legacy)
  getMarketStructure: () => fetchAPI<any>('/intelligence/structure'),
  getMarketStatistics: (params?: {
    correlation?: boolean
    covariance?: boolean
    distributions?: boolean
    timeframe?: string
    days_back?: number
  }) => {
    const query = new URLSearchParams()
    if (params?.correlation !== undefined) query.append('correlation', params.correlation.toString())
    if (params?.covariance !== undefined) query.append('covariance', params.covariance.toString())
    if (params?.distributions !== undefined) query.append('distributions', params.distributions.toString())
    if (params?.timeframe) query.append('timeframe', params.timeframe)
    if (params?.days_back) query.append('days_back', params.days_back.toString())
    return fetchAPI<any>(`/intelligence/statistics?${query.toString()}`)
  },
  getMarketPatterns: (params?: {
    timeframe?: string
    days_back?: number
  }) => {
    const query = new URLSearchParams()
    if (params?.timeframe) query.append('timeframe', params.timeframe)
    if (params?.days_back) query.append('days_back', params.days_back.toString())
    return fetchAPI<any>(`/intelligence/patterns?${query.toString()}`)
  },
  getStrategyInsights: () => fetchAPI<any>('/intelligence/insights'),
  getFullIntelligenceReport: (params?: {
    correlation?: boolean
    covariance?: boolean
    distributions?: boolean
    timeframe?: string
    days_back?: number
  }) => {
    const query = new URLSearchParams()
    if (params?.correlation !== undefined) query.append('correlation', params.correlation.toString())
    if (params?.covariance !== undefined) query.append('covariance', params.covariance.toString())
    if (params?.distributions !== undefined) query.append('distributions', params.distributions.toString())
    if (params?.timeframe) query.append('timeframe', params.timeframe)
    if (params?.days_back) query.append('days_back', params.days_back.toString())
    return fetchAPI<any>(`/intelligence/report?${query.toString()}`)
  },

  // Continuous Intelligence Service (NEW)
  getContinuousTrackedMarkets: (params?: {
    min_quality?: number
    limit?: number
  }) => {
    const query = new URLSearchParams()
    if (params?.min_quality !== undefined) query.append('min_quality', params.min_quality.toString())
    if (params?.limit) query.append('limit', params.limit.toString())
    return fetchAPI<any>(`/intelligence/continuous/markets?${query.toString()}`)
  },
  getContinuousMarketIntelligence: (marketId: string) =>
    fetchAPI<any>(`/intelligence/continuous/market/${marketId}`),
  getContinuousOpportunities: (params?: {
    min_confidence?: number
    opportunity_type?: string
    limit?: number
  }) => {
    const query = new URLSearchParams()
    if (params?.min_confidence !== undefined) query.append('min_confidence', params.min_confidence.toString())
    if (params?.opportunity_type) query.append('opportunity_type', params.opportunity_type)
    if (params?.limit) query.append('limit', params.limit.toString())
    return fetchAPI<any>(`/intelligence/continuous/opportunities?${query.toString()}`)
  },
  getContinuousTopQualityMarkets: (limit?: number) => {
    const query = limit ? `?limit=${limit}` : ''
    return fetchAPI<any>(`/intelligence/continuous/quality/top${query}`)
  },
  getContinuousAnomalies: (limit?: number) => {
    const query = limit ? `?limit=${limit}` : ''
    return fetchAPI<any>(`/intelligence/continuous/anomalies${query}`)
  },
  getContinuousIntelligenceStats: () =>
    fetchAPI<any>('/intelligence/continuous/stats'),

  // Correlation endpoints (Agent 11)
  getCorrelations: () => fetchAPI<any>('/risk/correlations'),
  getCorrelationMatrix: () => fetchAPI<any>('/risk/correlations/matrix'),
  refreshCorrelations: () => fetchAPI<any>('/risk/correlations/refresh', { method: 'POST' }),
  getPairCorrelation: (market1Id: string, market2Id: string) => 
    fetchAPI<any>(`/risk/correlations/pair/${market1Id}/${market2Id}`),

  // Analytics - Signal Evaluation
  getRecentSignalEvaluations: (limit: number = 100, sinceHours: number = 24) => fetchAPI<any>(`/signals/recent-evaluations?limit=${limit}&since_hours=${sinceHours}`),
  getSignalEvaluationDetails: (signalId: string) => fetchAPI<any>(`/signals/evaluation/${signalId}`),

  // Analytics - Correlation Analysis
  getCorrelationMatrixAnalysis: (timeframe: string = '1h', daysBack: number = 30, minBars: number = 20) => 
    fetchAPI<any>(`/analytics/correlation/matrix?timeframe=${timeframe}&days_back=${daysBack}&min_bars=${minBars}`),
  getHighlyCorrelatedPairs: (threshold: number = 0.7, timeframe: string = '1h', daysBack: number = 30) =>
    fetchAPI<any>(`/analytics/correlation/pairs/highly-correlated?threshold=${threshold}&timeframe=${timeframe}&days_back=${daysBack}`),
  getCorrelationClusters: (timeframe: string = '1h', daysBack: number = 30) =>
    fetchAPI<any>(`/analytics/correlation/clusters?timeframe=${timeframe}&days_back=${daysBack}`),
  getPortfolioCorrelationRisk: (marketIds: string[]) =>
    fetchAPI<any>(`/analytics/correlation/portfolio-risk?market_ids=${marketIds.join(',')}`),

  // Analytics - Kelly Criterion
  calculateKellyPosition: (request: any) =>
    fetchAPI<any>('/analytics/kelly/calculate-position', { method: 'POST', body: JSON.stringify(request) }),
  optimizeKellyPortfolio: (request: any) =>
    fetchAPI<any>('/analytics/kelly/optimize-portfolio', { method: 'POST', body: JSON.stringify(request) }),
  getKellyConfig: () => fetchAPI<any>('/analytics/kelly/config'),

  // Analytics - Backtest
  getBacktestResults: (strategyName?: string, limit: number = 50) => {
    const query = new URLSearchParams({ limit: limit.toString() });
    if (strategyName) query.append('strategy_name', strategyName);
    return fetchAPI<any>(`/analytics/backtest/results?${query.toString()}`);
  },
  getBacktestDetail: (backtestId: string) => fetchAPI<any>(`/analytics/backtest/results/${backtestId}`),
  compareBacktests: (backtestIds: string[]) =>
    fetchAPI<any>(`/analytics/backtest/comparison?backtest_ids=${backtestIds.join(',')}`),
  getBacktestHistoricalMetrics: (strategyName: string, metric: string = 'sharpe_ratio', limit: number = 20) =>
    fetchAPI<any>(`/analytics/backtest/metrics/historical?strategy_name=${strategyName}&metric=${metric}&limit=${limit}`),

  // Analytics - Regime Detection
  getCurrentRegime: () => fetchAPI<any>('/analytics/regime/current'),
  getRegimeHistory: (daysBack: number = 30, windowSize: number = 24) =>
    fetchAPI<any>(`/analytics/regime/historical?days_back=${daysBack}&window_size=${windowSize}`),
  getRegimeTransitions: (daysBack: number = 30) =>
    fetchAPI<any>(`/analytics/regime/transitions?days_back=${daysBack}`),

  // Analytics - CLV Tracking
  getCLVSummary: (strategyName?: string, daysBack: number = 30) => {
    const query = new URLSearchParams({ days_back: daysBack.toString() });
    if (strategyName) query.append('strategy_name', strategyName);
    return fetchAPI<any>(`/analytics/clv/summary?${query.toString()}`);
  },
  getRecentCLV: (limit: number = 100, strategyName?: string, positiveOnly: boolean = false) => {
    const query = new URLSearchParams({ limit: limit.toString(), positive_only: positiveOnly.toString() });
    if (strategyName) query.append('strategy_name', strategyName);
    return fetchAPI<any>(`/analytics/clv/recent?${query.toString()}`);
  },
  getCLVHistory: (strategyName?: string, daysBack: number = 30, interval: string = 'day') => {
    const query = new URLSearchParams({ days_back: daysBack.toString(), interval });
    if (strategyName) query.append('strategy_name', strategyName);
    return fetchAPI<any>(`/analytics/clv/history?${query.toString()}`);
  },

  // Analytics - Strategy Calibration
  listStrategyCalibrations: (limit: number = 50, wellCalibratedOnly: boolean = false) =>
    fetchAPI<any>(`/analytics/calibration/strategies?limit=${limit}&well_calibrated_only=${wellCalibratedOnly}`),
  getStrategyCalibration: (strategyName: string) =>
    fetchAPI<any>(`/analytics/calibration/strategy/${strategyName}`),
  getRecentPredictions: (strategyName?: string, resolvedOnly: boolean = false, limit: number = 100) => {
    const query = new URLSearchParams({ limit: limit.toString(), resolved_only: resolvedOnly.toString() });
    if (strategyName) query.append('strategy_name', strategyName);
    return fetchAPI<any>(`/analytics/calibration/predictions/recent?${query.toString()}`);
  },
  compareCalibrations: (strategyNames: string[]) =>
    fetchAPI<any>(`/analytics/calibration/comparison?strategy_names=${strategyNames.join(',')}`),

  // Analytics - Bet Results
  getBetPerformanceSummary: (strategyName?: string, category?: string, daysBack: number = 30) => {
    const query = new URLSearchParams({ days_back: daysBack.toString() });
    if (strategyName) query.append('strategy_name', strategyName);
    if (category) query.append('category', category);
    return fetchAPI<any>(`/analytics/bet-results/summary?${query.toString()}`);
  },
  getRecentBets: (limit: number = 100, strategyName?: string, winningOnly: boolean = false) => {
    const query = new URLSearchParams({ limit: limit.toString(), winning_only: winningOnly.toString() });
    if (strategyName) query.append('strategy_name', strategyName);
    return fetchAPI<any>(`/analytics/bet-results/recent?${query.toString()}`);
  },
  getBetPerformanceHistory: (strategyName?: string, daysBack: number = 30, interval: string = 'day') => {
    const query = new URLSearchParams({ days_back: daysBack.toString(), interval });
    if (strategyName) query.append('strategy_name', strategyName);
    return fetchAPI<any>(`/analytics/bet-results/history?${query.toString()}`);
  },

  // Intelligence - Whale Activity & Insider Risk
  getMarketIntelligence: (marketId: string) =>
    fetchAPI<any>(`/intelligence/continuous/market/${marketId}`),
  getOpportunities: (params?: { min_confidence?: number, opportunity_type?: string, limit?: number }) => {
    const query = new URLSearchParams();
    if (params?.min_confidence) query.append('min_confidence', params.min_confidence.toString());
    if (params?.opportunity_type) query.append('opportunity_type', params.opportunity_type);
    if (params?.limit) query.append('limit', params.limit.toString());
    return fetchAPI<any>(`/intelligence/continuous/opportunities?${query.toString()}`);
  },
  getTopQualityMarkets: (limit: number = 20) =>
    fetchAPI<any>(`/intelligence/continuous/quality/top?limit=${limit}`),
  getMarketQualityHistory: (marketId: string, daysBack: number = 7) =>
    fetchAPI<any>(`/intelligence/continuous/quality/history/${marketId}?days_back=${daysBack}`),
  getAnomalies: (limit: number = 50) =>
    fetchAPI<any>(`/intelligence/continuous/anomalies?limit=${limit}`),

  // Analytics - Portfolio Monitor
  getActivePositions: (strategyName?: string, category?: string) => {
    const query = new URLSearchParams();
    if (strategyName) query.append('strategy_name', strategyName);
    if (category) query.append('category', category);
    return fetchAPI<any>(`/analytics/portfolio/positions?${query.toString()}`);
  },
  getPortfolioSummary: () => fetchAPI<any>('/analytics/portfolio/summary'),
  getPositionCorrelations: (positionId?: string, minCorrelation: number = 0.5, significantOnly: boolean = false, limit: number = 100) => {
    const query = new URLSearchParams({ 
      min_correlation: minCorrelation.toString(),
      significant_only: significantOnly.toString(),
      limit: limit.toString()
    });
    if (positionId) query.append('position_id', positionId);
    return fetchAPI<any>(`/analytics/portfolio/correlations?${query.toString()}`);
  },
}
