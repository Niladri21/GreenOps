import axios from 'axios'

const API_BASE_URL = import.meta.env.VITE_API_BASE_URL || 'http://localhost:8000/api/v1'

const apiClient = axios.create({
  baseURL: API_BASE_URL,
  timeout: 10000,
  headers: {
    'Content-Type': 'application/json',
    Accept: 'application/json',
  },
})

// Request Interceptor
apiClient.interceptors.request.use(
  (config) => {
    // Inject auth or tracing headers if configured in future
    return config
  },
  (error) => {
    return Promise.reject(error)
  }
)

// Response Interceptor
apiClient.interceptors.response.use(
  (response) => {
    return response.data
  },
  (error) => {
    const errorDetails = {
      message:
        error.response?.data?.detail ||
        error.response?.data?.message ||
        error.message ||
        'Network error communicating with GreenOps backend',
      status: error.response?.status,
      code: error.code,
    }
    console.error('[GreenOps API Error]:', errorDetails)
    return Promise.reject(errorDetails)
  }
)

export default apiClient
