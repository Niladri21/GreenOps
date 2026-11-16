"""Pytest configuration for greenops-monitor test suite."""

import sys
from pathlib import Path

# Add greenops-monitor directory to sys.path
MONITOR_ROOT = Path(__file__).resolve().parent.parent
if str(MONITOR_ROOT) not in sys.path:
    sys.path.insert(0, str(MONITOR_ROOT))
