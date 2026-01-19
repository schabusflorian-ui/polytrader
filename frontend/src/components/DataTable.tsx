import React from 'react'

interface Column<T> {
  key: string
  label: string
  render?: (item: T) => React.ReactNode
}

interface DataTableProps<T> {
  data: T[]
  columns: Column<T>[]
  loading?: boolean
}

function DataTable<T extends Record<string, any>>({
  data,
  columns,
  loading = false,
}: DataTableProps<T>) {
  if (loading) {
    return <div className="loading">Loading...</div>
  }

  if (data.length === 0) {
    return <div className="loading">No data available</div>
  }

  return (
    <table className="table">
      <thead>
        <tr>
          {columns.map((column) => (
            <th key={column.key}>{column.label}</th>
          ))}
        </tr>
      </thead>
      <tbody>
        {data.map((item, index) => (
          <tr key={index}>
            {columns.map((column) => (
              <td key={column.key}>
                {column.render
                  ? column.render(item)
                  : (item[column.key] as React.ReactNode)}
              </td>
            ))}
          </tr>
        ))}
      </tbody>
    </table>
  )
}

export default DataTable
