import { Link, useLocation } from 'react-router-dom'
import { useState, useEffect } from 'react'
import { api } from '../services/api'
import AlertPanel from './AlertPanel'
import PreferencesPanel from './preferences/PreferencesPanel'
import './Navigation.css'

interface NavItem {
  path: string
  label: string
  submenu?: NavItem[]
}

interface NavSection {
  label: string
  items: NavItem[]
}

const NAVIGATION_STRUCTURE: Record<string, NavSection> = {
  main: {
    label: 'Main',
    items: [
      { path: '/', label: 'Dashboard' },
    ]
  },
  trading: {
    label: 'Trading',
    items: [
      { path: '/data', label: 'Markets' },
      { path: '/intelligence', label: 'Intelligence' },
      { path: '/strategies', label: 'Strategies' },
      { path: '/testing', label: 'Testing' },
    ]
  },
  portfolio: {
    label: 'Portfolio',
    items: [
      { path: '/portfolio', label: 'Overview' },
      { path: '/positions', label: 'Positions' },
      { path: '/trade-journal', label: 'Trades' },
      { path: '/risk', label: 'Risk' },
    ]
  },
  strategyManagement: {
    label: 'Strategy Management',
    items: [
      { path: '/strategy-management', label: 'Portfolio View' },
      { path: '/strategy-management/control', label: 'Control Panel' },
    ]
  },
  analytics: {
    label: 'Analytics',
    items: [
      {
        path: '/performance',
        label: 'Performance',
        submenu: [
          { path: '/analytics/bet-performance', label: 'Bet Results' },
          { path: '/analytics/strategy-pnl', label: 'Strategy P&L' },
          { path: '/analytics/clv', label: 'CLV' },
          { path: '/analytics/calibration', label: 'Calibration' },
        ]
      },
      {
        path: '/analytics/strategies',
        label: 'Strategies',
        submenu: [
          { path: '/analytics/strategy-validation', label: 'IC Analysis' },
          { path: '/analytics/backtest', label: 'Backtests' },
          { path: '/strategy-comparison', label: 'Comparison' },
        ]
      },
      {
        path: '/analytics/markets',
        label: 'Markets',
        submenu: [
          { path: '/analytics/factors', label: 'Factors' },
          { path: '/analytics/orderbook', label: 'Orderbook' },
          { path: '/analytics/correlation', label: 'Correlation' },
        ]
      },
      {
        path: '/analytics/advanced',
        label: 'Advanced',
        submenu: [
          { path: '/analytics/signals', label: 'Signal Quality' },
          { path: '/analytics/kelly', label: 'Kelly Optimizer' },
          { path: '/analytics/regime', label: 'Regime Detection' },
          { path: '/analytics/signal-evaluation', label: 'Signal Eval' },
          { path: '/analytics/portfolio-monitor', label: 'Live Portfolio' },
        ]
      },
    ]
  },
  system: {
    label: 'System',
    items: [
      { path: '/alerts', label: 'Alerts' },
      { path: '/accounts', label: 'Accounts' },
      { path: '/strategy-state', label: 'State' },
    ]
  }
}

export default function Navigation() {
  const location = useLocation()
  const [alertCount, setAlertCount] = useState(0)
  const [showAlertPanel, setShowAlertPanel] = useState(false)
  const [showPreferences, setShowPreferences] = useState(false)
  const [expandedSection, setExpandedSection] = useState<string | null>('analytics')
  const [expandedSubmenu, setExpandedSubmenu] = useState<string | null>(null)

  useEffect(() => {
    async function loadAlertCount() {
      try {
        const summary = await api.getAlertsSummary()
        setAlertCount(summary.total || 0)
      } catch (err) {
        // Silently fail
      }
    }
    loadAlertCount()
    const interval = setInterval(loadAlertCount, 10000)
    return () => clearInterval(interval)
  }, [])

  const isActive = (path: string) => {
    if (path === '/') return location.pathname === '/'
    return location.pathname.startsWith(path)
  }

  const toggleSection = (sectionKey: string) => {
    setExpandedSection(expandedSection === sectionKey ? null : sectionKey)
  }

  const toggleSubmenu = (itemPath: string) => {
    setExpandedSubmenu(expandedSubmenu === itemPath ? null : itemPath)
  }

  return (
    <>
      <nav className="nav-new">
        {/* Main Dashboard Link */}
        <Link to="/" className={`nav-link ${isActive('/') && location.pathname === '/' ? 'active' : ''}`}>
          Dashboard
        </Link>

        {/* Navigation Sections */}
        {Object.entries(NAVIGATION_STRUCTURE).filter(([key]) => key !== 'main').map(([sectionKey, section]) => (
          <div key={sectionKey} className="nav-section">
            <button 
              className={`nav-section-toggle ${expandedSection === sectionKey ? 'expanded' : ''}`}
              onClick={() => toggleSection(sectionKey)}
            >
              {section.label}
              <span className="nav-arrow">{expandedSection === sectionKey ? '▼' : '▶'}</span>
            </button>
            
            {expandedSection === sectionKey && (
              <div className="nav-submenu">
                {section.items.map(item => (
                  <div key={item.path} className="nav-submenu-item">
                    {item.submenu ? (
                      <>
                        <button
                          className={`nav-submenu-toggle ${expandedSubmenu === item.path ? 'expanded' : ''}`}
                          onClick={() => toggleSubmenu(item.path)}
                        >
                          {item.label}
                          <span className="nav-arrow-small">{expandedSubmenu === item.path ? '▼' : '▶'}</span>
                        </button>
                        {expandedSubmenu === item.path && (
                          <div className="nav-submenu-nested">
                            {item.submenu.map(subItem => (
                              <Link
                                key={subItem.path}
                                to={subItem.path}
                                className={`nav-link-nested ${isActive(subItem.path) ? 'active' : ''}`}
                              >
                                {subItem.label}
                              </Link>
                            ))}
                          </div>
                        )}
                      </>
                    ) : (
                      <Link
                        to={item.path}
                        className={`nav-link-sub ${isActive(item.path) ? 'active' : ''}`}
                      >
                        {item.label}
                      </Link>
                    )}
                  </div>
                ))}
              </div>
            )}
          </div>
        ))}

        {/* Alerts with Badge */}
        <Link
          to="/alerts"
          className={`nav-link ${isActive('/alerts') ? 'active' : ''}`}
          style={{ position: 'relative' }}
        >
          Alerts
          {alertCount > 0 && (
            <span className="alert-badge">
              {alertCount}
            </span>
          )}
        </Link>

        {/* Preferences */}
        <button
          className="nav-link"
          onClick={() => setShowPreferences(true)}
          style={{ marginLeft: 'auto' }}
        >
          ⚙️ Settings
        </button>
      </nav>
      
      {showAlertPanel && <AlertPanel onClose={() => setShowAlertPanel(false)} />}
      {showPreferences && <PreferencesPanel onClose={() => setShowPreferences(false)} />}
    </>
  )
}
