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
    estimatedDailyCarbonKg: 2.38,
    gridIntensityGPerKwh: 242,
    pueFactor: 1.25,
    projectedMonthlySavingsKg: 46.2,
  },
}

export const sustainabilityService = {
  async getMetrics() {
    try {
      return await apiClient.get('/sustainability/metrics')
    } catch {
      return SIMULATED_SUSTAINABILITY.metrics
    }
  },
}

