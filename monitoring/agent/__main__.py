"""Module entry point for `python -m monitoring.agent`."""

import sys
from monitoring.agent.cli import main

if __name__ == "__main__":
    sys.exit(main())

