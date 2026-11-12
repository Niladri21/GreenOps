import React from 'react'
import DataBadge from './DataBadge'

export default function MetricCard({
  title,
  value,
  subtext,
  icon: Icon,
  iconColor = 'text-sky-400',
  classification,
  trend,
  trendPositive,
}) {
  return (
    <div className="bg-[#141f30] border border-slate-800 rounded-xl p-5 flex flex-col justify-between hover:border-slate-700 transition-colors">
      <div className="flex items-center justify-between gap-2 mb-3">
        <span className="text-xs font-medium uppercase tracking-wider text-slate-400">
          {title}
        </span>
        {Icon && (
          <div className={`p-2 rounded-lg bg-slate-900/80 border border-slate-800 ${iconColor}`}>
            <Icon className="w-4 h-4" />
          </div>
        )}
      </div>

      <div className="space-y-1 my-1">
        <div className="text-2xl font-bold tracking-tight text-white">{value}</div>
        {subtext && <p className="text-xs text-slate-400">{subtext}</p>}
      </div>

      <div className="pt-3 border-t border-slate-800/60 mt-3 flex items-center justify-between gap-2">
        {classification && <DataBadge type={classification} size="xs" />}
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
    </div>
  )
}

