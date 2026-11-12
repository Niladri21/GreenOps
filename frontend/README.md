# GreenOps — Frontend Module

## Overview
The Frontend module is responsible for the user interface of GreenOps, a hybrid cloud and on-premises infrastructure monitoring, optimization, and sustainability platform.

It provides a centralized dashboard where users can monitor infrastructure resources, view telemetry, explore ML insights, review optimization recommendations, and analyze energy consumption and carbon emissions.

**Assigned Member:** Member 1 — Frontend Developer

## Technology Stack
- React.js
- JavaScript
- HTML5 and CSS3
- Tailwind CSS (if adopted)
- Recharts / Chart.js for visualizations
- Axios for API communication
- Vite

## Folder Structure
```text
frontend/
├── public/
└── src/
    ├── assets/
    ├── components/
    │   ├── layout/
    │   ├── infrastructure/
    │   ├── monitoring/
    │   ├── optimization/
    │   └── sustainability/
    ├── pages/
    ├── services/
    ├── hooks/
    ├── context/
    ├── App.jsx
    └── main.jsx
├── package.json
└── README.md
```

## Core Responsibilities

1. **Dashboard:** Display an overview of infrastructure health and resource utilization.
2. **Infrastructure Inventory:** Show AWS and on-premises resources.
3. **Monitoring:** Visualize CPU, memory, disk, and network metrics.
4. **ML Insights:** Display forecasts, anomaly alerts, and workload classifications.
5. **Optimization:** Present resource optimization recommendations and approval status.
6. **Sustainability:** Display estimated energy consumption and carbon emissions.

## API Integration

The frontend communicates exclusively with the central GreenOps Backend.

Expected API groups:
- `/api/v1/infrastructure`
- `/api/v1/monitoring`
- `/api/v1/ml`
- `/api/v1/optimization`
- `/api/v1/sustainability`

Use the shared API contracts defined by the Backend member. Do not connect directly to PostgreSQL, AWS, or individual module databases.

## Setup

```bash
cd frontend
npm install
npm run dev
```

Create a `.env` file:

```env
VITE_API_BASE_URL=http://localhost:8000/api/v1
```

Never commit real credentials or secrets.

## Development Guidelines
- Build reusable React components.
- Keep API calls inside the `services/` directory.
- Use consistent loading, empty, and error states.
- Ensure the dashboard supports both cloud and on-premises resources.
- Display unavailable metrics as unavailable rather than zero.
- Follow the shared API response schemas.
- Keep components responsive and maintainable.

## Integration Dependencies
- Backend: API endpoints and response schemas.
- Monitoring: telemetry data.
- ML: forecasts and anomaly insights.
- Optimization: recommendations and scenario results.

## Expected Outcome
A responsive GreenOps dashboard that provides a unified view of infrastructure monitoring, intelligent optimization, and sustainability analytics.
