import React, { useEffect, useState } from 'react'
import { api } from '../services/api'
import StrategyStatusBadge from '../components/strategy/StrategyStatusBadge'
import ConfirmationDialog from '../components/strategy/ConfirmationDialog'
import type { ControlActionResponse } from '../types/strategy'
import '../styles/strategy-control-panel.css'

interface StrategyControl {
  strategy_name: string
  enabled: boolean
  status: string
  circuit_breaker_active: boolean
  last_update?: string
  tags: string[]
  description?: string
}

export default function StrategyControlPanel() {
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)
  const [strategies, setStrategies] = useState<StrategyControl[]>([])
  const [selectedStrategy, setSelectedStrategy] = useState<string | null>(null)
  const [actionType, setActionType] = useState<'enable' | 'disable' | 'reset' | null>(null)
  const [actionResult, setActionResult] = useState<ControlActionResponse | null>(null)
  const [disableReason, setDisableReason] = useState('')

  useEffect(() => {
    loadStrategies()
  }, [])

  const loadStrategies = async () => {
    try {
      setLoading(true)
      setError(null)

      const allStrategies = await api.getStrategies()
      
      // Get control status for each strategy
      const statusPromises = allStrategies.map((s: any) =>
        api.getStrategyControlStatus(s.name).catch(() => null)
      )
      const statuses = await Promise.all(statusPromises)

      const controlData = statuses.filter(Boolean) as StrategyControl[]
      setStrategies(controlData)
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to load strategies')
    } finally {
      setLoading(false)
    }
  }

  const handleAction = (strategyName: string, action: 'enable' | 'disable' | 'reset') => {
    setSelectedStrategy(strategyName)
    setActionType(action)
    setDisableReason('')
    setActionResult(null)
  }

  const confirmAction = async () => {
    if (!selectedStrategy || !actionType) return

    try {
      let result: ControlActionResponse

      switch (actionType) {
        case 'enable':
          result = await api.enableStrategy(selectedStrategy)
          break
        case 'disable':
          if (!disableReason.trim()) {
            alert('Please provide a reason for disabling the strategy')
            return
          }
          result = await api.disableStrategy(selectedStrategy, disableReason)
          break
        case 'reset':
          result = await api.resetCircuitBreaker(selectedStrategy)
          break
        default:
          return
      }

      setActionResult(result)
      await loadStrategies()
      
      // Close dialog after 2 seconds
      setTimeout(() => {
        setSelectedStrategy(null)
        setActionType(null)
        setActionResult(null)
      }, 2000)
    } catch (err) {
      alert(err instanceof Error ? err.message : 'Action failed')
    }
  }

  const cancelAction = () => {
    setSelectedStrategy(null)
    setActionType(null)
    setDisableReason('')
    setActionResult(null)
  }

  if (loading) {
    return (
      <div className="control-panel">
        <div className="loading-state">Loading control panel...</div>
      </div>
    )
  }

  return (
    <div className="control-panel">
      <div className="control-panel__header">
        <h1>Strategy Control Panel</h1>
        <button className="refresh-button" onClick={loadStrategies}>
          ↻ Refresh
        </button>
      </div>

      {error && (
        <div className="error-banner">
          <span>⚠ {error}</span>
          <button onClick={loadStrategies}>Retry</button>
        </div>
      )}

      {actionResult && (
        <div className={`action-result ${actionResult.success ? 'success' : 'error'}`}>
          <span>{actionResult.success ? '✓' : '✕'}</span>
          <span>{actionResult.message}</span>
        </div>
      )}

      <div className="control-panel__warning">
        <span>⚠</span>
        <div>
          <strong>Warning:</strong> Control actions affect live trading. Use with caution and always
          provide clear reasons for disabling strategies.
        </div>
      </div>

      <div className="strategy-controls">
        {strategies.length === 0 ? (
          <div className="empty-state">No strategies available</div>
        ) : (
          strategies.map((strategy) => (
            <div key={strategy.strategy_name} className="control-card">
              <div className="control-card__header">
                <div className="control-card__title">
                  <h3>{strategy.strategy_name}</h3>
                  <StrategyStatusBadge status={strategy.status} size="small" />
                </div>
                <div className="control-card__tags">
                  {strategy.tags.map((tag) => (
                    <span key={tag} className="tag">
                      {tag}
                    </span>
                  ))}
                </div>
              </div>

              {strategy.description && (
                <div className="control-card__description">{strategy.description}</div>
              )}

              <div className="control-card__info">
                <div className="info-row">
                  <span className="label">Enabled:</span>
                  <span className={`value ${strategy.enabled ? 'positive' : 'negative'}`}>
                    {strategy.enabled ? 'Yes' : 'No'}
                  </span>
                </div>
                <div className="info-row">
                  <span className="label">Circuit Breaker:</span>
                  <span className={`value ${strategy.circuit_breaker_active ? 'negative' : 'neutral'}`}>
                    {strategy.circuit_breaker_active ? 'Active' : 'Inactive'}
                  </span>
                </div>
                {strategy.last_update && (
                  <div className="info-row">
                    <span className="label">Last Update:</span>
                    <span className="value">
                      {new Date(strategy.last_update).toLocaleString()}
                    </span>
                  </div>
                )}
              </div>

              <div className="control-card__actions">
                {strategy.enabled ? (
                  <button
                    className="control-button control-button--danger"
                    onClick={() => handleAction(strategy.strategy_name, 'disable')}
                  >
                    Disable Strategy
                  </button>
                ) : (
                  <button
                    className="control-button control-button--success"
                    onClick={() => handleAction(strategy.strategy_name, 'enable')}
                  >
                    Enable Strategy
                  </button>
                )}
                {strategy.circuit_breaker_active && (
                  <button
                    className="control-button control-button--warning"
                    onClick={() => handleAction(strategy.strategy_name, 'reset')}
                  >
                    Reset Circuit Breaker
                  </button>
                )}
              </div>
            </div>
          ))
        )}
      </div>

      {/* Confirmation Dialog */}
      {selectedStrategy && actionType === 'enable' && (
        <ConfirmationDialog
          isOpen={true}
          title="Enable Strategy"
          message={`Are you sure you want to enable strategy "${selectedStrategy}"? It will resume generating signals.`}
          confirmText="Enable"
          confirmVariant="primary"
          onConfirm={confirmAction}
          onCancel={cancelAction}
        />
      )}

      {selectedStrategy && actionType === 'disable' && !actionResult && (
        <div className="confirmation-dialog-overlay" onClick={cancelAction}>
          <div className="confirmation-dialog" onClick={(e) => e.stopPropagation()}>
            <div className="confirmation-dialog__header">
              <h3>Disable Strategy</h3>
            </div>
            <div className="confirmation-dialog__body">
              <p>
                You are about to disable strategy "<strong>{selectedStrategy}</strong>". This will
                prevent it from generating new signals.
              </p>
              <div className="input-group">
                <label htmlFor="disable-reason">Reason (required):</label>
                <textarea
                  id="disable-reason"
                  value={disableReason}
                  onChange={(e) => setDisableReason(e.target.value)}
                  placeholder="Enter reason for disabling this strategy..."
                  rows={3}
                  required
                />
              </div>
            </div>
            <div className="confirmation-dialog__footer">
              <button className="confirmation-dialog__button confirmation-dialog__button--cancel" onClick={cancelAction}>
                Cancel
              </button>
              <button
                className="confirmation-dialog__button confirmation-dialog__button--danger"
                onClick={confirmAction}
                disabled={!disableReason.trim()}
              >
                Disable Strategy
              </button>
            </div>
          </div>
        </div>
      )}

      {selectedStrategy && actionType === 'reset' && (
        <ConfirmationDialog
          isOpen={true}
          title="Reset Circuit Breaker"
          message={`Are you sure you want to reset the circuit breaker for "${selectedStrategy}"? Ensure the underlying issue has been resolved.`}
          confirmText="Reset"
          confirmVariant="warning"
          onConfirm={confirmAction}
          onCancel={cancelAction}
        />
      )}
    </div>
  )
}
