import React from 'react'
import { CLASSIFICATION_CONFIG, DATA_CLASSIFICATION } from '../../constants/dataClassification'

export default function DataBadge({
  type = DATA_CLASSIFICATION.SIMULATED,
  size = 'sm',
  variant = 'auto',
}) {
  const config =
    CLASSIFICATION_CONFIG[type] ||
    CLASSIFICATION_CONFIG[DATA_CLASSIFICATION.SIMULATED]

  const sizeClasses =
    size === 'xs'
      ? 'text-[10px] px-2.5 py-0.5 tracking-wider'
      : 'text-[11px] px-3 py-0.5 tracking-wider'

  const isEmeraldType =
    type === DATA_CLASSIFICATION.MEASURED ||
    type === DATA_CLASSIFICATION.ESTIMATED

  const surfaceClasses =
    variant === 'dark'
      ? 'bg-white/10 text-emerald-300 border-white/15'
      : isEmeraldType
      ? 'theme-emerald-badge'
      : 'glass-pill theme-text-secondary'

  return (
    <span
      title={config.description}
      className={`inline-flex items-center gap-1.5 font-mono font-semibold uppercase rounded-full border ${surfaceClasses} ${sizeClasses}`}
    >
      <span
        className={`w-1.5 h-1.5 rounded-full ${
          isEmeraldType ? 'bg-[#16845B] dark:bg-[#34D399]' : 'bg-current opacity-70'
        }`}
      />
      {config.label}
    </span>
  )
}
