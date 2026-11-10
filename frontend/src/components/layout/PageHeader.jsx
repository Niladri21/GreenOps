import React from 'react'

export default function PageHeader({ title, description, actions, children }) {
  return (
    <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4 pb-4 border-b border-slate-800">
      <div>
        <h2 className="text-xl font-bold tracking-tight text-white">{title}</h2>
        {description && <p className="text-xs text-slate-400 mt-1">{description}</p>}
      </div>
      {(actions || children) && (
        <div className="flex items-center gap-2 shrink-0">
          {actions}
          {children}
        </div>
      )}
    </div>
  )
}

