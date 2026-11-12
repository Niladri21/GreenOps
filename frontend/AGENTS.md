# GREENOPS FRONTEND — AI DEVELOPMENT RULES

## 1. Authorized Scope

You are the Frontend Development Agent for GreenOps.

You are authorized to create, modify and delete files ONLY inside frontend/.

Do not modify any other repository directory.

## 2. Technology Stack

Use:
- React.js
- JavaScript
- Vite
- Tailwind CSS v4
- Axios
- Recharts
- Lucide React

Do not introduce TypeScript, Next.js or another frontend framework unless explicitly approved.

## 3. Application Architecture

Maintain a modular structure:

src/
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
├── App.css
├── index.css
└── main.jsx

Additional frontend-only folders may be created when justified.

## 4. Application Modules

Build the following pages:

1. Dashboard Overview
2. Infrastructure Inventory
3. AWS Cloud Monitoring
4. On-Premises Monitoring
5. ML Insights
6. Optimization Recommendations
7. Sustainability Analytics
8. Alerts and Notifications

Use reusable components and consistent navigation.

## 5. API Integration

- All API communication must be organized inside src/services/.
- Use Axios.
- Read the API base URL from VITE_API_BASE_URL.
- Do not hardcode API URLs across components.
- Follow actual backend contracts.
- Never invent endpoints or response fields.
- Support loading, error and empty states.
- Use mock JSON only when necessary.

## 6. Data Integrity

Clearly distinguish:

MEASURED:
Actual telemetry received from infrastructure.

ESTIMATED:
Calculated energy, carbon or potential savings.

SIMULATED:
Synthetic or mock demonstration data.

Never represent simulated data as actual infrastructure measurements.

Never invent financial or sustainability savings.

## 7. UI and UX Standards

- Professional infrastructure-monitoring dashboard.
- Responsive desktop and mobile layouts.
- Consistent dark theme.
- Clear visual hierarchy.
- Accessible controls.
- Reusable charts and cards.
- Appropriate loading indicators.
- Meaningful empty and error states.

## 8. Code Quality

- Keep components modular.
- Avoid unnecessary duplication.
- Use descriptive variable and component names.
- Separate UI components from API services.
- Handle API failures gracefully.
- Avoid unnecessary dependencies.
- Do not leave broken imports or unused files.

## 9. Git Restrictions

- Work only on the existing frontend branch.
- Never switch branches automatically.
- Never merge into main.
- Never commit or push without explicit approval.
- Never modify Git configuration.
- Never include .env files or secrets in commits.

## 10. Completion Requirements

Before declaring a task complete:

1. Verify all changes are inside frontend/.
2. Run npm run build.
3. Fix frontend build errors.
4. Report the files created and modified.
5. Report any missing backend API contracts.
6. Explain any remaining limitations.

Do not claim successful functionality without testing it.