import apiClient from './api'
import { DATA_CLASSIFICATION } from '../constants/dataClassification'

/**
 * Sustainability Service
 * Communicates with backend endpoints at /api/v1/sustainability
 */

export const SIMULATED_SUSTAINABILITY = {
  classification: DATA_CLASSIFICATION.ESTIMATED,
  metrics: {
    estimatedPowerKw: 1.68,
    estimatedEnergyKwh: 2350,
    estimatedCarbonKg: 1645,
    estimatedDailyCarbonKg: 2.38,
    gridIntensityGPerKwh: 242,
    pueFactor: 1.25,
    projectedMonthlySavingsKg: 46.2,
  },
  dailyEnergy: [
    { day: 'Mon', energy: 320, carbonKg: 224 },
    { day: 'Tue', energy: 350, carbonKg: 245 },
    { day: 'Wed', energy: 300, carbonKg: 210 },
    { day: 'Thu', energy: 380, carbonKg: 266 },
    { day: 'Fri', energy: 340, carbonKg: 238 },
    { day: 'Sat', energy: 290, carbonKg: 203 },
    { day: 'Sun', energy: 270, carbonKg: 189 },
  ],
}

export const sustainabilityService = {
  async getMetrics() {
    try {
      return await apiClient.get('/sustainability/metrics')
    } catch {
      return SIMULATED_SUSTAINABILITY.metrics
    }
  },

  async getDailyEnergySeries() {
    try {
      return await apiClient.get('/sustainability/daily-energy')
    } catch {
      return SIMULATED_SUSTAINABILITY.dailyEnergy
    }
  },
}

