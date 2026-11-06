# GreenOps — Monitoring Module

## Overview
The Monitoring module collects infrastructure metrics from AWS cloud resources and on-premises machines.

It provides a unified telemetry collection pipeline so that GreenOps can monitor infrastructure utilization across different environments.

**Assigned Member:** Member 3 — Monitoring and Infrastructure Developer

## Technology Stack
- Python
- Boto3
- psutil
- Prometheus
- Node Exporter
- Requests / HTTPX

## Folder Structure
```text
monitoring/
├── agent/
│   ├── __init__.py
│   ├── main.py
│   ├── scheduler.py
│   └── config.py
├── collectors/
│   ├── base.py
│   ├── cloud/
│   │   └── aws.py
│   └── onprem/
│       ├── system.py
│       └── prometheus.py
├── exporters/
│   └── prometheus.py
├── normalizer/
│   └── metrics.py
├── schemas/
│   ├── resource.py
│   └── telemetry.py
├── config/
├── tests/
├── requirements.txt
└── README.md
```

## Core Responsibilities

1. **AWS Monitoring:** Discover EC2 resources and collect supported CloudWatch metrics.
2. **On-Premises Monitoring:** Collect CPU, memory, disk, and network metrics using a Python agent.
3. **Prometheus Integration:** Support Node Exporter and Prometheus-based metric collection.
4. **Telemetry Normalization:** Convert different provider metrics into a common schema.
5. **Secure Transmission:** Send collected data to the Backend using authenticated HTTPS.
6. **Collection Reliability:** Implement scheduling, retries, and bounded local buffering.

## Monitoring Workflow

```text
AWS Infrastructure       On-Premises Infrastructure
       |                           |
       v                           v
CloudWatch Collector        GreenOps Python Agent
       |                     /             \
       |                    v               v
       |                 psutil       Node Exporter
       |                    \               /
       +---------------------+-------------+
                             |
                             v
                    Telemetry Normalizer
                             |
                             v
                    Schema Validation
                             |
                             v
                  Authenticated HTTPS
                             |
                             v
                     GreenOps Backend
```

## Supported Metrics

| Metric | Description |
|---|---|
| CPU utilization | Percentage of CPU usage |
| Memory utilization | Percentage of memory usage |
| Disk utilization | Disk capacity usage percentage |
| Network in | Incoming bytes |
| Network out | Outgoing bytes |
| Disk read | Disk read bytes |
| Disk write | Disk write bytes |

Metric availability depends on the collection source.

**Important:** Standard EC2 CloudWatch metrics do not generally provide guest memory utilization or filesystem capacity utilization. Use CloudWatch Agent or another guest-level collector for these metrics.

## Setup

```bash
cd monitoring
python -m venv venv
```

Activate the environment and install dependencies:

```bash
pip install -r requirements.txt
```

Run the monitoring agent:

```bash
python -m agent.main
```

Configure the Backend endpoint and collection settings through environment variables or the configuration system.

## Development Guidelines
- Keep AWS and on-premises collectors separate.
- Use a common telemetry schema.
- Include timestamps in UTC.
- Preserve metric units and collection intervals.
- Represent missing values as null, not zero.
- Never hardcode AWS credentials.
- Use least-privilege IAM permissions.
- Use authenticated outbound HTTPS to communicate with the Backend.
- Implement retries and bounded buffering for network failures.

## Integration Dependencies
- Backend: receives normalized telemetry.
- ML: consumes historical telemetry through the Backend.
- Optimization: uses collected metrics to evaluate resource utilization.
- Frontend: displays the monitoring information through Backend APIs.

## Expected Outcome
A reliable hybrid monitoring system capable of collecting and normalizing infrastructure telemetry from AWS and on-premises environments.
