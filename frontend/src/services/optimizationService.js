import apiClient from './api'
import { DATA_CLASSIFICATION } from '../constants/dataClassification'

/**
 * Optimization Service
 * Communicates with backend endpoints at /api/v1/optimization
 */

export const SIMULATED_RECOMMENDATIONS = {
  classification: DATA_CLASSIFICATION.SIMULATED,
  totalPending: 3,
  items: [
    {
      id: 'REC-2026-081',
      affectedServer: 'prod-api-gateway-01 (t3.xlarge)',
      category: 'Right-Sizing',
      priority: 'Medium',
      description: 'Average CPU < 12% over 14 days. Downsize to t3.large.',
      estimatedSavings: '$42.50 / month',
      approvalStatus: 'Pending Review',
    },
    {
      id: 'REC-2026-082',
      affectedServer: 'onprem-storage-nfs-01',
      category: 'Power Management',
      priority: 'Low',
      description: 'Idle spindle spin-down policy can reduce baseline draw by 120W.',
      estimatedSavings: '86 kWh / month',
      approvalStatus: 'Approved',
    },
  ],
}

export const optimizationService = {
  async getRecommendations() {
    try {
      return await apiClient.get('/optimization/recommendations')
    } catch {
      return SIMULATED_RECOMMENDATIONS
    }
  },
}

