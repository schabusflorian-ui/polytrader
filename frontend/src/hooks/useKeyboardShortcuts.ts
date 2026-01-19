import { useEffect } from 'react'

interface KeyboardShortcut {
  key: string
  ctrlKey?: boolean
  shiftKey?: boolean
  altKey?: boolean
  metaKey?: boolean
  action: () => void
  description: string
}

const SHORTCUTS: Record<string, KeyboardShortcut> = {
  'ctrl+d': {
    key: 'd',
    ctrlKey: true,
    action: () => window.location.href = '/',
    description: 'Go to Dashboard',
  },
  'ctrl+p': {
    key: 'p',
    ctrlKey: true,
    action: () => window.location.href = '/positions',
    description: 'Go to Positions',
  },
  'ctrl+r': {
    key: 'r',
    ctrlKey: true,
    action: () => window.location.href = '/risk',
    description: 'Go to Risk Management',
  },
  'ctrl+m': {
    key: 'm',
    ctrlKey: true,
    action: () => window.location.href = '/data',
    description: 'Go to Markets',
  },
  'ctrl+i': {
    key: 'i',
    ctrlKey: true,
    action: () => window.location.href = '/intelligence',
    description: 'Go to Intelligence',
  },
  'ctrl+t': {
    key: 't',
    ctrlKey: true,
    action: () => window.location.href = '/trade-decision',
    description: 'Open Trade Decision',
  },
  'ctrl+a': {
    key: 'a',
    ctrlKey: true,
    action: () => window.location.href = '/alerts',
    description: 'Go to Alerts',
  },
}

export function useKeyboardShortcuts(customShortcuts?: Record<string, KeyboardShortcut>) {
  useEffect(() => {
    const shortcuts = { ...SHORTCUTS, ...(customShortcuts || {}) }

    function handleKeyDown(event: KeyboardEvent) {
      // Don't trigger shortcuts when typing in inputs
      const target = event.target as HTMLElement
      if (target.tagName === 'INPUT' || target.tagName === 'TEXTAREA' || target.tagName === 'SELECT') {
        return
      }

      // Build shortcut key
      const parts: string[] = []
      if (event.ctrlKey || event.metaKey) parts.push('ctrl')
      if (event.shiftKey) parts.push('shift')
      if (event.altKey) parts.push('alt')
      parts.push(event.key.toLowerCase())
      const shortcutKey = parts.join('+')

      const shortcut = shortcuts[shortcutKey]
      if (shortcut) {
        event.preventDefault()
        shortcut.action()
      }

      // Special case: Escape key
      if (event.key === 'Escape') {
        // Close modals, panels, etc.
        const closeButtons = document.querySelectorAll('[data-close], .modal-close, .panel-close')
        closeButtons.forEach(button => (button as HTMLElement).click())
      }

      // Special case: ? key to show help
      if (event.key === '?' && !event.ctrlKey && !event.shiftKey && !event.altKey) {
        event.preventDefault()
        showKeyboardShortcutsHelp(shortcuts)
      }
    }

    window.addEventListener('keydown', handleKeyDown)

    return () => {
      window.removeEventListener('keydown', handleKeyDown)
    }
  }, [customShortcuts])

  return SHORTCUTS
}

function showKeyboardShortcutsHelp(shortcuts: Record<string, KeyboardShortcut>) {
  // Create help modal
  const existingModal = document.getElementById('keyboard-shortcuts-modal')
  if (existingModal) {
    existingModal.remove()
    return
  }

  const modal = document.createElement('div')
  modal.id = 'keyboard-shortcuts-modal'
  modal.style.cssText = `
    position: fixed;
    top: 0;
    left: 0;
    width: 100%;
    height: 100%;
    background: rgba(0,0,0,0.5);
    display: flex;
    align-items: center;
    justify-content: center;
    z-index: 10000;
  `

  const content = document.createElement('div')
  content.style.cssText = `
    background: white;
    padding: 2rem;
    border-radius: 8px;
    max-width: 500px;
    max-height: 80vh;
    overflow-y: auto;
    box-shadow: 0 4px 16px rgba(0,0,0,0.2);
  `

  let html = `
    <h2 style="margin-top: 0; margin-bottom: 1.5rem; color: #0066cc;">Keyboard Shortcuts</h2>
    <table style="width: 100%; border-collapse: collapse;">
      <thead>
        <tr style="border-bottom: 2px solid #e0e0e0;">
          <th style="text-align: left; padding: 0.5rem; font-weight: 600;">Shortcut</th>
          <th style="text-align: left; padding: 0.5rem; font-weight: 600;">Action</th>
        </tr>
      </thead>
      <tbody>
  `

  Object.entries(shortcuts).forEach(([key, shortcut]) => {
    const displayKey = key
      .split('+')
      .map(k => k.charAt(0).toUpperCase() + k.slice(1))
      .join(' + ')
    html += `
      <tr style="border-bottom: 1px solid #e0e0e0;">
        <td style="padding: 0.75rem; font-family: monospace; background: #f5f5f5; border-radius: 4px;">
          ${displayKey}
        </td>
        <td style="padding: 0.75rem;">${shortcut.description}</td>
      </tr>
    `
  })

  html += `
        <tr style="border-bottom: 1px solid #e0e0e0;">
          <td style="padding: 0.75rem; font-family: monospace; background: #f5f5f5; border-radius: 4px;">
            Esc
          </td>
          <td style="padding: 0.75rem;">Close modals/panels</td>
        </tr>
        <tr>
          <td style="padding: 0.75rem; font-family: monospace; background: #f5f5f5; border-radius: 4px;">
            ?
          </td>
          <td style="padding: 0.75rem;">Show this help</td>
        </tr>
      </tbody>
    </table>
    <button 
      onclick="this.closest('#keyboard-shortcuts-modal').remove()"
      style="
        margin-top: 1.5rem;
        padding: 0.625rem 1.25rem;
        background: #0066cc;
        color: white;
        border: none;
        border-radius: 4px;
        cursor: pointer;
        font-size: 0.875rem;
        font-weight: 500;
        width: 100%;
      "
    >
      Close
    </button>
  `

  content.innerHTML = html
  modal.appendChild(content)

  modal.addEventListener('click', (e) => {
    if (e.target === modal) {
      modal.remove()
    }
  })

  document.body.appendChild(modal)
}

export default useKeyboardShortcuts
