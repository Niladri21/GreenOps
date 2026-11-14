import React, { useEffect, useState, useCallback } from 'react'
import { Cloud, Cpu, Activity, Sliders, ShieldCheck } from 'lucide-react'
import {
  ResponsiveContainer,
  AreaChart,
  Area,
  XAxis,
  YAxis,
  CartesianGrid,
  Tooltip,
} from 'recharts'
import MetricCard from '../components/common/MetricCard'
import GlassCard from '../components/common/GlassCard'
import ChartCard from '../components/common/ChartCard'
import SectionHeader from '../components/common/SectionHeader'
import ResourceTable from '../components/common/ResourceTable'
import RecommendationCard from '../components/common/RecommendationCard'
import DataBadge from '../components/common/DataBadge'
import LoadingSpinner from '../components/common/LoadingSpinner'
import ErrorMessage from '../components/common/ErrorMessage'
import { useTheme } from '../context/ThemeContext'
import { DATA_CLASSIFICATION } from '../constants/dataClassification'
import { infrastructureService } from '../services/infrastructureService'
import { monitoringService } from '../services/monitoringService'
import { optimizationService } from '../services/optimizationService'

export default function AwsMonitoring({ searchQuery = '', refreshKey = 0 }) {
  const { chartTheme } = useTheme()
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState(null)
  const [data, setData] = useState(null)

  const loadAwsData = useCallback(async () => {
    setLoading(true)
    setError(null)
    try {
      const [summary, resources, metricsOverview, timeSeries, recommendations] =
        await Promise.all([
          infrastructureService.getSummary(),
          infrastructureService.getResources(),
          monitoringService.getMetricsOverview(),
          monitoringService.getTimeSeriesTelemetry(),
          optimizationService.getRecommendations(),
        ])

      setData({
        summary,
        awsResources: (Array.isArray(resources) ? resources : []).filter(
          (r) => r.environment === 'AWS'
        ),
        metricsOverview,
        timeSeries: Array.isArray(timeSeries) ? timeSeries : [],
        awsRecommendations: (recommendations?.items || []).filter(
          (rec) =>
            rec.affectedServer.toLowerCase().includes('t3.') ||
            rec.affectedServer.toLowerCase().includes('c5.') ||
            rec.affectedServer.toLowerCase().includes('prod-api')
        ),
      })
    } catch (err) {
      setError(err?.message || 'Unable to load AWS monitoring data.')
    } finally {
      setLoading(false)
    }
  }, [])

  useEffect(() => {
    loadAwsData()
  }, [loadAwsData, refreshKey])

  if (loading && !data) {
    return <LoadingSpinner label="Loading AWS CloudWatch & EC2 telemetry..." />
  }

  if (error) {
    return (
      <ErrorMessage
        title="AWS Monitoring Unavailable"
        message={error}
        onRetry={loadAwsData}
      />
    )
  }

  const {
    summary,
    awsResources,
    metricsOverview,
    timeSeries,
    awsRecommendations,
  } = data

  const q = searchQuery.trim().toLowerCase()
  const filteredAws = q
    ? awsResources.filter(
        (r) =>
          r.name.toLowerCase().includes(q) ||
          r.id.toLowerCase().includes(q) ||
          r.type.toLowerCase().includes(q) ||
          r.region.toLowerCase().includes(q)
      )
    : awsResources

  return (
    <div className="space-y-6">
      {/* AWS KPI Row */}
      <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-5">
        <MetricCard
          title="Monitored EC2 Instances"
          value={String(summary?.awsCount ?? 18)}
          unit="Instances"
          description="Registered AWS cloud compute nodes"
          icon={Cloud}
          variant="dark"
          classification={DATA_CLASSIFICATION.SIMULATED}
        />
        <MetricCard
          title="Cluster Avg CPU Load"
          value={String(metricsOverview?.avgCpuPercent ?? 54.2)}
          unit="%"
          description="Aggregate utilization across monitored fleet"
          icon={Cpu}
          color="monochrome"
          classification={DATA_CLASSIFICATION.SIMULATED}
        />
        <MetricCard
          title="Network Throughput"
          value={String(metricsOverview?.networkThroughputMbps ?? 340.5)}
          unit="Mbps"
          description="Aggregate VPC ingress & egress telemetry"
          icon={Activity}
          color="emerald"
          classification={DATA_CLASSIFICATION.SIMULATED}
        />
        <MetricCard
          title="Right-Sizing Opportunities"
          value={String(awsRecommendations.length)}
          unit="Advisories"
          description="EC2 instance optimization candidates"
          icon={Sliders}
          color="emerald"
          classification={DATA_CLASSIFICATION.SIMULATED}
        />
      </div>

      {/* Telemetry Stream & Prototype Notice */}
      <div className="grid grid-cols-1 lg:grid-cols-12 gap-6">
        <div className="lg:col-span-8">
          <ChartCard
            title="AWS Compute Utilization Trend"
            subtitle="Time-series CPU (%) and memory (%) telemetry across hybrid collector stream"
            classification={DATA_CLASSIFICATION.SIMULATED}
          >
            <ResponsiveContainer width="100%" height="100%">
              <AreaChart
                data={timeSeries}
                margin={{ top: 10, right: 12, left: -16, bottom: 0 }}
              >
                <defs>
                  <linearGradient id="awsCpuFill" x1="0" y1="0" x2="0" y2="1">
                    <stop
                      offset="5%"
                      stopColor={chartTheme.emeraldSeries}
                      stopOpacity={0.28}
                    />
                    <stop
                      offset="95%"
                      stopColor={chartTheme.emeraldSeries}
                      stopOpacity={0.02}
                    />
                  </linearGradient>
                </defs>
                <CartesianGrid
                  strokeDasharray="3 3"
                  stroke={chartTheme.grid}
                  vertical={false}
                />
                <XAxis
                  dataKey="time"
                  stroke={chartTheme.axis}
                  fontSize={11}
                  tickLine={false}
                  axisLine={{ stroke: chartTheme.grid }}
                />
                <YAxis
                  domain={[0, 100]}
                  unit="%"
                  stroke={chartTheme.axis}
                  fontSize={11}
                  tickLine={false}
                  axisLine={false}
                />
                <Tooltip
                  contentStyle={chartTheme.tooltipStyle}
                  itemStyle={chartTheme.tooltipItemStyle}
                />
                <Area
                  type="monotone"
                  dataKey="cpu"
                  name="CPU Utilization (%)"
                  stroke={chartTheme.emeraldSeries}
                  strokeWidth={2.25}
                  fill="url(#awsCpuFill)"
                />
              </AreaChart>
            </ResponsiveContainer>
          </ChartCard>
        </div>

        <GlassCard className="lg:col-span-4 flex flex-col justify-between gap-4">
          <div className="space-y-3">
            <div className="flex items-center justify-between">
              <span className="text-xs font-semibold uppercase tracking-wider theme-text-secondary">
                Zero-Budget Architecture
              </span>
              <ShieldCheck className="w-4 h-4 text-[#16845B] dark:text-[#34D399]" />
            </div>
            <h3 className="text-base font-bold theme-text-primary">
              AWS Monitoring Scope
            </h3>
            <p className="text-xs theme-text-secondary leading-relaxed">
              GreenOps operates on a zero-budget prototype model. No paid AWS API calls or live instance mutations are triggered from the frontend.
            </p>
            <div className="p-3.5 glass-subpanel space-y-2 text-xs">
              <div className="flex justify-between">
                <span className="theme-text-secondary">Primary Region</span>
                <span className="font-mono font-medium theme-text-primary">
                  us-east-1
                </span>
              </div>
              <div className="flex justify-between">
                <span className="theme-text-secondary">Instance Families</span>
                <span className="font-mono font-medium theme-text-primary">
                  t3.xlarge, c5.large
                </span>
              </div>
              <div className="flex justify-between">
                <span className="theme-text-secondary">
                  RAM / Disk Telemetry
                </span>
                <span className="font-medium text-[#16845B] dark:text-[#34D399]">
                  Agent-Assisted
                </span>
              </div>
            </div>
          </div>

          <div className="pt-3 border-t theme-divider flex items-center justify-between text-xs theme-text-secondary">
            <span>Data Classification</span>
            <DataBadge type={DATA_CLASSIFICATION.SIMULATED} size="xs" />
          </div>
        </GlassCard>
      </div>

      {/* AWS Instance Inventory */}
      <GlassCard className="space-y-4">
        <SectionHeader
          title="AWS EC2 Resource Inventory"
          subtitle="Registered cloud compute nodes reported by /api/v1/infrastructure/resources"
          badge={<DataBadge type={DATA_CLASSIFICATION.SIMULATED} size="xs" />}
        />
        <ResourceTable
          resources={filteredAws}
          showExtendedColumns={true}
          emptyTitle="No AWS Instances Found"
          emptyDescription="No AWS EC2 resources match your current search query."
        />
      </GlassCard>

      {/* AWS Optimization Opportunities */}
      {awsRecommendations.length > 0 && (
        <div className="space-y-3">
          <SectionHeader
            title="AWS Right-Sizing Advisories"
            subtitle="EC2 instance optimization proposals from /api/v1/optimization/recommendations"
          />
          {awsRecommendations.map((rec) => (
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
