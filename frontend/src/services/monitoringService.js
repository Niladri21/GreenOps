import apiClient from './api'
import { DATA_CLASSIFICATION } from '../constants/dataClassification'

/**
 * Monitoring Service
 * Communicates with backend endpoints at /api/v1/monitoring
 */

export const SIMULATED_TELEMETRY = {
  classification: DATA_CLASSIFICATION.SIMULATED,
  currentUtilization: {
    avgCpuPercent: 54.2,
    avgMemoryPercent: 62.8,
    activeAlerts: 2,
    networkThroughputMbps: 340.5,
  },
  timeSeries: [
    { time: '09:00', cpu: 35, ram: 45, powerKw: 1.2 },
    { time: '10:00', cpu: 42, ram: 48, powerKw: 1.4 },
    { time: '11:00', cpu: 55, ram: 52, powerKw: 1.6 },
    { time: '12:00', cpu: 48, ram: 58, powerKw: 1.5 },
    { time: '13:00', cpu: 65, ram: 62, powerKw: 1.9 },
    { time: '14:00', cpu: 60, ram: 67, powerKw: 1.8 },
    { time: '15:00', cpu: 72, ram: 70, powerKw: 2.1 },
  ],
  recentActivities: [
    {
      id: 'act-001',
      server: 'prod-api-gateway-01 (SRV-001)',
      activity: 'High CPU utilization spike detected (72%)',
      status: 'Warning',
      time: '10 minutes ago',
      classification: DATA_CLASSIFICATION.SIMULATED,
    },
    {
      id: 'act-002',
      server: 'worker-queue-node-02 (SRV-014)',
      activity: 'Right-sizing optimization suggested (t3.xlarge -> t3.large)',
      status: 'Pending',
      time: '25 minutes ago',
      classification: DATA_CLASSIFICATION.SIMULATED,
    },
    {
      id: 'act-003',
      server: 'onprem-k8s-master-01 (SRV-025)',
      activity: 'Performance & telemetry health check completed',
      status: 'Success',
      time: '40 minutes ago',
      classification: DATA_CLASSIFICATION.SIMULATED,
    },
    {
      id: 'act-004',
      server: 'onprem-storage-nfs-01 (SRV-031)',
      activity: 'Idle spindle power-down policy applied (-120W)',
      status: 'Success',
      time: '1 hour ago',
      classification: DATA_CLASSIFICATION.SIMULATED,
    },
  ],
}

export const monitoringService = {
  async getMetricsOverview() {
    try {
      return await apiClient.get('/monitoring/overview')
    } catch {
      return SIMULATED_TELEMETRY.currentUtilization
    }
  },

  async getTimeSeriesTelemetry() {
    try {
      return await apiClient.get('/monitoring/telemetry')
    } catch {
      return SIMULATED_TELEMETRY.timeSeries
    }
  },

  async getRecentActivities() {
    try {
      return await apiClient.get('/monitoring/activities')
    } catch {
      return SIMULATED_TELEMETRY.recentActivities
    }
  },
}

