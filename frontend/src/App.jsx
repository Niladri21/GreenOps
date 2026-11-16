import React, { useState } from 'react'
import MainLayout from './components/layout/MainLayout'
import Overview from './pages/Overview'
import Infrastructure from './pages/Infrastructure'
import AwsMonitoring from './pages/AwsMonitoring'
import OnPremMonitoring from './pages/OnPremMonitoring'
import MlInsights from './pages/MlInsights'
import Optimization from './pages/Optimization'
import Sustainability from './pages/Sustainability'
import Alerts from './pages/Alerts'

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
    }, 500)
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
        <Infrastructure
          searchQuery={searchQuery}
          refreshKey={refreshKey}
        />
      )}

      {activeTab === 'aws' && (
        <AwsMonitoring
          searchQuery={searchQuery}
          refreshKey={refreshKey}
        />
      )}

      {activeTab === 'onprem' && (
        <OnPremMonitoring
          searchQuery={searchQuery}
          refreshKey={refreshKey}
        />
      )}

      {activeTab === 'ml' && <MlInsights refreshKey={refreshKey} />}

      {activeTab === 'optimization' && (
        <Optimization
          searchQuery={searchQuery}
          refreshKey={refreshKey}
        />
      )}

      {activeTab === 'sustainability' && (
        <Sustainability refreshKey={refreshKey} />
      )}

      {activeTab === 'alerts' && (
        <Alerts
          searchQuery={searchQuery}
          refreshKey={refreshKey}
        />
      )}
    </MainLayout>
  )
}
