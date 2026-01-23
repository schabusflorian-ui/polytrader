import React from 'react'
import { useApp } from '../../contexts/AppContext'
import './WorkspaceSwitcher.css'

export default function WorkspaceSwitcher() {
  const { state, setWorkspace } = useApp()

  return (
    <div className="workspace-switcher">
      <div className="workspace-buttons">
        <button
          className={`workspace-btn ${state.workspace === 'trading' ? 'active' : ''}`}
          onClick={() => setWorkspace('trading')}
        >
          📈 Trading
        </button>
        <button
          className={`workspace-btn ${state.workspace === 'research' ? 'active' : ''}`}
          onClick={() => setWorkspace('research')}
        >
          🔬 Research
        </button>
        <button
          className={`workspace-btn ${state.workspace === 'analysis' ? 'active' : ''}`}
          onClick={() => setWorkspace('analysis')}
        >
          📊 Analysis
        </button>
      </div>
    </div>
  )
}