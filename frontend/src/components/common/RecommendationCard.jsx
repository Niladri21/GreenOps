import React, { useState } from 'react'
import { ChevronDown, ChevronUp, Sliders, Sparkles, ShieldAlert } from 'lucide-react'
import StatusBadge from './StatusBadge'
import DataBadge from './DataBadge'
import { DATA_CLASSIFICATION } from '../../constants/dataClassification'

export default function RecommendationCard({
  recommendation,
  classification = DATA_CLASSIFICATION.SIMULATED,
  defaultExpanded = false,
}) {
  const [expanded, setExpanded] = useState(defaultExpanded)

  if (!recommendation) return null

  const priorityStyles = {
    High: 'bg-red-500/12 text-red-800 dark:text-red-300 border-red-500/25',
    Medium:
      'bg-amber-500/12 text-amber-800 dark:text-amber-300 border-amber-500/25',
    Low: 'glass-pill theme-text-secondary',
  }

  return (
    <div className="glass-panel glass-panel-interactive p-5">
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3">
        <div className="flex items-start gap-3.5 min-w-0">
          <div className="p-2.5 rounded-2xl glass-subpanel theme-text-primary shrink-0 mt-0.5">
            <Sliders className="w-4 h-4" />
          </div>
          <div className="min-w-0">
            <div className="flex items-center gap-2 flex-wrap">
              <span className="text-[11px] font-mono font-semibold theme-text-secondary">
                {recommendation.id}
              </span>
              <span
                className={`px-2.5 py-0.5 rounded-full text-[11px] font-medium border ${
                  priorityStyles[recommendation.priority] || priorityStyles.Low
                }`}
              >
                {recommendation.priority} Priority
              </span>
              <span className="px-2.5 py-0.5 rounded-full text-[11px] font-medium glass-pill theme-text-primary">
                {recommendation.category}
              </span>
            </div>
            <h4 className="text-sm font-semibold theme-text-primary mt-1.5 truncate">
              {recommendation.affectedServer}
            </h4>
            <p className="text-xs theme-text-secondary mt-1 leading-relaxed">
              {recommendation.description}
            </p>
          </div>
        </div>

        <div className="flex sm:flex-col items-center sm:items-end justify-between gap-2 shrink-0 pt-3 sm:pt-0 border-t sm:border-t-0 theme-divider">
          <div className="inline-flex items-center gap-1.5 px-3 py-1 rounded-full theme-emerald-badge text-xs font-semibold">
            <Sparkles className="w-3.5 h-3.5" />
            <span>{recommendation.estimatedSavings}</span>
          </div>
          <div className="flex items-center gap-2">
            <StatusBadge status={recommendation.approvalStatus} />
            <button
              type="button"
              onClick={() => setExpanded((prev) => !prev)}
              className="inline-flex items-center gap-1 px-3 py-1 rounded-full glass-pill hover:opacity-90 theme-text-primary text-xs font-medium transition-colors"
              aria-expanded={expanded}
            >
              <span>{expanded ? 'Hide Details' : 'Details'}</span>
              {expanded ? (
                <ChevronUp className="w-3.5 h-3.5" />
              ) : (
                <ChevronDown className="w-3.5 h-3.5" />
              )}
            </button>
          </div>
        </div>
      </div>

      {expanded && (
        <div className="mt-4 pt-4 border-t theme-divider grid grid-cols-1 md:grid-cols-3 gap-4 text-xs glass-subpanel p-4">
          <div>
            <span className="text-[11px] font-semibold uppercase tracking-wider theme-text-secondary block">
              Recommendation Rationale
            </span>
            <p className="theme-text-primary mt-1 leading-relaxed">
              {recommendation.description}
            </p>
          </div>
          <div>
            <span className="text-[11px] font-semibold uppercase tracking-wider theme-text-secondary block">
              Execution & Risk Governance
            </span>
            <p className="theme-text-secondary mt-1 leading-relaxed flex items-start gap-1.5">
              <ShieldAlert className="w-4 h-4 shrink-0 mt-0.5" />
              <span>
                Human-in-the-loop review required. GreenOps does not execute automated infrastructure mutations without operator approval.
              </span>
            </p>
          </div>
          <div className="flex flex-col justify-between gap-2">
            <div>
              <span className="text-[11px] font-semibold uppercase tracking-wider theme-text-secondary block">
                Data Classification & Status
              </span>
              <div className="flex items-center gap-2 mt-1.5">
                <DataBadge type={classification} size="xs" />
                <span className="theme-text-secondary font-mono">
                  {recommendation.approvalStatus}
                </span>
              </div>
            </div>
            <div className="text-[11px] theme-text-secondary">
              Source:{' '}
              <span className="font-mono">
                /api/v1/optimization/recommendations
              </span>
            </div>
          </div>
        </div>
      )}
    </div>
  )
}
