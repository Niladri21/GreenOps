import React, { useState } from 'react'
import Sidebar from './Sidebar'
import Topbar from './Topbar'

export default function MainLayout({
  activeTab,
  onSelectTab,
  onRefresh,
  isRefreshing,
  searchQuery,
  onSearchChange,
  children,
}) {
  const [mobileMenuOpen, setMobileMenuOpen] = useState(false)

  return (
    <div className="relative flex h-screen w-screen overflow-hidden app-ambient-bg font-sans antialiased lg:p-4 lg:gap-4">
      {/* Subtle Ambient Light/Dark Orbs behind Frosted Glass */}
      <div
        aria-hidden="true"
        className="pointer-events-none fixed inset-0 overflow-hidden z-0"
      >
        <div className="absolute -top-24 -left-20 w-96 h-96 rounded-full bg-[#16845B]/16 dark:bg-[#34D399]/14 blur-3xl" />
        <div className="absolute top-1/4 right-12 w-[28rem] h-[28rem] rounded-full bg-slate-400/22 dark:bg-emerald-900/20 blur-3xl" />
        <div className="absolute -bottom-24 left-1/3 w-[26rem] h-[26rem] rounded-full bg-[#16845B]/14 dark:bg-zinc-700/22 blur-3xl" />
      </div>

      <Sidebar
        activeTab={activeTab}
        onSelectTab={onSelectTab}
        isOpen={mobileMenuOpen}
        onClose={() => setMobileMenuOpen(false)}
      />

      <div className="relative z-10 flex flex-col flex-1 min-w-0 overflow-hidden p-3 sm:p-4 lg:p-0 gap-4">
        <Topbar
          activeTab={activeTab}
          onRefresh={onRefresh}
          isRefreshing={isRefreshing}
          searchQuery={searchQuery}
          onSearchChange={onSearchChange}
          onSelectTab={onSelectTab}
          onOpenMobileMenu={() => setMobileMenuOpen(true)}
        />

        <main className="flex-1 overflow-y-auto pr-0.5 pb-6">
          <div className="max-w-[1600px] mx-auto space-y-6">{children}</div>
        </main>
      </div>
    </div>
  )
}
