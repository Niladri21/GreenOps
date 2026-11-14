import React, { useState } from 'react'
import {
  Server,
  Cloud,
  HardDrive,
  BrainCircuit,
  Sliders,
  Leaf,
  Bell,
  Zap,
  AlertTriangle,
} from 'lucide-react'
import MainLayout from './components/layout/MainLayout'
import PageHeader from './components/layout/PageHeader'
import MetricCard from './components/common/MetricCard'
import DataBadge from './components/common/DataBadge'
import StatusBadge from './components/common/StatusBadge'
import EmptyState from './components/common/EmptyState'
import Overview from './pages/Overview'
import { DATA_CLASSIFICATION } from './constants/dataClassification'
import { SIMULATED_INFRASTRUCTURE } from './services/infrastructureService'
import { SIMULATED_TELEMETRY } from './services/monitoringService'
import { SIMULATED_ML_INSIGHTS } from './services/mlService'
import { SIMULATED_RECOMMENDATIONS } from './services/optimizationService'
import { SIMULATED_SUSTAINABILITY } from './services/sustainabilityService'

export default function App() {
  const [activeTab, setActiveTab] = useState('overview')
  const [isRefreshing, setIsRefreshing] = useState(false)
  const [refreshKey, setRefreshKey] = useState(0)
  const [searchQuery, setSearchQuery] = useState('')

  const handleRefresh = () => {
    setIsRefreshing(true)
    setRefreshKey((prev) => prev + 1)
    setTimeout(() => {
      setIsRefreshing(false)
    }, 600)
  }

  return (
    <MainLayout
      activeTab={activeTab}
      onSelectTab={setActiveTab}
      onRefresh={handleRefresh}
      isRefreshing={isRefreshing}
      searchQuery={searchQuery}
      onSearchChange={setSearchQuery}
    >
      {activeTab === 'overview' && (
        <Overview
          searchQuery={searchQuery}
          onSelectTab={setActiveTab}
          refreshKey={refreshKey}
        />
      )}

      {activeTab === 'inventory' && (
        <div className="space-y-6">
          <PageHeader
            title="Infrastructure Inventory"
            description="Registered AWS EC2 instances, on-premises bare-metal nodes, and virtual machines."
            actions={<DataBadge type={DATA_CLASSIFICATION.SIMULATED} />}
          />

          <div className="bg-[#111c2d] border border-slate-800/90 rounded-2xl p-6 space-y-4">
            <div className="overflow-x-auto">
              <table className="w-full text-left text-xs">
                <thead className="bg-[#0c1424] text-slate-400 border-b border-slate-800">
                  <tr>
                    <th className="py-3 px-4 font-medium">Server Name / ID</th>
                    <th className="py-3 px-4 font-medium">Environment</th>
                    <th className="py-3 px-4 font-medium">Operating System</th>
                    <th className="py-3 px-4 font-medium">Instance / Hardware</th>
                    <th className="py-3 px-4 font-medium">Capacity</th>
                    <th className="py-3 px-4 font-medium">Region / Location</th>
                    <th className="py-3 px-4 font-medium">Status</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-800/60 font-mono">
                  {SIMULATED_INFRASTRUCTURE.resources.map((item) => (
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
                      <td className="py-3 px-4 font-sans text-slate-300">{item.os}</td>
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
          </div>

          <EmptyState
            icon={Server}
            title="Infrastructure Inventory Module Ready"
            description="This view is prepared for full integration with the /api/v1/infrastructure endpoints. Filter by environment, region, and operating status."
          />
        </div>
      )}

      {activeTab === 'aws' && (
        <div className="space-y-6">
          <PageHeader
            title="AWS Cloud Monitoring"
            description="EC2 instances, CloudWatch metrics, CPU load, and network telemetry."
            actions={<DataBadge type={DATA_CLASSIFICATION.SIMULATED} />}
          />
          <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-5">
            <MetricCard
              title="AWS EC2 Instances"
              value={String(SIMULATED_INFRASTRUCTURE.summary.awsCount)}
              description="Registered in us-east-1"
              icon={Cloud}
              color="blue"
              classification={DATA_CLASSIFICATION.SIMULATED}
            />
            <MetricCard
              title="Avg Cloud CPU Load"
              value="51.4"
              unit="%"
              description="CloudWatch 5-min average"
              icon={Server}
              color="green"
              classification={DATA_CLASSIFICATION.SIMULATED}
            />
            <MetricCard
              title="Network Throughput"
              value={String(SIMULATED_TELEMETRY.currentUtilization.networkThroughputMbps)}
              unit="Mbps"
              description="Aggregate VPC ingress/egress"
              icon={Zap}
              color="purple"
              classification={DATA_CLASSIFICATION.SIMULATED}
            />
          </div>
          <EmptyState
            icon={Cloud}
            title="AWS Cloud Monitoring Module Ready"
            description="Displays AWS account status, EC2 types, and CloudWatch metrics. Note: RAM and filesystem metrics require the CloudWatch or GreenOps collector agent."
          />
        </div>
      )}

      {activeTab === 'onprem' && (
        <div className="space-y-6">
          <PageHeader
            title="On-Premises Monitoring"
            description="Bare-metal and VM telemetry collected via the GreenOps Monitoring Agent."
            actions={<DataBadge type={DATA_CLASSIFICATION.SIMULATED} />}
          />
          <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-5">
            <MetricCard
              title="Physical Servers"
              value={String(SIMULATED_INFRASTRUCTURE.summary.onPremCount)}
              description="Datacenter-Alpha (Rack 1)"
              icon={HardDrive}
              color="green"
              classification={DATA_CLASSIFICATION.SIMULATED}
            />
            <MetricCard
              title="On-Prem Avg RAM"
              value={String(SIMULATED_TELEMETRY.currentUtilization.avgMemoryPercent)}
              unit="%"
              description="Direct agent memory telemetry"
              icon={Server}
              color="purple"
              classification={DATA_CLASSIFICATION.SIMULATED}
            />
            <MetricCard
              title="Est. Rack Power Draw"
              value={String(SIMULATED_SUSTAINABILITY.metrics.estimatedPowerKw)}
              unit="kW"
              description={`PUE Factor: ${SIMULATED_SUSTAINABILITY.metrics.pueFactor}`}
              icon={Zap}
              color="orange"
              classification={DATA_CLASSIFICATION.ESTIMATED}
            />
          </div>
          <EmptyState
            icon={HardDrive}
            title="On-Premises Monitoring Module Ready"
            description="Direct node telemetry for CPU, RAM, disk, network throughput, and hardware temperatures collected from on-premises servers."
          />
        </div>
      )}

      {activeTab === 'ml' && (
        <div className="space-y-6">
          <PageHeader
            title="Machine Learning Insights"
            description="Utilization forecasts, anomaly detections, and automated workload classification."
            actions={<DataBadge type={DATA_CLASSIFICATION.SIMULATED} />}
          />
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-5">
            <MetricCard
              title="Anomalies Detected"
              value={String(SIMULATED_ML_INSIGHTS.anomaliesDetected)}
              description={SIMULATED_ML_INSIGHTS.forecastSummary}
              icon={AlertTriangle}
              color="red"
              classification={DATA_CLASSIFICATION.SIMULATED}
            />
            <MetricCard
              title="Workload Classification"
              value={SIMULATED_ML_INSIGHTS.workloadClass}
              description="Automated pattern recognition across hybrid cluster"
              icon={BrainCircuit}
              color="purple"
              classification={DATA_CLASSIFICATION.SIMULATED}
            />
          </div>
          <EmptyState
            icon={BrainCircuit}
            title="ML Insights Module Ready"
            description="Prepared to ingest forecasting horizons and anomaly scores from the central backend ML pipeline (/api/v1/ml)."
          />
        </div>
      )}

      {activeTab === 'optimization' && (
        <div className="space-y-6">
          <PageHeader
            title="Optimization Recommendations"
            description="Right-sizing guidance, idle asset reduction, and human-in-the-loop approval workflows."
            actions={<DataBadge type={DATA_CLASSIFICATION.SIMULATED} />}
          />
          <div className="bg-[#111c2d] border border-slate-800/90 rounded-2xl p-6 space-y-4">
            <h3 className="text-base font-semibold text-white">
              Active Optimization Advisories ({SIMULATED_RECOMMENDATIONS.items.length})
            </h3>
            <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
              {SIMULATED_RECOMMENDATIONS.items.map((item) => (
                <div
                  key={item.id}
                  className="bg-[#0c1424] border border-slate-800 rounded-xl p-4 space-y-2"
                >
                  <div className="flex items-center justify-between">
                    <span className="text-xs font-mono text-emerald-400">{item.id}</span>
                    <span className="px-2 py-0.5 rounded-full text-[11px] bg-amber-500/15 text-amber-300 border border-amber-500/30">
                      {item.approvalStatus}
                    </span>
                  </div>
                  <h4 className="text-sm font-semibold text-white">{item.affectedServer}</h4>
                  <p className="text-xs text-slate-400">{item.description}</p>
                  <div className="pt-2 flex items-center justify-between text-xs border-t border-slate-800/80">
                    <span className="text-slate-400">Category: {item.category}</span>
                    <span className="font-mono text-emerald-400 font-semibold">
                      Est. Savings: {item.estimatedSavings}
                    </span>
                  </div>
                </div>
              ))}
            </div>
          </div>
          <EmptyState
            icon={Sliders}
            title="Optimization Engine Ready"
            description="Surfaces server right-sizing proposals and estimated financial/energy savings with manual approval checkpoints."
          />
        </div>
      )}

      {activeTab === 'sustainability' && (
        <div className="space-y-6">
          <PageHeader
            title="Sustainability Analytics"
            description="Estimated power draw (kWh), carbon intensity, and environmental savings."
            actions={<DataBadge type={DATA_CLASSIFICATION.ESTIMATED} />}
          />
          <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-5">
            <MetricCard
              title="Energy Consumption"
              value={Number(SIMULATED_SUSTAINABILITY.metrics.estimatedEnergyKwh).toLocaleString()}
              unit="kWh"
              description={`Current Draw: ${SIMULATED_SUSTAINABILITY.metrics.estimatedPowerKw} kW`}
              icon={Zap}
              color="orange"
              classification={DATA_CLASSIFICATION.ESTIMATED}
            />
            <MetricCard
              title="Carbon Emissions"
              value={Number(SIMULATED_SUSTAINABILITY.metrics.estimatedCarbonKg).toLocaleString()}
              unit="kg CO₂e"
              description={`Grid Intensity: ${SIMULATED_SUSTAINABILITY.metrics.gridIntensityGPerKwh} g/kWh`}
              icon={Leaf}
              color="green"
              classification={DATA_CLASSIFICATION.ESTIMATED}
            />
            <MetricCard
              title="Projected Monthly Savings"
              value={String(SIMULATED_SUSTAINABILITY.metrics.projectedMonthlySavingsKg)}
              unit="kg CO₂e"
              description={`Datacenter PUE: ${SIMULATED_SUSTAINABILITY.metrics.pueFactor}`}
              icon={Leaf}
              color="green"
              classification={DATA_CLASSIFICATION.ESTIMATED}
            />
          </div>
          <EmptyState
            icon={Leaf}
            title="Sustainability Analytics Module Ready"
            description="Calculates energy consumption and GHG emissions using regional grid emission factors and datacenter PUE models."
          />
        </div>
      )}

      {activeTab === 'alerts' && (
        <div className="space-y-6">
          <PageHeader
            title="Alerts & Notifications"
            description="Infrastructure alerts, threshold breaches, and anomaly detections."
            actions={<DataBadge type={DATA_CLASSIFICATION.SIMULATED} />}
          />
          <EmptyState
            icon={Bell}
            title="Alert Management Module Ready"
            description="Centralized alerting stream for high CPU/RAM breaches, disconnected collectors, and critical optimization advisories."
          />
        </div>
      )}
    </MainLayout>
  )
}
