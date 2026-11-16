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
    bg: 'bg-[#E7F1EB]',
    text: 'text-[#16845B]',
    border: 'border-[#16845B]/25',
    dot: 'bg-[#16845B]',
    darkBg: 'bg-[#16845B]/20',
    darkText: 'text-[#6EE7B7]',
    darkBorder: 'border-[#16845B]/40',
    description: 'Real telemetry collected from infrastructure sensors',
  },
  [DATA_CLASSIFICATION.ESTIMATED]: {
    label: 'ESTIMATED',
    bg: 'bg-[#E7F1EB]/80',
    text: 'text-[#16845B]',
    border: 'border-[#16845B]/20',
    dot: 'bg-[#16845B]',
    darkBg: 'bg-[#242424]',
    darkText: 'text-[#A7F3D0]',
    darkBorder: 'border-[#16845B]/40',
    description: 'Calculated algorithmic estimates (energy / carbon / savings)',
  },
  [DATA_CLASSIFICATION.SIMULATED]: {
    label: 'SIMULATED',
    bg: 'bg-[#F7F8F6]',
    text: 'text-[#555555]',
    border: 'border-[#E5E7E5]',
    dot: 'bg-[#777777]',
    darkBg: 'bg-[#242424]',
    darkText: 'text-[#D4D4D4]',
    darkBorder: 'border-[#383838]',
    description: 'Synthetic demonstration data (backend integration pending)',
  },
}

