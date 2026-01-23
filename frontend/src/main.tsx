import React from 'react'
import ReactDOM from 'react-dom/client'
import App from './App.tsx'
import { AppProvider } from './contexts/AppContext'
import './index.css'

// #region agent log
const logError = (location: string, message: string, data: any) => {
  try {
    fetch('http://127.0.0.1:7242/ingest/213d4ab7-f086-4869-9dc2-f843781e40df', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        sessionId: 'debug-session',
        runId: 'frontend-startup',
        hypothesisId: 'E',
        location,
        message,
        data,
        timestamp: Date.now()
      })
    }).catch(() => {})
  } catch {}
}
// #endregion

// #region agent log
logError('main.tsx:6', 'Starting React app render', { step: 'before_render' })

// Global error handlers
window.addEventListener('error', (event) => {
  logError('main.tsx:error', 'Global error', {
    message: event.message,
    filename: event.filename,
    lineno: event.lineno,
    colno: event.colno,
    error: event.error?.toString(),
    stack: event.error?.stack
  })
})

window.addEventListener('unhandledrejection', (event) => {
  logError('main.tsx:unhandled', 'Unhandled promise rejection', {
    reason: event.reason?.toString(),
    stack: event.reason?.stack
  })
})
// #endregion

try {
  const rootElement = document.getElementById('root')
  if (!rootElement) {
    // #region agent log
    logError('main.tsx:10', 'Root element not found', { error: 'root element missing' })
    // #endregion
    throw new Error('Root element not found')
  }

  // #region agent log
  logError('main.tsx:15', 'Root element found, creating React root', { step: 'root_found' })
  // #endregion

  ReactDOM.createRoot(rootElement).render(
    <React.StrictMode>
      <QueryProvider>
        <AppProvider>
          <App />
        </AppProvider>
      </QueryProvider>
    </React.StrictMode>,
  )

  // #region agent log
  logError('main.tsx:22', 'React app rendered successfully', { step: 'after_render' })
  // #endregion
} catch (error) {
  // #region agent log
  logError('main.tsx:25', 'React app render failed', {
    error: error instanceof Error ? error.message : String(error),
    stack: error instanceof Error ? error.stack : undefined,
    step: 'render_error'
  })
  // #endregion
  console.error('Failed to render app:', error)
}
