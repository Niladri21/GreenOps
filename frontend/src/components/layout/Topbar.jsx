import React from 'react'
import {
  Bell,
  Search,
  CircleUserRound,
  RefreshCw,
  Menu,
} from 'lucide-react'

export default function Topbar({
  onRefresh,
  isRefreshing,
  searchQuery = '',
  onSearchChange,
  onSelectTab,
  onOpenMobileMenu,
}) {
  return (
    <header className="h-18 bg-[#101827] border-b border-slate-800 px-4 sm:px-6 flex items-center justify-between gap-4 shrink-0">
      <div className="flex items-center gap-3 min-w-0">
        {onOpenMobileMenu && (
          <button
            onClick={onOpenMobileMenu}
            className="lg:hidden p-2 rounded-lg bg-slate-800/80 text-slate-300 hover:text-white border border-slate-700"
            aria-label="Open navigation menu"
          >
            <Menu className="w-4 h-4" />
          </button>
        )}

        <div className="truncate">
          <div className="flex items-center gap-2.5">
            <h2 className="text-base sm:text-lg font-semibold text-white truncate">
              GreenOps Dashboard
            </h2>
            <span className="hidden md:inline-flex items-center gap-1.5 px-2 py-0.5 rounded-full text-[11px] font-mono bg-emerald-500/10 text-emerald-400 border border-emerald-500/20">
              <span className="w-1.5 h-1.5 rounded-full bg-emerald-500 animate-pulse" />
              Collector Operational
            </span>
          </div>
          <p className="text-xs text-slate-400 mt-0.5 truncate">
            Monitor. Optimize. Sustain.
          </p>
        </div>
      </div>

      <div className="flex items-center gap-3 sm:gap-4">
        {/* Search Input from New Design */}
        <div className="hidden md:flex items-center bg-[#080d19] border border-slate-800 focus-within:border-emerald-500/50 rounded-xl px-3 py-1.5 transition-colors">
          <Search className="w-4 h-4 text-slate-400 shrink-0" />
          <input
            type="text"
            value={searchQuery}
            onChange={(e) => onSearchChange && onSearchChange(e.target.value)}
            placeholder="Search infrastructure..."
            className="bg-transparent outline-none text-xs text-slate-200 placeholder:text-slate-500 ml-2 w-44 lg:w-56"
          />
        </div>

        {/* Refresh Action */}
        <button
          onClick={onRefresh}
          disabled={isRefreshing}
          className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-xl bg-slate-800/90 hover:bg-slate-700 text-slate-200 text-xs font-medium border border-slate-700 transition-colors disabled:opacity-50"
          title="Refresh telemetry"
        >
          <RefreshCw
            className={`w-3.5 h-3.5 ${
              isRefreshing ? 'animate-spin text-emerald-400' : ''
            }`}
          />
          <span className="hidden sm:inline">Refresh</span>
        </button>

        {/* Notification Bell from New Design */}
        <button
          onClick={() => onSelectTab && onSelectTab('alerts')}
          className="relative p-2 rounded-xl bg-slate-800/60 hover:bg-slate-800 text-slate-300 hover:text-white border border-slate-800 transition-colors"
          title="View Alerts & Notifications"
          aria-label="View Alerts & Notifications"
        >
          <Bell className="w-4 h-4" />
          <span className="absolute top-1.5 right-1.5 w-2 h-2 bg-rose-500 rounded-full" />
        </button>

        {/* User Profile from New Design */}
        <div className="hidden sm:flex items-center gap-2.5 pl-2 border-l border-slate-800">
          <CircleUserRound className="w-7 h-7 text-emerald-400 shrink-0" />
          <div className="leading-tight">
            <p className="text-xs font-medium text-white">Administrator</p>
            <p className="text-[11px] text-slate-400">GreenOps User</p>
          </div>
        </div>
      </div>
    </header>
  )
}

