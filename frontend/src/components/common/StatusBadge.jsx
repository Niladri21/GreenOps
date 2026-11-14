import React from 'react'
import { CheckCircle2, AlertTriangle, XCircle, Clock } from 'lucide-react'

export default function StatusBadge({ status = 'online' }) {
  const normalized = String(status).toLowerCase()

  const config = {
    online: {
      classes: 'theme-emerald-badge',
      icon: CheckCircle2,
      label: 'Online',
    },
    success: {
      classes: 'theme-emerald-badge',
      icon: CheckCircle2,
      label: 'Success',
    },
    approved: {
      classes: 'theme-emerald-badge',
      icon: CheckCircle2,
      label: 'Approved',
    },
    degraded: {
      classes:
        'bg-amber-500/12 text-amber-800 dark:text-amber-300 border-amber-500/25',
      icon: AlertTriangle,
      label: 'Degraded',
    },
    warning: {
      classes:
        'bg-amber-500/12 text-amber-800 dark:text-amber-300 border-amber-500/25',
      icon: AlertTriangle,
      label: 'Warning',
    },
    pending: {
      classes: 'glass-pill theme-text-secondary',
      icon: Clock,
      label: 'Pending',
    },
    'pending review': {
      classes: 'glass-pill theme-text-secondary',
      icon: Clock,
      label: 'Pending Review',
    },
    offline: {
      classes:
        'bg-red-500/12 text-red-800 dark:text-red-300 border-red-500/25',
      icon: XCircle,
      label: 'Offline',
    },
    idle: {
      classes: 'glass-pill theme-text-muted',
      icon: Clock,
      label: 'Idle',
    },
  }[normalized] || {
    classes: 'glass-pill theme-text-secondary',
    icon: Clock,
    label: status,
  }

  const Icon = config.icon

  return (
    <span
      className={`inline-flex items-center gap-1.5 px-2.5 py-1 rounded-full text-xs font-medium border ${config.classes}`}
    >
      <Icon className="w-3.5 h-3.5 shrink-0" />
      <span>{config.label}</span>
    </span>
  )
}
