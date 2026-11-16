import React from 'react'
import { ArrowUpRight, ArrowDownRight } from 'lucide-react'
import DataBadge from './DataBadge'

const ICON_VARIANTS = {
  emerald: 'theme-emerald-badge',
  green: 'theme-emerald-badge',
  monochrome: 'glass-subpanel theme-text-primary',
  dark: 'bg-white/10 text-white border-white/15',
  warning:
    'bg-amber-500/15 text-amber-800 dark:text-amber-300 border-amber-500/25',
  red: 'bg-red-500/15 text-red-700 dark:text-red-300 border-red-500/25',
  blue: 'glass-subpanel theme-text-primary',
  purple: 'glass-subpanel theme-text-primary',
  orange: 'theme-emerald-badge',
}

export default function MetricCard({
  title,
  value,
  unit,
  description,
  subtext,
  icon: Icon,
  color = 'monochrome',
  variant = 'light',
  classification,
  trend,
  trendPositive,
}) {
  const isDarkSurface = variant === 'dark'
  const secondaryText = description || subtext

  const iconStyle = isDarkSurface
    ? 'bg-white/10 text-white border-white/15'
    : ICON_VARIANTS[color] || ICON_VARIANTS.monochrome

  return (
    <div
      className={`p-6 flex flex-col justify-between ${
        isDarkSurface
          ? 'glass-panel-dark'
          : 'glass-panel glass-panel-interactive'
      }`}
    >
      <div className="flex items-start justify-between gap-3">
        <span
          className={`text-xs font-medium tracking-wide ${
            isDarkSurface ? 'text-white/70' : 'theme-text-secondary'
          }`}
        >
          {title}
        </span>

        {Icon && (
          <div className={`p-2.5 rounded-2xl border shrink-0 ${iconStyle}`}>
            <Icon className="w-4 h-4" />
          </div>
        )}
      </div>

      <div className="mt-4 space-y-1">
        <div className="flex items-baseline gap-1.5 flex-wrap">
          <span
            className={`text-3xl font-bold tracking-tight ${
              isDarkSurface ? 'text-white' : 'theme-text-primary'
            }`}
          >
            {value}
          </span>
          {unit && (
            <span
              className={`text-sm font-medium ${
                isDarkSurface ? 'text-white/65' : 'theme-text-secondary'
              }`}
            >
              {unit}
            </span>
          )}
        </div>

        {secondaryText && (
          <p
            className={`text-xs leading-relaxed ${
              isDarkSurface ? 'text-white/65' : 'theme-text-secondary'
            }`}
          >
            {secondaryText}
          </p>
        )}
      </div>

      {(classification || trend) && (
        <div
          className={`pt-3.5 mt-4 border-t flex items-center justify-between gap-2 flex-wrap ${
            isDarkSurface ? 'border-white/12' : 'theme-divider'
          }`}
        >
          {classification ? (
            <DataBadge
              type={classification}
              size="xs"
              variant={isDarkSurface ? 'dark' : 'auto'}
            />
          ) : (
            <span />
          )}

          {trend && (
            <span
              className={`inline-flex items-center gap-1 text-xs font-medium px-2.5 py-0.5 rounded-full ${
                trendPositive
                  ? isDarkSurface
                    ? 'bg-emerald-500/20 text-emerald-300 border border-emerald-400/25'
                    : 'theme-emerald-badge'
                  : isDarkSurface
                  ? 'bg-white/10 text-white/80'
                  : 'glass-pill theme-text-secondary'
              }`}
            >
              {trendPositive ? (
                <ArrowUpRight className="w-3 h-3" />
              ) : (
                <ArrowDownRight className="w-3 h-3" />
              )}
              {trend}
            </span>
          )}
        </div>
      )}
    </div>
  )
}
