import React from 'react'

export default function GlassCard({
  variant = 'default',
  className = '',
  children,
}) {
  const variants = {
    default: 'glass-panel glass-panel-interactive',
    glass: 'glass-panel-strong glass-panel-interactive',
    muted: 'glass-panel-muted',
    dark: 'glass-panel-dark',
    emerald: 'glass-panel-emerald',
  }

  return (
    <div
      className={`p-6 ${variants[variant] || variants.default} ${className}`}
    >
      {children}
    </div>
  )
}
