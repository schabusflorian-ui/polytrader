import React, { useState, useEffect } from 'react'
import './AnnotationSystem.css'

interface Annotation {
  id: string
  entityType: 'strategy' | 'market' | 'trade'
  entityId: string
  text: string
  tags: string[]
  createdAt: Date
}

interface AnnotationSystemProps {
  entityType: 'strategy' | 'market' | 'trade'
  entityId: string
}

export default function AnnotationSystem({ entityType, entityId }: AnnotationSystemProps) {
  const [annotations, setAnnotations] = useState<Annotation[]>([])
  const [newAnnotation, setNewAnnotation] = useState('')
  const [newTags, setNewTags] = useState('')
  const [showForm, setShowForm] = useState(false)

  useEffect(() => {
    loadAnnotations()
  }, [entityType, entityId])

  const loadAnnotations = () => {
    const saved = localStorage.getItem(`annotations_${entityType}_${entityId}`)
    if (saved) {
      setAnnotations(JSON.parse(saved))
    }
  }

  const handleAddAnnotation = () => {
    if (!newAnnotation.trim()) return

    const annotation: Annotation = {
      id: Date.now().toString(),
      entityType,
      entityId,
      text: newAnnotation,
      tags: newTags.split(',').map(t => t.trim()).filter(Boolean),
      createdAt: new Date(),
    }

    const updated = [...annotations, annotation]
    setAnnotations(updated)
    localStorage.setItem(`annotations_${entityType}_${entityId}`, JSON.stringify(updated))
    setNewAnnotation('')
    setNewTags('')
    setShowForm(false)
  }

  const handleDeleteAnnotation = (id: string) => {
    const updated = annotations.filter(a => a.id !== id)
    setAnnotations(updated)
    localStorage.setItem(`annotations_${entityType}_${entityId}`, JSON.stringify(updated))
  }

  return (
    <div className="annotation-system">
      <div className="annotations-header">
        <h3>Annotations</h3>
        <button className="btn-small" onClick={() => setShowForm(!showForm)}>
          {showForm ? 'Cancel' : '+ Add Note'}
        </button>
      </div>

      {showForm && (
        <div className="annotation-form">
          <textarea
            value={newAnnotation}
            onChange={e => setNewAnnotation(e.target.value)}
            placeholder="Enter your note..."
            rows={3}
          />
          <input
            type="text"
            value={newTags}
            onChange={e => setNewTags(e.target.value)}
            placeholder="Tags (comma-separated)"
          />
          <button className="btn-primary" onClick={handleAddAnnotation}>
            Save Note
          </button>
        </div>
      )}

      <div className="annotations-list">
        {annotations.length === 0 ? (
          <div className="empty-state">No annotations yet</div>
        ) : (
          annotations.map(annotation => (
            <div key={annotation.id} className="annotation-item">
              <div className="annotation-content">
                <p>{annotation.text}</p>
                {annotation.tags.length > 0 && (
                  <div className="annotation-tags">
                    {annotation.tags.map((tag, idx) => (
                      <span key={idx} className="tag">{tag}</span>
                    ))}
                  </div>
                )}
                <div className="annotation-meta">
                  {new Date(annotation.createdAt).toLocaleString()}
                </div>
              </div>
              <button
                className="btn-small delete"
                onClick={() => handleDeleteAnnotation(annotation.id)}
              >
                Delete
              </button>
            </div>
          ))
        )}
      </div>
    </div>
  )
}