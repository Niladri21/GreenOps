import React, { useEffect, useState, useCallback } from 'react'
import { Server, Cloud, HardDrive, CheckCircle2, Info } from 'lucide-react'
import MetricCard from '../components/common/MetricCard'
import GlassCard from '../components/common/GlassCard'
import SectionHeader from '../components/common/SectionHeader'
import FilterBar from '../components/common/FilterBar'
import ResourceTable from '../components/common/ResourceTable'
import DataBadge from '../components/common/DataBadge'
import LoadingSpinner from '../components/common/LoadingSpinner'
import ErrorMessage from '../components/common/ErrorMessage'
import { DATA_CLASSIFICATION } from '../constants/dataClassification'
import { infrastructureService } from '../services/infrastructureService'

export default function Infrastructure({ searchQuery = '', refreshKey = 0 }) {
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState(null)
  const [summary, setSummary] = useState(null)
  const [resources, setResources] = useState([])
  const [localSearch, setLocalSearch] = useState('')
  const [envFilter, setEnvFilter] = useState('ALL')
  const [statusFilter, setStatusFilter] = useState('ALL')

  const loadInfrastructure = useCallback(async () => {
    setLoading(true)
    setError(null)
    try {
      const [summaryRes, resourcesRes] = await Promise.all([
        infrastructureService.getSummary(),
        infrastructureService.getResources(),
      ])
      setSummary(summaryRes)
      setResources(Array.isArray(resourcesRes) ? resourcesRes : [])
    } catch (err) {
      setError(err?.message || 'Failed to load infrastructure inventory.')
    } finally {
      setLoading(false)
    }
  }, [])

  useEffect(() => {
    loadInfrastructure()
  }, [loadInfrastructure, refreshKey])

  if (loading && !summary) {
    return <LoadingSpinner label="Loading infrastructure inventory..." />
  }

  if (error) {
    return (
      <ErrorMessage
        title="Infrastructure Inventory Error"
        message={error}
        onRetry={loadInfrastructure}
      />
    )
  }

  const combinedSearch = (localSearch || searchQuery).trim().toLowerCase()

  const filteredResources = resources.filter((item) => {
    const matchesEnv = envFilter === 'ALL' || item.environment === envFilter
    const matchesStatus =
      statusFilter === 'ALL' ||
      String(item.status).toLowerCase() === statusFilter.toLowerCase()
    const matchesSearch =
      !combinedSearch ||
      item.name.toLowerCase().includes(combinedSearch) ||
      item.id.toLowerCase().includes(combinedSearch) ||
      item.type.toLowerCase().includes(combinedSearch) ||
      (item.os && item.os.toLowerCase().includes(combinedSearch)) ||
      item.region.toLowerCase().includes(combinedSearch)

    return matchesEnv && matchesStatus && matchesSearch
  })

  const awsListCount = resources.filter((r) => r.environment === 'AWS').length
  const onPremListCount = resources.filter(
    (r) => r.environment === 'On-Premises'
  ).length

  return (
    <div className="space-y-6">
      {/* Summary KPI Row */}
      <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-5">
        <MetricCard
          title="Total Registered Fleet"
          value={String(summary?.totalResources ?? resources.length)}
          unit="Nodes"
          description="Combined hybrid-cloud & on-premises inventory"
          icon={Server}
          variant="dark"
          classification={DATA_CLASSIFICATION.SIMULATED}
        />
        <MetricCard
          title="AWS Cloud Instances"
          value={String(summary?.awsCount ?? awsListCount)}
          unit="EC2"
          description="Elastic Compute Cloud instances"
          icon={Cloud}
          color="monochrome"
          classification={DATA_CLASSIFICATION.SIMULATED}
        />
        <MetricCard
          title="On-Premises Servers"
          value={String(summary?.onPremCount ?? onPremListCount)}
          unit="Physical"
          description="Bare-metal datacenter rack servers"
          icon={HardDrive}
          color="emerald"
          classification={DATA_CLASSIFICATION.SIMULATED}
        />
        <MetricCard
          title="Active Operational"
          value={String(summary?.activeCount ?? resources.length)}
          unit="Online"
          description={`${summary?.inactiveCount ?? 2} standby / inactive nodes`}
          icon={CheckCircle2}
          color="emerald"
          classification={DATA_CLASSIFICATION.SIMULATED}
        />
      </div>

      {/* Filter Bar */}
      <FilterBar
        searchValue={localSearch}
        onSearchChange={setLocalSearch}
        searchPlaceholder="Filter by name, resource ID, OS, or region..."
        filters={[
          { label: 'All Environments', value: 'ALL', count: resources.length },
          { label: 'AWS Cloud', value: 'AWS', count: awsListCount },
          { label: 'On-Premises', value: 'On-Premises', count: onPremListCount },
        ]}
        activeFilter={envFilter}
        onFilterChange={setEnvFilter}
        secondaryFilters={[
          { label: 'All Status', value: 'ALL' },
          { label: 'Online', value: 'online' },
          { label: 'Offline', value: 'offline' },
        ]}
        activeSecondaryFilter={statusFilter}
        onSecondaryFilterChange={setStatusFilter}
        rightSlot={<DataBadge type={DATA_CLASSIFICATION.SIMULATED} />}
      />

      {/* Resource Inventory Table */}
      <GlassCard className="space-y-4">
        <SectionHeader
          title="Registered Infrastructure Resources"
          subtitle={`Showing ${filteredResources.length} of ${resources.length} sample inventory records from /api/v1/infrastructure/resources`}
        />

        <ResourceTable
          resources={filteredResources}
          showExtendedColumns={true}
          emptyTitle="No Matching Infrastructure Nodes"
          emptyDescription="Adjust your search query or environment filter to view registered servers."
        />

        <div className="pt-3 border-t theme-divider flex items-start gap-2.5 text-xs theme-text-secondary">
          <Info className="w-4 h-4 shrink-0 mt-0.5" />
          <span>
            Per-node real-time CPU, RAM, Disk, and Last Updated timestamps are marked as pending when using the baseline{' '}
            <code className="font-mono theme-text-primary">
              /infrastructure/resources
            </code>{' '}
            contract, which provides static registration metadata (
            <code className="font-mono theme-text-primary">
              id, name, type, environment, os, capacity, region, status
            </code>
            ).
          </span>
        </div>
      </GlassCard>
    </div>
  )
}
