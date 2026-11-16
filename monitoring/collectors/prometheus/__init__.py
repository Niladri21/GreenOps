"""GreenOps Prometheus & Exporter Scraper Subpackage.

Provides:
- Resilient HTTP/HTTPS scraping client (client.py)
- Zero-dependency Prometheus / OpenMetrics exposition text parser (parser.py)
- Monotonic counter state cache and rate tracker (state.py)
- Node Exporter & Windows Exporter canonical metric mappers (mapper.py)
"""

from __future__ import annotations

