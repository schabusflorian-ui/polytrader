import React, { useEffect, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { api } from '../services/api'
import MetricCard from '../components/shared/MetricCard'
import './StrategyBuilder.css'

interface StrategyTemplate {
  name: string
  description: string
  category: string
  parameters: Record<string, any>
  tags: string[]
}

const STRATEGY_TEMPLATES: StrategyTemplate[] = [
  {
    name: 'Value-Based Selection',
    description: 'Identifies mispriced markets using value analysis',
    category: 'Value',
    parameters: {
      margin_of_safety: 0.2,
      min_edge_threshold: 0.05,
      min_confidence: 0.7,
    },
    tags: ['value', 'fundamental'],
  },
  {
    name: 'Clear Win Detection',
    description: 'Detects near-certain outcomes with high confidence',
    category: 'Momentum',
    parameters: {
      confidence_threshold: 0.85,
      max_price_threshold: 0.15,
    },
    tags: ['momentum', 'high-confidence'],
  },
  {
    name: 'Mean Reversion',
    description: 'Trades on price reversals from extremes',
    category: 'Mean Reversion',
    parameters: {
      lookback_period: 20,
      std_dev_threshold: 2.0,
      min_reversion_signal: 0.6,
    },
    tags: ['mean-reversion', 'statistical'],
  },
  {
    name: 'Trend Following',
    description: 'Follows price trends using moving averages',
    category: 'Trend',
    parameters: {
      short_period: 5,
      long_period: 20,
      min_trend_strength: 0.6,
    },
    tags: ['trend', 'technical'],
  },
]

export default function StrategyBuilder() {
  const navigate = useNavigate()
  const [strategies, setStrategies] = useState<any[]>([])
  const [selectedTemplate, setSelectedTemplate] = useState<StrategyTemplate | null>(null)
  const [parameters, setParameters] = useState<Record<string, any>>({})
  const [strategyName, setStrategyName] = useState('')
  const [previewResult, setPreviewResult] = useState<any>(null)
  const [loading, setLoading] = useState(false)

  useEffect(() => {
    loadStrategies()
  }, [])

  async function loadStrategies() {
    try {
      const data = await api.getStrategies()
      setStrategies(data)
    } catch (err) {
      console.error('[StrategyBuilder] Load error:', err)
    }
  }

  const handleTemplateSelect = (template: StrategyTemplate) => {
    setSelectedTemplate(template)
    setParameters({ ...template.parameters })
    setStrategyName(template.name.toLowerCase().replace(/\s+/g, '_'))
  }

  const handleParameterChange = (key: string, value: any) => {
    setParameters(prev => ({
      ...prev,
      [key]: typeof value === 'string' ? parseFloat(value) || value : value,
    }))
  }

  const handlePreview = async () => {
    if (!selectedTemplate) return

    setLoading(true)
    try {
      // Simulate preview - in real implementation, this would call a preview API
      setPreviewResult({
        estimated_signals_per_day: Math.floor(Math.random() * 10) + 1,
        expected_win_rate: 0.55 + Math.random() * 0.2,
        risk_level: 'medium',
        capital_required: 1000,
      })
    } catch (err) {
      console.error('[StrategyBuilder] Preview error:', err)
    } finally {
      setLoading(false)
    }
  }

  const handleSave = () => {
    // In real implementation, this would save the strategy configuration
    alert('Strategy configuration saved! (This would integrate with backend)')
  }

  const handleDeploy = () => {
    navigate('/strategy-deploy', {
      state: {
        strategyName,
        parameters,
        template: selectedTemplate,
      },
    })
  }

  return (
    <div className="strategy-builder">
      <div className="builder-header">
        <h1>Strategy Builder</h1>
        <p className="builder-subtitle">Create and configure trading strategies with visual parameter tuning</p>
      </div>

      <div className="builder-grid">
        {/* Left: Template Library */}
        <div className="builder-section">
          <h2>Strategy Templates</h2>
          <div className="templates-grid">
            {STRATEGY_TEMPLATES.map((template, idx) => (
              <div
                key={idx}
                className={`template-card ${selectedTemplate?.name === template.name ? 'selected' : ''}`}
                onClick={() => handleTemplateSelect(template)}
              >
                <div className="template-header">
                  <h3>{template.name}</h3>
                  <span className="template-category">{template.category}</span>
                </div>
                <p className="template-description">{template.description}</p>
                <div className="template-tags">
                  {template.tags.map((tag, i) => (
                    <span key={i} className="tag">{tag}</span>
                  ))}
                </div>
              </div>
            ))}
          </div>
        </div>

        {/* Center: Parameter Configuration */}
        <div className="builder-section">
          <h2>Configuration</h2>
          {selectedTemplate ? (
            <div className="config-panel">
              <div className="config-field">
                <label>Strategy Name</label>
                <input
                  type="text"
                  value={strategyName}
                  onChange={e => setStrategyName(e.target.value)}
                  placeholder="my_strategy"
                />
              </div>

              <div className="parameters-section">
                <h3>Parameters</h3>
                {Object.entries(parameters).map(([key, value]) => (
                  <div key={key} className="parameter-field">
                    <label>
                      {key.replace(/_/g, ' ').replace(/\b\w/g, l => l.toUpperCase())}
                    </label>
                    <input
                      type="number"
                      step="0.01"
                      value={value}
                      onChange={e => handleParameterChange(key, e.target.value)}
                    />
                    <div className="parameter-info">
                      Default: {selectedTemplate.parameters[key]}
                    </div>
                  </div>
                ))}
              </div>

              <div className="config-actions">
                <button className="btn-secondary" onClick={handlePreview} disabled={loading}>
                  {loading ? 'Previewing...' : 'Preview'}
                </button>
                <button className="btn-primary" onClick={handleSave}>
                  Save Configuration
                </button>
                <button className="btn-primary" onClick={handleDeploy}>
                  Deploy Strategy
                </button>
              </div>
            </div>
          ) : (
            <div className="empty-state">
              <p>Select a template to begin configuring your strategy</p>
            </div>
          )}
        </div>

        {/* Right: Live Preview */}
        <div className="builder-section">
          <h2>Live Preview</h2>
          {previewResult ? (
            <div className="preview-panel">
              <div className="preview-metrics">
                <MetricCard
                  title="Est. Signals/Day"
                  value={previewResult.estimated_signals_per_day}
                  icon="📡"
                  color="info"
                />
                <MetricCard
                  title="Expected Win Rate"
                  value={`${(previewResult.expected_win_rate * 100).toFixed(1)}%`}
                  icon="📊"
                  color="success"
                />
                <MetricCard
                  title="Risk Level"
                  value={previewResult.risk_level}
                  icon="⚠️"
                  color="warning"
                />
                <MetricCard
                  title="Capital Required"
                  value={`$${previewResult.capital_required.toLocaleString()}`}
                  icon="💰"
                  color="primary"
                />
              </div>
            </div>
          ) : (
            <div className="empty-state">
              <p>Click "Preview" to see strategy estimates</p>
            </div>
          )}
        </div>
      </div>
    </div>
  )
}