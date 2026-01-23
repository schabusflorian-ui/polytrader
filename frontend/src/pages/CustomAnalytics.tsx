import React, { useState } from 'react'
import { LineChart, Line, BarChart, Bar, PieChart, Pie, Cell, XAxis, YAxis, CartesianGrid, Tooltip, ResponsiveContainer } from 'recharts'
import MetricCard from '../components/shared/MetricCard'
import './CustomAnalytics.css'

interface DashboardWidget {
  id: string
  type: 'chart' | 'metric' | 'table'
  title: string
  config: any
}

const DASHBOARD_TEMPLATES = [
  {
    name: 'Trading Overview',
    widgets: [
      { type: 'metric', title: 'Total P&L', config: { metric: 'totalPnl' } },
      { type: 'chart', title: 'Equity Curve', config: { chartType: 'line', dataKey: 'equity' } },
    ],
  },
  {
    name: 'Strategy Performance',
    widgets: [
      { type: 'chart', title: 'Strategy Comparison', config: { chartType: 'bar' } },
      { type: 'metric', title: 'Best Strategy', config: { metric: 'bestStrategy' } },
    ],
  },
]

export default function CustomAnalytics() {
  const [widgets, setWidgets] = useState<DashboardWidget[]>([])
  const [selectedTemplate, setSelectedTemplate] = useState<string | null>(null)
  const [dashboardName, setDashboardName] = useState('')

  const handleAddWidget = (type: DashboardWidget['type']) => {
    const widget: DashboardWidget = {
      id: Date.now().toString(),
      type,
      title: `New ${type}`,
      config: {},
    }
    setWidgets(prev => [...prev, widget])
  }

  const handleLoadTemplate = (templateName: string) => {
    const template = DASHBOARD_TEMPLATES.find(t => t.name === templateName)
    if (template) {
      setWidgets(template.widgets as DashboardWidget[])
      setSelectedTemplate(templateName)
    }
  }

  const handleSaveDashboard = () => {
    if (!dashboardName) {
      alert('Please enter a dashboard name')
      return
    }

    const saved = JSON.parse(localStorage.getItem('saved_dashboards') || '[]')
    saved.push({
      name: dashboardName,
      widgets,
      createdAt: new Date(),
    })
    localStorage.setItem('saved_dashboards', JSON.stringify(saved))
    setDashboardName('')
    alert('Dashboard saved!')
  }

  return (
    <div className="custom-analytics">
      <div className="analytics-header">
        <h1>Custom Analytics Dashboard</h1>
        <p className="analytics-subtitle">Build your own analytics dashboard with custom widgets</p>
      </div>

      <div className="analytics-controls">
        <div className="widget-buttons">
          <button className="btn-primary" onClick={() => handleAddWidget('metric')}>
            Add Metric
          </button>
          <button className="btn-primary" onClick={() => handleAddWidget('chart')}>
            Add Chart
          </button>
          <button className="btn-primary" onClick={() => handleAddWidget('table')}>
            Add Table
          </button>
        </div>

        <div className="template-selector">
          <label>Load Template:</label>
          <select
            value={selectedTemplate || ''}
            onChange={e => e.target.value && handleLoadTemplate(e.target.value)}
          >
            <option value="">Select template...</option>
            {DASHBOARD_TEMPLATES.map(t => (
              <option key={t.name} value={t.name}>{t.name}</option>
            ))}
          </select>
        </div>

        <div className="save-dashboard">
          <input
            type="text"
            placeholder="Dashboard name"
            value={dashboardName}
            onChange={e => setDashboardName(e.target.value)}
          />
          <button className="btn-secondary" onClick={handleSaveDashboard}>
            Save Dashboard
          </button>
        </div>
      </div>

      <div className="dashboard-grid">
        {widgets.map(widget => (
          <div key={widget.id} className="dashboard-widget">
            <div className="widget-header">
              <h3>{widget.title}</h3>
              <button
                className="btn-small"
                onClick={() => setWidgets(prev => prev.filter(w => w.id !== widget.id))}
              >
                Remove
              </button>
            </div>
            <div className="widget-content">
              {widget.type === 'metric' && (
                <MetricCard
                  title={widget.title}
                  value="N/A"
                  icon="📊"
                  color="info"
                />
              )}
              {widget.type === 'chart' && (
                <div className="chart-placeholder">
                  <p>Chart widget - configure in settings</p>
                </div>
              )}
              {widget.type === 'table' && (
                <div className="table-placeholder">
                  <p>Table widget - configure in settings</p>
                </div>
              )}
            </div>
          </div>
        ))}
      </div>

      {widgets.length === 0 && (
        <div className="empty-state">
          <p>Add widgets to build your custom dashboard</p>
          <p className="help-text">Click "Add Metric", "Add Chart", or "Add Table" to get started</p>
        </div>
      )}
    </div>
  )
}