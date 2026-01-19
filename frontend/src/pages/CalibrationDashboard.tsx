import { useState, useEffect } from 'react'
import { api } from '../services/api'

function CalibrationDashboard() {
  const [calibrations, setCalibrations] = useState<any[]>([])
  const [loading, setLoading] = useState(true)

  useEffect(() => {
    loadCalibrations()
  }, [])

  const loadCalibrations = async () => {
    try {
      const data = await api.listStrategyCalibrations(50, false)
      setCalibrations(data)
    } catch (err) {
      console.error(err)
    } finally {
      setLoading(false)
    }
  }

  if (loading) return <div className="page"><h1>Calibration Dashboard</h1><p>Loading...</p></div>

  return (
    <div className="page">
      <h1>🎯 Strategy Calibration Dashboard</h1>
      <p className="subtitle">Probability calibration analysis (Jim Simons methodology)</p>

      <div className="card">
        <h3>Strategy Calibrations</h3>
        <table>
          <thead>
            <tr>
              <th>Strategy</th>
              <th>Brier Score</th>
              <th>ECE</th>
              <th>Predictions</th>
              <th>Well Calibrated</th>
              <th>Date</th>
            </tr>
          </thead>
          <tbody>
            {calibrations.map((cal, idx) => (
              <tr key={idx}>
                <td>{cal.strategy_name}</td>
                <td className={cal.brier_score < 0.1 ? 'positive' : 'negative'}>{cal.brier_score?.toFixed(4) || 'N/A'}</td>
                <td className={cal.expected_calibration_error < 0.05 ? 'positive' : 'negative'}>{cal.expected_calibration_error?.toFixed(4) || 'N/A'}</td>
                <td>{cal.n_predictions}</td>
                <td><span className={`badge ${cal.is_well_calibrated ? 'badge-success' : 'badge-warning'}`}>{cal.is_well_calibrated ? 'Yes' : 'No'}</span></td>
                <td style={{ fontSize: '0.85em' }}>{new Date(cal.calculation_date).toLocaleDateString()}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>

      <div className="card">
        <h3>About Calibration</h3>
        <p><strong>Brier Score:</strong> Lower is better (0 = perfect, 1 = worst). Measures accuracy of probability predictions.</p>
        <p><strong>ECE (Expected Calibration Error):</strong> Lower is better. Measures if predicted probabilities match actual frequencies.</p>
      </div>
    </div>
  )
}

export default CalibrationDashboard
