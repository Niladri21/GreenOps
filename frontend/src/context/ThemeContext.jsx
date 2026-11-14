import React, { createContext, useContext, useEffect, useState, useMemo } from 'react'

const STORAGE_KEY = 'greenops-theme'
const VALID_THEMES = ['light', 'dark', 'system']

const ThemeContext = createContext(null)

function getStoredTheme() {
  try {
    const stored = localStorage.getItem(STORAGE_KEY)
    if (stored && VALID_THEMES.includes(stored)) {
      return stored
    }
  } catch {
    // Safe fallback if localStorage is unavailable
  }
  return 'system'
}

function getSystemPreference() {
  if (typeof window !== 'undefined' && window.matchMedia) {
    return window.matchMedia('(prefers-color-scheme: dark)').matches
      ? 'dark'
      : 'light'
  }
  return 'light'
}

export function ThemeProvider({ children }) {
  const [theme, setThemeState] = useState(getStoredTheme)
  const [systemTheme, setSystemTheme] = useState(getSystemPreference)

  // Listen to OS color-scheme changes
  useEffect(() => {
    if (typeof window === 'undefined' || !window.matchMedia) return undefined
    const mediaQuery = window.matchMedia('(prefers-color-scheme: dark)')

    const handleChange = (event) => {
      setSystemTheme(event.matches ? 'dark' : 'light')
    }

    if (mediaQuery.addEventListener) {
      mediaQuery.addEventListener('change', handleChange)
      return () => mediaQuery.removeEventListener('change', handleChange)
    } else if (mediaQuery.addListener) {
      mediaQuery.addListener(handleChange)
      return () => mediaQuery.removeListener(handleChange)
    }
    return undefined
  }, [])

  const resolvedTheme = theme === 'system' ? systemTheme : theme
  const isDark = resolvedTheme === 'dark'

  // Apply theme class to document root and persist selection
  useEffect(() => {
    const root = document.documentElement
    root.classList.toggle('dark', isDark)
    root.dataset.theme = resolvedTheme
    root.dataset.themeMode = theme
  }, [isDark, resolvedTheme, theme])

  const setTheme = (nextTheme) => {
    if (!VALID_THEMES.includes(nextTheme)) return
    setThemeState(nextTheme)
    try {
      localStorage.setItem(STORAGE_KEY, nextTheme)
    } catch {
      // Ignore storage write errors in restricted environments
    }
  }

  const chartTheme = useMemo(
    () => ({
      axis: isDark ? '#9CA39F' : '#646D68',
      grid: isDark ? 'rgba(255, 255, 255, 0.08)' : 'rgba(17, 19, 18, 0.08)',
      primarySeries: isDark ? '#F3F5F4' : '#111312',
      emeraldSeries: isDark ? '#34D399' : '#16845B',
      tooltipStyle: {
        backgroundColor: isDark
          ? 'rgba(24, 27, 26, 0.88)'
          : 'rgba(255, 255, 255, 0.86)',
        backdropFilter: 'blur(16px)',
        WebkitBackdropFilter: 'blur(16px)',
        borderColor: isDark
          ? 'rgba(255, 255, 255, 0.14)'
          : 'rgba(255, 255, 255, 0.85)',
        borderRadius: '16px',
        boxShadow: isDark
          ? '0 8px 28px rgba(0, 0, 0, 0.45)'
          : '0 8px 28px rgba(0, 0, 0, 0.08)',
        fontSize: '12px',
        color: isDark ? '#F3F5F4' : '#111312',
      },
      tooltipItemStyle: {
        color: isDark ? '#F3F5F4' : '#111312',
      },
    }),
    [isDark]
  )

  const value = useMemo(
    () => ({
      theme,
      resolvedTheme,
      isDark,
      setTheme,
      chartTheme,
    }),
    [theme, resolvedTheme, isDark, chartTheme]
  )

  return <ThemeContext.Provider value={value}>{children}</ThemeContext.Provider>
}

export function useTheme() {
  const ctx = useContext(ThemeContext)
  if (!ctx) {
    throw new Error('useTheme must be used within a ThemeProvider')
  }
  return ctx
}
