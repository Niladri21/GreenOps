import React from 'react'
import DataBadge from './DataBadge'

const COLOR_VARIANTS = {
  green: 'bg-emerald-500/15 text-emerald-400 border-emerald-500/30',
  emerald: 'bg-emerald-500/15 text-emerald-400 border-emerald-500/30',
  blue: 'bg-sky-500/15 text-sky-400 border-sky-500/30',
  sky: 'bg-sky-500/15 text-sky-400 border-sky-500/30',
  purple: 'bg-purple-500/15 text-purple-400 border-purple-500/30',
  orange: 'bg-amber-500/15 text-amber-400 border-amber-500/30',
  amber: 'bg-amber-500/15 text-amber-400 border-amber-500/30',
  red: 'bg-rose-500/15 text-rose-400 border-rose-500/30',
}

export default function MetricCard({
  title,
  value,
  unit,
  description,
  subtext,
  icon: Icon,
  color = 'green',
  iconColor,
  classification,
  trend,
  trendPositive,
}) {
  const badgeColorClass = iconColor
    ? `bg-slate-900/80 border-slate-800 ${iconColor}`
    : COLOR_VARIANTS[color] || COLOR_VARIANTS.green

  const secondaryText = description || subtext

  return (
    <div className="bg-[#111c2d] border border-slate-800/90 rounded-2xl p-5 flex flex-col justify-between shadow-sm hover:border-emerald-500/40 hover:shadow-md transition-all">
      <div className="flex items-center justify-between gap-2">
        <p className="text-xs font-semibold uppercase tracking-wider text-slate-400">
          {title}
        </p>

        {Icon && (
          <div className={`p-2.5 rounded-xl border ${badgeColorClass}`}>
            <Icon className="w-5 h-5" />
          </div>
        )}
      </div>

      <div className="mt-4 space-y-1">
        <div className="flex items-baseline gap-1.5">
          <h2 className="text-2xl font-bold tracking-tight text-white">
            {value}
          </h2>
          {unit && (
            <span className="text-sm font-medium text-slate-400">
              {unit}
            </span>
          )}
        </div>

        {secondaryText && (
          <p className="text-xs text-slate-400">{secondaryText}</p>
        )}
      </div>

      {(classification || trend) && (
        <div className="pt-3 border-t border-slate-800/70 mt-4 flex items-center justify-between gap-2">
          {classification ? <DataBadge type={classification} size="xs" /> : <span />}
          {trend && (
            <span
              className={`text-xs font-medium ${
                trendPositive ? 'text-emerald-400' : 'text-amber-400'
              }`}
            >
              {trend}
            </span>
          )}
        </div>
      )}
    </div>
  )
}

