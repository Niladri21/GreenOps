import React from 'react'
import { Search, X } from 'lucide-react'

export default function FilterBar({
  searchValue = '',
  onSearchChange,
  searchPlaceholder = 'Filter records...',
  filters = [],
  activeFilter = 'ALL',
  onFilterChange,
  secondaryFilters = [],
  activeSecondaryFilter = 'ALL',
  onSecondaryFilterChange,
  rightSlot,
}) {
  return (
    <div className="glass-panel p-4 flex flex-col lg:flex-row lg:items-center justify-between gap-3">
      <div className="flex flex-wrap items-center gap-3 flex-1">
        {onSearchChange && (
          <div className="glass-input relative flex items-center rounded-full px-3.5 py-2 w-full sm:w-64 transition-colors">
            <Search className="w-3.5 h-3.5 theme-text-secondary shrink-0" />
            <input
              type="text"
              value={searchValue}
              onChange={(e) => onSearchChange(e.target.value)}
              placeholder={searchPlaceholder}
              className="bg-transparent outline-none text-xs theme-text-primary placeholder:opacity-60 ml-2 w-full"
            />
            {searchValue && (
              <button
                type="button"
                onClick={() => onSearchChange('')}
                className="theme-text-secondary hover:opacity-100 ml-1"
                aria-label="Clear filter search"
              >
                <X className="w-3.5 h-3.5" />
              </button>
            )}
          </div>
        )}

        {filters.length > 0 && (
          <div className="glass-pill flex flex-wrap items-center gap-1.5 p-1 rounded-full">
            {filters.map((item) => {
              const active = activeFilter === item.value
              return (
                <button
                  key={item.value}
                  type="button"
                  onClick={() => onFilterChange && onFilterChange(item.value)}
                  className={`px-3 py-1.5 rounded-full text-xs font-medium transition-all ${
                    active
                      ? 'bg-[#111312] text-white dark:bg-white dark:text-[#111312] shadow-2xs'
                      : 'theme-text-secondary hover:opacity-100'
                  }`}
                >
                  {item.label}
                  {typeof item.count === 'number' && (
                    <span className="ml-1.5 text-[10px] font-mono opacity-75">
                      ({item.count})
                    </span>
                  )}
                </button>
              )
            })}
          </div>
        )}

        {secondaryFilters.length > 0 && (
          <div className="glass-pill flex flex-wrap items-center gap-1.5 p-1 rounded-full">
            {secondaryFilters.map((item) => {
              const active = activeSecondaryFilter === item.value
              return (
                <button
                  key={item.value}
                  type="button"
                  onClick={() =>
                    onSecondaryFilterChange &&
                    onSecondaryFilterChange(item.value)
                  }
                  className={`px-3 py-1.5 rounded-full text-xs font-medium transition-all ${
                    active
                      ? 'theme-emerald-badge'
                      : 'theme-text-secondary hover:opacity-100'
                  }`}
                >
                  {item.label}
                </button>
              )
            })}
          </div>
        )}
      </div>

      {rightSlot && (
        <div className="flex items-center gap-2 shrink-0">{rightSlot}</div>
      )}
    </div>
  )
}
