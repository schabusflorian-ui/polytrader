import React, { useEffect, useState } from 'react'
import { api } from '../services/api'
import { StrategyState as StrategyStateType, SaveStateRequest } from '../types/strategy-state'
import DataTable from '../components/DataTable'
import StateViewer from '../components/StateViewer'

export default function StrategyState() {
  const [states, setStates] = useState<StrategyStateType[]>([])
  const [selectedState, setSelectedState] = useState<StrategyStateType | null>(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)
  const [filterStrategy, setFilterStrategy] = useState<string>('')
  const [strategies, setStrategies] = useState<string[]>([])

  useEffect(() => {
    loadStates()
    loadStrategies()
  }, [filterStrategy])

  async function loadStrategies() {
    try {
      const strategyList = await api.getStrategies()
      setStrategies(strategyList.map((s: any) => s.name))
    } catch (err) {
      // Silently fail
    }
  }

  async function loadStates() {
    try {
      setLoading(true)
      const data = await api.listStrategyStates(filterStrategy || undefined)
      setStates(data)
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to load strategy states')
    } finally {
      setLoading(false)
    }
  }

  async function handleSaveState(newData: Record<string, any>) {
    if (!selectedState) return

    try {
      const request: SaveStateRequest = {
        strategy_version: selectedState.strategy_version,
        state_data: newData,
        state_version: selectedState.state_version,
      }
      const updated = await api.saveStrategyState(selectedState.strategy_name, request)
      setSelectedState(updated)
      loadStates()
      alert('State saved successfully')
    } catch (err) {
      alert(`Failed to save state: ${err instanceof Error ? err.message : 'Unknown error'}`)
    }
  }

  async function handleDeleteState(strategyName: string, version: string) {
    if (!confirm(`Delete state for ${strategyName} version ${version}?`)) return

    try {
      await api.deleteStrategyState(strategyName, version)
      if (selectedState && selectedState.strategy_name === strategyName && selectedState.strategy_version === version) {
        setSelectedState(null)
      }
      loadStates()
    } catch (err) {
      alert(`Failed to delete state: ${err instanceof Error ? err.message : 'Unknown error'}`)
    }
  }

  const columns = [
    { key: 'strategy_name', label: 'Strategy' },
    { key: 'strategy_version', label: 'Version' },
    { key: 'state_version', label: 'State Version' },
    {
      key: 'updated_at',
      label: 'Updated',
      render: (item: StrategyStateType) => new Date(item.updated_at).toLocaleString(),
    },
    {
      key: 'actions',
      label: 'Actions',
      render: (item: StrategyStateType) => (
        <div style={{ display: 'flex', gap: '0.5rem' }}>
          <button className="button" onClick={() => setSelectedState(item)}>
            View
          </button>
          <button
            className="button"
            onClick={() => handleDeleteState(item.strategy_name, item.strategy_version)}
            style={{ background: '#ef4444', color: 'white' }}
          >
            Delete
          </button>
        </div>
      ),
    },
  ]

  // Group states by strategy for version history
  const statesByStrategy = states.reduce((acc, state) => {
    if (!acc[state.strategy_name]) {
      acc[state.strategy_name] = []
    }
    acc[state.strategy_name].push(state)
    return acc
  }, {} as Record<string, StrategyStateType[]>)

  return (
    <div>
      <h1>Strategy State Management</h1>

      <div className="card" style={{ marginBottom: '1rem' }}>
        <h2>Filters</h2>
        <div className="form-group">
          <label>Strategy</label>
          <select value={filterStrategy} onChange={(e) => setFilterStrategy(e.target.value)}>
            <option value="">All Strategies</option>
            {strategies.map((s) => (
              <option key={s} value={s}>
                {s}
              </option>
            ))}
          </select>
        </div>
      </div>

      {selectedState ? (
        <div>
          <button className="button" onClick={() => setSelectedState(null)} style={{ marginBottom: '1rem' }}>
            ← Back to List
          </button>

          <div className="card">
            <h2>
              State: {selectedState.strategy_name} v{selectedState.strategy_version}
            </h2>

            <div style={{ marginBottom: '1rem', padding: '1rem', background: '#f5f5f5', borderRadius: '4px' }}>
              <div style={{ display: 'grid', gridTemplateColumns: 'repeat(2, 1fr)', gap: '1rem' }}>
                <div>
                  <div style={{ fontSize: '0.875rem', color: '#666' }}>Strategy</div>
                  <div style={{ fontWeight: 600 }}>{selectedState.strategy_name}</div>
                </div>
                <div>
                  <div style={{ fontSize: '0.875rem', color: '#666' }}>Strategy Version</div>
                  <div style={{ fontWeight: 600 }}>{selectedState.strategy_version}</div>
                </div>
                <div>
                  <div style={{ fontSize: '0.875rem', color: '#666' }}>State Version</div>
                  <div style={{ fontWeight: 600 }}>{selectedState.state_version}</div>
                </div>
                <div>
                  <div style={{ fontSize: '0.875rem', color: '#666' }}>Last Updated</div>
                  <div style={{ fontWeight: 600 }}>{new Date(selectedState.updated_at).toLocaleString()}</div>
                </div>
              </div>
            </div>

            <StateViewer
              stateData={selectedState.state_data}
              editable={true}
              onSave={handleSaveState}
            />

            {statesByStrategy[selectedState.strategy_name]?.length > 1 && (
              <div style={{ marginTop: '2rem' }}>
                <h3>Version History</h3>
                <DataTable
                  data={statesByStrategy[selectedState.strategy_name]}
                  columns={columns.filter((c) => c.key !== 'actions')}
                  loading={false}
                />
              </div>
            )}
          </div>
        </div>
      ) : (
        <div className="card">
          <h2>Strategy States</h2>
          <DataTable data={states} columns={columns} loading={loading} />
        </div>
      )}
    </div>
  )
}
