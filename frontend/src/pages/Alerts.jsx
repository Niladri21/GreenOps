import React, { useEffect, useState, useCallback } from 'react'
import { Bell, AlertTriangle, CheckCircle2, Clock } from 'lucide-react'
import MetricCard from '../components/common/MetricCard'
import GlassCard from '../components/common/GlassCard'
import SectionHeader from '../components/common/SectionHeader'
import FilterBar from '../components/common/FilterBar'
import StatusBadge from '../components/common/StatusBadge'
import DataBadge from '../components/common/DataBadge'
import EmptyState from '../components/common/EmptyState'
import LoadingSpinner from '../components/common/LoadingSpinner'
import ErrorMessage from '../components/common/ErrorMessage'
import { DATA_CLASSIFICATION } from '../constants/dataClassification'
import { monitoringService } from '../services/monitoringService'

export default function Alerts({ searchQuery = '', refreshKey = 0 }) {
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState(null)
  const [metricsOverview, setMetricsOverview] = useState(null)
  const [activities, setActivities] = useState([])
  const [localSearch, setLocalSearch] = useState('')
  const [statusFilter, setStatusFilter] = useState('ALL')

  const loadAlerts = useCallback(async () => {
    setLoading(true)
    setError(null)
    try {
      const [overviewRes, activitiesRes] = await Promise.all([
        monitoringService.getMetricsOverview(),
        monitoringService.getRecentActivities(),
      ])
      setMetricsOverview(overviewRes)
      setActivities(Array.isArray(activitiesRes) ? activitiesRes : [])
    } catch (err) {
      setError(err?.message || 'Unable to load alerts and monitoring events.')
    } finally {
      setLoading(false)
    }
  }, [])

  useEffect(() => {
    loadAlerts()
  }, [loadAlerts, refreshKey])

  if (loading && !metricsOverview) {
    return <LoadingSpinner label="Loading alerts & monitoring events..." />
  }

  if (error) {
    return (
      <ErrorMessage
        title="Alert Stream Unavailable"
        message={error}
        onRetry={loadAlerts}
      />
    )
  }

  const combinedSearch = (localSearch || searchQuery).trim().toLowerCase()

  const filteredEvents = activities.filter((ev) => {
    const matchesStatus =
      statusFilter === 'ALL' || ev.status === statusFilter
    const matchesSearch =
      !combinedSearch ||
      ev.server.toLowerCase().includes(combinedSearch) ||
      ev.activity.toLowerCase().includes(combinedSearch) ||
      ev.status.toLowerCase().includes(combinedSearch)

    return matchesStatus && matchesSearch
  })

  const warningCount = activities.filter((a) => a.status === 'Warning').length
  const pendingCount = activities.filter((a) => a.status === 'Pending').length
  const successCount = activities.filter((a) => a.status === 'Success').length

  return (
    <div className="space-y-6">
      {/* Alert KPI Summary */}
      <div className="grid grid-cols-1 sm:grid-cols-3 gap-5">
        <MetricCard
          title="Active Infrastructure Alerts"
          value={String(metricsOverview?.activeAlerts ?? warningCount)}
          unit="Active"
          description="Threshold breaches requiring operator attention"
          icon={AlertTriangle}
          variant="dark"
          classification={DATA_CLASSIFICATION.SIMULATED}
        />
        <MetricCard
          title="Pending Action Events"
          value={String(pendingCount)}
          unit="Pending"
          description="Optimization & maintenance advisories in queue"
          icon={Clock}
          color="monochrome"
          classification={DATA_CLASSIFICATION.SIMULATED}
        />
        <MetricCard
          title="Resolved / Healthy Checks"
          value={String(successCount)}
          unit="Events"
          description="Completed telemetry & power-policy verifications"
          icon={CheckCircle2}
          color="emerald"
          classification={DATA_CLASSIFICATION.SIMULATED}
        />
      </div>

      {/* Filter Bar */}
      <FilterBar
        searchValue={localSearch}
        onSearchChange={setLocalSearch}
        searchPlaceholder="Filter alerts by server, description, or status..."
        filters={[
          { label: 'All Events', value: 'ALL', count: activities.length },
          { label: 'Warning', value: 'Warning', count: warningCount },
          { label: 'Pending', value: 'Pending', count: pendingCount },
          { label: 'Success', value: 'Success', count: successCount },
        ]}
        activeFilter={statusFilter}
        onFilterChange={setStatusFilter}
        rightSlot={<DataBadge type={DATA_CLASSIFICATION.SIMULATED} />}
      />

      {/* Alert & Activity Feed */}
      <GlassCard className="space-y-4">
        <SectionHeader
          title="Infrastructure Alert & Event Stream"
          subtitle="Chronological log of threshold alerts, optimization triggers, and health checks"
        />

        {filteredEvents.length === 0 ? (
          <EmptyState
            icon={Bell}
            title="No Matching Alerts"
            description="No alert or event records match your active filter criteria."
          />
        ) : (
          <div className="divide-y theme-divider">
            {filteredEvents.map((ev) => (
              <div
                key={ev.id || ev.server}
                className="py-4 first:pt-0 last:pb-0 flex flex-col sm:flex-row sm:items-center justify-between gap-3"
              >
                <div className="space-y-1">
                  <div className="flex items-center gap-2.5 flex-wrap">
                    <span className="font-mono text-xs font-semibold theme-text-primary">
                      {ev.server}
                    </span>
                    <StatusBadge status={ev.status} />
                    <DataBadge
                      type={ev.classification || DATA_CLASSIFICATION.SIMULATED}
                      size="xs"
                    />
                  </div>
                  <p className="text-sm theme-text-primary font-medium mt-1">
                    {ev.activity}
                  </p>
                </div>

                <div className="text-xs font-mono theme-text-secondary shrink-0">
                  {ev.time}
                </div>
              </div>
            ))}
          </div>
        )}
      </GlassCard>
    </div>
  )
}
