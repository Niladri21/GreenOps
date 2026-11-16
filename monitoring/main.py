"""GreenOps Infrastructure Monitoring Agent Daemon Entry Point.

Architecture 2: Enterprise Telemetry Daemon.
Configures structured enterprise logging, registers OS signal handlers (SIGINT, SIGTERM)
for graceful teardown, wires orchestration through CollectionEngine, and incorporates
a Standby Failsafe mode if dependencies or submodules fail to load.
"""

from __future__ import annotations

import logging
import signal
import sys
import time
from pathlib import Path
from types import FrameType
from typing import Optional

# Ensure repository root is on sys.path so 'monitoring' package can be imported
# whether invoked via `python -m monitoring.main` or `python monitoring/main.py`
_CURRENT_DIR = Path(__file__).resolve().parent
_REPO_ROOT = str(_CURRENT_DIR.parent if _CURRENT_DIR.name == "monitoring" else _CURRENT_DIR)
if _REPO_ROOT not in sys.path:
    sys.path.insert(0, _REPO_ROOT)

# 1. Enterprise Logging Configuration
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    datefmt="%Y-%m-%dT%H:%M:%S%z",
    handlers=[
        logging.StreamHandler(sys.stdout),
    ],
)

try:
    from monitoring.config.security import install_global_secret_redaction
    install_global_secret_redaction()
except ImportError:
    pass

logger = logging.getLogger("greenops.monitoring")


def register_signal_handlers(engine: Optional[object] = None) -> None:
    """Register OS signal handlers for graceful termination and buffer safety.

    Catches SIGINT (Ctrl+C) and SIGTERM (systemd/process supervisor termination).
    Ensures that ongoing harvest/flush operations can terminate cleanly before
    exiting via sys.exit(0) to prevent buffer corruption.
    """

    def shutdown_signal_handler(signum: int, frame: Optional[FrameType]) -> None:
        signal_name = signal.Signals(signum).name if hasattr(signal, "Signals") else str(signum)
        logger.info(
            "Received termination signal %s (%d). Initiating graceful shutdown...",
            signal_name,
            signum,
        )
        if engine is not None and hasattr(engine, "stop"):
            try:
                engine.stop()
            except Exception as stop_exc:
                logger.error("Error encountered while stopping collection engine: %s", stop_exc)
        logger.info("Shutdown sequence completed safely. Exiting process.")
        sys.exit(0)

    # 2. Graceful Shutdown Signal Registration
    signal.signal(signal.SIGINT, shutdown_signal_handler)
    signal.signal(signal.SIGTERM, shutdown_signal_handler)

    if hasattr(signal, "SIGBREAK"):  # Windows console break support
        signal.signal(signal.SIGBREAK, shutdown_signal_handler)


def run_standby_loop(error: ImportError) -> None:
    """Execute the fallback standby loop when modules fail to import.

    Prevents daemon container/service crashes by logging warnings every 10 seconds.
    """
    logger.warning("Monitoring engine modules missing or failed to load: %s", error)
    logger.warning("Entering Standby Failsafe mode. Daemon will remain alive.")
    register_signal_handlers(engine=None)

    while True:
        logger.warning("Standby Failsafe: Agent idle, waiting for modules to be resolved (checking every 10s)...")
        time.sleep(10)


def main() -> None:
    """Entry point for running the GreenOps monitoring agent daemon."""
    import argparse
    from monitoring.config.settings import settings

    parser = argparse.ArgumentParser(
        prog="greenops-agent",
        description="GreenOps Autonomous Infrastructure Monitoring Agent Daemon.",
    )
    parser.add_argument(
        "--once",
        action="store_true",
        help="Execute a single metric harvest and dispatch cycle, then exit immediately (useful for health checks & CI/CD).",
    )
    parser.add_argument(
        "--interval",
        type=int,
        default=None,
        help=f"Override telemetry polling interval in seconds (default: {settings.polling_interval_seconds}s).",
    )
    parser.add_argument(
        "--version",
        action="version",
        version=f"%(prog)s {getattr(settings, 'agent_version', '1.0.0')}",
    )
    args = parser.parse_args()

    polling_interval = args.interval if args.interval and args.interval > 0 else None

    logger.info("Initializing GreenOps Infrastructure Monitoring Agent...")

    # 3 & 4. Standby Failsafe & Orchestration Wiring
    try:
        try:
            from monitoring.engine.scheduler import CollectionEngine
        except ImportError:
            from engine.scheduler import CollectionEngine

        engine = CollectionEngine(polling_interval=polling_interval)
    except ImportError as import_err:
        run_standby_loop(import_err)
        return

    register_signal_handlers(engine)

    if args.once:
        logger.info("CLI --once flag detected: Executing single test harvest cycle...")
        sample = engine.run_once()
        if sample:
            logger.info(
                "Single harvest cycle completed successfully: SampleID=%s, CPU=%s%%, Memory=%s%%",
                sample.sample_id,
                sample.cpu.usage_percent if sample.cpu else "N/A",
                sample.memory.usage_percent if sample.memory else "N/A",
            )
            sys.exit(0)
        else:
            logger.error("Single harvest cycle failed to yield valid telemetry.")
            sys.exit(1)

    try:
        logger.info("CollectionEngine successfully wired. Starting collection scheduler...")
        engine.run()
    except (KeyboardInterrupt, SystemExit):
        logger.info("Agent process received exit command. Shutting down safely.")
        sys.exit(0)
    except Exception as exc:
        logger.critical("Fatal unhandled exception in monitoring daemon: %s", exc, exc_info=True)
        sys.exit(1)


if __name__ == "__main__":
    main()
