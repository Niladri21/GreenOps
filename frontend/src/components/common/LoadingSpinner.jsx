import React from 'react'

export default function LoadingSpinner({ label = 'Loading metrics...' }) {
  return (
    <div className="glass-panel flex flex-col items-center justify-center p-12 space-y-3">
      <div className="w-8 h-8 border-2 border-current/15 border-t-[#16845B] dark:border-t-[#34D399] rounded-full animate-spin" />
      {label && (
        <p className="text-xs font-medium theme-text-secondary">{label}</p>
      )}
    </div>
  )
}
