import React, { useEffect, useState, useCallback } from 'react'
import {
  Server,
  Cpu,
  MemoryStick,
  Zap,
  Leaf,
  AlertTriangle,
  BrainCircuit,
  Sliders,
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
import PageHeader from '../components/layout/PageHeader'
import MetricCard from '../components/common/MetricCard'
import DataBadge from '../components/common/DataBadge'
import StatusBadge from '../components/common/StatusBadge'
import LoadingSpinner from '../components/common/LoadingSpinner'
import ErrorMessage from '../components/common/ErrorMessage'
import EmptyState from '../components/common/EmptyState'
import { DATA_CLASSIFICATION } from '../constants/dataClassification'
import { infrastructureService } from '../services/infrastructureService'
import { monitoringService } from '../services/monitoringService'
import { sustainabilityService } from '../services/sustainabilityService'
import { mlService } from '../services/mlService'
import { optimizationService } from '../services/optimizationService'

export default function Overview({ searchQuery = '', onSelectTab, refreshKey = 0 }) {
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
        recentActivities: Array.isArray(recentActivities) ? recentActivities : [],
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
    return <LoadingSpinner label="Synchronizing hybrid infrastructure & sustainability telemetry..." />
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

  const kpiCards = [
    {
      title: 'Total Monitored Servers',
      value: String(summary?.totalResources ?? 24),
      description: `${summary?.awsCount ?? 18} AWS EC2 · ${summary?.onPremCount ?? 6} On-Premises`,
      icon: Server,
      color: 'green',
      classification: DATA_CLASSIFICATION.SIMULATED,
      trend: `${summary?.activeCount ?? 22} online`,
      trendPositive: true,
    },
    {
      title: 'Average CPU Utilization',
      value: String(metricsOverview?.avgCpuPercent ?? 54.2),
      unit: '%',
      description: 'Across all monitored servers',
      icon: Cpu,
      color: 'blue',
      classification: DATA_CLASSIFICATION.SIMULATED,
      trend: '-4.1% vs peak',
      trendPositive: true,
    },
    {
      title: 'Average RAM Utilization',
      value: String(metricsOverview?.avgMemoryPercent ?? 62.8),
      unit: '%',
      description: 'Cluster memory consumption',
      icon: MemoryStick,
      color: 'purple',
      classification: DATA_CLASSIFICATION.SIMULATED,
      trend: 'Balanced load',
      trendPositive: true,
    },
    {
      title: 'Energy Consumption',
      value: Number(sustainabilityMetrics?.estimatedEnergyKwh ?? 2350).toLocaleString(),
      unit: 'kWh',
      description: `Est. weekly (${sustainabilityMetrics?.estimatedPowerKw ?? 1.68} kW draw)`,
      icon: Zap,
      color: 'orange',
      classification: DATA_CLASSIFICATION.ESTIMATED,
      trend: `PUE ${sustainabilityMetrics?.pueFactor ?? 1.25}`,
      trendPositive: true,
    },
    {
      title: 'Carbon Emissions',
      value: Number(sustainabilityMetrics?.estimatedCarbonKg ?? 1645).toLocaleString(),
      unit: 'kg CO₂e',
      description: `Est. weekly (${sustainabilityMetrics?.estimatedDailyCarbonKg ?? 2.38} kg/day rate)`,
      icon: Leaf,
      color: 'green',
      classification: DATA_CLASSIFICATION.ESTIMATED,
      trend: `Grid: ${sustainabilityMetrics?.gridIntensityGPerKwh ?? 242}g/kWh`,
      trendPositive: false,
    },
    {
      title: 'Detected Anomalies',
      value: String(mlInsights?.anomaliesDetected ?? 1),
      description: 'Requires investigation',
      icon: AlertTriangle,
      color: 'red',
      classification: DATA_CLASSIFICATION.SIMULATED,
      trend: `${metricsOverview?.activeAlerts ?? 2} active alerts`,
      trendPositive: false,
    },
  ]

  const getActivityStatusStyle = (status) => {
    if (status === 'Success') {
      return 'bg-emerald-500/15 text-emerald-400 border border-emerald-500/30'
    }
    if (status === 'Warning') {
      return 'bg-rose-500/15 text-rose-400 border border-rose-500/30'
    }
    return 'bg-amber-500/15 text-amber-300 border border-amber-500/30'
  }

  return (
    <div className="space-y-6">
      {/* Dashboard Heading */}
      <PageHeader
        title="Overview Dashboard"
        description="Monitor your hybrid cloud infrastructure, resource telemetry, and sustainability performance."
        actions={
          <div className="flex items-center gap-2">
            <DataBadge type={DATA_CLASSIFICATION.SIMULATED} />
            <DataBadge type={DATA_CLASSIFICATION.ESTIMATED} />
          </div>
        }
      />

      {/* 6 KPI Metric Cards Grid (New Design Layout) */}
      <div className="grid grid-cols-1 sm:grid-cols-2 xl:grid-cols-3 gap-5">
        {kpiCards.map((metric) => (
          <MetricCard key={metric.title} {...metric} />
        ))}
      </div>

      {/* Dual Charts Grid: Infrastructure Performance & Energy Consumption */}
      <div className="grid grid-cols-1 xl:grid-cols-2 gap-6">
        {/* Performance Chart */}
        <div className="bg-[#111c2d] rounded-2xl p-6 border border-slate-800/90 shadow-sm space-y-4">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div>
              <div className="flex items-center gap-2">
                <h2 className="text-base font-semibold text-white">
                  Infrastructure Performance
                </h2>
                <DataBadge type={DATA_CLASSIFICATION.SIMULATED} size="xs" />
              </div>
              <p className="text-xs text-slate-400 mt-1">
                CPU and RAM utilization over time (%)
              </p>
            </div>
          </div>

          <div className="w-full h-72">
            <ResponsiveContainer width="100%" height="100%">
              <LineChart
                data={timeSeries}
                margin={{ top: 10, right: 10, left: -15, bottom: 0 }}
              >
                <CartesianGrid strokeDasharray="3 3" stroke="#1e293b" />
                <XAxis dataKey="time" stroke="#64748b" fontSize={11} tickLine={false} />
                <YAxis
                  domain={[0, 100]}
                  unit="%"
                  stroke="#64748b"
                  fontSize={11}
                  tickLine={false}
                />
                <Tooltip
                  contentStyle={{
                    backgroundColor: '#101827',
                    borderColor: '#334155',
                    borderRadius: '0.75rem',
                    fontSize: '12px',
                    color: '#f8fafc',
                  }}
                />
                <Legend wrapperStyle={{ fontSize: '12px', paddingTop: '8px' }} />
                <Line
                  type="monotone"
                  dataKey="cpu"
                  name="CPU Usage (%)"
                  stroke="#22c55e"
                  strokeWidth={3}
                  dot={{ r: 3, fill: '#22c55e' }}
                  activeDot={{ r: 5 }}
                />
                <Line
                  type="monotone"
                  dataKey="ram"
                  name="RAM Usage (%)"
                  stroke="#38bdf8"
                  strokeWidth={3}
                  dot={{ r: 3, fill: '#38bdf8' }}
                  activeDot={{ r: 5 }}
                />
              </LineChart>
            </ResponsiveContainer>
          </div>
        </div>

        {/* Energy Consumption Chart */}
        <div className="bg-[#111c2d] rounded-2xl p-6 border border-slate-800/90 shadow-sm space-y-4">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div>
              <div className="flex items-center gap-2">
                <h2 className="text-base font-semibold text-white">
                  Energy Consumption
                </h2>
                <DataBadge type={DATA_CLASSIFICATION.ESTIMATED} size="xs" />
              </div>
              <p className="text-xs text-slate-400 mt-1">
                Estimated daily energy usage in kWh
              </p>
            </div>
            <span className="text-xs font-mono text-emerald-400">
              Projected Savings: {sustainabilityMetrics?.projectedMonthlySavingsKg ?? 46.2} kg CO₂e/mo
            </span>
          </div>

          <div className="w-full h-72">
            <ResponsiveContainer width="100%" height="100%">
              <AreaChart
                data={dailyEnergy}
                margin={{ top: 10, right: 10, left: -15, bottom: 0 }}
              >
                <defs>
                  <linearGradient id="energyGradient" x1="0" y1="0" x2="0" y2="1">
                    <stop offset="5%" stopColor="#22c55e" stopOpacity={0.45} />
                    <stop offset="95%" stopColor="#22c55e" stopOpacity={0.02} />
                  </linearGradient>
                </defs>
                <CartesianGrid strokeDasharray="3 3" stroke="#1e293b" />
                <XAxis dataKey="day" stroke="#64748b" fontSize={11} tickLine={false} />
                <YAxis stroke="#64748b" fontSize={11} tickLine={false} unit=" kWh" />
                <Tooltip
                  contentStyle={{
                    backgroundColor: '#101827',
                    borderColor: '#334155',
                    borderRadius: '0.75rem',
                    fontSize: '12px',
                    color: '#f8fafc',
                  }}
                />
                <Legend wrapperStyle={{ fontSize: '12px', paddingTop: '8px' }} />
                <Area
                  type="monotone"
                  dataKey="energy"
                  name="Energy (kWh)"
                  stroke="#16a34a"
                  strokeWidth={2.5}
                  fill="url(#energyGradient)"
                  fillOpacity={1}
                />
              </AreaChart>
            </ResponsiveContainer>
          </div>
        </div>
      </div>

      {/* Recent Infrastructure Activity (from New Design) */}
      <div className="bg-[#111c2d] rounded-2xl p-6 border border-slate-800/90 shadow-sm space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div>
            <div className="flex items-center gap-2">
              <h2 className="text-base font-semibold text-white">
                Recent Infrastructure Activity
              </h2>
              <DataBadge type={DATA_CLASSIFICATION.SIMULATED} size="xs" />
            </div>
            <p className="text-xs text-slate-400 mt-1">
              Latest telemetry alerts, optimization events, and health checks
            </p>
          </div>
          {onSelectTab && (
            <button
              onClick={() => onSelectTab('alerts')}
              className="text-xs text-emerald-400 hover:text-emerald-300 font-medium"
            >
              View All Alerts &rarr;
            </button>
          )}
        </div>

        {filteredActivities.length === 0 ? (
          <EmptyState
            title="No Matching Activity"
            description={`No recent activity matches "${searchQuery}".`}
          />
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-xs text-left">
              <thead>
                <tr className="border-b border-slate-800 text-slate-400 bg-[#0c1424]">
                  <th className="py-3 px-4 font-medium">Server</th>
                  <th className="py-3 px-4 font-medium">Activity</th>
                  <th className="py-3 px-4 font-medium">Status</th>
                  <th className="py-3 px-4 font-medium">Time</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-800/60">
                {filteredActivities.map((activity) => (
                  <tr
                    key={activity.id || activity.server}
                    className="hover:bg-slate-800/30 transition-colors"
                  >
                    <td className="py-3.5 px-4 font-medium text-white font-mono">
                      {activity.server}
                    </td>
                    <td className="py-3.5 px-4 text-slate-300">
                      {activity.activity}
                    </td>
                    <td className="py-3.5 px-4">
                      <span
                        className={`px-2.5 py-1 rounded-full text-[11px] font-medium ${getActivityStatusStyle(
                          activity.status
                        )}`}
                      >
                        {activity.status}
                      </span>
                    </td>
                    <td className="py-3.5 px-4 text-slate-400 font-mono">
                      {activity.time}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>

      {/* Registered Infrastructure Nodes Table (Preserved & Enhanced) */}
      <div className="bg-[#111c2d] rounded-2xl p-6 border border-slate-800/90 shadow-sm space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div>
            <div className="flex items-center gap-2">
              <h3 className="text-base font-semibold text-white">
                Registered Infrastructure Nodes
              </h3>
              <DataBadge type={DATA_CLASSIFICATION.SIMULATED} size="xs" />
            </div>
            <p className="text-xs text-slate-400 mt-1">
              Active servers across AWS and On-Premises clusters
            </p>
          </div>
          {onSelectTab && (
            <button
              onClick={() => onSelectTab('inventory')}
              className="text-xs text-emerald-400 hover:text-emerald-300 font-medium"
            >
              View Complete Inventory &rarr;
            </button>
          )}
        </div>

        {filteredResources.length === 0 ? (
          <EmptyState
            icon={Server}
            title="No Matching Servers"
            description={`No registered nodes match "${searchQuery}".`}
          />
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-left text-xs">
              <thead className="bg-[#0c1424] text-slate-400 border-b border-slate-800">
                <tr>
                  <th className="py-3 px-4 font-medium">Server Name / ID</th>
                  <th className="py-3 px-4 font-medium">Environment</th>
                  <th className="py-3 px-4 font-medium">Instance / Hardware</th>
                  <th className="py-3 px-4 font-medium">Capacity</th>
                  <th className="py-3 px-4 font-medium">Region / Location</th>
                  <th className="py-3 px-4 font-medium">Status</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-800/60 font-mono">
                {filteredResources.map((item) => (
                  <tr key={item.id} className="hover:bg-slate-800/30 transition-colors">
                    <td className="py-3 px-4 text-slate-200">
                      <div className="font-sans font-medium text-white">{item.name}</div>
                      <div className="text-[11px] text-slate-500">{item.id}</div>
                    </td>
                    <td className="py-3 px-4">
                      <span
                        className={`px-2.5 py-0.5 rounded-full text-[11px] font-sans font-medium ${
                          item.environment === 'AWS'
                            ? 'bg-sky-500/10 text-sky-400 border border-sky-500/20'
                            : 'bg-emerald-500/10 text-emerald-400 border border-emerald-500/20'
                        }`}
                      >
                        {item.environment}
                      </span>
                    </td>
                    <td className="py-3 px-4 font-sans text-slate-300">{item.type}</td>
                    <td className="py-3 px-4 text-slate-400">{item.capacity}</td>
                    <td className="py-3 px-4 font-sans text-slate-400">{item.region}</td>
                    <td className="py-3 px-4">
                      <StatusBadge status={item.status} />
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>

      {/* AI Forecast & Optimization Preview */}
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
        <div className="bg-[#111c2d] rounded-2xl p-5 border border-slate-800/90 flex flex-col justify-between gap-4">
          <div className="flex items-start justify-between gap-3">
            <div className="flex items-center gap-3">
              <div className="p-2.5 rounded-xl bg-purple-500/15 text-purple-400 border border-purple-500/30">
                <BrainCircuit className="w-5 h-5" />
              </div>
              <div>
                <h3 className="text-sm font-semibold text-white">ML Workload Forecast</h3>
                <p className="text-xs text-slate-400">
                  Class: {mlInsights?.workloadClass}
                </p>
              </div>
            </div>
            <DataBadge type={DATA_CLASSIFICATION.SIMULATED} size="xs" />
          </div>
          <p className="text-xs text-slate-300 bg-[#0c1424] p-3.5 rounded-xl border border-slate-800">
            {mlInsights?.forecastSummary}
          </p>
        </div>

        <div className="bg-[#111c2d] rounded-2xl p-5 border border-slate-800/90 flex flex-col justify-between gap-4">
          <div className="flex items-start justify-between gap-3">
            <div className="flex items-center gap-3">
              <div className="p-2.5 rounded-xl bg-emerald-500/15 text-emerald-400 border border-emerald-500/30">
                <Sliders className="w-5 h-5" />
              </div>
              <div>
                <h3 className="text-sm font-semibold text-white">
                  Active Optimization Proposals ({recommendations?.totalPending ?? 3} Pending)
                </h3>
                <p className="text-xs text-slate-400">
                  Right-sizing and power management advisories
                </p>
              </div>
            </div>
            {onSelectTab && (
              <button
                onClick={() => onSelectTab('optimization')}
                className="text-xs text-emerald-400 hover:text-emerald-300 font-medium"
              >
                Review &rarr;
              </button>
            )}
          </div>
          <div className="space-y-2">
            {(recommendations?.items || []).slice(0, 2).map((rec) => (
              <div
                key={rec.id}
                className="flex items-center justify-between gap-2 text-xs bg-[#0c1424] px-3.5 py-2.5 rounded-xl border border-slate-800"
              >
                <div className="truncate">
                  <span className="font-medium text-white">{rec.affectedServer}</span>
                  <span className="text-slate-400 ml-2">— {rec.description}</span>
                </div>
                <span className="shrink-0 font-mono text-emerald-400 font-medium">
                  {rec.estimatedSavings}
                </span>
              </div>
            ))}
          </div>
        </div>
      </div>
    </div>
  )
}
