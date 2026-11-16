import React from 'react'
import { AlertCircle, RefreshCw } from 'lucide-react'

export default function ErrorMessage({
  title = 'Failed to load telemetry',
  message = 'Unable to connect to the backend service. Please check network connectivity.',
  onRetry,
}) {
  return (
    <div className="glass-panel p-5 border-red-500/30 flex flex-col sm:flex-row sm:items-center justify-between gap-4">
      <div className="flex items-start gap-3">
        <div className="p-2 rounded-xl bg-red-500/15 border border-red-500/30 text-red-700 dark:text-red-300 shrink-0">
          <AlertCircle className="w-5 h-5" />
        </div>
        <div>
          <h4 className="text-sm font-semibold theme-text-primary">{title}</h4>
          <p className="text-xs theme-text-secondary mt-1 leading-relaxed">
            {message}
          </p>
        </div>
      </div>
      {onRetry && (
        <button
          type="button"
          onClick={onRetry}
          className="inline-flex items-center gap-1.5 px-4 py-2 rounded-full bg-[#111312] text-white dark:bg-white dark:text-[#111312] text-xs font-medium transition-colors self-start sm:self-center shrink-0"
        >
          <RefreshCw className="w-3.5 h-3.5" />
          Retry
        </button>
      )}
    </div>
  )
}
