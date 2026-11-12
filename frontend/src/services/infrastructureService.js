import apiClient from './api'
import { DATA_CLASSIFICATION } from '../constants/dataClassification'

/**
 * Infrastructure Service
 * Communicates with backend endpoints at /api/v1/infrastructure
 */

// Isolated simulated dataset for local development prior to backend deployment
export const SIMULATED_INFRASTRUCTURE = {
  classification: DATA_CLASSIFICATION.SIMULATED,
  summary: {
    totalResources: 24,
    awsCount: 18,
    onPremCount: 6,
    activeCount: 22,
    inactiveCount: 2,
  },
  resources: [
    {
      id: 'i-0a89f311c91bc2101',
      name: 'prod-api-gateway-01',
      type: 'AWS EC2 (t3.xlarge)',
      environment: 'AWS',
      os: 'Ubuntu 24.04 LTS',
      capacity: '4 vCPU / 16 GB',
      region: 'us-east-1',
      status: 'online',
    },
    {
      id: 'i-08b29c4172f3d3402',
      name: 'worker-queue-node-02',
      type: 'AWS EC2 (c5.large)',
      environment: 'AWS',
      os: 'Amazon Linux 2023',
      capacity: '2 vCPU / 4 GB',
      region: 'us-east-1',
      status: 'online',
    },
    {
      id: 'onprem-rack01-srv01',
      name: 'onprem-k8s-master-01',
      type: 'Physical Server (Dell R740)',
      environment: 'On-Premises',
      os: 'RHEL 9.2',
      capacity: '32 Cores / 128 GB',
      region: 'Datacenter-Alpha (Rack 1)',
      status: 'online',
    },
    {
      id: 'onprem-rack01-srv02',
      name: 'onprem-storage-nfs-01',
      type: 'Physical Server (Supermicro)',
      environment: 'On-Premises',
      os: 'Ubuntu 22.04 LTS',
      capacity: '16 Cores / 64 GB',
      region: 'Datacenter-Alpha (Rack 1)',
      status: 'online',
    },
  ],
}

export const infrastructureService = {
  async getSummary() {
    try {
      return await apiClient.get('/infrastructure/summary')
    } catch {
      // Return isolated simulated data with explicit classification tag
      return SIMULATED_INFRASTRUCTURE.summary
    }
  },

  async getResources() {
    try {
      return await apiClient.get('/infrastructure/resources')
    } catch {
      return SIMULATED_INFRASTRUCTURE.resources
    }
  },
}

