import React, { useState, useEffect } from 'react'
import { api } from '../services/api'
import { LineChart, Line, AreaChart, Area, XAxis, YAxis, CartesianGrid, Tooltip, ResponsiveContainer } from 'recharts'
import MetricCard from '../components/shared/MetricCard'
import './RiskScenarios.css'

interface Scenario {
  id: string
  name: string
  description: string
  type: 'market_crash' | 'volatility_spike' | 'liquidity_crisis' | 'correlation_breakdown' | 'custom'
  parameters: Record<string, any>
}

const PRESET_SCENARIOS: Scenario[] = [
  {
    id: 'market_crash',
    name: 'Market Crash',
    description: 'Simulate a 30% market-wide price drop',
    type: 'market_crash',
    parameters: { price_drop: 0.3, duration_days: 3 },
  },
  {
    id: 'volatility_spike',
    name: 'Volatility Spike',
    description: 'Simulate 3x increase in market volatility',
    type: 'volatility_spike',
    parameters: { volatility_multiplier: 3.0, duration_days: 5 },
  },
  {
    id: 'liquidity_crisis',
    name: 'Liquidity Crisis',
    description: 'Simulate 50% reduction in market liquidity',
    type: 'liquidity_crisis',
    parameters: { liquidity_reduction: 0.5, spread_increase: 2.0 },
  },
  {
    id: 'correlation_breakdown',
    name: 'Correlation Breakdown',
    description: 'Simulate breakdown of historical correlations',
    type: 'correlation_breakdown',
    parameters: { correlation_reduction: 0.5 },
  },
]

export default function RiskScenarios() {
  const [selectedScenario, setSelectedScenario] = useState<Scenario | null>(null)
  const [scenarioResults, setScenarioResults] = useState<any>(null)
  const [running, setRunning] = useState(false)
  const [currentRisk, setCurrentRisk] = useState<any>(null)
  const [sensitivityData, setSensitivityData] = useState<any[]>([])

  useEffect(() => {
    loadCurrentRisk()
  }, [])

  async function loadCurrentRisk() {
    try {
      const risk = await api.getRiskStatus()
      setCurrentRisk(risk)
    } catch (err) {
      console.error('[RiskScenarios] Load error:', err)
    }
  }

  const runScenario = async () => {
    if (!selectedScenario) return

    setRunning(true)
    try {
      // Simulate scenario results
      const results = {
        portfolioImpact: currentRisk?.portfolio_exposure || 0 * (selectedScenario.parameters.price_drop || 0.3),
        maxDrawdown: (currentRisk?.current_drawdown || 0) + (selectedScenario.parameters.price_drop || 0.3),
        var95: (currentRisk?.portfolio_exposure || 0) * 0.25,
        cvar95: (currentRisk?.portfolio_exposure || 0) * 0.30,
        positionsAtRisk: Math.floor((currentRisk?.position_count || 0) * 0.7),
        estimatedLoss: (currentRisk?.portfolio_exposure || 0) * (selectedScenario.parameters.price_drop || 0.3),
      }

      // Generate sensitivity data
      const sensitivity = []
      for (let i = 0; i <= 100; i += 10) {
        const impact = (currentRisk?.portfolio_exposure || 0) * (i / 100)
        sensitivity.push({
          stressLevel: i,
          portfolioImpact: impact,
          estimatedLoss: impact * (selectedScenario.parameters.price_drop || 0.3),
        })
      }
      setSensitivityData(sensitivity)

      setScenarioResults(results)
    } catch (err) {
      console.error('[RiskScenarios] Scenario error:', err)
    } finally {
      setRunning(false)
    }
  }

  return (
    <div className="risk-scenarios">
      <div className="scenarios-header">
        <h1>Risk Scenario Analysis</h1>
        <p className="scenarios-subtitle">Stress test your portfolio under various market conditions</p>
      </div>

      {/* Current Risk Status */}
      {currentRisk && (
        <div className="current-risk-section">
          <h2>Current Portfolio Risk</h2>
          <div className="risk-metrics">
            <MetricCard
              title="Portfolio Exposure"
              value={`${currentRisk.portfolio_exposure_pct?.toFixed(0) || 0}%`}
              icon="⚠️"
              color={currentRisk.portfolio_exposure_pct > 80 ? 'danger' : 'warning'}
            />
            <MetricCard
              title="Current Drawdown"
              value={`${((currentRisk.current_drawdown || 0) * 100).toFixed(1)}%`}
              icon="📉"
              color="danger"
            />
            <MetricCard
              title="Active Positions"
              value={currentRisk.position_count || 0}
              icon="📍"
              color="info"
            />
            <MetricCard
              title="VaR (95%)"
              value={`$${((currentRisk.portfolio_exposure || 0) * 0.1).toFixed(2)}`}
              icon="📊"
              color="warning"
            />
          </div>
        </div>
      )}

      <div className="scenarios-grid">
        {/* Left: Scenario Selection */}
        <div className="scenarios-panel">
          <h2>Select Scenario</h2>
          <div className="scenarios-list">
            {PRESET_SCENARIOS.map(scenario => (
              <div
                key={scenario.id}
                className={`scenario-card ${selectedScenario?.id === scenario.id ? 'selected' : ''}`}
                onClick={() => setSelectedScenario(scenario)}
              >
                <div className="scenario-header">
                  <h3>{scenario.name}</h3>
                  <span className="scenario-type">{scenario.type.replace('_', ' ')}</span>
                </div>
                <p className="scenario-description">{scenario.description}</p>
                <div className="scenario-parameters">
                  {Object.entries(scenario.parameters).map(([key, value]) => (
                    <div key={key} className="parameter-tag">
                      {key}: {String(value)}
                    </div>
                  ))}
                </div>
              </div>
            ))}
          </div>

          {selectedScenario && (
            <div className="scenario-actions">
              <button className="btn-primary" onClick={runScenario} disabled={running}>
                {running ? 'Running Scenario...' : 'Run Scenario'}
              </button>
            </div>
          )}
        </div>

        {/* Right: Results */}
        <div className="results-panel">
          <h2>Scenario Results</h2>
          {scenarioResults ? (
            <div className="results-content">
              <div className="results-metrics">
                <MetricCard
                  title="Estimated Loss"
                  value={`$${scenarioResults.estimatedLoss.toLocaleString(undefined, { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`}
                  icon="💰"
                  color="danger"
                />
                <MetricCard
                  title="Max Drawdown"
                  value={`${(scenarioResults.maxDrawdown * 100).toFixed(1)}%`}
                  icon="📉"
                  color="danger"
                />
                <MetricCard
                  title="VaR (95%)"
                  value={`$${scenarioResults.var95.toLocaleString(undefined, { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`}
                  icon="📊"
                  color="warning"
                />
                <MetricCard
                  title="CVaR (95%)"
                  value={`$${scenarioResults.cvar95.toLocaleString(undefined, { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`}
                  icon="⚠️"
                  color="danger"
                />
              </div>

              {/* Sensitivity Analysis */}
              {sensitivityData.length > 0 && (
                <div className="sensitivity-chart">
                  <h3>Portfolio Sensitivity</h3>
                  <ResponsiveContainer width="100%" height={300}>
                    <AreaChart data={sensitivityData}>
                      <defs>
                        <linearGradient id="sensitivityGradient" x1="0" y1="0" x2="0" y2="1">
                          <stop offset="5%" stopColor="#f44336" stopOpacity={0.3}/>
                          <stop offset="95%" stopColor="#f44336" stopOpacity={0}/>
                        </linearGradient>
                      </defs>
                      <CartesianGrid strokeDasharray="3 3" />
                      <XAxis dataKey="stressLevel" label={{ value: 'Stress Level (%)', position: 'insideBottom', offset: -5 }} />
                      <YAxis label={{ value: 'Impact ($)', angle: -90, position: 'insideLeft' }} />
                      <Tooltip formatter={(value: number) => `$${value.toFixed(2)}`} />
                      <Area
                        type="monotone"
                        dataKey="portfolioImpact"
                        stroke="#f44336"
                        fillOpacity={1}
                        fill="url(#sensitivityGradient)"
                      />
                    </AreaChart>
                  </ResponsiveContainer>
                </div>
              )}
            </div>
          ) : (
            <div className="empty-state">
              <p>Select a scenario and click "Run Scenario" to see results</p>
            </div>
          )}
        </div>
      </div>
    </div>
  )
}