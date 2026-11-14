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
  {
    id: 'overview',
    label: 'Overview',
    fullTitle: 'Overview Dashboard',
    subtitle:
      'Hybrid infrastructure performance, optimization, and sustainability telemetry.',
    icon: LayoutDashboard,
  },
  {
    id: 'inventory',
    label: 'Infrastructure',
    fullTitle: 'Infrastructure Inventory',
    subtitle:
      'Registered AWS EC2 instances and on-premises bare-metal servers.',
    icon: Server,
  },
  {
    id: 'aws',
    label: 'AWS',
    fullTitle: 'AWS Cloud Monitoring',
    subtitle:
      'Zero-budget prototype telemetry and right-sizing insights for AWS EC2.',
    icon: Cloud,
  },
  {
    id: 'onprem',
    label: 'On-Premises',
    fullTitle: 'On-Premises Monitoring',
    subtitle:
      'Physical rack telemetry, memory load, and power management controls.',
    icon: HardDrive,
  },
  {
    id: 'ml',
    label: 'ML Insights',
    fullTitle: 'Machine Learning Insights',
    subtitle:
      'Workload classification, utilization forecasts, and anomaly detection.',
    icon: BrainCircuit,
  },
  {
    id: 'optimization',
    label: 'Optimization',
    fullTitle: 'Resource Optimization',
    subtitle:
      'Explainable right-sizing, consolidation, and power-saving advisories.',
    icon: Sliders,
  },
  {
    id: 'sustainability',
    label: 'Sustainability',
    fullTitle: 'Sustainability Analytics',
    subtitle:
      'Estimated electrical energy consumption (kWh), PUE, and carbon emissions (kg CO₂e).',
    icon: Leaf,
  },
  {
    id: 'alerts',
    label: 'Alerts',
    fullTitle: 'Alerts & Notifications',
    subtitle:
      'Active infrastructure events, threshold warnings, and operational logs.',
    icon: Bell,
    badgeCount: 2,
  },
]

export default function Sidebar({
  activeTab,
  onSelectTab,
  isOpen = false,
  onClose,
}) {
  const handleSelect = (id) => {
    onSelectTab(id)
    if (onClose) onClose()
  }

  return (
    <>
      {isOpen && (
        <div
          className="fixed inset-0 z-30 bg-black/45 backdrop-blur-xs lg:hidden"
          onClick={onClose}
        />
      )}

      <aside
        aria-label="Primary Sidebar Navigation"
        className={`fixed lg:static inset-y-0 left-0 z-40 w-68 lg:w-64 p-3 lg:p-0 flex flex-col shrink-0 select-none transition-transform duration-200 ease-out ${
          isOpen ? 'translate-x-0' : '-translate-x-full lg:translate-x-0'
        }`}
      >
        <div className="h-full glass-panel-strong rounded-[26px] flex flex-col justify-between p-4 overflow-hidden">
          {/* Brand Header */}
          <div>
            <div className="flex items-center justify-between px-2 pt-1 pb-4 border-b theme-divider">
              <div className="flex items-center gap-3">
                <div className="w-9 h-9 rounded-2xl bg-[#111312] dark:bg-white/12 border border-white/15 flex items-center justify-center text-white shadow-xs">
                  <Leaf className="w-4 h-4 text-[#34D399]" />
                </div>
                <div>
                  <div className="flex items-center gap-1.5">
                    <span className="font-bold text-base tracking-tight theme-text-primary">
                      GreenOps
                    </span>
                    <span className="w-1.5 h-1.5 rounded-full bg-[#16845B] dark:bg-[#34D399]" />
                  </div>
                  <span className="block text-[11px] theme-text-secondary font-medium">
                    Hybrid Cloud & Sustainability
                  </span>
                </div>
              </div>

              {onClose && (
                <button
                  type="button"
                  onClick={onClose}
                  className="lg:hidden p-1.5 rounded-full glass-pill theme-text-secondary hover:opacity-100"
                  aria-label="Close navigation drawer"
                >
                  <X className="w-4 h-4" />
                </button>
              )}
            </div>

            {/* Navigation Links */}
            <nav
              className="mt-4 space-y-1 overflow-y-auto"
              aria-label="Module Navigation"
            >
              <div className="px-3 pb-2 text-[10px] font-semibold uppercase tracking-widest theme-text-secondary">
                Platform Modules
              </div>
              {NAVIGATION_ITEMS.map((item) => {
                const Icon = item.icon
                const isActive = activeTab === item.id
                const isSustainability = item.id === 'sustainability'
                return (
                  <button
                    key={item.id}
                    type="button"
                    onClick={() => handleSelect(item.id)}
                    aria-current={isActive ? 'page' : undefined}
                    className={`w-full flex items-center justify-between px-3.5 py-2.5 rounded-full text-xs font-medium transition-all focus:outline-none focus-visible:ring-2 focus-visible:ring-[#16845B] ${
                      isActive
                        ? 'bg-[#111312] text-white dark:bg-white dark:text-[#111312] shadow-xs'
                        : 'theme-text-secondary hover:bg-black/4 dark:hover:bg-white/6'
                    }`}
                  >
                    <div className="flex items-center gap-3 truncate">
                      <Icon
                        className={`w-4 h-4 shrink-0 ${
                          isActive
                            ? isSustainability
                              ? 'text-[#34D399] dark:text-[#16845B]'
                              : 'text-current'
                            : isSustainability
                            ? 'text-[#16845B] dark:text-[#34D399]'
                            : 'opacity-75'
                        }`}
                      />
                      <span className="truncate">{item.label}</span>
                    </div>

                    <div className="flex items-center gap-1.5">
                      {item.badgeCount && (
                        <span
                          className={`px-2 py-0.5 rounded-full text-[10px] font-semibold ${
                            isActive
                              ? 'bg-white/20 text-white dark:bg-black/15 dark:text-[#111312]'
                              : 'theme-emerald-badge'
                          }`}
                        >
                          {item.badgeCount}
                        </span>
                      )}
                      {isActive && (
                        <span className="w-1.5 h-1.5 rounded-full bg-[#34D399] dark:bg-[#16845B]" />
                      )}
                    </div>
                  </button>
                )
              })}
            </nav>
          </div>

          {/* Dark Frosted Glass System Footer Card */}
          <div className="mt-4 glass-panel-dark rounded-[20px] p-3.5">
            <div className="flex items-center justify-between text-xs">
              <span className="font-medium text-white">Telemetry Engine</span>
              <span className="inline-flex items-center gap-1 text-[10px] font-mono px-2 py-0.5 rounded-full bg-white/10 text-[#6EE7B7]">
                <span className="w-1.5 h-1.5 rounded-full bg-[#34D399]" />
                Ready
              </span>
            </div>
            <p className="text-[11px] text-white/65 mt-1 leading-snug">
              Zero-budget hybrid prototype · FastAPI & Recharts
            </p>
          </div>
        </div>
      </aside>
    </>
  )
}
