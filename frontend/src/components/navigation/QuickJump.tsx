import React, { useState, useEffect, useRef } from 'react'
import { useNavigate } from 'react-router-dom'
import './QuickJump.css'

interface QuickJumpItem {
  path: string
  label: string
  category: string
  keywords: string[]
}

const QUICK_JUMP_ITEMS: QuickJumpItem[] = [
  { path: '/', label: 'Command Center', category: 'Main', keywords: ['dashboard', 'home', 'overview'] },
  { path: '/data', label: 'Markets', category: 'Trading', keywords: ['markets', 'data', 'inspection'] },
  { path: '/intelligence', label: 'Market Intelligence', category: 'Trading', keywords: ['intelligence', 'insights', 'opportunities'] },
  { path: '/strategies', label: 'Strategies', category: 'Trading', keywords: ['strategies', 'validation'] },
  { path: '/testing', label: 'Strategy Testing', category: 'Trading', keywords: ['testing', 'backtest', 'test'] },
  { path: '/portfolio', label: 'Portfolio Overview', category: 'Portfolio', keywords: ['portfolio', 'overview'] },
  { path: '/positions', label: 'Positions', category: 'Portfolio', keywords: ['positions', 'trades'] },
  { path: '/trade-journal', label: 'Trade Journal', category: 'Portfolio', keywords: ['journal', 'trades', 'history'] },
  { path: '/risk', label: 'Risk Management', category: 'Portfolio', keywords: ['risk', 'exposure'] },
  { path: '/strategy-management', label: 'Strategy Portfolio', category: 'Strategy Management', keywords: ['strategy', 'portfolio', 'management'] },
  { path: '/strategy-management/control', label: 'Strategy Control', category: 'Strategy Management', keywords: ['control', 'enable', 'disable'] },
  { path: '/performance', label: 'Performance Monitoring', category: 'Analytics', keywords: ['performance', 'monitoring'] },
  { path: '/analytics/kelly', label: 'Kelly Optimizer', category: 'Analytics', keywords: ['kelly', 'sizing', 'optimizer'] },
  { path: '/analytics/regime', label: 'Market Regime', category: 'Analytics', keywords: ['regime', 'market'] },
  { path: '/analytics/correlation', label: 'Correlation Analysis', category: 'Analytics', keywords: ['correlation', 'analysis'] },
  { path: '/alerts', label: 'Alerts', category: 'System', keywords: ['alerts', 'notifications'] },
]

export default function QuickJump() {
  const [isOpen, setIsOpen] = useState(false)
  const [searchQuery, setSearchQuery] = useState('')
  const [selectedIndex, setSelectedIndex] = useState(0)
  const navigate = useNavigate()
  const inputRef = useRef<HTMLInputElement>(null)
  const resultsRef = useRef<HTMLDivElement>(null)

  useEffect(() => {
    const handleKeyDown = (e: KeyboardEvent) => {
      // Cmd+K or Ctrl+K to open
      if ((e.metaKey || e.ctrlKey) && e.key === 'k') {
        e.preventDefault()
        setIsOpen(true)
      }
      
      // Escape to close
      if (e.key === 'Escape' && isOpen) {
        setIsOpen(false)
        setSearchQuery('')
      }
    }

    window.addEventListener('keydown', handleKeyDown)
    return () => window.removeEventListener('keydown', handleKeyDown)
  }, [isOpen])

  useEffect(() => {
    if (isOpen && inputRef.current) {
      inputRef.current.focus()
    }
  }, [isOpen])

  const filteredItems = searchQuery
    ? QUICK_JUMP_ITEMS.filter(item =>
        item.label.toLowerCase().includes(searchQuery.toLowerCase()) ||
        item.keywords.some(kw => kw.toLowerCase().includes(searchQuery.toLowerCase())) ||
        item.category.toLowerCase().includes(searchQuery.toLowerCase())
      )
    : QUICK_JUMP_ITEMS

  const handleSelect = (path: string) => {
    navigate(path)
    setIsOpen(false)
    setSearchQuery('')
  }

  const handleKeyDown = (e: React.KeyboardEvent) => {
    if (e.key === 'ArrowDown') {
      e.preventDefault()
      setSelectedIndex(prev => Math.min(prev + 1, filteredItems.length - 1))
    } else if (e.key === 'ArrowUp') {
      e.preventDefault()
      setSelectedIndex(prev => Math.max(prev - 1, 0))
    } else if (e.key === 'Enter') {
      e.preventDefault()
      if (filteredItems[selectedIndex]) {
        handleSelect(filteredItems[selectedIndex].path)
      }
    }
  }

  useEffect(() => {
    if (resultsRef.current && selectedIndex >= 0) {
      const selectedElement = resultsRef.current.children[selectedIndex] as HTMLElement
      if (selectedElement) {
        selectedElement.scrollIntoView({ block: 'nearest' })
      }
    }
  }, [selectedIndex, filteredItems])

  if (!isOpen) return null

  return (
    <div className="quick-jump-overlay" onClick={() => setIsOpen(false)}>
      <div className="quick-jump-modal" onClick={e => e.stopPropagation()}>
        <div className="quick-jump-header">
          <input
            ref={inputRef}
            type="text"
            className="quick-jump-input"
            placeholder="Search pages... (Cmd+K)"
            value={searchQuery}
            onChange={e => {
              setSearchQuery(e.target.value)
              setSelectedIndex(0)
            }}
            onKeyDown={handleKeyDown}
          />
        </div>
        <div className="quick-jump-results" ref={resultsRef}>
          {filteredItems.length === 0 ? (
            <div className="quick-jump-empty">No results found</div>
          ) : (
            filteredItems.map((item, index) => (
              <div
                key={item.path}
                className={`quick-jump-item ${index === selectedIndex ? 'selected' : ''}`}
                onClick={() => handleSelect(item.path)}
                onMouseEnter={() => setSelectedIndex(index)}
              >
                <div className="quick-jump-item-label">{item.label}</div>
                <div className="quick-jump-item-category">{item.category}</div>
              </div>
            ))
          )}
        </div>
        <div className="quick-jump-footer">
          <span>↑↓ Navigate</span>
          <span>↵ Select</span>
          <span>Esc Close</span>
        </div>
      </div>
    </div>
  )
}