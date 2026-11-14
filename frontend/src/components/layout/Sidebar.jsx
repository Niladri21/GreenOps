import React from 'react'
import {
  LayoutDashboard,
  Server,
  Cloud,
  HardDrive,
  BrainCircuit,
  Sliders,
  Leaf,
  Bell,
  X,
} from 'lucide-react'

export const NAVIGATION_ITEMS = [
  { id: 'overview', label: 'Dashboard Overview', icon: LayoutDashboard },
  { id: 'inventory', label: 'Infrastructure Inventory', icon: Server },
  { id: 'aws', label: 'AWS Cloud Monitoring', icon: Cloud },
  { id: 'onprem', label: 'On-Premises Monitoring', icon: HardDrive },
  { id: 'ml', label: 'ML Insights', icon: BrainCircuit },
  { id: 'optimization', label: 'Optimization Recommendations', icon: Sliders },
  { id: 'sustainability', label: 'Sustainability Analytics', icon: Leaf },
  { id: 'alerts', label: 'Alerts & Notifications', icon: Bell, badgeCount: 2 },
]

export default function Sidebar({ activeTab, onSelectTab, isOpen = false, onClose }) {
  const handleSelect = (id) => {
    onSelectTab(id)
    if (onClose) onClose()
  }

  return (
    <>
      {/* Mobile backdrop */}
      {isOpen && (
        <div
          className="fixed inset-0 z-30 bg-black/60 backdrop-blur-xs lg:hidden"
          onClick={onClose}
        />
      )}

      <aside
        className={`fixed lg:static inset-y-0 left-0 z-40 w-64 bg-[#14251C] text-white border-r border-emerald-950/80 flex flex-col shrink-0 select-none transition-transform duration-200 ease-in-out ${
          isOpen ? 'translate-x-0' : '-translate-x-full lg:translate-x-0'
        }`}
      >
        <div className="p-5 border-b border-white/10 flex items-center justify-between">
          <div className="flex items-center gap-3">
            <div className="bg-emerald-500 p-2.5 rounded-xl text-slate-950 shadow-sm">
              <Cloud className="w-5 h-5" />
            </div>
            <div>
              <h1 className="font-bold text-lg text-white tracking-tight leading-none">
                GreenOps
              </h1>
              <span className="block text-xs text-emerald-300 mt-1 font-medium">
                Sustainable Cloud
              </span>
            </div>
          </div>

          {onClose && (
            <button
              onClick={onClose}
              className="lg:hidden p-1.5 rounded-lg text-slate-300 hover:text-white hover:bg-white/10"
              aria-label="Close navigation menu"
            >
              <X className="w-4 h-4" />
            </button>
          )}
        </div>

        <nav className="flex-1 p-4 space-y-1.5 overflow-y-auto">
          <p className="px-3 py-1.5 text-[11px] font-semibold uppercase tracking-wider text-emerald-300/70">
            Main Menu
          </p>
          {NAVIGATION_ITEMS.map((item) => {
            const Icon = item.icon
            const isActive = activeTab === item.id
            return (
              <button
                key={item.id}
                onClick={() => handleSelect(item.id)}
                className={`w-full flex items-center justify-between px-3.5 py-2.5 rounded-xl text-xs font-medium transition-all ${
                  isActive
                    ? 'bg-emerald-600 text-white shadow-sm'
                    : 'text-slate-300 hover:text-white hover:bg-white/10'
                }`}
              >
                <div className="flex items-center gap-3 truncate">
                  <Icon
                    className={`w-4 h-4 shrink-0 ${
                      isActive ? 'text-white' : 'text-emerald-300/80'
                    }`}
                  />
                  <span className="truncate">{item.label}</span>
                </div>
                {item.badgeCount && (
                  <span
                    className={`px-1.5 py-0.5 rounded-full text-[10px] font-bold ${
                      isActive
                        ? 'bg-white/20 text-white'
                        : 'bg-amber-500/20 text-amber-300 border border-amber-500/30'
                    }`}
                  >
                    {item.badgeCount}
                  </span>
                )}
              </button>
            )
          })}
        </nav>

        <div className="p-4 border-t border-white/10 space-y-1.5">
          <div className="flex items-center justify-between text-xs">
            <span className="text-slate-300 font-medium">GreenOps Platform</span>
            <span className="px-1.5 py-0.5 rounded text-[10px] font-mono bg-emerald-500/20 text-emerald-300 border border-emerald-500/30">
              Hybrid
            </span>
          </div>
          <p className="text-[11px] text-emerald-400">
            AI-powered sustainability
          </p>
          <div className="pt-1 flex items-center justify-between text-[10px] text-slate-400 font-mono">
            <span>Env: Local Dev</span>
            <span className="text-emerald-400">API Ready</span>
          </div>
        </div>
      </aside>
    </>
  )
}

