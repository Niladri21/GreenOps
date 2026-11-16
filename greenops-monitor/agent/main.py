"""GreenOps Monitor Main Execution Entrypoint."""

from __future__ import annotations

import argparse
import logging
import signal
import sys
from pathlib import Path
from typing import Any

# Ensure greenops-monitor package and repository root are on sys.path
_PACKAGE_ROOT = Path(__file__).resolve().parent.parent
if str(_PACKAGE_ROOT) not in sys.path:
    sys.path.insert(0, str(_PACKAGE_ROOT))
_REPO_ROOT = _PACKAGE_ROOT.parent
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

try:
    from agent.config import config
    from agent.scheduler import MonitoringScheduler
except ImportError:
    from greenops_monitor.agent.config import config  # type: ignore
    from greenops_monitor.agent.scheduler import MonitoringScheduler  # type: ignore

logging.basicConfig(
    level=getattr(logging, config.log_level.upper(), logging.INFO),
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    handlers=[logging.StreamHandler(sys.stdout)],
)

logger = logging.getLogger("greenops.monitor.agent.main")


def main() -> None:
    """CLI execution entrypoint for GreenOps Infrastructure Monitoring Agent."""
    parser = argparse.ArgumentParser(
        description="GreenOps Infrastructure Monitoring and Telemetry Collection Agent."
    )
    parser.add_argument(
        "--once",
        action="store_true",
        help="Execute a single collection cycle and exit immediately (useful for testing and diagnostics).",
    )
    parser.add_argument(
        "--interval",
        type=int,
        default=None,
        help=f"Override measurement collection interval in seconds (default: {config.monitoring_interval}s).",
    )
    parser.add_argument(
        "--backend",
        type=str,
        default=None,
        help="Override central backend REST API base URL.",
    )
    args = parser.parse_args()

    if args.interval:
        config.monitoring_interval = max(1, args.interval)
    if args.backend:
        config.backend_url = args.backend

    scheduler = MonitoringScheduler(config=config)

    if args.once:
        logger.info("Executing single test collection cycle...")
        payload = scheduler.collect_once()
        if payload:
            logger.info(
                f"Sample collected successfully: SampleID={payload.sample_id}, "
                f"CPU={payload.cpu.usage_percent if payload.cpu else 'N/A'}%, "
                f"RAM={payload.memory.usage_percent if payload.memory else 'N/A'}%"
            )
            sys.exit(0)
        else:
            logger.error("Single test collection failed.")
            sys.exit(1)

    # Setup graceful signal handlers
    def handle_shutdown(signum: int, frame: Any) -> None:
        logger.info(f"Received shutdown signal ({signum}). Initiating graceful termination...")
        scheduler.stop()
        sys.exit(0)

    signal.signal(signal.SIGINT, handle_shutdown)
    if hasattr(signal, "SIGTERM"):
        signal.signal(signal.SIGTERM, handle_shutdown)

    logger.info("=" * 60)
    logger.info("GREENOPS INFRASTRUCTURE MONITORING AGENT")
    logger.info(f"Collection Interval: {config.monitoring_interval}s")
    logger.info(f"Local Outbox DB:     {config.database_path}")
    logger.info(f"Historical CSV:      {config.csv_export_path}")
    logger.info(f"Central Backend:     {config.backend_url or 'Disabled (Local Outbox Only)'}")
    logger.info("=" * 60)

    try:
        scheduler.run()
    except Exception as exc:
        logger.critical(f"Fatal error in agent monitoring execution: {exc}", exc_info=True)
        sys.exit(1)


if __name__ == "__main__":
    main()
