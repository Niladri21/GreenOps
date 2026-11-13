import React from 'react'

export default function StatusBadge({ status = 'online' }) {
  const normalized = status.toLowerCase()

  const config = {
    online: {
      bg: 'bg-emerald-500/10',
      text: 'text-emerald-400',
      border: 'border-emerald-500/20',
      dot: 'bg-emerald-500',
      label: 'Online',
    },
    degraded: {
      bg: 'bg-amber-500/10',
      text: 'text-amber-400',
      border: 'border-amber-500/20',
      dot: 'bg-amber-500',
      label: 'Degraded',
    },
    offline: {
      bg: 'bg-rose-500/10',
      text: 'text-rose-400',
      border: 'border-rose-500/20',
      dot: 'bg-rose-500',
      label: 'Offline',
    },
    idle: {
      bg: 'bg-slate-700/20',
      text: 'text-slate-400',
      border: 'border-slate-700',
      dot: 'bg-slate-400',
      label: 'Idle',
    },
  }[normalized] || {
    bg: 'bg-slate-800',
    text: 'text-slate-400',
    border: 'border-slate-700',
    dot: 'bg-slate-500',
    label: status,
  }

  return (
    <span
      className={`inline-flex items-center gap-1.5 px-2.5 py-1 rounded-full text-xs font-medium border ${config.bg} ${config.text} ${config.border}`}
    >
      <span className={`w-1.5 h-1.5 rounded-full ${config.dot}`} />
      {config.label}
    </span>
  )
}

