import React, { useEffect, useState } from 'react'
import { api } from '../services/api'
import { BarChart, Bar, PieChart, Pie, Cell, XAxis, YAxis, CartesianGrid, Tooltip, ResponsiveContainer } from 'recharts'
import MetricCard from '../components/shared/MetricCard'
import './RiskAttribution.css'

const COLORS = ['#4caf50', '#2196F3', '#FF9800', '#9C27B0', '#F44336', '#00BCD4']

export default function RiskAttribution() {
  const [riskAttribution, setRiskAttribution] = useState<any>(null)
  const [correlationData, setCorrelationData] = useState<any[]>([])
  const [concentrationData, setConcentrationData] = useState<any[]>([])
  const [loading, setLoading] = useState(true)

  useEffect(() => {
    loadRiskAttribution()
  }, [])

  async function loadRiskAttribution() {
    try {
      setLoading(true)
      
      const [positions, riskStatus] = await Promise.all([
        api.getPositions(),
        api.getRiskStatus(),
      ])
      
      // Correlation data would come from correlation API endpoint
      const correlation: any[] = []

      // Calculate risk by strategy
      const strategyRisk: Record<string, any> = {}
      positions.forEach((pos: any) => {
        const strategy = pos.strategy_name || 'unknown'
        if (!strategyRisk[strategy]) {
          strategyRisk[strategy] = {
            exposure: 0,
            var: 0,
            positions: 0,
          }
        }
        strategyRisk[strategy].exposure += Math.abs(pos.quantity * (pos.current_price || 0))
        strategyRisk[strategy].var += Math.abs(pos.quantity * (pos.current_price || 0)) * 0.1
        strategyRisk[strategy].positions += 1
      })

      // Calculate concentration risk
      const totalExposure = Object.values(strategyRisk).reduce((sum: number, data: any) => sum + data.exposure, 0)
      const concentration = Object.entries(strategyRisk).map(([name, data]: [string, any]) => ({
        name,
        exposure: data.exposure,
        percentage: totalExposure > 0 ? (data.exposure / totalExposure) * 100 : 0,
      }))

      setRiskAttribution({
        byStrategy: Object.entries(strategyRisk).map(([name, data]: [string, any]) => ({
          name,
          exposure: data.exposure,
          var: data.var,
          positions: data.positions,
        })),
        totalExposure,
        totalVar: Object.values(strategyRisk).reduce((sum: number, data: any) => sum + data.var, 0),
      })

      setConcentrationData(concentration.sort((a, b) => b.percentage - a.percentage))

      // Correlation impact (simulated)
      if (correlation && correlation.length > 0) {
        setCorrelationData(correlation.slice(0, 10))
      }

      setLoading(false)
    } catch (err) {
      console.error('[RiskAttribution] Load error:', err)
      setLoading(false)
    }
  }

  if (loading) {
    return <div className="page"><div className="loading">Loading risk attribution...</div></div>
  }

  if (!riskAttribution) {
    return <div className="page"><div className="error">No risk attribution data available</div></div>
  }

  return (
    <div className="risk-attribution">
      <div className="attribution-header">
        <h1>Risk Attribution</h1>
        <p className="attribution-subtitle">Decompose risk by strategy, correlation, and concentration</p>
      </div>

      {/* Summary Metrics */}
      <div className="attribution-summary">
        <MetricCard
          title="Total Exposure"
          value={`$${riskAttribution.totalExposure.toLocaleString(undefined, { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`}
          icon="💰"
          color="warning"
        />
        <MetricCard
          title="Total VaR"
          value={`$${riskAttribution.totalVar.toLocaleString(undefined, { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`}
          icon="⚠️"
          color="danger"
        />
        <MetricCard
          title="Strategies"
          value={riskAttribution.byStrategy?.length || 0}
          icon="⚙️"
          color="info"
        />
        <MetricCard
          title="Top Concentration"
          value={concentrationData.length > 0 ? `${concentrationData[0].percentage.toFixed(1)}%` : '0%'}
          subtitle={concentrationData.length > 0 ? concentrationData[0].name : ''}
          icon="📊"
          color="warning"
        />
      </div>

      {/* Risk by Strategy */}
      {riskAttribution.byStrategy && riskAttribution.byStrategy.length > 0 && (
        <div className="attribution-section">
          <h2>Risk by Strategy</h2>
          <div className="attribution-charts">
            <div className="chart-container">
              <h3>Exposure by Strategy</h3>
              <ResponsiveContainer width="100%" height={300}>
                <BarChart data={riskAttribution.byStrategy}>
                  <CartesianGrid strokeDasharray="3 3" />
                  <XAxis dataKey="name" angle={-45} textAnchor="end" height={100} />
                  <YAxis />
                  <Tooltip formatter={(value: number) => `$${value.toFixed(2)}`} />
                  <Bar dataKey="exposure" fill="#4caf50" />
                </BarChart>
              </ResponsiveContainer>
            </div>

            <div className="chart-container">
              <h3>VaR by Strategy</h3>
              <ResponsiveContainer width="100%" height={300}>
                <PieChart>
                  <Pie
                    data={riskAttribution.byStrategy}
                    dataKey="var"
                    nameKey="name"
                    cx="50%"
                    cy="50%"
                    outerRadius={100}
                    label={({ name, percent }) => `${name}: ${(percent * 100).toFixed(0)}%`}
                  >
                    {riskAttribution.byStrategy.map((entry: any, index: number) => (
                      <Cell key={`cell-${index}`} fill={COLORS[index % COLORS.length]} />
                    ))}
                  </Pie>
                  <Tooltip formatter={(value: number) => `$${value.toFixed(2)}`} />
                </PieChart>
              </ResponsiveContainer>
            </div>
          </div>
        </div>
      )}

      {/* Concentration Risk */}
      {concentrationData.length > 0 && (
        <div className="attribution-section">
          <h2>Concentration Risk</h2>
          <div className="concentration-chart">
            <ResponsiveContainer width="100%" height={300}>
              <BarChart data={concentrationData}>
                <CartesianGrid strokeDasharray="3 3" />
                <XAxis dataKey="name" angle={-45} textAnchor="end" height={100} />
                <YAxis label={{ value: 'Percentage (%)', angle: -90, position: 'insideLeft' }} />
                <Tooltip formatter={(value: number) => `${value.toFixed(1)}%`} />
                <Bar dataKey="percentage" fill="#FF9800">
                  {concentrationData.map((entry, index) => (
                    <Cell key={`cell-${index}`} fill={entry.percentage > 30 ? '#f44336' : entry.percentage > 20 ? '#FF9800' : '#4caf50'} />
                  ))}
                </Bar>
              </BarChart>
            </ResponsiveContainer>
          </div>
        </div>
      )}

      {/* Correlation Impact */}
      {correlationData.length > 0 && (
        <div className="attribution-section">
          <h2>Correlation Impact</h2>
          <div className="correlation-table">
            <table>
              <thead>
                <tr>
                  <th>Strategy Pair</th>
                  <th>Correlation</th>
                  <th>Risk Impact</th>
                </tr>
              </thead>
              <tbody>
                {correlationData.map((item: any, idx: number) => (
                  <tr key={idx}>
                    <td>{item.strategy_1} / {item.strategy_2}</td>
                    <td className={Math.abs(item.correlation) > 0.7 ? 'high' : ''}>
                      {item.correlation?.toFixed(2) || 'N/A'}
                    </td>
                    <td>{item.risk_impact || 'N/A'}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}
    </div>
  )
}