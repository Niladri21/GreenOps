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
    { time: '11:00', cpu: 44, ram: 58, powerKw: 1.3 },
    { time: '11:05', cpu: 52, ram: 60, powerKw: 1.5 },
    { time: '11:10', cpu: 61, ram: 63, powerKw: 1.7 },
    { time: '11:15', cpu: 48, ram: 62, powerKw: 1.4 },
    { time: '11:20', cpu: 72, ram: 67, powerKw: 2.1 },
    { time: '11:25', cpu: 55, ram: 64, powerKw: 1.6 },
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
}

