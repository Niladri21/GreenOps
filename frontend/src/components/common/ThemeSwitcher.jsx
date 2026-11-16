import React from 'react'
import { Sun, Moon, Monitor } from 'lucide-react'
import { useTheme } from '../../context/ThemeContext'

const THEME_OPTIONS = [
  { id: 'light', label: 'Light', icon: Sun },
  { id: 'dark', label: 'Dark', icon: Moon },
  { id: 'system', label: 'System', icon: Monitor },
]

export default function ThemeSwitcher() {
  const { theme, setTheme } = useTheme()

  return (
    <div
      role="group"
      aria-label="Theme preference selector"
      className="glass-pill inline-flex items-center p-1 rounded-full gap-0.5"
    >
      {THEME_OPTIONS.map((option) => {
        const Icon = option.icon
        const isActive = theme === option.id
        return (
          <button
            key={option.id}
            type="button"
            onClick={() => setTheme(option.id)}
            aria-pressed={isActive}
            aria-label={`Switch to ${option.label} theme`}
            title={`${option.label} theme`}
            className={`inline-flex items-center gap-1.5 px-2.5 py-1.5 rounded-full text-xs font-medium transition-all focus:outline-none focus-visible:ring-2 focus-visible:ring-[#16845B] ${
              isActive
                ? 'bg-[#111312] text-white dark:bg-white dark:text-[#111312] shadow-xs'
                : 'theme-text-secondary hover:opacity-100 opacity-80'
            }`}
          >
            <Icon className="w-3.5 h-3.5 shrink-0" />
            <span className="hidden xl:inline">{option.label}</span>
          </button>
        )
      })}
    </div>
  )
}
