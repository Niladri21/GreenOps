import React from 'react'
import { useTheme } from '../../context/ThemeContext'

export default function ProgressRing({
  value = 0,
  max = 100,
  size = 84,
  strokeWidth = 7,
  label,
  sublabel,
  unit = '%',
  tone = 'emerald',
  variant = 'auto',
}) {
  const { isDark } = useTheme()
  const safeVal = Math.min(Math.max(Number(value) || 0, 0), max)
  const radius = (size - strokeWidth) / 2
  const circumference = 2 * Math.PI * radius
  const progressOffset = circumference - (safeVal / max) * circumference

  const isDarkSurface = variant === 'dark' || (variant === 'auto' && isDark)
  const trackColor = isDarkSurface
    ? 'rgba(255, 255, 255, 0.14)'
    : 'rgba(17, 19, 18, 0.10)'
  const strokeColor =
    tone === 'emerald'
      ? isDarkSurface
        ? '#34D399'
        : '#16845B'
      : tone === 'warning'
      ? '#D97706'
      : isDarkSurface
      ? '#F3F5F4'
      : '#111312'

  return (
    <div className="flex items-center gap-3.5">
      <div
        className="relative inline-flex items-center justify-center shrink-0"
        style={{ width: size, height: size }}
      >
        <svg width={size} height={size} className="-rotate-90">
          <circle
            cx={size / 2}
            cy={size / 2}
            r={radius}
            stroke={trackColor}
            strokeWidth={strokeWidth}
            fill="transparent"
          />
          <circle
            cx={size / 2}
            cy={size / 2}
            r={radius}
            stroke={strokeColor}
            strokeWidth={strokeWidth}
            strokeDasharray={circumference}
            strokeDashoffset={progressOffset}
            strokeLinecap="round"
            fill="transparent"
          />
        </svg>
        <div className="absolute inset-0 flex flex-col items-center justify-center text-center">
          <span
            className={`text-sm font-bold tracking-tight ${
              variant === 'dark' ? 'text-white' : 'theme-text-primary'
            }`}
          >
            {safeVal}
            <span className="text-[10px] font-medium opacity-75">{unit}</span>
          </span>
        </div>
      </div>

      {(label || sublabel) && (
        <div className="min-w-0">
          {label && (
            <div
              className={`text-xs font-semibold truncate ${
                variant === 'dark' ? 'text-white' : 'theme-text-primary'
              }`}
            >
              {label}
            </div>
          )}
          {sublabel && (
            <div
              className={`text-[11px] mt-0.5 ${
                variant === 'dark' ? 'text-white/65' : 'theme-text-secondary'
              }`}
            >
              {sublabel}
            </div>
          )}
        </div>
      )}
    </div>
  )
}
