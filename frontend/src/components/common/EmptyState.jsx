import React from 'react'
import { Inbox } from 'lucide-react'

export default function EmptyState({
  icon: Icon = Inbox,
  title = 'No Data Available',
  description = 'No telemetry or records match the specified filters.',
  actionLabel,
  onAction,
}) {
  return (
    <div className="glass-subpanel flex flex-col items-center justify-center p-10 text-center">
      <div className="p-3.5 rounded-2xl glass-pill theme-text-primary mb-3">
        <Icon className="w-5 h-5" />
      </div>
      <h3 className="text-sm font-semibold theme-text-primary">{title}</h3>
      <p className="text-xs theme-text-secondary max-w-md mt-1.5 leading-relaxed">
        {description}
      </p>
      {actionLabel && onAction && (
        <button
          type="button"
          onClick={onAction}
          className="mt-4 px-4 py-2 rounded-full bg-[#111312] text-white dark:bg-white dark:text-[#111312] text-xs font-medium transition-colors"
        >
          {actionLabel}
        </button>
      )}
    </div>
  )
}
