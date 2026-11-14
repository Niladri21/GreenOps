import React, { useEffect, useState, useCallback } from 'react'
import { Sliders, CheckCircle2, Clock, Sparkles } from 'lucide-react'
import MetricCard from '../components/common/MetricCard'
import GlassCard from '../components/common/GlassCard'
import SectionHeader from '../components/common/SectionHeader'
import FilterBar from '../components/common/FilterBar'
import RecommendationCard from '../components/common/RecommendationCard'
import EmptyState from '../components/common/EmptyState'
import DataBadge from '../components/common/DataBadge'
import LoadingSpinner from '../components/common/LoadingSpinner'
import ErrorMessage from '../components/common/ErrorMessage'
import { DATA_CLASSIFICATION } from '../constants/dataClassification'
import { optimizationService } from '../services/optimizationService'

export default function Optimization({ searchQuery = '', refreshKey = 0 }) {
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState(null)
  const [recommendationsData, setRecommendationsData] = useState(null)
  const [localSearch, setLocalSearch] = useState('')
  const [categoryFilter, setCategoryFilter] = useState('ALL')
  const [statusFilter, setStatusFilter] = useState('ALL')

  const loadRecommendations = useCallback(async () => {
    setLoading(true)
    setError(null)
    try {
      const res = await optimizationService.getRecommendations()
      setRecommendationsData(res)
    } catch (err) {
      setError(err?.message || 'Unable to load optimization recommendations.')
    } finally {
      setLoading(false)
    }
  }, [])

  useEffect(() => {
    loadRecommendations()
  }, [loadRecommendations, refreshKey])

  if (loading && !recommendationsData) {
    return <LoadingSpinner label="Loading optimization recommendations..." />
  }

  if (error) {
    return (
      <ErrorMessage
        title="Optimization Engine Unavailable"
        message={error}
        onRetry={loadRecommendations}
      />
    )
  }

  const items = recommendationsData?.items || []
  const combinedSearch = (localSearch || searchQuery).trim().toLowerCase()

  const filteredItems = items.filter((item) => {
    const matchesCategory =
      categoryFilter === 'ALL' || item.category === categoryFilter
    const matchesStatus =
      statusFilter === 'ALL' || item.approvalStatus === statusFilter
    const matchesSearch =
      !combinedSearch ||
      item.id.toLowerCase().includes(combinedSearch) ||
      item.affectedServer.toLowerCase().includes(combinedSearch) ||
      item.description.toLowerCase().includes(combinedSearch) ||
      item.category.toLowerCase().includes(combinedSearch)

    return matchesCategory && matchesStatus && matchesSearch
  })

  const categories = Array.from(new Set(items.map((i) => i.category)))

  return (
    <div className="space-y-6">
      {/* KPI Summary */}
      <div className="grid grid-cols-1 sm:grid-cols-3 gap-5">
        <MetricCard
          title="Pending Review Queue"
          value={String(recommendationsData?.totalPending ?? 3)}
          unit="Advisories"
          description="Awaiting operator verification"
          icon={Clock}
          variant="dark"
          classification={DATA_CLASSIFICATION.SIMULATED}
        />
        <MetricCard
          title="Active Recommendation Rules"
          value={String(items.length)}
          unit="Proposals"
          description="Right-sizing & power management opportunities"
          icon={Sliders}
          color="monochrome"
          classification={DATA_CLASSIFICATION.SIMULATED}
        />
        <MetricCard
          title="Approved Optimizations"
          value={String(
            items.filter((i) => i.approvalStatus === 'Approved').length
          )}
          unit="Approved"
          description="Verified for scheduled maintenance window"
          icon={CheckCircle2}
          color="emerald"
          classification={DATA_CLASSIFICATION.SIMULATED}
        />
      </div>

      {/* Filter Bar */}
      <FilterBar
        searchValue={localSearch}
        onSearchChange={setLocalSearch}
        searchPlaceholder="Search by server, ID, or rationale..."
        filters={[
          { label: 'All Categories', value: 'ALL', count: items.length },
          ...categories.map((cat) => ({
            label: cat,
            value: cat,
            count: items.filter((i) => i.category === cat).length,
          })),
        ]}
        activeFilter={categoryFilter}
        onFilterChange={setCategoryFilter}
        secondaryFilters={[
          { label: 'All Statuses', value: 'ALL' },
          { label: 'Pending Review', value: 'Pending Review' },
          { label: 'Approved', value: 'Approved' },
        ]}
        activeSecondaryFilter={statusFilter}
        onSecondaryFilterChange={setStatusFilter}
        rightSlot={<DataBadge type={DATA_CLASSIFICATION.SIMULATED} />}
      />

      {/* Expandable Recommendations List */}
      <div className="space-y-4">
        <SectionHeader
          title="Optimization Proposals"
          subtitle="Click 'Details' on any proposal to inspect rationale, governance policy, and data classification."
        />

        {filteredItems.length === 0 ? (
          <EmptyState
            icon={Sparkles}
            title="No Matching Recommendations"
            description="No optimization advisories match the selected filters."
          />
        ) : (
          <div className="space-y-4">
            {filteredItems.map((rec, idx) => (
              <RecommendationCard
                key={rec.id}
                recommendation={rec}
                classification={
                  recommendationsData?.classification ||
                  DATA_CLASSIFICATION.SIMULATED
                }
                defaultExpanded={idx === 0}
              />
            ))}
          </div>
        )}
      </div>

      {/* Consolidation & Capacity Planning Scope Card */}
      <GlassCard
        variant="muted"
        className="flex flex-col sm:flex-row sm:items-center justify-between gap-4"
      >
        <div>
          <h4 className="text-sm font-semibold theme-text-primary">
            Backend Optimization Engine Integration
          </h4>
          <p className="text-xs theme-text-secondary mt-1 leading-relaxed">
            All right-sizing, memory optimization, and workload consolidation calculations are executed in the Python Optimization module and surfaced via{' '}
            <code className="font-mono theme-text-primary">
              /api/v1/optimization/recommendations
            </code>
            .
          </p>
        </div>
        <DataBadge type={DATA_CLASSIFICATION.SIMULATED} size="xs" />
      </GlassCard>
    </div>
  )
}
