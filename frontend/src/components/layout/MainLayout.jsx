import React from 'react'
import Sidebar from './Sidebar'
import Topbar from './Topbar'

export default function MainLayout({ activeTab, onSelectTab, onRefresh, isRefreshing, children }) {
  return (
    <div className="flex h-screen w-screen overflow-hidden bg-[#080d19] text-[#f8fafc] font-sans antialiased">
      <Sidebar activeTab={activeTab} onSelectTab={onSelectTab} />
      <div className="flex flex-col flex-1 min-w-0 overflow-hidden">
        <Topbar onRefresh={onRefresh} isRefreshing={isRefreshing} />
        <main className="flex-1 overflow-y-auto p-6 space-y-6">
          {children}
        </main>
      </div>
    </div>
  )
}

