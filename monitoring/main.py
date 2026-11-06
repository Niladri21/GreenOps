"""GreenOps Infrastructure Monitoring Agent Daemon Entry Point.

Initializes logging, registers operating system signal handlers for graceful shutdown,
and executes the telemetry collection engine.
"""

from __future__ import annotations

import logging
import signal
import sys
from types import FrameType
from typing import Optional

from monitoring.engine.scheduler import CollectionEngine

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    datefmt="%Y-%m-%dT%H:%M:%S%z",
    handlers=[
        logging.StreamHandler(sys.stdout),
    ],
)

logger = logging.getLogger("greenops.monitoring")


def main() -> None:
    """Entry point for running the GreenOps monitoring agent daemon."""
    logger.info("Initializing GreenOps Infrastructure Monitoring Agent...")

    engine = CollectionEngine()

    def shutdown_signal_handler(signum: int, frame: Optional[FrameType]) -> None:
        signal_name = signal.Signals(signum).name if hasattr(signal, "Signals") else str(signum)
        logger.info("Received OS shutdown signal %s (%d); initiating graceful teardown...", signal_name, signum)
        engine.stop()

    signal.signal(signal.SIGINT, shutdown_signal_handler)
    signal.signal(signal.SIGTERM, shutdown_signal_handler)

    if hasattr(signal, "SIGBREAK"):
        signal.signal(signal.SIGBREAK, shutdown_signal_handler)

    try:
        engine.run()
    except (KeyboardInterrupt, SystemExit):
        logger.info("Agent process interrupted; exiting.")
    except Exception as exc:
        logger.critical("Fatal error encountered in monitoring daemon: %s", exc, exc_info=True)
        sys.exit(1)


if __name__ == "__main__":
    main()

