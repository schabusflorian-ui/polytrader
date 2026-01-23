import React, { useRef, useState } from 'react'
import './DraggablePanel.css'

interface DraggablePanelProps {
  children: React.ReactNode
  title: string
  defaultWidth?: number
  minWidth?: number
  maxWidth?: number
}

export default function DraggablePanel({
  children,
  title,
  defaultWidth = 300,
  minWidth = 200,
  maxWidth = 800,
}: DraggablePanelProps) {
  const [width, setWidth] = useState(defaultWidth)
  const [isResizing, setIsResizing] = useState(false)
  const panelRef = useRef<HTMLDivElement>(null)

  const handleMouseDown = (e: React.MouseEvent) => {
    e.preventDefault()
    setIsResizing(true)
  }

  React.useEffect(() => {
    const handleMouseMove = (e: MouseEvent) => {
      if (!isResizing || !panelRef.current) return

      const newWidth = e.clientX - panelRef.current.getBoundingClientRect().left
      if (newWidth >= minWidth && newWidth <= maxWidth) {
        setWidth(newWidth)
      }
    }

    const handleMouseUp = () => {
      setIsResizing(false)
    }

    if (isResizing) {
      document.addEventListener('mousemove', handleMouseMove)
      document.addEventListener('mouseup', handleMouseUp)
    }

    return () => {
      document.removeEventListener('mousemove', handleMouseMove)
      document.removeEventListener('mouseup', handleMouseUp)
    }
  }, [isResizing, minWidth, maxWidth])

  return (
    <div
      ref={panelRef}
      className="draggable-panel"
      style={{ width: `${width}px` }}
    >
      <div className="panel-header">
        <h3>{title}</h3>
      </div>
      <div className="panel-content">{children}</div>
      <div
        className="resize-handle"
        onMouseDown={handleMouseDown}
      />
    </div>
  )
}