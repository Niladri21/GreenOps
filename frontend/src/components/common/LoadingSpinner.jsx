import React from 'react'

export default function LoadingSpinner({ label = 'Loading metrics...' }) {
  return (
    <div className="flex flex-col items-center justify-center p-8 space-y-3">
      <div className="w-8 h-8 border-2 border-emerald-500/20 border-t-emerald-400 rounded-full animate-spin" />
      {label && <p className="text-xs text-slate-400">{label}</p>}
    </div>
  )
}

