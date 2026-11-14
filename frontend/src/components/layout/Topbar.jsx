import React from 'react'
import {
  Bell,
  Search,
  RefreshCw,
  Menu,
  X,
  UserCheck,
} from 'lucide-react'
import { NAVIGATION_ITEMS } from './Sidebar'
import ThemeSwitcher from '../common/ThemeSwitcher'

export default function Topbar({
  activeTab = 'overview',
  onRefresh,
  isRefreshing,
  searchQuery = '',
  onSearchChange,
  onSelectTab,
  onOpenMobileMenu,
}) {
  const activeNav =
    NAVIGATION_ITEMS.find((item) => item.id === activeTab) ||
    NAVIGATION_ITEMS[0]

  return (
    <header className="glass-panel-strong rounded-[24px] px-4 sm:px-6 py-3.5 flex items-center justify-between gap-3 shrink-0">
      <div className="flex items-center gap-3 min-w-0">
        {onOpenMobileMenu && (
          <button
            type="button"
            onClick={onOpenMobileMenu}
            className="lg:hidden p-2 rounded-full glass-pill theme-text-primary hover:opacity-90 transition-colors"
            aria-label="Open navigation menu"
          >
            <Menu className="w-4 h-4" />
          </button>
        )}

        <div className="min-w-0">
          <div className="flex items-center gap-2.5">
            <h1 className="text-base sm:text-lg font-bold tracking-tight theme-text-primary truncate">
              {activeNav.fullTitle}
            </h1>
            <span className="hidden 2xl:inline-flex items-center gap-1.5 px-2.5 py-0.5 rounded-full text-[11px] font-medium theme-emerald-badge">
              <span className="w-1.5 h-1.5 rounded-full bg-[#16845B] dark:bg-[#34D399]" />
              Hybrid Telemetry
            </span>
          </div>
          <p className="text-xs theme-text-secondary truncate mt-0.5">
            {activeNav.subtitle}
          </p>
        </div>
      </div>

      <div className="flex items-center gap-2 sm:gap-2.5 shrink-0">
        {/* Global Infrastructure Search */}
        <div className="hidden md:flex items-center glass-input rounded-full px-3.5 py-1.5 transition-all">
          <Search className="w-3.5 h-3.5 theme-text-secondary shrink-0" />
          <input
            type="text"
            value={searchQuery}
            onChange={(e) => onSearchChange && onSearchChange(e.target.value)}
            placeholder="Search servers, IDs, or alerts..."
            aria-label="Search infrastructure"
            className="bg-transparent outline-none text-xs theme-text-primary placeholder:opacity-60 ml-2 w-40 lg:w-52"
          />
          {searchQuery && (
            <button
              type="button"
              onClick={() => onSearchChange && onSearchChange('')}
              className="theme-text-secondary hover:opacity-100 ml-1"
              aria-label="Clear search query"
            >
              <X className="w-3.5 h-3.5" />
            </button>
          )}
        </div>

        {/* Theme Switcher: Light / Dark / System */}
        <ThemeSwitcher />

        {/* Refresh Telemetry Pill Button */}
        <button
          type="button"
          onClick={onRefresh}
          disabled={isRefreshing}
          className="inline-flex items-center gap-1.5 px-3 py-2 rounded-full glass-pill hover:opacity-90 text-xs font-medium transition-colors disabled:opacity-50"
          title="Synchronize telemetry"
        >
          <RefreshCw
            className={`w-3.5 h-3.5 ${
              isRefreshing
                ? 'animate-spin text-[#16845B] dark:text-[#34D399]'
                : ''
            }`}
          />
          <span className="hidden lg:inline">Refresh</span>
        </button>

        {/* Alerts Shortcut Pill */}
        <button
          type="button"
          onClick={() => onSelectTab && onSelectTab('alerts')}
          className={`relative inline-flex items-center gap-1.5 px-3 py-2 rounded-full text-xs font-medium transition-colors ${
            activeTab === 'alerts'
              ? 'bg-[#111312] text-white dark:bg-white dark:text-[#111312]'
              : 'glass-pill hover:opacity-90'
          }`}
          title="View Alerts & Notifications"
          aria-label="View Alerts and Notifications"
        >
          <Bell className="w-3.5 h-3.5" />
          <span className="px-1.5 py-0.2 rounded-full text-[10px] font-mono theme-emerald-badge font-semibold">
            2
          </span>
        </button>

        {/* Operator Role Indicator */}
        <div className="hidden sm:flex items-center gap-2 pl-2 border-l theme-divider">
          <div className="w-8 h-8 rounded-full bg-[#111312] dark:bg-white/12 border border-white/15 text-white flex items-center justify-center">
            <UserCheck className="w-4 h-4 text-[#34D399]" />
          </div>
          <div className="hidden 2xl:block leading-tight">
            <p className="text-xs font-semibold theme-text-primary">Operator</p>
            <p className="text-[10px] theme-text-secondary">GreenOps Admin</p>
          </div>
        </div>
      </div>
    </header>
  )
}
