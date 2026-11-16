import React, { useEffect, useState, useCallback } from 'react'
import { HardDrive, Zap, Activity, Server } from 'lucide-react'
import MetricCard from '../components/common/MetricCard'
import GlassCard from '../components/common/GlassCard'
import SectionHeader from '../components/common/SectionHeader'
import ProgressRing from '../components/common/ProgressRing'
import ResourceTable from '../components/common/ResourceTable'
import RecommendationCard from '../components/common/RecommendationCard'
import DataBadge from '../components/common/DataBadge'
import LoadingSpinner from '../components/common/LoadingSpinner'
import ErrorMessage from '../components/common/ErrorMessage'
import { DATA_CLASSIFICATION } from '../constants/dataClassification'
import { infrastructureService } from '../services/infrastructureService'
import { monitoringService } from '../services/monitoringService'
import { sustainabilityService } from '../services/sustainabilityService'
import { optimizationService } from '../services/optimizationService'

export default function OnPremMonitoring({ searchQuery = '', refreshKey = 0 }) {
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState(null)
  const [data, setData] = useState(null)

  const loadOnPremData = useCallback(async () => {
    setLoading(true)
    setError(null)
    try {
      const [
        summary,
        resources,
        metricsOverview,
        sustainabilityMetrics,
        recommendations,
      ] = await Promise.all([
        infrastructureService.getSummary(),
        infrastructureService.getResources(),
        monitoringService.getMetricsOverview(),
        sustainabilityService.getMetrics(),
        optimizationService.getRecommendations(),
      ])

      setData({
        summary,
        onPremResources: (Array.isArray(resources) ? resources : []).filter(
          (r) => r.environment === 'On-Premises'
        ),
        metricsOverview,
        sustainabilityMetrics,
        onPremRecommendations: (recommendations?.items || []).filter((rec) =>
          rec.affectedServer.toLowerCase().includes('onprem')
        ),
      })
    } catch (err) {
      setError(err?.message || 'Unable to load on-premises telemetry.')
    } finally {
      setLoading(false)
    }
  }, [])

  useEffect(() => {
    loadOnPremData()
  }, [loadOnPremData, refreshKey])

  if (loading && !data) {
    return <LoadingSpinner label="Loading on-premises rack telemetry..." />
  }

  if (error) {
    return (
      <ErrorMessage
        title="On-Premises Telemetry Error"
        message={error}
        onRetry={loadOnPremData}
      />
    )
  }

  const {
    summary,
    onPremResources,
    metricsOverview,
    sustainabilityMetrics,
    onPremRecommendations,
  } = data

  const q = searchQuery.trim().toLowerCase()
  const filteredNodes = q
    ? onPremResources.filter(
        (r) =>
          r.name.toLowerCase().includes(q) ||
          r.id.toLowerCase().includes(q) ||
          r.type.toLowerCase().includes(q) ||
          r.region.toLowerCase().includes(q)
      )
    : onPremResources

  return (
    <div className="space-y-6">
      {/* KPI Strip */}
      <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-5">
        <MetricCard
          title="Physical Rack Servers"
          value={String(summary?.onPremCount ?? 6)}
          unit="Servers"
          description="Datacenter-Alpha (Rack 1) bare-metal fleet"
          icon={HardDrive}
          variant="dark"
          classification={DATA_CLASSIFICATION.SIMULATED}
        />
        <MetricCard
          title="Memory Utilization"
          value={String(metricsOverview?.avgMemoryPercent ?? 62.8)}
          unit="%"
          description="Cluster RAM consumption"
          icon={Server}
          color="monochrome"
          classification={DATA_CLASSIFICATION.SIMULATED}
        />
        <MetricCard
          title="Estimated Power Draw"
          value={String(sustainabilityMetrics?.estimatedPowerKw ?? 1.68)}
          unit="kW"
          description={`Facility PUE Factor: ${
            sustainabilityMetrics?.pueFactor ?? 1.25
          }`}
          icon={Zap}
          color="emerald"
          classification={DATA_CLASSIFICATION.ESTIMATED}
        />
        <MetricCard
          title="Network Throughput"
          value={String(metricsOverview?.networkThroughputMbps ?? 340.5)}
          unit="Mbps"
          description="Aggregate rack switch throughput"
          icon={Activity}
          color="monochrome"
          classification={DATA_CLASSIFICATION.SIMULATED}
        />
      </div>

      {/* Utilization Rings & Telemetry Integrity Notice */}
      <div className="grid grid-cols-1 lg:grid-cols-12 gap-6">
        <GlassCard className="lg:col-span-7 flex flex-col justify-between gap-5">
          <SectionHeader
            title="Cluster Resource Utilization"
            subtitle="Aggregate CPU and memory utilization across monitored nodes"
            badge={<DataBadge type={DATA_CLASSIFICATION.SIMULATED} size="xs" />}
          />

          <div className="grid grid-cols-1 sm:grid-cols-2 gap-6 p-4 glass-subpanel">
            <ProgressRing
              value={metricsOverview?.avgCpuPercent ?? 54.2}
              size={88}
              strokeWidth={8}
              label="CPU Load"
              sublabel="Aggregate compute utilization"
              tone="monochrome"
            />
            <ProgressRing
              value={metricsOverview?.avgMemoryPercent ?? 62.8}
              size={88}
              strokeWidth={8}
              label="Memory Load"
              sublabel="Physical RAM allocation"
              tone="emerald"
            />
          </div>

          <div className="text-xs theme-text-secondary flex items-center justify-between pt-2 border-t theme-divider">
            <span>Disk Usage Telemetry:</span>
            <span className="font-mono theme-text-primary">
              Not supplied by baseline /monitoring/overview endpoint
            </span>
          </div>
        </GlassCard>

        <GlassCard
          variant="muted"
          className="lg:col-span-5 flex flex-col justify-between gap-4"
        >
          <div className="space-y-3">
            <span className="text-[11px] font-semibold uppercase tracking-wider theme-text-secondary">
              Telemetry Governance
            </span>
            <h3 className="text-base font-bold theme-text-primary">
              Measured vs. Simulated Distinction
            </h3>
            <p className="text-xs theme-text-secondary leading-relaxed">
              When the local GreenOps Monitoring Agent (<code className="font-mono">psutil</code> collector) streams host metrics to the FastAPI backend, telemetry is badged as{' '}
              <strong className="theme-text-primary">MEASURED</strong>. When running in offline frontend preview mode, values fall back to isolated{' '}
              <strong className="theme-text-primary">SIMULATED</strong> datasets.
            </p>
            <div className="flex flex-wrap items-center gap-2 pt-2">
              <DataBadge type={DATA_CLASSIFICATION.MEASURED} size="xs" />
              <DataBadge type={DATA_CLASSIFICATION.ESTIMATED} size="xs" />
              <DataBadge type={DATA_CLASSIFICATION.SIMULATED} size="xs" />
            </div>
          </div>
          <div className="p-3.5 glass-subpanel text-xs flex items-center justify-between">
            <span className="theme-text-secondary">Active Collector Mode</span>
            <span className="font-mono font-semibold theme-text-primary">
              Simulated Fallback
            </span>
          </div>
        </GlassCard>
      </div>

      {/* Physical Server Inventory */}
      <GlassCard className="space-y-4">
        <SectionHeader
          title="On-Premises Server Inventory"
          subtitle="Bare-metal nodes registered in Datacenter-Alpha"
          badge={<DataBadge type={DATA_CLASSIFICATION.SIMULATED} size="xs" />}
        />
        <ResourceTable
          resources={filteredNodes}
          showExtendedColumns={true}
          emptyTitle="No On-Premises Servers Found"
          emptyDescription="No physical servers match your search filter."
        />
      </GlassCard>

      {/* Hardware Power Management Recommendations */}
      {onPremRecommendations.length > 0 && (
        <div className="space-y-3">
          <SectionHeader
            title="On-Premises Power & Storage Advisories"
            subtitle="Hardware optimization opportunities from /api/v1/optimization/recommendations"
          />
          {onPremRecommendations.map((rec) => (
            <RecommendationCard
              key={rec.id}
              recommendation={rec}
              defaultExpanded={true}
            />
          ))}
        </div>
      )}
    </div>
  )
}
