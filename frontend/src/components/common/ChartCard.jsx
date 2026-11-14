import React from 'react'
import DataBadge from './DataBadge'

export default function ChartCard({
  title,
  subtitle,
  classification,
  actions,
  heightClass = 'h-72',
  children,
  footer,
}) {
  return (
    <div className="glass-panel glass-panel-interactive p-6 flex flex-col justify-between space-y-5">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <div className="flex items-center gap-2.5 flex-wrap">
            <h3 className="text-base font-semibold tracking-tight theme-text-primary">
              {title}
            </h3>
            {classification && <DataBadge type={classification} size="xs" />}
          </div>
          {subtitle && (
            <p className="text-xs theme-text-secondary mt-1 leading-relaxed">
              {subtitle}
            </p>
          )}
        </div>
        {actions && (
          <div className="flex items-center gap-2 shrink-0">{actions}</div>
        )}
      </div>

      <div className={`w-full ${heightClass}`}>{children}</div>

      {footer && (
        <div className="pt-4 border-t theme-divider text-xs theme-text-secondary">
          {footer}
        </div>
      )}
    </div>
  )
}
