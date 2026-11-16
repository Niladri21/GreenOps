import React, { useEffect, useState, useCallback } from 'react'
import { Leaf, Zap, Gauge, Sparkles, Info } from 'lucide-react'
import {
  ResponsiveContainer,
  AreaChart,
  Area,
  LineChart,
  Line,
  XAxis,
  YAxis,
  CartesianGrid,
  Tooltip,
  Legend,
} from 'recharts'
import MetricCard from '../components/common/MetricCard'
import GlassCard from '../components/common/GlassCard'
import ChartCard from '../components/common/ChartCard'
import SectionHeader from '../components/common/SectionHeader'
import DataBadge from '../components/common/DataBadge'
import LoadingSpinner from '../components/common/LoadingSpinner'
import ErrorMessage from '../components/common/ErrorMessage'
import { useTheme } from '../context/ThemeContext'
import { DATA_CLASSIFICATION } from '../constants/dataClassification'
import { sustainabilityService } from '../services/sustainabilityService'

export default function Sustainability({ refreshKey = 0 }) {
  const { chartTheme } = useTheme()
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState(null)
  const [metrics, setMetrics] = useState(null)
  const [dailyEnergy, setDailyEnergy] = useState([])

  const loadSustainability = useCallback(async () => {
    setLoading(true)
    setError(null)
    try {
      const [metricsRes, seriesRes] = await Promise.all([
        sustainabilityService.getMetrics(),
        sustainabilityService.getDailyEnergySeries(),
      ])
      setMetrics(metricsRes)
      setDailyEnergy(Array.isArray(seriesRes) ? seriesRes : [])
    } catch (err) {
      setError(err?.message || 'Unable to load sustainability analytics.')
    } finally {
      setLoading(false)
    }
  }, [])

  useEffect(() => {
    loadSustainability()
  }, [loadSustainability, refreshKey])

  if (loading && !metrics) {
    return (
      <LoadingSpinner label="Calculating energy & carbon sustainability estimates..." />
    )
  }

  if (error) {
    return (
      <ErrorMessage
        title="Sustainability Analytics Unavailable"
        message={error}
        onRetry={loadSustainability}
      />
    )
  }

  return (
    <div className="space-y-6">
      {/* Hero Sustainability Row: Dark Glass Card + 3 Frosted-Glass Metric Cards */}
      <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-5">
        <MetricCard
          title="Estimated Weekly Energy"
          value={Number(metrics?.estimatedEnergyKwh ?? 2350).toLocaleString()}
          unit="kWh"
          description={`Active draw: ${
            metrics?.estimatedPowerKw ?? 1.68
          } kW across hybrid fleet`}
          icon={Zap}
          variant="dark"
          classification={DATA_CLASSIFICATION.ESTIMATED}
        />

        <MetricCard
          title="Estimated Weekly Carbon"
          value={Number(metrics?.estimatedCarbonKg ?? 1645).toLocaleString()}
          unit="kg CO₂e"
          description={`Daily baseline: ${
            metrics?.estimatedDailyCarbonKg ?? 2.38
          } kg CO₂e/day`}
          icon={Leaf}
          color="emerald"
          classification={DATA_CLASSIFICATION.ESTIMATED}
        />

        <MetricCard
          title="Datacenter PUE & Grid"
          value={String(metrics?.pueFactor ?? 1.25)}
          unit="PUE"
          description={`Regional grid intensity: ${
            metrics?.gridIntensityGPerKwh ?? 242
          } g CO₂e/kWh`}
          icon={Gauge}
          color="monochrome"
          classification={DATA_CLASSIFICATION.ESTIMATED}
        />

        <MetricCard
          title="Projected Monthly Savings"
          value={String(metrics?.projectedMonthlySavingsKg ?? 46.2)}
          unit="kg CO₂e"
          description="Achievable via pending right-sizing & power policies"
          icon={Sparkles}
          color="emerald"
          classification={DATA_CLASSIFICATION.ESTIMATED}
          trend="Optimization impact"
          trendPositive={true}
        />
      </div>

      {/* Dual Sustainability Visualizations */}
      <div className="grid grid-cols-1 xl:grid-cols-2 gap-6">
        <ChartCard
          title="Estimated Daily Energy Consumption"
          subtitle="Electrical energy consumption (kWh) modeled from server utilization"
          classification={DATA_CLASSIFICATION.ESTIMATED}
        >
          <ResponsiveContainer width="100%" height="100%">
            <AreaChart
              data={dailyEnergy}
              margin={{ top: 10, right: 12, left: -12, bottom: 0 }}
            >
              <defs>
                <linearGradient id="sustEnergyFill" x1="0" y1="0" x2="0" y2="1">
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
                fill="url(#sustEnergyFill)"
                fillOpacity={1}
              />
            </AreaChart>
          </ResponsiveContainer>
        </ChartCard>

        <ChartCard
          title="Estimated Daily Carbon Emissions"
          subtitle="Greenhouse gas emissions (kg CO₂e) derived from energy consumption & grid factor"
          classification={DATA_CLASSIFICATION.ESTIMATED}
        >
          <ResponsiveContainer width="100%" height="100%">
            <LineChart
              data={dailyEnergy}
              margin={{ top: 10, right: 12, left: -12, bottom: 0 }}
            >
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
                unit=" kg"
              />
              <Tooltip
                contentStyle={chartTheme.tooltipStyle}
                itemStyle={chartTheme.tooltipItemStyle}
              />
              <Legend wrapperStyle={{ fontSize: '12px', paddingTop: '8px' }} />
              <Line
                type="monotone"
                dataKey="carbonKg"
                name="Estimated Carbon (kg CO₂e)"
                stroke={chartTheme.primarySeries}
                strokeWidth={2.25}
                dot={{ r: 3.5, fill: chartTheme.emeraldSeries }}
              />
            </LineChart>
          </ResponsiveContainer>
        </ChartCard>
      </div>

      {/* Methodology & Estimation Governance */}
      <GlassCard variant="emerald" className="space-y-3">
        <SectionHeader
          title="Estimation Governance & Methodology"
          subtitle="All energy and carbon figures are algorithmic estimates, not hardware power-meter readings"
          badge={<DataBadge type={DATA_CLASSIFICATION.ESTIMATED} size="xs" />}
        />
        <div className="grid grid-cols-1 md:grid-cols-3 gap-4 pt-1 text-xs">
          <div className="glass-subpanel p-4">
            <span className="font-semibold theme-text-primary block">
              Power Estimation Model
            </span>
            <p className="theme-text-secondary mt-1 leading-relaxed">
              Computed by the backend Energy Estimation Engine from idle/peak server power profiles and observed CPU utilization.
            </p>
          </div>
          <div className="glass-subpanel p-4">
            <span className="font-semibold theme-text-primary block">
              Facility Overhead (PUE: {metrics?.pueFactor ?? 1.25})
            </span>
            <p className="theme-text-secondary mt-1 leading-relaxed">
              Accounts for cooling and power distribution overhead prior to applying regional grid carbon intensity.
            </p>
          </div>
          <div className="glass-subpanel p-4">
            <span className="font-semibold theme-text-primary block">
              Grid Intensity ({metrics?.gridIntensityGPerKwh ?? 242} g CO₂e/kWh)
            </span>
            <p className="theme-text-secondary mt-1 leading-relaxed flex items-start gap-1.5">
              <Info className="w-3.5 h-3.5 text-[#16845B] dark:text-[#34D399] shrink-0 mt-0.5" />
              <span>
                Supplied by{' '}
                <code className="font-mono theme-text-primary">
                  /api/v1/sustainability/metrics
                </code>
                .
              </span>
            </p>
          </div>
        </div>
      </GlassCard>
    </div>
  )
}
