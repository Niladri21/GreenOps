import React, { useState } from 'react'
import {
  Activity,
  Server,
  Cloud,
  HardDrive,
  BrainCircuit,
  Sliders,
  Leaf,
  Bell,
  Zap,
  TrendingDown,
  CheckCircle2,
  Clock,
  Sparkles,
} from 'lucide-react'
import {
  AreaChart,
  Area,
  XAxis,
  YAxis,
  CartesianGrid,
  Tooltip,
  ResponsiveContainer,
} from 'recharts'
import MainLayout from './components/layout/MainLayout'
import PageHeader from './components/layout/PageHeader'
import MetricCard from './components/common/MetricCard'
import DataBadge from './components/common/DataBadge'
import StatusBadge from './components/common/StatusBadge'
import EmptyState from './components/common/EmptyState'
import { DATA_CLASSIFICATION } from './constants/dataClassification'
import { SIMULATED_INFRASTRUCTURE } from './services/infrastructureService'
import { SIMULATED_TELEMETRY } from './services/monitoringService'

export default function App() {
  const [activeTab, setActiveTab] = useState('overview')
  const [isRefreshing, setIsRefreshing] = useState(false)

  const handleRefresh = () => {
    setIsRefreshing(true)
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
    >
      {activeTab === 'overview' && (
        <div className="space-y-6">
          <PageHeader
            title="Hybrid Infrastructure Overview"
            description="Centralized telemetry, capacity metrics, and sustainability tracking across AWS and On-Premises environments."
            actions={
              <div className="flex items-center gap-2">
                <DataBadge type={DATA_CLASSIFICATION.SIMULATED} />
                <span className="text-xs text-slate-500 font-mono">Telemetry: Live</span>
              </div>
            }
          />

          {/* Metric Cards Grid */}
          <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
            <MetricCard
              title="AWS EC2 Resources"
              value="18 Instances"
              subtext="16 active, 2 under-utilized"
              icon={Cloud}
              iconColor="text-sky-400"
              classification={DATA_CLASSIFICATION.SIMULATED}
              trend="+2 this month"
              trendPositive={true}
            />
            <MetricCard
              title="On-Premises Nodes"
              value="6 Physical Servers"
              subtext="Datacenter Rack Alpha"
              icon={HardDrive}
              iconColor="text-emerald-400"
              classification={DATA_CLASSIFICATION.SIMULATED}
              trend="100% operational"
              trendPositive={true}
            />
            <MetricCard
              title="Cluster Avg CPU"
              value="54.2%"
              subtext="Aggregate 48 cores"
              icon={Activity}
              iconColor="text-indigo-400"
              classification={DATA_CLASSIFICATION.SIMULATED}
              trend="-4.1% vs peak"
              trendPositive={true}
            />
            <MetricCard
              title="Est. Power Draw"
              value="1.68 kW"
              subtext="Est. Carbon: 2.38 kg/day"
              icon={Zap}
              iconColor="text-amber-400"
              classification={DATA_CLASSIFICATION.ESTIMATED}
              trend="Grid: 242g/kWh"
              trendPositive={false}
            />
          </div>

          {/* Telemetry Chart Section */}
          <div className="bg-[#141f30] border border-slate-800 rounded-xl p-5 space-y-4">
            <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-2">
              <div>
                <div className="flex items-center gap-2">
                  <h3 className="text-sm font-semibold text-white">Hybrid Telemetry Stream</h3>
                  <DataBadge type={DATA_CLASSIFICATION.SIMULATED} size="xs" />
                </div>
                <p className="text-xs text-slate-400 mt-0.5">
                  Aggregate CPU utilization (%) and calculated power demand (kW) over time
                </p>
              </div>
              <div className="flex items-center gap-4 text-xs">
                <span className="flex items-center gap-1.5 text-emerald-400">
                  <span className="w-2.5 h-2.5 rounded bg-emerald-500" /> CPU Load (%)
                </span>
                <span className="flex items-center gap-1.5 text-sky-400">
                  <span className="w-2.5 h-2.5 rounded bg-sky-400" /> RAM Load (%)
                </span>
              </div>
            </div>

            <div className="h-64 w-full">
              <ResponsiveContainer width="100%" height="100%">
                <AreaChart
                  data={SIMULATED_TELEMETRY.timeSeries}
                  margin={{ top: 10, right: 10, left: -20, bottom: 0 }}
                >
                  <defs>
                    <linearGradient id="cpuArea" x1="0" y1="0" x2="0" y2="1">
                      <stop offset="5%" stopColor="#22c55e" stopOpacity={0.35} />
                      <stop offset="95%" stopColor="#22c55e" stopOpacity={0.0} />
                    </linearGradient>
                    <linearGradient id="ramArea" x1="0" y1="0" x2="0" y2="1">
                      <stop offset="5%" stopColor="#38bdf8" stopOpacity={0.25} />
                      <stop offset="95%" stopColor="#38bdf8" stopOpacity={0.0} />
                    </linearGradient>
                  </defs>
                  <CartesianGrid strokeDasharray="3 3" stroke="#1e293b" />
                  <XAxis dataKey="time" stroke="#64748b" fontSize={11} tickLine={false} />
                  <YAxis stroke="#64748b" fontSize={11} tickLine={false} domain={[0, 100]} />
                  <Tooltip
                    contentStyle={{
                      backgroundColor: '#101827',
                      borderColor: '#334155',
                      borderRadius: '0.5rem',
                      fontSize: '12px',
                    }}
                  />
                  <Area
                    type="monotone"
                    dataKey="cpu"
                    stroke="#22c55e"
                    strokeWidth={2}
                    fillOpacity={1}
                    fill="url(#cpuArea)"
                    name="CPU Utilization (%)"
                  />
                  <Area
                    type="monotone"
                    dataKey="ram"
                    stroke="#38bdf8"
                    strokeWidth={2}
                    fillOpacity={1}
                    fill="url(#ramArea)"
                    name="Memory Utilization (%)"
                  />
                </AreaChart>
              </ResponsiveContainer>
            </div>
          </div>

          {/* Infrastructure Resource Inventory Preview */}
          <div className="bg-[#141f30] border border-slate-800 rounded-xl p-5 space-y-4">
            <div className="flex items-center justify-between">
              <div>
                <h3 className="text-sm font-semibold text-white">Registered Infrastructure Nodes</h3>
                <p className="text-xs text-slate-400 mt-0.5">Active servers across AWS and On-Premises clusters</p>
              </div>
              <button
                onClick={() => setActiveTab('inventory')}
                className="text-xs text-emerald-400 hover:text-emerald-300 font-medium"
              >
                View Complete Inventory &rarr;
              </button>
            </div>

            <div className="overflow-x-auto">
              <table className="w-full text-left text-xs">
                <thead className="bg-[#101827] text-slate-400 border-b border-slate-800">
                  <tr>
                    <th className="py-2.5 px-3 font-medium">Server Name / ID</th>
                    <th className="py-2.5 px-3 font-medium">Environment</th>
                    <th className="py-2.5 px-3 font-medium">Instance / Hardware</th>
                    <th className="py-2.5 px-3 font-medium">Capacity</th>
                    <th className="py-2.5 px-3 font-medium">Region / Location</th>
                    <th className="py-2.5 px-3 font-medium">Status</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-800/60 font-mono">
                  {SIMULATED_INFRASTRUCTURE.resources.map((item) => (
                    <tr key={item.id} className="hover:bg-slate-800/30 transition-colors">
                      <td className="py-2.5 px-3 text-slate-200">
                        <div className="font-sans font-medium text-white">{item.name}</div>
                        <div className="text-[11px] text-slate-500">{item.id}</div>
                      </td>
                      <td className="py-2.5 px-3">
                        <span
                          className={`px-2 py-0.5 rounded text-[11px] font-sans ${
                            item.environment === 'AWS'
                              ? 'bg-sky-500/10 text-sky-400 border border-sky-500/20'
                              : 'bg-emerald-500/10 text-emerald-400 border border-emerald-500/20'
                          }`}
                        >
                          {item.environment}
                        </span>
                      </td>
                      <td className="py-2.5 px-3 font-sans text-slate-300">{item.type}</td>
                      <td className="py-2.5 px-3 text-slate-400">{item.capacity}</td>
                      <td className="py-2.5 px-3 font-sans text-slate-400">{item.region}</td>
                      <td className="py-2.5 px-3">
                        <StatusBadge status={item.status} />
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>
        </div>
      )}

      {activeTab === 'inventory' && (
        <div className="space-y-6">
          <PageHeader
            title="Infrastructure Inventory"
            description="Registered AWS EC2 instances, on-premises bare-metal nodes, and virtual machines."
            actions={<DataBadge type={DATA_CLASSIFICATION.SIMULATED} />}
          />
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
