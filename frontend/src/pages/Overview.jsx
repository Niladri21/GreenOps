import React, { useEffect, useState, useCallback } from 'react'
import {
  Server,
  Zap,
  Leaf,
  AlertTriangle,
  BrainCircuit,
  Sliders,
  ArrowRight,
  Cloud,
  HardDrive,
  CheckCircle2,
} from 'lucide-react'
import {
  ResponsiveContainer,
  LineChart,
  Line,
  XAxis,
  YAxis,
  CartesianGrid,
  Tooltip,
  Legend,
  AreaChart,
  Area,
} from 'recharts'
import MetricCard from '../components/common/MetricCard'
import GlassCard from '../components/common/GlassCard'
import ChartCard from '../components/common/ChartCard'
import SectionHeader from '../components/common/SectionHeader'
import ProgressRing from '../components/common/ProgressRing'
import DataBadge from '../components/common/DataBadge'
import StatusBadge from '../components/common/StatusBadge'
import LoadingSpinner from '../components/common/LoadingSpinner'
import ErrorMessage from '../components/common/ErrorMessage'
import EmptyState from '../components/common/EmptyState'
import ResourceTable from '../components/common/ResourceTable'
import { useTheme } from '../context/ThemeContext'
import { DATA_CLASSIFICATION } from '../constants/dataClassification'
import { infrastructureService } from '../services/infrastructureService'
import { monitoringService } from '../services/monitoringService'
import { sustainabilityService } from '../services/sustainabilityService'
import { mlService } from '../services/mlService'
import { optimizationService } from '../services/optimizationService'

export default function Overview({
  searchQuery = '',
  onSelectTab,
  refreshKey = 0,
}) {
  const { chartTheme } = useTheme()
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState(null)
  const [dashboardData, setDashboardData] = useState(null)

  const loadDashboardData = useCallback(async () => {
    setLoading(true)
    setError(null)
    try {
      const [
        summary,
        resources,
        metricsOverview,
        timeSeries,
        recentActivities,
        sustainabilityMetrics,
        dailyEnergy,
        mlInsights,
        recommendations,
      ] = await Promise.all([
        infrastructureService.getSummary(),
        infrastructureService.getResources(),
        monitoringService.getMetricsOverview(),
        monitoringService.getTimeSeriesTelemetry(),
        monitoringService.getRecentActivities(),
        sustainabilityService.getMetrics(),
        sustainabilityService.getDailyEnergySeries(),
        mlService.getInsights(),
        optimizationService.getRecommendations(),
      ])

      setDashboardData({
        summary,
        resources: Array.isArray(resources) ? resources : [],
        metricsOverview,
        timeSeries: Array.isArray(timeSeries) ? timeSeries : [],
        recentActivities: Array.isArray(recentActivities)
          ? recentActivities
          : [],
        sustainabilityMetrics,
        dailyEnergy: Array.isArray(dailyEnergy) ? dailyEnergy : [],
        mlInsights,
        recommendations,
      })
    } catch (err) {
      setError(err?.message || 'Unable to load dashboard telemetry data.')
    } finally {
      setLoading(false)
    }
  }, [])

  useEffect(() => {
    loadDashboardData()
  }, [loadDashboardData, refreshKey])

  if (loading && !dashboardData) {
    return (
      <LoadingSpinner label="Synchronizing hybrid infrastructure & sustainability telemetry..." />
    )
  }

  if (error) {
    return (
      <ErrorMessage
        title="Overview Telemetry Unavailable"
        message={error}
        onRetry={loadDashboardData}
      />
    )
  }

  const {
    summary,
    resources,
    metricsOverview,
    timeSeries,
    recentActivities,
    sustainabilityMetrics,
    dailyEnergy,
    mlInsights,
    recommendations,
  } = dashboardData

  const normalizedQuery = searchQuery.trim().toLowerCase()

  const filteredResources = normalizedQuery
    ? resources.filter(
        (item) =>
          item.name.toLowerCase().includes(normalizedQuery) ||
          item.id.toLowerCase().includes(normalizedQuery) ||
          item.environment.toLowerCase().includes(normalizedQuery) ||
          item.type.toLowerCase().includes(normalizedQuery) ||
          item.region.toLowerCase().includes(normalizedQuery)
      )
    : resources

  const filteredActivities = normalizedQuery
    ? recentActivities.filter(
        (act) =>
          act.server.toLowerCase().includes(normalizedQuery) ||
          act.activity.toLowerCase().includes(normalizedQuery) ||
          act.status.toLowerCase().includes(normalizedQuery)
      )
    : recentActivities

  return (
    <div className="space-y-6">
      {/* BENTO ROW 1: Large Dark Glass Infrastructure Overview Card + 4 Glass Metric Cards */}
      <div className="grid grid-cols-1 lg:grid-cols-12 gap-5">
        {/* Large Dark Feature Glass Surface: Infrastructure Overview */}
        <GlassCard
          variant="dark"
          className="lg:col-span-5 flex flex-col justify-between gap-6"
        >
          <div className="flex items-start justify-between gap-3">
            <div>
              <span className="text-[11px] font-mono uppercase tracking-widest text-white/60">
                Fleet Telemetry Summary
              </span>
              <h2 className="text-xl font-bold tracking-tight text-white mt-1">
                Infrastructure Overview
              </h2>
            </div>
            <DataBadge
              type={DATA_CLASSIFICATION.SIMULATED}
              size="xs"
              variant="dark"
            />
          </div>

          {/* Primary Fleet Numerals */}
          <div className="grid grid-cols-2 gap-4">
            <div className="glass-dark-subpanel p-4">
              <div className="flex items-center justify-between text-xs text-white/70">
                <span>Monitored Servers</span>
                <Server className="w-4 h-4 text-white" />
              </div>
              <div className="text-3xl font-bold text-white mt-2">
                {summary?.totalResources ?? 24}
              </div>
              <div className="flex items-center gap-3 text-[11px] text-white/70 mt-2">
                <span className="inline-flex items-center gap-1">
                  <Cloud className="w-3 h-3 text-white" />
                  {summary?.awsCount ?? 18} AWS
                </span>
                <span className="inline-flex items-center gap-1">
                  <HardDrive className="w-3 h-3 text-[#6EE7B7]" />
                  {summary?.onPremCount ?? 6} On-Prem
                </span>
              </div>
            </div>

            <div className="glass-dark-subpanel p-4">
              <div className="flex items-center justify-between text-xs text-white/70">
                <span>Healthy Resources</span>
                <CheckCircle2 className="w-4 h-4 text-[#6EE7B7]" />
              </div>
              <div className="text-3xl font-bold text-white mt-2">
                {summary?.activeCount ?? 22}
                <span className="text-sm font-normal text-white/60 ml-1.5">
                  / {summary?.totalResources ?? 24}
                </span>
              </div>
              <div className="text-[11px] text-[#6EE7B7] mt-2 font-medium">
                {summary?.inactiveCount ?? 2} inactive / standby nodes
              </div>
            </div>
          </div>

          {/* Utilization Rings inside Dark Glass Card */}
          <div className="glass-dark-subpanel p-4 grid grid-cols-1 sm:grid-cols-2 gap-4">
            <ProgressRing
              value={metricsOverview?.avgCpuPercent ?? 54.2}
              size={68}
              strokeWidth={6}
              label="Avg CPU Utilization"
              sublabel="Aggregate fleet load"
              tone="emerald"
              variant="dark"
            />
            <ProgressRing
              value={metricsOverview?.avgMemoryPercent ?? 62.8}
              size={68}
              strokeWidth={6}
              label="Avg RAM Utilization"
              sublabel={`${
                metricsOverview?.networkThroughputMbps ?? 340.5
              } Mbps net`}
              tone="monochrome"
              variant="dark"
            />
          </div>
        </GlassCard>

        {/* 4 Frosted-Glass Metric Cards (2x2 Bento Grid) */}
        <div className="lg:col-span-7 grid grid-cols-1 sm:grid-cols-2 gap-5">
          <MetricCard
            title="Estimated Energy Consumption"
            value={Number(
              sustainabilityMetrics?.estimatedEnergyKwh ?? 2350
            ).toLocaleString()}
            unit="kWh"
            description={`Weekly estimate · ${
              sustainabilityMetrics?.estimatedPowerKw ?? 1.68
            } kW active draw`}
            icon={Zap}
            color="emerald"
            classification={DATA_CLASSIFICATION.ESTIMATED}
            trend={`PUE ${sustainabilityMetrics?.pueFactor ?? 1.25}`}
            trendPositive={true}
          />

          <MetricCard
            title="Estimated Carbon Emissions"
            value={Number(
              sustainabilityMetrics?.estimatedCarbonKg ?? 1645
            ).toLocaleString()}
            unit="kg CO₂e"
            description={`Daily rate: ${
              sustainabilityMetrics?.estimatedDailyCarbonKg ?? 2.38
            } kg CO₂e · Grid ${
              sustainabilityMetrics?.gridIntensityGPerKwh ?? 242
            } g/kWh`}
            icon={Leaf}
            color="emerald"
            classification={DATA_CLASSIFICATION.ESTIMATED}
            trend={`-${
              sustainabilityMetrics?.projectedMonthlySavingsKg ?? 46.2
            } kg/mo potential`}
            trendPositive={true}
          />

          <MetricCard
            title="Optimization Opportunities"
            value={String(recommendations?.totalPending ?? 3)}
            unit="Proposals"
            description="Right-sizing & power management advisories ready for review"
            icon={Sliders}
            color="monochrome"
            classification={DATA_CLASSIFICATION.SIMULATED}
            trend={`${(recommendations?.items || []).length} active rules`}
            trendPositive={true}
          />

          <MetricCard
            title="ML Anomaly Detection"
            value={String(mlInsights?.anomaliesDetected ?? 1)}
            unit="Detected"
            description={
              mlInsights?.workloadClass ||
              'Steady-State with Periodic Batch Spikes'
            }
            icon={AlertTriangle}
            color="warning"
            classification={DATA_CLASSIFICATION.SIMULATED}
            trend={`${metricsOverview?.activeAlerts ?? 2} active alerts`}
            trendPositive={false}
          />
        </div>
      </div>

      {/* BENTO ROW 2: Infrastructure Performance & Energy/Sustainability Charts */}
      <div className="grid grid-cols-1 xl:grid-cols-2 gap-6">
        <ChartCard
          title="Infrastructure Performance"
          subtitle="Historical CPU and memory utilization trend across monitored nodes (%)"
          classification={DATA_CLASSIFICATION.SIMULATED}
          footer="Primary monochrome series represents CPU load; emerald series represents memory utilization."
        >
          <ResponsiveContainer width="100%" height="100%">
            <LineChart
              data={timeSeries}
              margin={{ top: 10, right: 12, left: -16, bottom: 0 }}
            >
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
              <Legend wrapperStyle={{ fontSize: '12px', paddingTop: '8px' }} />
              <Line
                type="monotone"
                dataKey="cpu"
                name="CPU Utilization (%)"
                stroke={chartTheme.primarySeries}
                strokeWidth={2.25}
                dot={{ r: 3, fill: chartTheme.primarySeries }}
                activeDot={{ r: 5 }}
              />
              <Line
                type="monotone"
                dataKey="ram"
                name="RAM Utilization (%)"
                stroke={chartTheme.emeraldSeries}
                strokeWidth={2.25}
                dot={{ r: 3, fill: chartTheme.emeraldSeries }}
                activeDot={{ r: 5 }}
              />
            </LineChart>
          </ResponsiveContainer>
        </ChartCard>

        <ChartCard
          title="Energy & Sustainability Trend"
          subtitle="Estimated daily electrical energy usage (kWh) and carbon footprint (kg CO₂e)"
          classification={DATA_CLASSIFICATION.ESTIMATED}
          actions={
            <span className="px-3 py-1 rounded-full text-xs font-medium theme-emerald-badge">
              PUE {sustainabilityMetrics?.pueFactor ?? 1.25} ·{' '}
              {sustainabilityMetrics?.gridIntensityGPerKwh ?? 242} g/kWh
            </span>
          }
          footer="Calculated from server utilization profiles and configurable grid carbon intensity."
        >
          <ResponsiveContainer width="100%" height="100%">
            <AreaChart
              data={dailyEnergy}
              margin={{ top: 10, right: 12, left: -12, bottom: 0 }}
            >
              <defs>
                <linearGradient
                  id="emeraldEnergyFill"
                  x1="0"
                  y1="0"
                  x2="0"
                  y2="1"
                >
                  <stop
                    offset="5%"
                    stopColor={chartTheme.emeraldSeries}
                    stopOpacity={0.32}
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
                dataKey="day"
                stroke={chartTheme.axis}
                fontSize={11}
                tickLine={false}
                axisLine={{ stroke: chartTheme.grid }}
              />
              <YAxis
                stroke={chartTheme.axis}
                fontSize={11}
                tickLine={false}
                axisLine={false}
                unit=" kWh"
              />
              <Tooltip
                contentStyle={chartTheme.tooltipStyle}
                itemStyle={chartTheme.tooltipItemStyle}
              />
              <Legend wrapperStyle={{ fontSize: '12px', paddingTop: '8px' }} />
              <Area
                type="monotone"
                dataKey="energy"
                name="Estimated Energy (kWh)"
                stroke={chartTheme.emeraldSeries}
                strokeWidth={2.25}
                fill="url(#emeraldEnergyFill)"
                fillOpacity={1}
              />
              <Line
                type="monotone"
                dataKey="carbonKg"
                name="Estimated Carbon (kg CO₂e)"
                stroke={chartTheme.primarySeries}
                strokeWidth={1.75}
              />
            </AreaChart>
          </ResponsiveContainer>
        </ChartCard>
      </div>

      {/* BENTO ROW 3: Optimization Overview & ML Insights */}
      <div className="grid grid-cols-1 lg:grid-cols-12 gap-6">
        {/* Optimization Overview */}
        <GlassCard className="lg:col-span-7 flex flex-col justify-between gap-4">
          <SectionHeader
            title="Optimization Overview"
            subtitle="Right-sizing and power-management opportunities from the Optimization module"
            badge={<DataBadge type={DATA_CLASSIFICATION.SIMULATED} size="xs" />}
            action={
              onSelectTab && (
                <button
                  type="button"
                  onClick={() => onSelectTab('optimization')}
                  className="inline-flex items-center gap-1.5 px-3.5 py-1.5 rounded-full glass-pill hover:opacity-90 text-xs font-medium transition-colors"
                >
                  <span>View All ({recommendations?.totalPending ?? 3})</span>
                  <ArrowRight className="w-3.5 h-3.5" />
                </button>
              )
            }
          />

          <div className="space-y-3">
            {(recommendations?.items || []).map((rec) => (
              <div
                key={rec.id}
                className="p-4 glass-subpanel flex flex-col sm:flex-row sm:items-center justify-between gap-3"
              >
                <div className="space-y-1 min-w-0">
                  <div className="flex items-center gap-2 flex-wrap">
                    <span className="font-mono text-[11px] font-semibold theme-text-secondary">
                      {rec.id}
                    </span>
                    <span className="px-2.5 py-0.5 rounded-full text-[11px] font-medium glass-pill theme-text-primary">
                      {rec.category}
                    </span>
                    <StatusBadge status={rec.approvalStatus} />
                  </div>
                  <div className="text-sm font-semibold theme-text-primary truncate">
                    {rec.affectedServer}
                  </div>
                  <p className="text-xs theme-text-secondary">
                    {rec.description}
                  </p>
                </div>

                <div className="shrink-0 sm:text-right">
                  <span className="inline-block px-3 py-1 rounded-full theme-emerald-badge text-xs font-semibold">
                    {rec.estimatedSavings}
                  </span>
                </div>
              </div>
            ))}
          </div>
        </GlassCard>

        {/* ML Insights Summary */}
        <GlassCard className="lg:col-span-5 flex flex-col justify-between gap-4">
          <SectionHeader
            title="ML Insights"
            subtitle="Predictive utilization and automated workload classification"
            badge={<DataBadge type={DATA_CLASSIFICATION.SIMULATED} size="xs" />}
            action={
              onSelectTab && (
                <button
                  type="button"
                  onClick={() => onSelectTab('ml')}
                  className="inline-flex items-center gap-1.5 px-3.5 py-1.5 rounded-full glass-pill hover:opacity-90 text-xs font-medium transition-colors"
                >
                  <span>Inspect ML</span>
                  <ArrowRight className="w-3.5 h-3.5" />
                </button>
              )
            }
          />

          <div className="space-y-3">
            <div className="p-4 glass-panel-dark rounded-2xl">
              <div className="flex items-center justify-between text-xs text-white/70">
                <span>CPU Forecast Advisory</span>
                <BrainCircuit className="w-4 h-4 text-[#6EE7B7]" />
              </div>
              <p className="text-sm font-medium text-white mt-2 leading-relaxed">
                {mlInsights?.forecastSummary}
              </p>
              <p className="text-[11px] text-white/60 mt-2">
                Note: Forecasts represent statistical projections, not guaranteed outcomes.
              </p>
            </div>

            <div className="grid grid-cols-2 gap-3">
              <div className="p-3.5 glass-subpanel">
                <span className="text-[11px] theme-text-secondary block">
                  Workload Classification
                </span>
                <span className="text-xs font-semibold theme-text-primary mt-1 block">
                  {mlInsights?.workloadClass}
                </span>
              </div>
              <div className="p-3.5 glass-subpanel">
                <span className="text-[11px] theme-text-secondary block">
                  Anomalies Flagged
                </span>
                <span className="text-lg font-bold theme-text-primary mt-0.5 block">
                  {mlInsights?.anomaliesDetected ?? 1}{' '}
                  <span className="text-xs font-normal theme-text-secondary">
                    active
                  </span>
                </span>
              </div>
            </div>
          </div>
        </GlassCard>
      </div>

      {/* BENTO ROW 4: Recent Infrastructure Activity & Registered Infrastructure Nodes */}
      <div className="grid grid-cols-1 xl:grid-cols-12 gap-6">
        <GlassCard className="xl:col-span-5 space-y-4">
          <SectionHeader
            title="Recent Infrastructure Activity"
            subtitle="Monitoring events, alerts, and optimization actions"
            badge={<DataBadge type={DATA_CLASSIFICATION.SIMULATED} size="xs" />}
            action={
              onSelectTab && (
                <button
                  type="button"
                  onClick={() => onSelectTab('alerts')}
                  className="text-xs font-medium text-[#16845B] dark:text-[#34D399] hover:underline"
                >
                  All Alerts &rarr;
                </button>
              )
            }
          />

          {filteredActivities.length === 0 ? (
            <EmptyState
              title="No Matching Activity"
              description={`No activity records match "${searchQuery}".`}
            />
          ) : (
            <div className="divide-y theme-divider">
              {filteredActivities.map((act) => (
                <div
                  key={act.id || act.server}
                  className="py-3.5 first:pt-0 last:pb-0 flex items-start justify-between gap-3"
                >
                  <div className="min-w-0">
                    <div className="text-xs font-semibold theme-text-primary font-mono truncate">
                      {act.server}
                    </div>
                    <p className="text-xs theme-text-secondary mt-0.5 leading-relaxed">
                      {act.activity}
                    </p>
                    <span className="text-[11px] theme-text-muted font-mono mt-1 block">
                      {act.time}
                    </span>
                  </div>
                  <div className="shrink-0">
                    <StatusBadge status={act.status} />
                  </div>
                </div>
              ))}
            </div>
          )}
        </GlassCard>

        <GlassCard className="xl:col-span-7 space-y-4">
          <SectionHeader
            title="Registered Infrastructure Nodes"
            subtitle="Active AWS EC2 instances and on-premises physical servers"
            badge={<DataBadge type={DATA_CLASSIFICATION.SIMULATED} size="xs" />}
            action={
              onSelectTab && (
                <button
                  type="button"
                  onClick={() => onSelectTab('inventory')}
                  className="inline-flex items-center gap-1.5 px-3.5 py-1.5 rounded-full glass-pill hover:opacity-90 text-xs font-medium transition-colors"
                >
                  <span>Full Inventory</span>
                  <ArrowRight className="w-3.5 h-3.5" />
                </button>
              )
            }
          />

          <ResourceTable
            resources={filteredResources}
            emptyTitle="No Matching Servers"
            emptyDescription={`No infrastructure nodes match "${searchQuery}".`}
          />
        </GlassCard>
      </div>
    </div>
  )
}
