import React from 'react'
import { Link, useLocation } from 'react-router-dom'
import './Breadcrumbs.css'

interface BreadcrumbItem {
  label: string
  path?: string
}

interface BreadcrumbsProps {
  items?: BreadcrumbItem[]
  className?: string
}

export default function Breadcrumbs({ items, className }: BreadcrumbsProps) {
  const location = useLocation()
  
  // Auto-generate breadcrumbs from path if not provided
  const breadcrumbs = items || generateBreadcrumbs(location.pathname)

  return (
    <nav className={`breadcrumbs ${className || ''}`} aria-label="Breadcrumb">
      <ol className="breadcrumbs-list">
        {breadcrumbs.map((item, index) => (
          <li key={index} className="breadcrumb-item">
            {index < breadcrumbs.length - 1 && item.path ? (
              <Link to={item.path} className="breadcrumb-link">
                {item.label}
              </Link>
            ) : (
              <span className="breadcrumb-current">{item.label}</span>
            )}
            {index < breadcrumbs.length - 1 && (
              <span className="breadcrumb-separator">/</span>
            )}
          </li>
        ))}
      </ol>
    </nav>
  )
}

function generateBreadcrumbs(pathname: string): BreadcrumbItem[] {
  const parts = pathname.split('/').filter(Boolean)
  const breadcrumbs: BreadcrumbItem[] = [{ label: 'Home', path: '/' }]

  let currentPath = ''
  parts.forEach((part, index) => {
    currentPath += `/${part}`
    const label = formatLabel(part)
    breadcrumbs.push({
      label,
      path: index < parts.length - 1 ? currentPath : undefined,
    })
  })

  return breadcrumbs
}

function formatLabel(part: string): string {
  // Convert kebab-case to Title Case
  return part
    .split('-')
    .map(word => word.charAt(0).toUpperCase() + word.slice(1))
    .join(' ')
}