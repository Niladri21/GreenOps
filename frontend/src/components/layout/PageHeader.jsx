import React from 'react'

export default function PageHeader({ title, description, actions, children }) {
  return (
    <div className="glass-panel px-6 py-5 flex flex-col sm:flex-row sm:items-center justify-between gap-4">
      <div>
        <h2 className="text-lg sm:text-xl font-bold tracking-tight theme-text-primary">
          {title}
        </h2>
        {description && (
          <p className="text-xs theme-text-secondary mt-1 leading-relaxed">
            {description}
          </p>
        )}
      </div>
      {(actions || children) && (
        <div className="flex items-center gap-2 flex-wrap shrink-0">
          {actions}
          {children}
        </div>
      )}
    </div>
  )
}
