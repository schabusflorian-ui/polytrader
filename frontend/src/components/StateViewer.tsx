import React, { useState } from 'react'

interface StateViewerProps {
  stateData: Record<string, any>
  editable?: boolean
  onSave?: (data: Record<string, any>) => void
}

export default function StateViewer({ stateData, editable = false, onSave }: StateViewerProps) {
  const [editMode, setEditMode] = useState(false)
  const [editedData, setEditedData] = useState(JSON.stringify(stateData, null, 2))
  const [error, setError] = useState<string | null>(null)

  const handleSave = () => {
    try {
      const parsed = JSON.parse(editedData)
      setError(null)
      if (onSave) {
        onSave(parsed)
      }
      setEditMode(false)
    } catch (err) {
      setError('Invalid JSON: ' + (err instanceof Error ? err.message : 'Unknown error'))
    }
  }

  const handleCancel = () => {
    setEditedData(JSON.stringify(stateData, null, 2))
    setEditMode(false)
    setError(null)
  }

  if (editMode) {
    return (
      <div>
        <div style={{ display: 'flex', justifyContent: 'space-between', marginBottom: '0.5rem' }}>
          <h4>Edit State Data</h4>
          <div>
            <button className="button" onClick={handleCancel} style={{ marginRight: '0.5rem' }}>
              Cancel
            </button>
            <button className="button button-primary" onClick={handleSave}>
              Save
            </button>
          </div>
        </div>
        {error && <div className="error" style={{ marginBottom: '0.5rem' }}>{error}</div>}
        <textarea
          value={editedData}
          onChange={(e) => setEditedData(e.target.value)}
          style={{
            width: '100%',
            minHeight: '300px',
            fontFamily: 'monospace',
            fontSize: '0.875rem',
            padding: '0.5rem',
            border: '1px solid var(--border-color)',
            borderRadius: '4px',
          }}
        />
      </div>
    )
  }

  return (
    <div>
      <div style={{ display: 'flex', justifyContent: 'space-between', marginBottom: '0.5rem' }}>
        <h4>State Data</h4>
        {editable && (
          <button className="button" onClick={() => setEditMode(true)}>
            Edit
          </button>
        )}
      </div>
      <pre
        style={{
          background: '#f5f5f5',
          padding: '1rem',
          borderRadius: '4px',
          overflow: 'auto',
          fontSize: '0.875rem',
          maxHeight: '400px',
        }}
      >
        {JSON.stringify(stateData, null, 2)}
      </pre>
    </div>
  )
}
