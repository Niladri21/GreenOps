"""GreenOps Infrastructure Monitoring Agent - Root Entry Point.

Provides a clean repository root entry point that resolves sys.path
and delegates execution to the core monitoring daemon.
"""

from __future__ import annotations

import sys
from pathlib import Path

# Ensure repository root is on sys.path
_REPO_ROOT = Path(__file__).resolve().parent
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

from monitoring.main import main

if __name__ == "__main__":
    main()

