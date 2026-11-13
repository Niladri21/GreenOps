import React from 'react'
import { Activity, ShieldCheck, RefreshCw } from 'lucide-react'

export default function Topbar({ onRefresh, isRefreshing }) {
  return (
    <header className="h-14 bg-[#101827] border-b border-slate-800 px-6 flex items-center justify-between shrink-0">
      <div className="flex items-center gap-4 text-xs">
        <div className="flex items-center gap-2">
          <span className="w-2 h-2 rounded-full bg-emerald-500 animate-pulse" />
          <span className="text-slate-300 font-medium">Hybrid Collector Status:</span>
          <span className="text-emerald-400 font-mono">Operational</span>
        </div>
        <span className="text-slate-700">|</span>
        <div className="hidden sm:flex items-center gap-1.5 text-slate-400">
          <ShieldCheck className="w-3.5 h-3.5 text-sky-400" />
          <span>Role: Frontend Engineering</span>
        </div>
      </div>

      <div className="flex items-center gap-3">
        <button
          onClick={onRefresh}
          disabled={isRefreshing}
          className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-slate-800 hover:bg-slate-700 text-slate-200 text-xs font-medium border border-slate-700 transition-colors disabled:opacity-50"
        >
          <RefreshCw className={`w-3.5 h-3.5 ${isRefreshing ? 'animate-spin text-emerald-400' : ''}`} />
          <span>Refresh</span>
        </button>
        <span className="px-2 py-0.5 rounded text-[11px] font-mono bg-slate-800 text-slate-400 border border-slate-700">
          v0.1.0
        </span>
      </div>
    </header>
  )
}

