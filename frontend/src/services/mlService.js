import apiClient from './api'
import { DATA_CLASSIFICATION } from '../constants/dataClassification'

/**
 * Machine Learning (ML) Insights Service
 * Communicates with backend endpoints at /api/v1/ml
 */

export const SIMULATED_ML_INSIGHTS = {
  classification: DATA_CLASSIFICATION.SIMULATED,
  anomaliesDetected: 1,
  forecastSummary: 'Forecast predicts 18% CPU spike within next 2 hours on cluster-01.',
  workloadClass: 'Steady-State with Periodic Batch Spikes',
}

export const mlService = {
  async getInsights() {
    try {
      return await apiClient.get('/ml/insights')
    } catch {
      return SIMULATED_ML_INSIGHTS
    }
  },
}

