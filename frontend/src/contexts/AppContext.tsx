import React, { createContext, useContext, useState, useEffect, ReactNode } from 'react'
import { websocketService } from '../services/websocket'

interface AppState {
  // Real-time data
  positions: any[]
  orders: any[]
  signals: any[]
  riskMetrics: any
  performance: any
  pnl: any
  
  // System state
  isConnected: boolean
  lastUpdate: Date | null
  
  // UI state
  workspace: 'trading' | 'research' | 'analysis'
  theme: 'light' | 'dark' | 'auto'
}

interface AppContextType {
  state: AppState
  updateState: (updates: Partial<AppState>) => void
  setWorkspace: (workspace: 'trading' | 'research' | 'analysis') => void
  setTheme: (theme: 'light' | 'dark' | 'auto') => void
}

const AppContext = createContext<AppContextType | undefined>(undefined)

export function AppProvider({ children }: { children: ReactNode }) {
  const [state, setState] = useState<AppState>({
    positions: [],
    orders: [],
    signals: [],
    riskMetrics: null,
    performance: null,
    pnl: null,
    isConnected: false,
    lastUpdate: null,
    workspace: 'trading',
    theme: (localStorage.getItem('theme') as 'light' | 'dark' | 'auto') || 'auto',
  })

  // Load saved preferences
  useEffect(() => {
    const savedWorkspace = localStorage.getItem('workspace') as 'trading' | 'research' | 'analysis'
    if (savedWorkspace) {
      setState(prev => ({ ...prev, workspace: savedWorkspace }))
    }
  }, [])

  // Connect WebSocket on mount
  useEffect(() => {
    websocketService.connect()
    
    // Subscribe to all channels
    const unsubPositions = websocketService.subscribe('positions', (msg) => {
      setState(prev => ({ ...prev, positions: msg.data, lastUpdate: new Date() }))
    })
    
    const unsubOrders = websocketService.subscribe('orders', (msg) => {
      setState(prev => ({ ...prev, orders: msg.data, lastUpdate: new Date() }))
    })
    
    const unsubSignals = websocketService.subscribe('signals', (msg) => {
      setState(prev => ({ ...prev, signals: [...prev.signals, msg.data].slice(-100), lastUpdate: new Date() }))
    })
    
    const unsubRisk = websocketService.subscribe('risk', (msg) => {
      setState(prev => ({ ...prev, riskMetrics: msg.data, lastUpdate: new Date() }))
    })
    
    const unsubPnl = websocketService.subscribe('pnl', (msg) => {
      setState(prev => ({ ...prev, pnl: msg.data, lastUpdate: new Date() }))
    })
    
    const unsubPerformance = websocketService.subscribe('performance', (msg) => {
      setState(prev => ({ ...prev, performance: msg.data, lastUpdate: new Date() }))
    })

    // Check connection status
    const checkConnection = setInterval(() => {
      setState(prev => ({ ...prev, isConnected: websocketService.isConnected() }))
    }, 1000)

    return () => {
      unsubPositions()
      unsubOrders()
      unsubSignals()
      unsubRisk()
      unsubPnl()
      unsubPerformance()
      clearInterval(checkConnection)
    }
  }, [])

  const updateState = (updates: Partial<AppState>) => {
    setState(prev => ({ ...prev, ...updates }))
  }

  const setWorkspace = (workspace: 'trading' | 'research' | 'analysis') => {
    localStorage.setItem('workspace', workspace)
    setState(prev => ({ ...prev, workspace }))
  }

  const setTheme = (theme: 'light' | 'dark' | 'auto') => {
    localStorage.setItem('theme', theme)
    setState(prev => ({ ...prev, theme }))
    
    // Apply theme
    if (theme === 'dark') {
      document.documentElement.classList.add('dark')
    } else if (theme === 'light') {
      document.documentElement.classList.remove('dark')
    } else {
      // Auto - use system preference
      if (window.matchMedia('(prefers-color-scheme: dark)').matches) {
        document.documentElement.classList.add('dark')
      } else {
        document.documentElement.classList.remove('dark')
      }
    }
  }

  return (
    <AppContext.Provider value={{ state, updateState, setWorkspace, setTheme }}>
      {children}
    </AppContext.Provider>
  )
}

export function useApp() {
  const context = useContext(AppContext)
  if (!context) {
    throw new Error('useApp must be used within AppProvider')
  }
  return context
}