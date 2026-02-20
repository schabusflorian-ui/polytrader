import { useState, useMemo } from 'react'
import { useQuery } from '@tanstack/react-query'
import { api } from '../services/api'
import ReliabilityDiagram from '../components/charts/ReliabilityDiagram'
import {
  BarChart,
  Bar,
  XAxis,
  YAxis,
  CartesianGrid,
  Tooltip,
  ResponsiveContainer,
  Cell,
} from 'recharts'
import './CalibrationDashboard.css'

interface CalibrationData {
  strategy_name: string
  calculation_date: string
  brier_score: number | null
  log_score: number | null
  expected_calibration_error: number | null
  n_predictions: number
  n_bins: number
  calibration_curve: {
    bin_start: number
    bin_end: number
    predicted_probability: number
    actual_frequency: number
    count: number
  }[] | null
  is_well_calibrated: boolean | null
  simons_approved: boolean | null
}

interface Prediction {
  id: number
  strategy_name: string
  market_id: string
  outcome_id: string | null
  predicted_probability: number
  actual_outcome: boolean | null
  prediction_timestamp: string
  resolution_timestamp: string | null
  category: string | null
}

type TabType = 'overview' | 'strategy' | 'predictions'

function CalibrationDashboard() {
  const [activeTab, setActiveTab] = useState<TabType>('overview')
  const [selectedStrategy, setSelectedStrategy] = useState<string | null>(null)
  const [predictionFilter, setPredictionFilter] = useState<'all' | 'resolved' | 'pending'>('all')

  // Fetch all calibrations
  const { data: calibrations = [], isLoading: loadingCalibrations } = useQuery({
    queryKey: ['calibrations'],
    queryFn: () => api.listStrategyCalibrations(100, false),
    refetchInterval: 60000,
  })

  // Get unique strategies and their latest calibration
  const strategyCalibrations = useMemo(() => {
    const strategyMap = new Map<string, CalibrationData>()
    calibrations.forEach((cal: CalibrationData) => {
      if (!strategyMap.has(cal.strategy_name)) {
        strategyMap.set(cal.strategy_name, cal)
      }
    })
    return Array.from(strategyMap.values())
  }, [calibrations])

  // Fetch predictions for selected strategy or all
  const { data: predictions = [], isLoading: loadingPredictions } = useQuery({
    queryKey: ['predictions', selectedStrategy, predictionFilter],
    queryFn: () => api.getRecentPredictions(
      selectedStrategy || undefined,
      predictionFilter === 'resolved',
      200
    ),
    enabled: activeTab === 'predictions' || activeTab === 'strategy',
  })

  // Filter predictions based on filter state
  const filteredPredictions = useMemo(() => {
    if (predictionFilter === 'all') return predictions
    if (predictionFilter === 'resolved') return predictions.filter((p: Prediction) => p.actual_outcome !== null)
    return predictions.filter((p: Prediction) => p.actual_outcome === null)
  }, [predictions, predictionFilter])

  // Calculate aggregate metrics
  const aggregateMetrics = useMemo(() => {
    if (strategyCalibrations.length === 0) return null

    const withBrier = strategyCalibrations.filter(c => c.brier_score !== null)
    const withECE = strategyCalibrations.filter(c => c.expected_calibration_error !== null)
    const wellCalibrated = strategyCalibrations.filter(c => c.is_well_calibrated)
    const simonsApproved = strategyCalibrations.filter(c => c.simons_approved)

    return {
      totalStrategies: strategyCalibrations.length,
      wellCalibratedCount: wellCalibrated.length,
      simonsApprovedCount: simonsApproved.length,
      avgBrierScore: withBrier.length > 0
        ? withBrier.reduce((sum, c) => sum + (c.brier_score || 0), 0) / withBrier.length
        : null,
      avgECE: withECE.length > 0
        ? withECE.reduce((sum, c) => sum + (c.expected_calibration_error || 0), 0) / withECE.length
        : null,
      totalPredictions: strategyCalibrations.reduce((sum, c) => sum + c.n_predictions, 0),
    }
  }, [strategyCalibrations])

  // Strategy comparison data for bar chart
  const comparisonData = useMemo(() => {
    return strategyCalibrations
      .filter(c => c.brier_score !== null)
      .sort((a, b) => (a.brier_score || 0) - (b.brier_score || 0))
      .map(c => ({
        name: c.strategy_name.replace(/_/g, ' '),
        shortName: c.strategy_name.substring(0, 15) + (c.strategy_name.length > 15 ? '...' : ''),
        brierScore: c.brier_score,
        ece: c.expected_calibration_error,
        predictions: c.n_predictions,
        wellCalibrated: c.is_well_calibrated,
        fullName: c.strategy_name,
      }))
  }, [strategyCalibrations])

  // Selected strategy data
  const selectedStrategyData = useMemo(() => {
    if (!selectedStrategy) return null
    return strategyCalibrations.find(c => c.strategy_name === selectedStrategy) || null
  }, [strategyCalibrations, selectedStrategy])

  // Predictions for selected strategy
  const strategyPredictions = useMemo(() => {
    if (!selectedStrategy) return []
    return predictions.filter((p: Prediction) => p.strategy_name === selectedStrategy)
  }, [predictions, selectedStrategy])

  const renderOverviewTab = () => (
    <>
      {/* Aggregate Metrics */}
      {aggregateMetrics && (
        <div className="calibration-metrics-row">
          <div className="metric-card">
            <div className="metric-value">{aggregateMetrics.totalStrategies}</div>
            <div className="metric-label">Total Strategies</div>
          </div>
          <div className="metric-card highlight-success">
            <div className="metric-value">{aggregateMetrics.wellCalibratedCount}</div>
            <div className="metric-label">Well Calibrated</div>
          </div>
          <div className="metric-card highlight-gold">
            <div className="metric-value">{aggregateMetrics.simonsApprovedCount}</div>
            <div className="metric-label">Simons Approved</div>
          </div>
          <div className="metric-card">
            <div className={`metric-value ${aggregateMetrics.avgBrierScore && aggregateMetrics.avgBrierScore < 0.15 ? 'positive' : 'warning'}`}>
              {aggregateMetrics.avgBrierScore?.toFixed(4) || 'N/A'}
            </div>
            <div className="metric-label">Avg Brier Score</div>
          </div>
          <div className="metric-card">
            <div className={`metric-value ${aggregateMetrics.avgECE && aggregateMetrics.avgECE < 0.05 ? 'positive' : 'warning'}`}>
              {aggregateMetrics.avgECE ? `${(aggregateMetrics.avgECE * 100).toFixed(2)}%` : 'N/A'}
            </div>
            <div className="metric-label">Avg ECE</div>
          </div>
          <div className="metric-card">
            <div className="metric-value">{aggregateMetrics.totalPredictions.toLocaleString()}</div>
            <div className="metric-label">Total Predictions</div>
          </div>
        </div>
      )}

      {/* Strategy Brier Score Comparison */}
      <div className="card">
        <h3>Strategy Calibration Comparison</h3>
        <p className="card-subtitle">Brier Score by strategy (lower is better, click bar for details)</p>
        {comparisonData.length > 0 ? (
          <ResponsiveContainer width="100%" height={300}>
            <BarChart
              data={comparisonData}
              layout="vertical"
              margin={{ top: 20, right: 30, left: 100, bottom: 20 }}
            >
              <CartesianGrid strokeDasharray="3 3" opacity={0.3} />
              <XAxis type="number" domain={[0, 'auto']} />
              <YAxis dataKey="shortName" type="category" tick={{ fontSize: 11 }} width={100} />
              <Tooltip
                content={({ active, payload }: any) => {
                  if (active && payload && payload.length) {
                    const d = payload[0].payload
                    return (
                      <div className="calibration-tooltip">
                        <p className="tooltip-title">{d.name}</p>
                        <p><span className="tooltip-label">Brier Score:</span> {d.brierScore?.toFixed(4)}</p>
                        <p><span className="tooltip-label">ECE:</span> {d.ece ? `${(d.ece * 100).toFixed(2)}%` : 'N/A'}</p>
                        <p><span className="tooltip-label">Predictions:</span> {d.predictions.toLocaleString()}</p>
                        <p><span className="tooltip-label">Well Calibrated:</span> {d.wellCalibrated ? 'Yes' : 'No'}</p>
                      </div>
                    )
                  }
                  return null
                }}
              />
              <Bar
                dataKey="brierScore"
                name="Brier Score"
                onClick={(data: any) => {
                  setSelectedStrategy(data.fullName)
                  setActiveTab('strategy')
                }}
                cursor="pointer"
              >
                {comparisonData.map((entry, index) => (
                  <Cell
                    key={`cell-${index}`}
                    fill={entry.wellCalibrated ? '#4caf50' : '#ff9800'}
                  />
                ))}
              </Bar>
            </BarChart>
          </ResponsiveContainer>
        ) : (
          <p className="empty-state">No calibration data available</p>
        )}
      </div>

      {/* Strategy Reliability Diagrams Grid */}
      <div className="card">
        <h3>Reliability Diagrams by Strategy</h3>
        <p className="card-subtitle">Calibration curves showing predicted vs actual probabilities</p>
        <div className="reliability-grid">
          {strategyCalibrations
            .filter(c => c.calibration_curve && c.calibration_curve.length > 0)
            .slice(0, 6)
            .map(cal => (
              <div
                key={cal.strategy_name}
                className="reliability-grid-item"
                onClick={() => {
                  setSelectedStrategy(cal.strategy_name)
                  setActiveTab('strategy')
                }}
              >
                <ReliabilityDiagram
                  data={cal.calibration_curve!}
                  title=""
                  height={200}
                  showCount={false}
                  strategyName={cal.strategy_name.replace(/_/g, ' ')}
                />
              </div>
            ))}
        </div>
        {strategyCalibrations.filter(c => c.calibration_curve && c.calibration_curve.length > 0).length > 6 && (
          <p className="view-more-hint">
            Showing 6 of {strategyCalibrations.filter(c => c.calibration_curve).length} strategies.
            Click on a strategy to view details.
          </p>
        )}
      </div>

      {/* Strategy Table */}
      <div className="card">
        <h3>All Strategies</h3>
        <table className="calibration-table">
          <thead>
            <tr>
              <th>Strategy</th>
              <th>Brier Score</th>
              <th>ECE</th>
              <th>Predictions</th>
              <th>Status</th>
              <th>Last Updated</th>
            </tr>
          </thead>
          <tbody>
            {strategyCalibrations.map(cal => (
              <tr
                key={cal.strategy_name}
                onClick={() => {
                  setSelectedStrategy(cal.strategy_name)
                  setActiveTab('strategy')
                }}
                className="clickable-row"
              >
                <td>{cal.strategy_name.replace(/_/g, ' ')}</td>
                <td className={cal.brier_score && cal.brier_score < 0.15 ? 'positive' : 'warning'}>
                  {cal.brier_score?.toFixed(4) || 'N/A'}
                </td>
                <td className={cal.expected_calibration_error && cal.expected_calibration_error < 0.05 ? 'positive' : 'warning'}>
                  {cal.expected_calibration_error ? `${(cal.expected_calibration_error * 100).toFixed(2)}%` : 'N/A'}
                </td>
                <td>{cal.n_predictions.toLocaleString()}</td>
                <td>
                  <span className={`badge ${cal.is_well_calibrated ? 'badge-success' : 'badge-warning'}`}>
                    {cal.is_well_calibrated ? 'Well Calibrated' : 'Needs Work'}
                  </span>
                  {cal.simons_approved && (
                    <span className="badge badge-gold">Simons</span>
                  )}
                </td>
                <td className="date-cell">{new Date(cal.calculation_date).toLocaleDateString()}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </>
  )

  const renderStrategyTab = () => (
    <>
      {/* Strategy Selector */}
      <div className="strategy-selector">
        <label>Select Strategy:</label>
        <select
          value={selectedStrategy || ''}
          onChange={(e) => setSelectedStrategy(e.target.value || null)}
        >
          <option value="">-- Select a strategy --</option>
          {strategyCalibrations.map(cal => (
            <option key={cal.strategy_name} value={cal.strategy_name}>
              {cal.strategy_name.replace(/_/g, ' ')}
            </option>
          ))}
        </select>
      </div>

      {selectedStrategyData ? (
        <>
          {/* Strategy Summary */}
          <div className="strategy-summary-card">
            <div className="strategy-header">
              <h2>{selectedStrategyData.strategy_name.replace(/_/g, ' ')}</h2>
              <div className="strategy-badges">
                <span className={`badge ${selectedStrategyData.is_well_calibrated ? 'badge-success' : 'badge-warning'}`}>
                  {selectedStrategyData.is_well_calibrated ? 'Well Calibrated' : 'Needs Improvement'}
                </span>
                {selectedStrategyData.simons_approved && (
                  <span className="badge badge-gold">Simons Approved</span>
                )}
              </div>
            </div>
            <div className="strategy-metrics">
              <div className="metric-item">
                <span className="metric-label">Brier Score</span>
                <span className={`metric-value ${selectedStrategyData.brier_score && selectedStrategyData.brier_score < 0.15 ? 'positive' : 'warning'}`}>
                  {selectedStrategyData.brier_score?.toFixed(4) || 'N/A'}
                </span>
              </div>
              <div className="metric-item">
                <span className="metric-label">ECE</span>
                <span className={`metric-value ${selectedStrategyData.expected_calibration_error && selectedStrategyData.expected_calibration_error < 0.05 ? 'positive' : 'warning'}`}>
                  {selectedStrategyData.expected_calibration_error ? `${(selectedStrategyData.expected_calibration_error * 100).toFixed(2)}%` : 'N/A'}
                </span>
              </div>
              <div className="metric-item">
                <span className="metric-label">Log Score</span>
                <span className="metric-value">
                  {selectedStrategyData.log_score?.toFixed(4) || 'N/A'}
                </span>
              </div>
              <div className="metric-item">
                <span className="metric-label">Predictions</span>
                <span className="metric-value">{selectedStrategyData.n_predictions.toLocaleString()}</span>
              </div>
              <div className="metric-item">
                <span className="metric-label">Bins</span>
                <span className="metric-value">{selectedStrategyData.n_bins}</span>
              </div>
              <div className="metric-item">
                <span className="metric-label">Last Updated</span>
                <span className="metric-value">{new Date(selectedStrategyData.calculation_date).toLocaleDateString()}</span>
              </div>
            </div>
          </div>

          {/* Large Reliability Diagram */}
          {selectedStrategyData.calibration_curve && selectedStrategyData.calibration_curve.length > 0 ? (
            <div className="card">
              <ReliabilityDiagram
                data={selectedStrategyData.calibration_curve}
                title="Reliability Diagram"
                height={400}
                showCount={true}
                strategyName={selectedStrategyData.strategy_name.replace(/_/g, ' ')}
              />
            </div>
          ) : (
            <div className="card">
              <h3>Reliability Diagram</h3>
              <p className="empty-state">No calibration curve data available</p>
            </div>
          )}

          {/* Recent Predictions for Strategy */}
          <div className="card">
            <h3>Recent Predictions</h3>
            {loadingPredictions ? (
              <p>Loading predictions...</p>
            ) : strategyPredictions.length > 0 ? (
              <table className="predictions-table">
                <thead>
                  <tr>
                    <th>Market ID</th>
                    <th>Predicted</th>
                    <th>Actual</th>
                    <th>Category</th>
                    <th>Timestamp</th>
                  </tr>
                </thead>
                <tbody>
                  {strategyPredictions.slice(0, 20).map((pred: Prediction) => (
                    <tr key={pred.id}>
                      <td className="market-id">{pred.market_id.substring(0, 12)}...</td>
                      <td>{(pred.predicted_probability * 100).toFixed(1)}%</td>
                      <td>
                        {pred.actual_outcome === null ? (
                          <span className="badge badge-pending">Pending</span>
                        ) : pred.actual_outcome ? (
                          <span className="badge badge-success">Won</span>
                        ) : (
                          <span className="badge badge-error">Lost</span>
                        )}
                      </td>
                      <td>{pred.category || '-'}</td>
                      <td className="date-cell">{new Date(pred.prediction_timestamp).toLocaleString()}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            ) : (
              <p className="empty-state">No predictions available</p>
            )}
          </div>
        </>
      ) : (
        <div className="card">
          <p className="empty-state">Select a strategy to view details</p>
        </div>
      )}
    </>
  )

  const renderPredictionsTab = () => (
    <>
      {/* Predictions Filter */}
      <div className="predictions-filters">
        <div className="filter-group">
          <label>Strategy:</label>
          <select
            value={selectedStrategy || ''}
            onChange={(e) => setSelectedStrategy(e.target.value || null)}
          >
            <option value="">All Strategies</option>
            {strategyCalibrations.map(cal => (
              <option key={cal.strategy_name} value={cal.strategy_name}>
                {cal.strategy_name.replace(/_/g, ' ')}
              </option>
            ))}
          </select>
        </div>
        <div className="filter-group">
          <label>Status:</label>
          <div className="filter-buttons">
            <button
              className={predictionFilter === 'all' ? 'active' : ''}
              onClick={() => setPredictionFilter('all')}
            >
              All
            </button>
            <button
              className={predictionFilter === 'resolved' ? 'active' : ''}
              onClick={() => setPredictionFilter('resolved')}
            >
              Resolved
            </button>
            <button
              className={predictionFilter === 'pending' ? 'active' : ''}
              onClick={() => setPredictionFilter('pending')}
            >
              Pending
            </button>
          </div>
        </div>
      </div>

      {/* Predictions Table */}
      <div className="card">
        <h3>Predictions Log ({filteredPredictions.length.toLocaleString()} results)</h3>
        {loadingPredictions ? (
          <p>Loading predictions...</p>
        ) : filteredPredictions.length > 0 ? (
          <table className="predictions-table full-width">
            <thead>
              <tr>
                <th>ID</th>
                <th>Strategy</th>
                <th>Market ID</th>
                <th>Predicted</th>
                <th>Actual</th>
                <th>Category</th>
                <th>Prediction Time</th>
                <th>Resolution Time</th>
              </tr>
            </thead>
            <tbody>
              {filteredPredictions.map((pred: Prediction) => {
                const isCorrect = pred.actual_outcome !== null &&
                  ((pred.predicted_probability >= 0.5 && pred.actual_outcome) ||
                   (pred.predicted_probability < 0.5 && !pred.actual_outcome))
                return (
                  <tr key={pred.id} className={pred.actual_outcome !== null ? (isCorrect ? 'correct' : 'incorrect') : ''}>
                    <td>{pred.id}</td>
                    <td>{pred.strategy_name.replace(/_/g, ' ')}</td>
                    <td className="market-id">{pred.market_id.substring(0, 12)}...</td>
                    <td className={pred.predicted_probability >= 0.5 ? 'high-prob' : 'low-prob'}>
                      {(pred.predicted_probability * 100).toFixed(1)}%
                    </td>
                    <td>
                      {pred.actual_outcome === null ? (
                        <span className="badge badge-pending">Pending</span>
                      ) : pred.actual_outcome ? (
                        <span className="badge badge-success">Won</span>
                      ) : (
                        <span className="badge badge-error">Lost</span>
                      )}
                    </td>
                    <td>{pred.category || '-'}</td>
                    <td className="date-cell">{new Date(pred.prediction_timestamp).toLocaleString()}</td>
                    <td className="date-cell">
                      {pred.resolution_timestamp ? new Date(pred.resolution_timestamp).toLocaleString() : '-'}
                    </td>
                  </tr>
                )
              })}
            </tbody>
          </table>
        ) : (
          <p className="empty-state">No predictions match the current filters</p>
        )}
      </div>
    </>
  )

  if (loadingCalibrations) {
    return (
      <div className="page calibration-dashboard">
        <h1>Calibration Dashboard</h1>
        <p>Loading calibration data...</p>
      </div>
    )
  }

  return (
    <div className="page calibration-dashboard">
      <h1>Calibration Dashboard</h1>
      <p className="subtitle">Probability calibration analysis using Jim Simons methodology</p>

      {/* Tab Navigation */}
      <div className="tab-navigation">
        <button
          className={activeTab === 'overview' ? 'active' : ''}
          onClick={() => setActiveTab('overview')}
        >
          Overview
        </button>
        <button
          className={activeTab === 'strategy' ? 'active' : ''}
          onClick={() => setActiveTab('strategy')}
        >
          Strategy Detail
        </button>
        <button
          className={activeTab === 'predictions' ? 'active' : ''}
          onClick={() => setActiveTab('predictions')}
        >
          Predictions Log
        </button>
      </div>

      {/* Tab Content */}
      {activeTab === 'overview' && renderOverviewTab()}
      {activeTab === 'strategy' && renderStrategyTab()}
      {activeTab === 'predictions' && renderPredictionsTab()}

      {/* Educational Footer */}
      <div className="card educational-card">
        <h3>Understanding Calibration</h3>
        <div className="education-grid">
          <div className="education-item">
            <strong>Brier Score</strong>
            <p>Measures accuracy of probability predictions. Lower is better (0 = perfect, 1 = worst).</p>
            <p className="threshold">&lt; 0.15 is good, &lt; 0.10 is excellent</p>
          </div>
          <div className="education-item">
            <strong>ECE (Expected Calibration Error)</strong>
            <p>Measures if predicted probabilities match actual frequencies. Lower is better.</p>
            <p className="threshold">&lt; 5% is well-calibrated, &lt; 2% is excellent</p>
          </div>
          <div className="education-item">
            <strong>Reliability Diagram</strong>
            <p>Visualizes calibration: if we predict 70% confidence, events should occur 70% of the time.</p>
            <p className="threshold">Perfect calibration = points on diagonal</p>
          </div>
          <div className="education-item">
            <strong>Simons Approved</strong>
            <p>Strategies meeting Renaissance Technologies-style criteria for prediction quality.</p>
            <p className="threshold">Requires Brier &lt; 0.1 and ECE &lt; 2%</p>
          </div>
        </div>
      </div>
    </div>
  )
}

export default CalibrationDashboard
