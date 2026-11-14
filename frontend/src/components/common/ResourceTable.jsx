import React from 'react'
import { Server, Cloud, HardDrive } from 'lucide-react'
import StatusBadge from './StatusBadge'
import EmptyState from './EmptyState'

export default function ResourceTable({
  resources = [],
  emptyTitle = 'No Infrastructure Resources Found',
  emptyDescription = 'No infrastructure nodes match the current filter criteria.',
  showExtendedColumns = false,
}) {
  if (!resources || resources.length === 0) {
    return (
      <EmptyState
        icon={Server}
        title={emptyTitle}
        description={emptyDescription}
      />
    )
  }

  return (
    <div className="overflow-x-auto">
      <table className="w-full text-left text-xs">
        <thead>
          <tr className="border-b theme-divider theme-text-secondary glass-subpanel">
            <th className="py-3.5 px-4 font-medium rounded-tl-xl">
              Resource Name & ID
            </th>
            <th className="py-3.5 px-4 font-medium">Environment</th>
            <th className="py-3.5 px-4 font-medium">Instance / Hardware</th>
            {showExtendedColumns && (
              <th className="py-3.5 px-4 font-medium">Operating System</th>
            )}
            <th className="py-3.5 px-4 font-medium">Provisioned Capacity</th>
            <th className="py-3.5 px-4 font-medium">Region / Location</th>
            {showExtendedColumns && (
              <th className="py-3.5 px-4 font-medium">
                Node Telemetry (CPU/RAM/Disk)
              </th>
            )}
            <th className="py-3.5 px-4 font-medium rounded-tr-xl">Status</th>
          </tr>
        </thead>
        <tbody className="divide-y theme-divider">
          {resources.map((item) => {
            const isAws = item.environment === 'AWS'
            const EnvIcon = isAws ? Cloud : HardDrive
            return (
              <tr
                key={item.id}
                className="hover:bg-black/3 dark:hover:bg-white/4 transition-colors"
              >
                <td className="py-4 px-4">
                  <div className="font-semibold theme-text-primary">
                    {item.name}
                  </div>
                  <div className="text-[11px] font-mono theme-text-secondary mt-0.5">
                    {item.id}
                  </div>
                </td>
                <td className="py-4 px-4">
                  <span
                    className={`inline-flex items-center gap-1.5 px-2.5 py-1 rounded-full text-[11px] font-medium border ${
                      isAws
                        ? 'glass-pill theme-text-primary'
                        : 'theme-emerald-badge'
                    }`}
                  >
                    <EnvIcon className="w-3 h-3" />
                    {item.environment}
                  </span>
                </td>
                <td className="py-4 px-4 theme-text-primary font-medium">
                  {item.type}
                </td>
                {showExtendedColumns && (
                  <td className="py-4 px-4 theme-text-secondary">
                    {item.os || 'Not provided'}
                  </td>
                )}
                <td className="py-4 px-4 font-mono theme-text-secondary">
                  {item.capacity}
                </td>
                <td className="py-4 px-4 theme-text-secondary">
                  {item.region}
                </td>
                {showExtendedColumns && (
                  <td className="py-4 px-4 theme-text-secondary">
                    {item.cpu !== undefined ? (
                      <span className="font-mono theme-text-primary">
                        CPU: {item.cpu}% · RAM: {item.ram ?? 'N/A'}%
                      </span>
                    ) : (
                      <span className="inline-flex items-center px-2.5 py-0.5 rounded-full glass-pill text-[11px] theme-text-secondary">
                        Aggregate only (per-node pending API)
                      </span>
                    )}
                  </td>
                )}
                <td className="py-4 px-4">
                  <StatusBadge status={item.status} />
                </td>
              </tr>
            )
          })}
        </tbody>
      </table>
    </div>
  )
}
