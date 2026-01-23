import React, { useState, useEffect } from 'react'
import { useLocation, useNavigate } from 'react-router-dom'
import { api } from '../services/api'
import MetricCard from '../components/shared/MetricCard'
import './StrategyDeploy.css'

interface DeploymentStep {
  id: string
  title: string
  description: string
  completed: boolean
  component: React.ReactNode
}

export default function StrategyDeploy() {
  const location = useLocation()
  const navigate = useNavigate()
  const [currentStep, setCurrentStep] = useState(0)
  const [strategyConfig, setStrategyConfig] = useState<any>(location.state || {})
  const [riskReview, setRiskReview] = useState<any>(null)
  const [capitalAllocation, setCapitalAllocation] = useState(1000)
  const [paperTrading, setPaperTrading] = useState(true)
  const [deploymentPreview, setDeploymentPreview] = useState<any>(null)

  useEffect(() => {
    if (strategyConfig.strategyName) {
      calculatePreview()
    }
  }, [strategyConfig, capitalAllocation, paperTrading])

  const calculatePreview = async () => {
    try {
      // Simulate preview calculation
      const preview = {
        expectedDailySignals: Math.floor(Math.random() * 5) + 1,
        estimatedRisk: capitalAllocation * 0.1,
        maxDrawdown: capitalAllocation * 0.15,
        capitalRequired: capitalAllocation,
      }
      setDeploymentPreview(preview)
    } catch (err) {
      console.error('[StrategyDeploy] Preview error:', err)
    }
  }

  const steps: DeploymentStep[] = [
    {
      id: 'config',
      title: 'Configuration Review',
      description: 'Review strategy parameters',
      completed: !!strategyConfig.strategyName,
      component: (
        <div className="step-content">
          <h3>Strategy Configuration</h3>
          <div className="config-review">
            <div className="review-item">
              <span className="review-label">Strategy Name:</span>
              <span className="review-value">{strategyConfig.strategyName || 'Not set'}</span>
            </div>
            {Object.entries(strategyConfig.parameters || {}).map(([key, value]) => (
              <div key={key} className="review-item">
                <span className="review-label">{key.replace(/_/g, ' ')}:</span>
                <span className="review-value">{String(value)}</span>
              </div>
            ))}
          </div>
        </div>
      ),
    },
    {
      id: 'risk',
      title: 'Risk Review',
      description: 'Review and configure risk limits',
      completed: false,
      component: (
        <div className="step-content">
          <h3>Risk Limits</h3>
          <div className="risk-config">
            <div className="config-field">
              <label>Max Position Size (% of capital)</label>
              <input type="number" defaultValue="10" min="1" max="100" />
            </div>
            <div className="config-field">
              <label>Max Drawdown (%)</label>
              <input type="number" defaultValue="15" min="1" max="50" />
            </div>
            <div className="config-field">
              <label>Max Daily Loss ($)</label>
              <input type="number" defaultValue={capitalAllocation * 0.1} min="0" />
            </div>
          </div>
        </div>
      ),
    },
    {
      id: 'capital',
      title: 'Capital Allocation',
      description: 'Allocate capital for this strategy',
      completed: false,
      component: (
        <div className="step-content">
          <h3>Capital Allocation</h3>
          <div className="capital-config">
            <div className="config-field">
              <label>Allocated Capital ($)</label>
              <input
                type="number"
                value={capitalAllocation}
                onChange={e => setCapitalAllocation(parseFloat(e.target.value) || 0)}
                min="0"
                step="100"
              />
            </div>
            <div className="config-field">
              <label>
                <input
                  type="checkbox"
                  checked={paperTrading}
                  onChange={e => setPaperTrading(e.target.checked)}
                />
                Paper Trading Mode
              </label>
            </div>
          </div>
        </div>
      ),
    },
    {
      id: 'preview',
      title: 'Deployment Preview',
      description: 'Review deployment impact',
      completed: false,
      component: (
        <div className="step-content">
          <h3>Deployment Preview</h3>
          {deploymentPreview && (
            <div className="preview-metrics">
              <MetricCard
                title="Expected Signals/Day"
                value={deploymentPreview.expectedDailySignals}
                icon="📡"
                color="info"
              />
              <MetricCard
                title="Estimated Risk"
                value={`$${deploymentPreview.estimatedRisk.toFixed(2)}`}
                icon="⚠️"
                color="warning"
              />
              <MetricCard
                title="Max Drawdown"
                value={`$${deploymentPreview.maxDrawdown.toFixed(2)}`}
                icon="📉"
                color="danger"
              />
              <MetricCard
                title="Capital Required"
                value={`$${deploymentPreview.capitalRequired.toLocaleString()}`}
                icon="💰"
                color="primary"
              />
            </div>
          )}
        </div>
      ),
    },
  ]

  const handleNext = () => {
    if (currentStep < steps.length - 1) {
      setCurrentStep(currentStep + 1)
    }
  }

  const handleBack = () => {
    if (currentStep > 0) {
      setCurrentStep(currentStep - 1)
    }
  }

  const handleDeploy = async () => {
    try {
      // In real implementation, this would call the deployment API
      alert('Strategy deployed successfully! (This would integrate with backend)')
      navigate('/strategy-management')
    } catch (err) {
      console.error('[StrategyDeploy] Deploy error:', err)
      alert('Deployment failed')
    }
  }

  return (
    <div className="strategy-deploy">
      <div className="deploy-header">
        <h1>Deploy Strategy</h1>
        <p className="deploy-subtitle">Step-by-step deployment wizard</p>
      </div>

      {/* Progress Steps */}
      <div className="deploy-steps">
        {steps.map((step, idx) => (
          <div key={step.id} className={`step-indicator ${idx === currentStep ? 'active' : ''} ${step.completed ? 'completed' : ''}`}>
            <div className="step-number">{idx + 1}</div>
            <div className="step-info">
              <div className="step-title">{step.title}</div>
              <div className="step-description">{step.description}</div>
            </div>
          </div>
        ))}
      </div>

      {/* Current Step Content */}
      <div className="deploy-content">
        <div className="step-panel">
          {steps[currentStep].component}
        </div>

        {/* Navigation */}
        <div className="deploy-navigation">
          <button
            className="btn-secondary"
            onClick={handleBack}
            disabled={currentStep === 0}
          >
            Back
          </button>
          {currentStep < steps.length - 1 ? (
            <button className="btn-primary" onClick={handleNext}>
              Next
            </button>
          ) : (
            <button className="btn-primary" onClick={handleDeploy}>
              Deploy Strategy
            </button>
          )}
        </div>
      </div>
    </div>
  )
}