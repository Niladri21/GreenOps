"""GreenOps Monitoring Agent CLI Entry Point.

Provides a unified command-line interface for:
- start: Run the monitoring agent daemon.
- check: Execute pre-flight hardware sensor diagnostics.
- status: Print live system summary and persistent identity.
- collect-once: Capture and output a single normalized telemetry payload.
- version: Print agent and environment version metadata.
"""

from __future__ import annotations

import argparse
import json
import logging
import platform
import signal
import sys
from types import FrameType
from typing import Optional

from monitoring.agent.agent import MonitoringAgent
from monitoring.config.settings import settings

logger = logging.getLogger("greenops.monitoring.agent.cli")


def _register_signals(agent: MonitoringAgent) -> None:
    """Register OS signals for graceful shutdown."""

    def handler(signum: int, frame: Optional[FrameType]) -> None:
        sig_name = signal.Signals(signum).name if hasattr(signal, "Signals") else str(signum)
        logger.info("Received termination signal %s. Shutting down gracefully...", sig_name)
        agent.stop()
        sys.exit(0)

    signal.signal(signal.SIGINT, handler)
    signal.signal(signal.SIGTERM, handler)
    if hasattr(signal, "SIGBREAK"):
        signal.signal(signal.SIGBREAK, handler)


def cmd_start(args: argparse.Namespace) -> int:
    """Start the monitoring agent daemon."""
    interval = args.interval or settings.effective_polling_interval
    print(f"Starting GreenOps Monitoring Agent (interval={interval}s)...")
    agent = MonitoringAgent(interval_seconds=interval)
    _register_signals(agent)
    try:
        agent.start(background=False)
        return 0
    except (KeyboardInterrupt, SystemExit):
        agent.stop()
        return 0
    except Exception as exc:
        print(f"Agent terminated with fatal error: {exc}", file=sys.stderr)
        return 1


def cmd_check(args: argparse.Namespace) -> int:
    """Run pre-flight diagnostics across all hardware collectors."""
    agent = MonitoringAgent()
    print("Running GreenOps Hardware Sensor Diagnostics...")
    report = agent.health_check()
    print(json.dumps(report, indent=2))
    return 0 if report.get("status") == "healthy" else 1


def cmd_status(args: argparse.Namespace) -> int:
    """Display live host infrastructure and agent status."""
    agent = MonitoringAgent()
    status = agent.get_status()
    print("=" * 60)
    print("GREENOPS AGENT STATUS")
    print("=" * 60)
    for k, v in status.items():
        print(f"{k:<30}: {v}")
    return 0


def cmd_collect_once(args: argparse.Namespace) -> int:
    """Execute a single harvest cycle and print payload JSON."""
    agent = MonitoringAgent()
    payload = agent.collect_once()
    if payload is None:
        print("Collection failed.", file=sys.stderr)
        return 1
    if args.common:
        common = payload.to_common_payload()
        print(common.model_dump_json(indent=2))
    else:
        print(payload.model_dump_json(indent=2))
    return 0


def cmd_version(args: argparse.Namespace) -> int:
    """Print agent version and machine metadata."""
    agent_ver = getattr(settings, "agent_version", "1.0.0")
    server_id = settings.get_or_create_server_id()
    print(f"GreenOps Monitoring Agent v{agent_ver}")
    print(f"Host UUID:        {server_id}")
    print(f"Operating System: {platform.system()} ({platform.release()})")
    print(f"Machine Arch:     {platform.machine()}")
    print(f"Python Version:   {platform.python_version()}")
    return 0


def main(argv: Optional[list[str]] = None) -> int:
    """Main CLI entry point."""
    parser = argparse.ArgumentParser(
        prog="greenops-agent",
        description="GreenOps Infrastructure Monitoring Agent CLI",
    )
    subparsers = parser.add_subparsers(dest="command", help="Agent command to execute")

    # start
    p_start = subparsers.add_parser("start", help="Start continuous monitoring daemon")
    p_start.add_argument(
        "-i", "--interval", type=int, help="Sampling interval in seconds (default: 5s)"
    )

    # check
    subparsers.add_parser("check", help="Run pre-flight sensor diagnostics")

    # status
    subparsers.add_parser("status", help="Show live agent and host status")

    # collect-once
    p_once = subparsers.add_parser("collect-once", help="Capture a single telemetry snapshot")
    p_once.add_argument(
        "--common", action="store_true", help="Output in CommonTelemetryPayload format"
    )

    # version
    subparsers.add_parser("version", help="Print agent version information")

    args = parser.parse_args(argv)

    if not args.command or args.command == "start":
        # Default action is start
        return cmd_start(args)
    elif args.command == "check":
        return cmd_check(args)
    elif args.command == "status":
        return cmd_status(args)
    elif args.command == "collect-once":
        return cmd_collect_once(args)
    elif args.command == "version":
        return cmd_version(args)
    else:
        parser.print_help()
        return 1


if __name__ == "__main__":
    sys.exit(main())

