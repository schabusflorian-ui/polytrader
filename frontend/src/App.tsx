import { BrowserRouter, Routes, Route } from 'react-router-dom'
import { useEffect } from 'react'
import Dashboard from './pages/Dashboard'
import DashboardNew from './pages/DashboardNew'
import CommandCenter from './pages/CommandCenter'
import TradeDecision from './pages/TradeDecision'
import StrategyValidation from './pages/StrategyValidation'
import DataInspection from './pages/DataInspection'
import PerformanceMonitoring from './pages/PerformanceMonitoring'
import StrategyTesting from './pages/StrategyTesting'
import Alerts from './pages/Alerts'
import AccountManagement from './pages/AccountManagement'
import StrategyState from './pages/StrategyState'
import RiskManagement from './pages/RiskManagement'
import MarketIntelligence from './pages/MarketIntelligence'
import PositionManagement from './pages/PositionManagement'
import StrategyComparison from './pages/StrategyComparison'
import TradeJournal from './pages/TradeJournal'
import FactorAnalytics from './pages/FactorAnalytics'
import OrderbookAnalytics from './pages/OrderbookAnalytics'
import StrategyValidationIC from './pages/StrategyValidation'
import SignalEvaluation from './pages/SignalEvaluation'
import CorrelationAnalysis from './pages/CorrelationAnalysis'
import KellyOptimizer from './pages/KellyOptimizer'
import BacktestVisualization from './pages/BacktestVisualization'
import MarketRegimeDetection from './pages/MarketRegimeDetection'
import CLVDashboard from './pages/CLVDashboard'
import CalibrationDashboard from './pages/CalibrationDashboard'
import BetPerformanceTracker from './pages/BetPerformanceTracker'
import PortfolioMonitor from './pages/PortfolioMonitor'
import Portfolio from './pages/Portfolio'
import UMAIntelligence from './pages/UMAIntelligence'
import StrategyPortfolio from './pages/StrategyPortfolio'
import StrategyDashboard from './pages/StrategyDashboard'
import StrategySignalTracker from './pages/StrategySignalTracker'
import StrategyControlPanel from './pages/StrategyControlPanel'
import TradingCommandCenter from './pages/TradingCommandCenter'
import SignalReview from './pages/SignalReview'
import OpportunityScanner from './pages/OpportunityScanner'
import StrategyPnLDashboard from './pages/StrategyPnLDashboard'
import SignalQualityDashboard from './pages/SignalQualityDashboard'
import StrategyBuilder from './pages/StrategyBuilder'
import PerformanceAttribution from './pages/PerformanceAttribution'
import PerformanceDeepDive from './pages/PerformanceDeepDive'
import StrategyDeploy from './pages/StrategyDeploy'
import RiskScenarios from './pages/RiskScenarios'
import RiskAttribution from './pages/RiskAttribution'
import BacktestDesigner from './pages/BacktestDesigner'
import BacktestCompare from './pages/BacktestCompare'
import MarketDeepDive from './pages/MarketDeepDive'
import StrategyResearch from './pages/StrategyResearch'
import StrategyTestingWorkbench from './pages/StrategyTestingWorkbench'
import DataQueryBuilder from './pages/DataQueryBuilder'
import CustomAnalytics from './pages/CustomAnalytics'
import Navigation from './components/Navigation'
import WorkspaceSwitcher from './components/workspace/WorkspaceSwitcher'
import QuickJump from './components/navigation/QuickJump'
import ErrorBoundary from './components/ErrorBoundary'
import useKeyboardShortcuts from './hooks/useKeyboardShortcuts'
import './index.css'

// #region agent log
const logError = (location: string, message: string, data: any) => {
  try {
    fetch('http://127.0.0.1:7242/ingest/213d4ab7-f086-4869-9dc2-f843781e40df', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        sessionId: 'debug-session',
        runId: 'frontend-startup',
        hypothesisId: 'F',
        location,
        message,
        data,
        timestamp: Date.now()
      })
    }).catch(() => {})
  } catch {}
}
// #endregion

// #region agent log
logError('App.tsx:15', 'App component importing', { step: 'before_imports' })
// #endregion


function App() {
  // Enable keyboard shortcuts
  useKeyboardShortcuts()
  
  // #region agent log
  useEffect(() => {
    logError('App.tsx:98', 'App component mounted', { step: 'app_mounted' })
  }, [])
  // #endregion

  try {
    // #region agent log
    logError('App.tsx:103', 'App component rendering', { step: 'before_render' })
    // #endregion

    return (
      <ErrorBoundary>
        <BrowserRouter future={{ v7_startTransition: true, v7_relativeSplatPath: true }}>
          <QuickJump />
          <div className="app">
            <header className="header">
              <h1>Polytrader</h1>
              <Navigation />
            </header>
            <WorkspaceSwitcher />
            <main className="main">
            <Routes>
              <Route path="/" element={<CommandCenter />} />
              <Route path="/dashboard-old" element={<Dashboard />} />
              <Route path="/dashboard" element={<DashboardNew />} />
              <Route path="/trade-decision" element={<TradeDecision />} />
              <Route path="/strategies" element={<StrategyValidation />} />
              <Route path="/data" element={<DataInspection />} />
              <Route path="/performance" element={<PerformanceMonitoring />} />
              <Route path="/testing" element={<StrategyTesting />} />
              <Route path="/alerts" element={<Alerts />} />
              <Route path="/accounts" element={<AccountManagement />} />
              <Route path="/strategy-state" element={<StrategyState />} />
              <Route path="/risk" element={<RiskManagement />} />
              <Route path="/intelligence" element={<MarketIntelligence />} />
              <Route path="/portfolio" element={<Portfolio />} />
              <Route path="/trade-journal" element={<TradeJournal />} />
              <Route path="/strategy-comparison" element={<StrategyComparison />} />
              <Route path="/positions" element={<PositionManagement />} />
              <Route path="/analytics/factors" element={<FactorAnalytics />} />
              <Route path="/analytics/orderbook" element={<OrderbookAnalytics />} />
              <Route path="/analytics/strategy-validation" element={<StrategyValidationIC />} />
              <Route path="/analytics/signal-evaluation" element={<SignalEvaluation />} />
              <Route path="/analytics/correlation" element={<CorrelationAnalysis />} />
              <Route path="/analytics/kelly" element={<KellyOptimizer />} />
              <Route path="/analytics/backtest" element={<BacktestVisualization />} />
              <Route path="/analytics/regime" element={<MarketRegimeDetection />} />
              <Route path="/analytics/clv" element={<CLVDashboard />} />
              <Route path="/analytics/calibration" element={<CalibrationDashboard />} />
              <Route path="/analytics/bet-performance" element={<BetPerformanceTracker />} />
              <Route path="/analytics/portfolio-monitor" element={<PortfolioMonitor />} />
              <Route path="/analytics/strategy-pnl" element={<StrategyPnLDashboard />} />
              <Route path="/analytics/signals" element={<SignalQualityDashboard />} />
              <Route path="/uma" element={<UMAIntelligence />} />
              <Route path="/strategy-management" element={<StrategyPortfolio />} />
              <Route path="/strategy-management/control" element={<StrategyControlPanel />} />
              <Route path="/strategies/:strategyName" element={<StrategyDashboard />} />
              <Route path="/strategies/:strategyName/signals" element={<StrategySignalTracker />} />
              <Route path="/trading-center" element={<TradingCommandCenter />} />
              <Route path="/signals/live" element={<SignalReview />} />
              <Route path="/opportunities" element={<OpportunityScanner />} />
              <Route path="/strategy-builder" element={<StrategyBuilder />} />
              <Route path="/performance/attribution" element={<PerformanceAttribution />} />
              <Route path="/performance/attribution/:strategyName" element={<PerformanceAttribution />} />
              <Route path="/performance/strategy/:strategyName" element={<PerformanceDeepDive />} />
              <Route path="/strategy-deploy" element={<StrategyDeploy />} />
              <Route path="/risk/scenarios" element={<RiskScenarios />} />
              <Route path="/risk/attribution" element={<RiskAttribution />} />
              <Route path="/backtest/design" element={<BacktestDesigner />} />
              <Route path="/backtest/compare" element={<BacktestCompare />} />
              <Route path="/markets/:id" element={<MarketDeepDive />} />
              <Route path="/strategy-research" element={<StrategyResearch />} />
              <Route path="/testing-workbench" element={<StrategyTestingWorkbench />} />
              <Route path="/data/query" element={<DataQueryBuilder />} />
              <Route path="/analytics/custom" element={<CustomAnalytics />} />
            </Routes>
            </main>
          </div>
        </BrowserRouter>
      </ErrorBoundary>
    )
  } catch (error) {
    // #region agent log
    logError('App.tsx:125', 'App component render error', {
      error: error instanceof Error ? error.message : String(error),
      stack: error instanceof Error ? error.stack : undefined,
      step: 'render_error'
    })
    // #endregion
    return <div>Error: {error instanceof Error ? error.message : String(error)}</div>
  }
}

export default App
