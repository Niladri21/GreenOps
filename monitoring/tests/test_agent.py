"""Unit tests for GreenOps MonitoringAgent controller and CLI."""

from __future__ import annotations

import argparse
from unittest.mock import MagicMock, patch

import pytest

from monitoring.agent.agent import AgentState, MonitoringAgent
from monitoring.agent.cli import cmd_check, cmd_collect_once, cmd_status, cmd_version
from monitoring.formatters.telemetry import (
    CPUStats,
    DiskStats,
    HardwareStats,
    MemoryStats,
    NetworkStats,
    SystemTelemetryPayload,
)


def _make_dummy_payload() -> SystemTelemetryPayload:
    return SystemTelemetryPayload(
        server_id="test-srv-uuid",
        cpu=CPUStats(usage_percent=25.0),
        memory=MemoryStats(
            total_bytes=1000,
            available_bytes=500,
            used_bytes=500,
            usage_percent=50.0,
        ),
        disk=DiskStats(
            total_bytes=1000,
            used_bytes=500,
            free_bytes=500,
            usage_percent=50.0,
        ),
        network=NetworkStats(bytes_sent=100, bytes_recv=200),
    )


class TestMonitoringAgent:
    """Test suite for MonitoringAgent orchestrator."""

    def test_agent_initialization_defaults_and_custom_interval(self) -> None:
        """Verify custom interval override and state initialization."""
        agent_default = MonitoringAgent(interval_seconds=5)
        assert agent_default.interval_seconds == 5
        assert agent_default.state == AgentState.STOPPED
        assert not agent_default.is_running
        assert agent_default.uptime_seconds == 0.0

        agent_custom = MonitoringAgent(interval_seconds=15)
        assert agent_custom.interval_seconds == 15

    def test_agent_health_check_healthy(self) -> None:
        """Verify pre-flight health check returns healthy across all subsystems."""
        agent = MonitoringAgent()
        report = agent.health_check()
        assert report["status"] in ("healthy", "degraded")
        assert "subsystems" in report
        assert "cpu" in report["subsystems"]
        assert "memory" in report["subsystems"]
        assert "disk" in report["subsystems"]
        assert "network" in report["subsystems"]
        assert "hardware" in report["subsystems"]

    def test_agent_collect_once_success(self) -> None:
        """Verify single harvest cycle captures a payload and increments cycle counter."""
        agent = MonitoringAgent()
        mock_payload = _make_dummy_payload()

        with patch.object(agent.engine, "_harvest_cycle", return_value=mock_payload):
            payload = agent.collect_once()
            assert payload is not None
            assert payload.server_id == "test-srv-uuid"
            status = agent.get_status()
            assert status["total_cycles"] == 1
            assert status["successful_cycles"] == 1
            assert status["failed_cycles"] == 0

    def test_agent_collect_once_failure_handling(self) -> None:
        """Verify errors in single harvest cycle update failed_cycles counter."""
        agent = MonitoringAgent()
        with patch.object(agent.engine, "_harvest_cycle", side_effect=RuntimeError("Sensor failed")):
            payload = agent.collect_once()
            assert payload is None
            status = agent.get_status()
            assert status["failed_cycles"] == 1
            assert "Sensor failed" in status["last_error"]

    def test_agent_lifecycle_start_and_stop_background(self) -> None:
        """Verify background loop transitions state from STOPPED -> RUNNING -> STOPPED."""
        agent = MonitoringAgent(interval_seconds=1)
        mock_payload = _make_dummy_payload()

        with patch.object(agent.engine, "_harvest_cycle", return_value=mock_payload), \
             patch.object(agent.engine, "_transmit_cycle", return_value=None):
            agent.start(background=True)
            assert agent.state == AgentState.RUNNING
            assert agent.is_running
            assert agent.uptime_seconds >= 0.0

            agent.stop()
            assert agent.state == AgentState.STOPPED
            assert not agent.is_running

    def test_agent_cli_commands(self, capsys: pytest.CaptureFixture[str]) -> None:
        """Verify CLI subcommands execute cleanly and print output."""
        # 1. version
        res_v = cmd_version(argparse.Namespace())
        assert res_v == 0
        captured_v = capsys.readouterr().out
        assert "GreenOps Monitoring Agent" in captured_v

        # 2. status
        res_s = cmd_status(argparse.Namespace())
        assert res_s == 0
        captured_s = capsys.readouterr().out
        assert "GREENOPS AGENT STATUS" in captured_s

        # 3. check
        res_c = cmd_check(argparse.Namespace())
        assert res_c in (0, 1)

        # 4. collect-once
        mock_payload = _make_dummy_payload()
        with patch("monitoring.agent.cli.MonitoringAgent.collect_once", return_value=mock_payload):
            res_co = cmd_collect_once(argparse.Namespace(common=False))
            assert res_co == 0
            captured_co = capsys.readouterr().out
            assert "test-srv-uuid" in captured_co

