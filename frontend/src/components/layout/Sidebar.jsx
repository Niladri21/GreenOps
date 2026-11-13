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

export default function Sidebar({ activeTab, onSelectTab }) {
  return (
    <aside className="w-64 bg-[#101827] border-r border-slate-800 flex flex-col shrink-0 select-none">
      <div className="p-4 border-b border-slate-800 flex items-center gap-3">
        <div className="p-2 rounded-lg bg-emerald-500/10 text-emerald-400 border border-emerald-500/20">
          <Leaf className="w-5 h-5" />
        </div>
        <div>
          <span className="font-bold text-base text-white tracking-tight">GreenOps</span>
          <span className="block text-[10px] text-slate-400 uppercase tracking-wider font-mono">
            Hybrid Platform
          </span>
        </div>
      </div>

      <nav className="flex-1 p-3 space-y-1 overflow-y-auto">
        <div className="px-3 py-2 text-[11px] font-semibold uppercase tracking-wider text-slate-500">
          Navigation
        </div>
        {NAVIGATION_ITEMS.map((item) => {
          const Icon = item.icon
          const isActive = activeTab === item.id
          return (
            <button
              key={item.id}
              onClick={() => onSelectTab(item.id)}
              className={`w-full flex items-center justify-between px-3 py-2.5 rounded-lg text-xs font-medium transition-colors ${
                isActive
                  ? 'bg-emerald-500/10 text-emerald-400 border border-emerald-500/20'
                  : 'text-slate-400 hover:text-slate-200 hover:bg-slate-800/50'
              }`}
            >
              <div className="flex items-center gap-3 truncate">
                <Icon className={`w-4 h-4 shrink-0 ${isActive ? 'text-emerald-400' : 'text-slate-400'}`} />
                <span className="truncate">{item.label}</span>
              </div>
              {item.badgeCount && (
                <span className="px-1.5 py-0.5 rounded-full text-[10px] font-bold bg-amber-500/20 text-amber-300 border border-amber-500/30">
                  {item.badgeCount}
                </span>
              )}
            </button>
          )
        })}
      </nav>

      <div className="p-3 border-t border-slate-800 text-[11px] text-slate-500 font-mono">
        <div>Env: <span className="text-slate-300">Local Dev</span></div>
        <div>Backend: <span className="text-emerald-400">Ready</span></div>
      </div>
    </aside>
  )
}

