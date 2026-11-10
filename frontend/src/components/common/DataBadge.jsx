import React from 'react'
import { CLASSIFICATION_CONFIG, DATA_CLASSIFICATION } from '../../constants/dataClassification'

export default function DataBadge({ type = DATA_CLASSIFICATION.SIMULATED, size = 'sm' }) {
  const config = CLASSIFICATION_CONFIG[type] || CLASSIFICATION_CONFIG[DATA_CLASSIFICATION.SIMULATED]

  const sizeClasses = size === 'xs' ? 'text-[10px] px-1.5 py-0.5' : 'text-xs px-2 py-0.5'

  return (
    <span
      title={config.description}
      className={`inline-flex items-center gap-1.5 font-mono font-semibold rounded border ${config.bg} ${config.text} ${config.border} ${sizeClasses}`}
    >
      <span className={`w-1.5 h-1.5 rounded-full ${config.dot}`} />
      {config.label}
    </span>
  )
}

