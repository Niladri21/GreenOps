/**
 * GreenOps Data Integrity Classifications
 *
 * MEASURED: Real telemetry collected from AWS or on-premises infrastructure.
 * ESTIMATED: Calculated energy consumption, carbon emissions, or potential savings.
 * SIMULATED: Synthetic or mock values created for development and demonstrations.
 */
export const DATA_CLASSIFICATION = {
  MEASURED: 'MEASURED',
  ESTIMATED: 'ESTIMATED',
  SIMULATED: 'SIMULATED',
}

export const CLASSIFICATION_CONFIG = {
  [DATA_CLASSIFICATION.MEASURED]: {
    label: 'MEASURED',
    bg: 'bg-emerald-500/10',
    text: 'text-emerald-400',
    border: 'border-emerald-500/30',
    dot: 'bg-emerald-500',
    description: 'Real telemetry collected from infrastructure sensors',
  },
  [DATA_CLASSIFICATION.ESTIMATED]: {
    label: 'ESTIMATED',
    bg: 'bg-sky-500/10',
    text: 'text-sky-400',
    border: 'border-sky-500/30',
    dot: 'bg-sky-500',
    description: 'Calculated algorithmic estimates (energy / carbon / savings)',
  },
  [DATA_CLASSIFICATION.SIMULATED]: {
    label: 'SIMULATED',
    bg: 'bg-amber-500/10',
    text: 'text-amber-400',
    border: 'border-amber-500/30',
    dot: 'bg-amber-500',
    description: 'Synthetic demonstration data (backend integration pending)',
  },
}

