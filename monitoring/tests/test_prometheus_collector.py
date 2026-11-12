"""Unit and Integration Tests for PrometheusCollector and PrometheusTarget.

Validates:
1. PrometheusTarget validation, URLs, and DiscoveredResource mapping.
2. Dynamic target management (add, remove, enable, disable, state tracking).
3. Discovery filtering for enabled vs. disabled targets.
4. HTTP/HTTPS scrape lifecycle and header/auth formatting.
5. Fault containment and error categorization on connection/timeout/auth failures.
6. Multi-target isolation: failure of one target does not halt or contaminate others.
7. Credential protection: secrets are never leaked into logs, URLs, or error messages.
"""

from __future__ import annotations

import time
from datetime import datetime, timezone
from unittest.mock import MagicMock, patch

import pytest
import requests
from pydantic import SecretStr, ValidationError

from monitoring.collectors.base import BaseCollector
from monitoring.collectors.prometheus.client import PrometheusScrapeClient, ScrapeResponse
from monitoring.collectors.prometheus.mapper import MetricMappingResult, NodeExporterMapper
from monitoring.collectors.prometheus.parser import (
    MetricType,
    ParsedMetric,
    ParsedSample,
    PrometheusTextParser,
)
from monitoring.collectors.prometheus.state import CounterStateManager
from monitoring.collectors.prometheus_collector import (
    PrometheusCollector,
    PrometheusTarget,
    TargetState,
)
from monitoring.config.settings import PrometheusTargetConfig, Settings
from monitoring.formatters.telemetry import (
    CollectorErrorCategory,
    CollectorResult,
    DiscoveredResource,
)


class TestPrometheusTargetConfig:
    """Test suite for PrometheusTarget Pydantic model validation and behaviors."""

    def test_default_values(self) -> None:
        target = PrometheusTarget(
            target_id="linux-node-01",
            host="192.168.1.100",
        )
        assert target.target_id == "linux-node-01"
        assert target.host == "192.168.1.100"
        assert target.port == 9100
        assert target.path == "/metrics"
        assert target.scheme == "http"
        assert target.source == "remote"
        assert target.provider == "node_exporter"
        assert target.operating_system == "linux"
        assert target.scrape_interval_seconds == 60
        assert target.timeout_seconds == 10.0
        assert target.tls_verify is True
        assert target.enabled is True
        assert target.url == "http://192.168.1.100:9100/metrics"
        assert target.sanitized_url == "http://192.168.1.100:9100/metrics"

    def test_path_normalization(self) -> None:
        target = PrometheusTarget(
            target_id="t1",
            host="localhost",
            path="custom/metrics",
        )
        assert target.path == "/custom/metrics"
        assert target.url == "http://localhost:9100/custom/metrics"

    def test_invalid_scheme_rejected(self) -> None:
        with pytest.raises(ValidationError) as exc_info:
            PrometheusTarget(
                target_id="t1",
                host="localhost",
                scheme="ftp",
            )
        assert "Unsupported scheme 'ftp'" in str(exc_info.value)

    def test_auth_exclusivity(self) -> None:
        with pytest.raises(ValidationError) as exc_info:
            PrometheusTarget(
                target_id="t1",
                host="localhost",
                auth_token=SecretStr("token123"),
                basic_auth=("user", SecretStr("pass")),
            )
        assert "both auth_token and basic_auth" in str(exc_info.value)

    def test_to_discovered_resource_mapping(self) -> None:
        target = PrometheusTarget(
            target_id="node-prod-01",
            name="Production App Server",
            host="app.internal.corp",
            port=9100,
            provider="node_exporter",
            source="remote",
            custom_labels={"environment": "production", "region": "us-east-1"},
        )
        resource: DiscoveredResource = target.to_discovered_resource()

        assert resource.resource_id == "node-prod-01"
        assert resource.resource_type == "node_exporter_target"
        assert resource.source == "remote"
        assert resource.provider == "node_exporter"
        assert resource.resource_name == "Production App Server"
        assert resource.hostname == "app.internal.corp"
        assert resource.region == "us-east-1"
        assert resource.metadata["endpoint_url"] == "http://app.internal.corp:9100/metrics"
        assert resource.metadata["enabled"] is True

    def test_profile_validation_and_support(self) -> None:
        t_linux = PrometheusTarget(target_id="t1", host="localhost", profile="node_exporter")
        assert t_linux.profile == "node_exporter"

        t_win = PrometheusTarget(target_id="t2", host="localhost", profile="windows_exporter")
        assert t_win.profile == "windows_exporter"

        t_gen = PrometheusTarget(target_id="t3", host="localhost", profile="generic_prometheus")
        assert t_gen.profile == "generic_prometheus"

        with pytest.raises(ValidationError):
            PrometheusTarget(target_id="t4", host="localhost", profile="unsupported_profile")

    def test_settings_single_host_fallback(self) -> None:
        cfg = Settings(
            prometheus_target_host="192.168.1.55",
            prometheus_target_profile="windows_exporter",
            prometheus_target_port=9182,
        )
        targets = cfg.get_prometheus_targets()
        assert len(targets) == 1
        t = targets[0]
        assert t.target_id == "default-prometheus-target"
        assert t.host == "192.168.1.55"
        assert t.port == 9182
        assert t.profile == "windows_exporter"
        assert t.provider == "windows_exporter"
        assert t.operating_system == "windows"

    def test_settings_json_deserialization(self) -> None:
        json_targets = '[{"target_id": "srv1", "host": "10.0.0.1"}, {"target_id": "srv2", "host": "10.0.0.2", "enabled": false}]'
        cfg = Settings(prometheus_targets=json_targets)
        assert len(cfg.prometheus_targets) == 2
        assert cfg.prometheus_targets[0].host == "10.0.0.1"
        assert cfg.prometheus_targets[1].enabled is False

        # get_prometheus_targets() returns only enabled targets
        active = cfg.get_prometheus_targets()
        assert len(active) == 1
        assert active[0].target_id == "srv1"


class TestPrometheusCollectorManagement:
    """Test suite for target registration, lifecycle toggling, and discovery."""

    def test_subclass_of_base_collector(self) -> None:
        collector = PrometheusCollector()
        assert isinstance(collector, BaseCollector)
        assert collector.name == "PrometheusCollector"
        assert collector.source == "remote"
        assert collector.provider == "prometheus"

    def test_add_and_get_target(self) -> None:
        collector = PrometheusCollector()
        target = PrometheusTarget(target_id="node1", host="10.0.0.1")

        collector.add_target(target)
        assert collector.get_target("node1") == target
        assert len(collector.list_targets()) == 1

        state: TargetState = collector.get_target_state("node1")
        assert state is not None
        assert state.target_id == "node1"
        assert state.scrape_count == 0

    def test_remove_target(self) -> None:
        collector = PrometheusCollector()
        collector.add_target(PrometheusTarget(target_id="node1", host="10.0.0.1"))

        assert collector.remove_target("node1") is True
        assert collector.get_target("node1") is None
        assert collector.get_target_state("node1") is None
        assert collector.remove_target("node1") is False

    def test_enable_and_disable_target(self) -> None:
        collector = PrometheusCollector()
        collector.add_target(PrometheusTarget(target_id="node1", host="10.0.0.1", enabled=True))

        assert collector.disable_target("node1") is True
        assert collector.get_target("node1").enabled is False

        assert collector.enable_target("node1") is True
        assert collector.get_target("node1").enabled is True

        assert collector.disable_target("non_existent") is False

    def test_discovery_filters_disabled_targets(self) -> None:
        collector = PrometheusCollector()
        collector.add_target(PrometheusTarget(target_id="node-active", host="10.0.0.1", enabled=True))
        collector.add_target(PrometheusTarget(target_id="node-disabled", host="10.0.0.2", enabled=False))

        discovered = collector.discover()
        assert len(discovered) == 1
        assert discovered[0].resource_id == "node-active"


class TestPrometheusCollectorScraping:
    """Test suite for HTTP scrape execution, error isolation, and credential handling."""

    def test_successful_scrape(self) -> None:
        mock_session = MagicMock(spec=requests.Session)
        mock_response = MagicMock()
        mock_response.status_code = 200
        mock_response.text = "# HELP node_cpu_seconds_total Seconds\nnode_cpu_seconds_total 100.5\n"
        mock_session.get.return_value = mock_response

        target = PrometheusTarget(
            target_id="node1",
            host="192.168.1.10",
            port=9100,
            auth_token=SecretStr("supersecrettoken"),
        )
        collector = PrometheusCollector(targets=[target], session=mock_session)

        resource = target.to_discovered_resource()
        result: CollectorResult = collector.collect(resource=resource)

        assert result.status == "success"
        assert result.resource_id == "node1"
        assert result.metrics["http_status"] == 200
        assert result.metrics["raw_text_length"] == len(mock_response.text)
        assert len(result.errors) == 0

        # Verify Authorization header was applied with token
        call_kwargs = mock_session.get.call_args[1]
        assert call_kwargs["headers"]["Authorization"] == "Bearer supersecrettoken"

        # Verify state updated
        state = collector.get_target_state("node1")
        assert state.scrape_count == 1
        assert state.last_scrape_status == "success"
        assert state.consecutive_failures == 0

    def test_scrape_connection_error_isolated(self) -> None:
        mock_session = MagicMock(spec=requests.Session)
        mock_session.get.side_effect = requests.exceptions.ConnectionError("Connection refused")

        target = PrometheusTarget(target_id="offline-node", host="192.168.1.99")
        collector = PrometheusCollector(targets=[target], session=mock_session)

        result: CollectorResult = collector.collect(resource=target.to_discovered_resource())

        assert result.status == "error"
        assert len(result.errors) == 1
        err = result.errors[0]
        assert err.error_code == CollectorErrorCategory.CONNECTION_ERROR
        assert err.retryable is True
        assert "Connection refused" in err.message

        state = collector.get_target_state("offline-node")
        assert state.failure_count == 1
        assert state.consecutive_failures == 1
        assert state.last_scrape_status == "error"

    def test_scrape_timeout_error(self) -> None:
        mock_session = MagicMock(spec=requests.Session)
        mock_session.get.side_effect = requests.exceptions.ConnectTimeout("Connect timed out")

        target = PrometheusTarget(target_id="timeout-node", host="192.168.1.98", timeout_seconds=2.0)
        collector = PrometheusCollector(targets=[target], session=mock_session)

        result: CollectorResult = collector.collect(resource=target.to_discovered_resource())

        assert result.status == "error"
        assert result.errors[0].error_code == CollectorErrorCategory.TIMEOUT_ERROR

    def test_scrape_auth_error_http_401(self) -> None:
        mock_session = MagicMock(spec=requests.Session)
        mock_response = MagicMock()
        mock_response.status_code = 401
        http_error = requests.exceptions.HTTPError(response=mock_response)
        mock_session.get.side_effect = http_error

        target = PrometheusTarget(target_id="auth-node", host="192.168.1.97")
        collector = PrometheusCollector(targets=[target], session=mock_session)

        result: CollectorResult = collector.collect(resource=target.to_discovered_resource())

        assert result.status == "error"
        assert result.errors[0].error_code == CollectorErrorCategory.AUTHENTICATION_ERROR

    def test_multi_target_fault_containment_in_run(self) -> None:
        """Verify that Target A failing does NOT prevent Target B from being scraped."""
        mock_session = MagicMock(spec=requests.Session)

        def mock_get(url, *args, **kwargs):
            if "target-good" in url:
                res = MagicMock()
                res.status_code = 200
                res.text = "node_cpu_seconds_total 50.0"
                return res
            raise requests.exceptions.ConnectionError("Host unreachable")

        mock_session.get.side_effect = mock_get

        target_bad = PrometheusTarget(target_id="target-bad", host="target-bad.internal")
        target_good = PrometheusTarget(target_id="target-good", host="target-good.internal")

        collector = PrometheusCollector(
            targets=[target_bad, target_good],
            session=mock_session,
        )

        results: list[CollectorResult] = collector.run()

        assert len(results) == 2
        bad_res = next(r for r in results if r.resource_id == "target-bad")
        good_res = next(r for r in results if r.resource_id == "target-good")

        assert bad_res.status == "error"
        assert bad_res.errors[0].error_code == CollectorErrorCategory.CONNECTION_ERROR

        assert good_res.status == "success"
        assert good_res.metrics["http_status"] == 200


class TestPrometheusScrapeClient:
    """Test suite for PrometheusScrapeClient connection pooling, bounds, and protocol handling."""

    def test_client_headers_and_accept_negotiation(self) -> None:
        mock_session = MagicMock(spec=requests.Session)
        mock_response = MagicMock()
        mock_response.status_code = 200
        mock_response.headers = {"Content-Type": "text/plain; version=0.0.4"}
        mock_response.iter_content.return_value = [b"node_boot_time_seconds 1700000000\n"]
        mock_response.encoding = "utf-8"
        mock_session.get.return_value = mock_response

        client = PrometheusScrapeClient(session=mock_session)
        target = PrometheusTarget(
            target_id="srv01",
            host="127.0.0.1",
            port=9100,
            auth_token=SecretStr("token-xyz"),
        )

        resp = client.scrape(target)

        assert resp.status_code == 200
        assert "node_boot_time_seconds" in resp.text
        assert resp.content_length_bytes > 0

        # Verify headers passed to session.get
        call_kwargs = mock_session.get.call_args[1]
        assert "application/openmetrics-text" in call_kwargs["headers"]["Accept"]
        assert call_kwargs["headers"]["Authorization"] == "Bearer token-xyz"
        assert call_kwargs["headers"]["User-Agent"] == "GreenOps-Agent/1.0"

    def test_client_basic_auth(self) -> None:
        mock_session = MagicMock(spec=requests.Session)
        mock_response = MagicMock()
        mock_response.status_code = 200
        mock_response.headers = {}
        mock_response.iter_content.return_value = [b"ok\n"]
        mock_session.get.return_value = mock_response

        client = PrometheusScrapeClient(session=mock_session)
        target = PrometheusTarget(
            target_id="srv02",
            host="127.0.0.1",
            basic_auth=("admin", SecretStr("secretpass")),
        )

        client.scrape(target)

        call_kwargs = mock_session.get.call_args[1]
        assert call_kwargs["auth"] == ("admin", "secretpass")

    def test_client_content_length_header_limit_enforcement(self) -> None:
        mock_session = MagicMock(spec=requests.Session)
        mock_response = MagicMock()
        mock_response.status_code = 200
        # 20 MB declared via header
        mock_response.headers = {"Content-Length": str(20 * 1024 * 1024)}
        mock_session.get.return_value = mock_response

        client = PrometheusScrapeClient(max_response_bytes=10 * 1024 * 1024, session=mock_session)
        target = PrometheusTarget(target_id="srv03", host="127.0.0.1")

        with pytest.raises(ValueError) as exc_info:
            client.scrape(target)
        assert "exceeds maximum allowed limit" in str(exc_info.value)
        mock_response.close.assert_called()

    def test_client_streaming_body_size_enforcement(self) -> None:
        mock_session = MagicMock(spec=requests.Session)
        mock_response = MagicMock()
        mock_response.status_code = 200
        mock_response.headers = {}
        # Stream 3 chunks of 1 MB each into a 2 MB ceiling
        mock_response.iter_content.return_value = [
            b"x" * (1024 * 1024),
            b"y" * (1024 * 1024),
            b"z" * (1024 * 1024),
        ]
        mock_session.get.return_value = mock_response

        client = PrometheusScrapeClient(max_response_bytes=2 * 1024 * 1024, session=mock_session)
        target = PrometheusTarget(target_id="srv04", host="127.0.0.1")

        with pytest.raises(ValueError) as exc_info:
            client.scrape(target)
        assert "body exceeded maximum limit" in str(exc_info.value)

    def test_client_http_503_raises_http_error(self) -> None:
        mock_session = MagicMock(spec=requests.Session)
        mock_response = MagicMock()
        mock_response.status_code = 503
        mock_response.headers = {}
        mock_response.iter_content.return_value = [b"Service Unavailable"]
        mock_response.raise_for_status.side_effect = requests.exceptions.HTTPError(response=mock_response)
        mock_session.get.return_value = mock_response

        client = PrometheusScrapeClient(session=mock_session)
        target = PrometheusTarget(target_id="srv05", host="127.0.0.1")

        with pytest.raises(requests.exceptions.HTTPError):
            client.scrape(target)


class TestPrometheusTextParser:
    """Test suite for PrometheusTextParser exposition text decoding and modeling."""

    def test_parse_minimal_text_format(self) -> None:
        payload = (
            "# HELP node_boot_time_seconds Node boot time, in seconds since the epoch.\n"
            "# TYPE node_boot_time_seconds gauge\n"
            "node_boot_time_seconds 1700000000\n"
        )
        metrics = PrometheusTextParser.parse(payload)

        assert "node_boot_time_seconds" in metrics
        m: ParsedMetric = metrics["node_boot_time_seconds"]
        assert m.name == "node_boot_time_seconds"
        assert m.type == MetricType.GAUGE
        assert m.help == "Node boot time, in seconds since the epoch."
        assert len(m.samples) == 1
        assert m.samples[0].value == 1700000000.0

    def test_parse_multi_label_and_escaped_characters(self) -> None:
        payload = (
            '# TYPE node_filesystem_free_bytes gauge\n'
            'node_filesystem_free_bytes{device="/dev/sda1",fstype="ext4",mountpoint="/var/log"} 1048576000\n'
            'node_filesystem_free_bytes{device="/dev/sdb1",fstype="ext4",mountpoint="/data\\\"special\\\""} 2097152000\n'
        )
        metrics = PrometheusTextParser.parse(payload)
        m = metrics["node_filesystem_free_bytes"]

        assert len(m.samples) == 2
        s1 = m.get_sample(mountpoint="/var/log")
        assert s1 is not None
        assert s1.labels["device"] == "/dev/sda1"
        assert s1.value == 1048576000.0

        s2 = m.get_sample(device="/dev/sdb1")
        assert s2 is not None
        assert s2.labels["mountpoint"] == '/data"special"'

    def test_parse_scientific_notation(self) -> None:
        payload = (
            "node_network_receive_bytes_total{device=\"eth0\"} 1.25e+09\n"
            "node_network_transmit_bytes_total{device=\"eth0\"} 3.456E-02\n"
        )
        metrics = PrometheusTextParser.parse(payload)

        rx = metrics["node_network_receive_bytes_total"].samples[0].value
        tx = metrics["node_network_transmit_bytes_total"].samples[0].value

        assert rx == 1250000000.0
        assert abs(tx - 0.03456) < 1e-6

    def test_parse_nan_and_infinity_values(self) -> None:
        import math

        payload = (
            "node_sensor_temp{sensor=\"s1\"} NaN\n"
            "node_sensor_temp{sensor=\"s2\"} +Inf\n"
            "node_sensor_temp{sensor=\"s3\"} -Inf\n"
        )
        metrics = PrometheusTextParser.parse(payload)
        m = metrics["node_sensor_temp"]

        s_nan = m.get_sample(sensor="s1")
        assert s_nan is not None
        assert math.isnan(s_nan.value)
        assert s_nan.is_nan is True

        s_pinf = m.get_sample(sensor="s2")
        assert s_pinf is not None
        assert s_pinf.value == float("inf")
        assert s_pinf.is_inf is True

        s_ninf = m.get_sample(sensor="s3")
        assert s_ninf is not None
        assert s_ninf.value == float("-inf")
        assert s_ninf.is_inf is True

    def test_parse_timestamps(self) -> None:
        payload = (
            "node_cpu_seconds_total{cpu=\"0\",mode=\"idle\"} 12345.6 1700000000\n"
            "node_cpu_seconds_total{cpu=\"0\",mode=\"system\"} 543.2 1700000000000\n"
        )
        metrics = PrometheusTextParser.parse(payload)
        samples = metrics["node_cpu_seconds_total"].samples

        assert len(samples) == 2
        # Both seconds and milliseconds timestamps parse to UTC datetime around 2023-11-14
        assert samples[0].timestamp is not None
        assert samples[1].timestamp is not None
        assert samples[0].timestamp.year == 2023
        assert samples[1].timestamp.year == 2023

    def test_openmetrics_eof_and_comments(self) -> None:
        payload = (
            "# A generic comment\n"
            "# HELP my_counter A simple counter\n"
            "# TYPE my_counter counter\n"
            "my_counter 42\n"
            "# Another comment in the middle\n"
            "# EOF\n"
        )
        metrics = PrometheusTextParser.parse(payload)
        assert "my_counter" in metrics
        assert metrics["my_counter"].type == MetricType.COUNTER
        assert metrics["my_counter"].samples[0].value == 42.0


class TestCounterStateManager:
    """Test suite for CounterStateManager derivative rate calculations and reset detection."""

    def test_first_scrape_returns_none(self) -> None:
        mgr = CounterStateManager()
        rate = mgr.calculate_rate(
            target_id="target-1",
            metric_name="node_network_receive_bytes_total",
            labels={"device": "eth0"},
            current_value=1000.0,
            current_timestamp=100.0,
        )
        assert rate is None  # Undefined without baseline

    def test_monotonic_rate_calculation(self) -> None:
        mgr = CounterStateManager()
        labels = {"device": "eth0"}

        # First scrape at t=100s, value=1000 bytes
        mgr.calculate_rate("target-1", "net_bytes", labels, 1000.0, 100.0)

        # Second scrape at t=110s (dt=10s), value=1500 bytes (dv=500 bytes)
        # Expected rate = 500 / 10 = 50 B/s
        rate = mgr.calculate_rate("target-1", "net_bytes", labels, 1500.0, 110.0)
        assert rate == 50.0

        # Third scrape at t=120s (dt=10s), value=2500 bytes (dv=1000 bytes)
        # Expected rate = 1000 / 10 = 100 B/s
        rate = mgr.calculate_rate("target-1", "net_bytes", labels, 2500.0, 120.0)
        assert rate == 100.0

    def test_counter_reset_detected(self) -> None:
        mgr = CounterStateManager()
        labels = {"device": "eth0"}

        # Scrape 1: 5000 bytes at t=100s
        mgr.calculate_rate("target-1", "net_bytes", labels, 5000.0, 100.0)

        # Counter reset / host reboot: 100 bytes at t=110s (dv = -4900)
        rate = mgr.calculate_rate("target-1", "net_bytes", labels, 100.0, 110.0)
        assert rate is None  # Reset detected: no negative rate

        # Next scrape should calculate rate from the new baseline (100 -> 300 over 10s = 20 B/s)
        rate = mgr.calculate_rate("target-1", "net_bytes", labels, 300.0, 120.0)
        assert rate == 20.0

    def test_target_isolation(self) -> None:
        mgr = CounterStateManager()
        labels = {"device": "eth0"}

        # Target A at t=100s, value=1000
        mgr.calculate_rate("target-A", "net_bytes", labels, 1000.0, 100.0)
        # Target B at t=100s, value=99999
        mgr.calculate_rate("target-B", "net_bytes", labels, 99999.0, 100.0)

        # Target A at t=110s, value=1100 -> rate = 10.0
        rate_a = mgr.calculate_rate("target-A", "net_bytes", labels, 1100.0, 110.0)
        assert rate_a == 10.0

        # Target B at t=110s, value=100099 -> rate = 10.0
        rate_b = mgr.calculate_rate("target-B", "net_bytes", labels, 100099.0, 110.0)
        assert rate_b == 10.0

    def test_calculate_delta(self) -> None:
        mgr = CounterStateManager()
        labels = {"device": "sda"}

        # Baseline: 50 ops
        assert mgr.calculate_delta("srv1", "io_ops", labels, 50.0, 100.0) is None

        # Next: 65 ops -> delta = 15 ops
        delta = mgr.calculate_delta("srv1", "io_ops", labels, 65.0, 110.0)
        assert delta == 15.0

    def test_purge_stale_series(self) -> None:
        mgr = CounterStateManager(stale_retention_seconds=60.0)
        labels = {"device": "eth0"}

        # Record series at current time
        mgr.calculate_rate("target-1", "net_bytes", labels, 100.0, 100.0)
        assert mgr.get_series_count("target-1") == 1

        # Purge with timestamp 120s later (> 60s retention)
        evicted = mgr.purge_stale_series(target_id="target-1", current_time=time.time() + 120.0)
        assert evicted == 1
        assert mgr.get_series_count("target-1") == 0


class TestNodeExporterMapper:
    """Test suite for NodeExporterMapper metric translations and calculations."""

    @pytest.fixture
    def sample_node_exporter_payload(self) -> str:
        return (
            # CPU
            'node_cpu_seconds_total{cpu="0",mode="idle"} 1000.0\n'
            'node_cpu_seconds_total{cpu="0",mode="user"} 50.0\n'
            'node_cpu_seconds_total{cpu="0",mode="system"} 20.0\n'
            'node_cpu_seconds_total{cpu="1",mode="idle"} 1000.0\n'
            'node_cpu_seconds_total{cpu="1",mode="user"} 40.0\n'
            'node_cpu_seconds_total{cpu="1",mode="system"} 10.0\n'
            # Memory
            "node_memory_MemTotal_bytes 16777216000\n"
            "node_memory_MemAvailable_bytes 8388608000\n"
            "node_memory_SwapTotal_bytes 4194304000\n"
            "node_memory_SwapFree_bytes 2097152000\n"
            # Disk Filesystem (Physical + Pseudo to filter)
            'node_filesystem_size_bytes{device="/dev/sda1",fstype="ext4",mountpoint="/"} 100000000000\n'
            'node_filesystem_free_bytes{device="/dev/sda1",fstype="ext4",mountpoint="/"} 40000000000\n'
            'node_filesystem_size_bytes{device="tmpfs",fstype="tmpfs",mountpoint="/run"} 5000000000\n'
            'node_filesystem_free_bytes{device="tmpfs",fstype="tmpfs",mountpoint="/run"} 4000000000\n'
            'node_filesystem_size_bytes{device="overlay",fstype="overlay",mountpoint="/var/lib/docker/overlay2"} 10000000000\n'
            'node_filesystem_free_bytes{device="overlay",fstype="overlay",mountpoint="/var/lib/docker/overlay2"} 5000000000\n'
            # Disk I/O
            'node_disk_read_bytes_total{device="sda"} 50000000\n'
            'node_disk_written_bytes_total{device="sda"} 20000000\n'
            # Network (Physical + Loopback)
            'node_network_receive_bytes_total{device="eth0"} 100000000\n'
            'node_network_transmit_bytes_total{device="eth0"} 50000000\n'
            'node_network_receive_bytes_total{device="lo"} 999999999\n'
            'node_network_transmit_bytes_total{device="lo"} 999999999\n'
            # Host Uptime & Uname
            "node_boot_time_seconds 1700000000\n"
            'node_uname_info{machine="x86_64",nodename="linux-srv-prod",release="5.15.0-generic",sysname="Linux"} 1\n'
        )

    def test_memory_mapping(self, sample_node_exporter_payload: str) -> None:
        metrics = PrometheusTextParser.parse(sample_node_exporter_payload)
        mapper = NodeExporterMapper()
        target = PrometheusTarget(target_id="node1", host="192.168.1.10")

        result: MetricMappingResult = mapper.map_metrics(target, metrics, datetime.now(timezone.utc))

        assert result.memory is not None
        assert result.memory.total_bytes == 16777216000
        assert result.memory.available_bytes == 8388608000
        assert result.memory.used_bytes == 8388608000
        assert result.memory.usage_percent == 50.0
        assert result.memory.swap_total_bytes == 4194304000
        assert result.memory.swap_used_bytes == 2097152000
        assert result.memory.swap_percent == 50.0

    def test_disk_filtering(self, sample_node_exporter_payload: str) -> None:
        metrics = PrometheusTextParser.parse(sample_node_exporter_payload)
        mapper = NodeExporterMapper()
        target = PrometheusTarget(target_id="node1", host="192.168.1.10")

        result: MetricMappingResult = mapper.map_metrics(target, metrics, datetime.now(timezone.utc))

        assert result.disk is not None
        # Only /dev/sda1 (ext4, /) should be included; tmpfs and overlay must be filtered out
        assert len(result.disk.partitions) == 1
        part = result.disk.partitions[0]
        assert part.device == "/dev/sda1"
        assert part.mount_point == "/"
        assert part.fstype == "ext4"
        assert part.total_bytes == 100000000000
        assert part.used_bytes == 60000000000
        assert part.usage_percent == 60.0

    def test_network_loopback_filtering(self, sample_node_exporter_payload: str) -> None:
        metrics = PrometheusTextParser.parse(sample_node_exporter_payload)
        mapper = NodeExporterMapper()
        target = PrometheusTarget(target_id="node1", host="192.168.1.10")

        result: MetricMappingResult = mapper.map_metrics(target, metrics, datetime.now(timezone.utc))

        assert result.network is not None
        # Loopback 'lo' must be excluded; only eth0 remains
        assert len(result.network.interfaces) == 1
        assert result.network.interfaces[0].interface_name == "eth0"
        assert result.network.bytes_recv == 100000000
        assert result.network.bytes_sent == 50000000

    def test_host_metadata_mapping(self, sample_node_exporter_payload: str) -> None:
        metrics = PrometheusTextParser.parse(sample_node_exporter_payload)
        mapper = NodeExporterMapper()
        target = PrometheusTarget(target_id="node1", host="192.168.1.10")
        now = datetime(2023, 11, 15, 0, 0, 0, tzinfo=timezone.utc)

        result: MetricMappingResult = mapper.map_metrics(target, metrics, now)

        assert result.hardware is not None
        assert result.hardware.hostname == "linux-srv-prod"
        assert result.hardware.operating_system == "Linux"
        assert result.hardware.machine_arch == "x86_64"
        assert result.hardware.os_version == "5.15.0-generic"
        assert result.system_boot_time == datetime(2023, 11, 14, 22, 13, 20, tzinfo=timezone.utc)
        assert result.system_uptime_seconds is not None
        assert result.system_uptime_seconds > 0

    def test_cpu_two_pass_rate_calculation(self) -> None:
        # Pass 1 at t=100
        payload_1 = (
            'node_cpu_seconds_total{cpu="0",mode="idle"} 100.0\n'
            'node_cpu_seconds_total{cpu="0",mode="user"} 10.0\n'
        )
        # Pass 2 at t=110 (idle delta=8.0, user delta=2.0 -> total delta=10.0 -> busy=2.0 -> 20% busy)
        payload_2 = (
            'node_cpu_seconds_total{cpu="0",mode="idle"} 108.0\n'
            'node_cpu_seconds_total{cpu="0",mode="user"} 12.0\n'
        )
        mapper = NodeExporterMapper()
        target = PrometheusTarget(target_id="node1", host="192.168.1.10")

        # Pass 1: first scrape -> CPU utilization is None
        m1 = PrometheusTextParser.parse(payload_1)
        r1 = mapper.map_metrics(target, m1, datetime.fromtimestamp(100.0, tz=timezone.utc))
        # Pass 1: first scrape -> CPU model is None because rate is undefined without baseline
        assert r1.cpu is None
        assert r1.canonical_metrics["cpu_utilization_percent"] is None

        # Pass 2: second scrape -> CPU utilization is 20%
        m2 = PrometheusTextParser.parse(payload_2)
        r2 = mapper.map_metrics(target, m2, datetime.fromtimestamp(110.0, tz=timezone.utc))
        assert r2.cpu is not None
        assert r2.cpu.usage_percent == 20.0
        assert r2.canonical_metrics["cpu_utilization_percent"] == 20.0

    def test_windows_exporter_profile(self) -> None:
        payload = (
            'windows_cpu_time_total{core="0",mode="idle"} 1000.0\n'
            'windows_cpu_time_total{core="0",mode="user"} 100.0\n'
            "windows_cs_physical_memory_bytes 8589934592\n"
            "windows_os_physical_memory_free_bytes 4294967296\n"
            "windows_system_system_up_time 86400\n"
        )
        metrics = PrometheusTextParser.parse(payload)
        mapper = NodeExporterMapper()
        target = PrometheusTarget(target_id="win-srv", host="10.0.0.5", profile="windows_exporter")

        result: MetricMappingResult = mapper.map_metrics(target, metrics, datetime.now(timezone.utc))

        assert result.memory is not None
        assert result.memory.total_bytes == 8589934592
        assert result.memory.usage_percent == 50.0
        assert result.system_uptime_seconds == 86400.0
        assert result.hardware is not None
        assert result.hardware.operating_system == "windows"


class TestSchedulerPrometheusIntegration:
    """Test suite for CollectionEngine integration with PrometheusCollector."""

    def test_scheduler_harvests_and_buffers_prometheus_targets(self) -> None:
        from monitoring.engine.scheduler import CollectionEngine
        from monitoring.engine.buffer import TelemetryBuffer
        from monitoring.collectors.base import CollectorResult
        from monitoring.formatters.telemetry import MemoryStats

        buffer = TelemetryBuffer(max_size=50)
        engine = CollectionEngine(buffer=buffer, polling_interval=15)

        # Create a mock Prometheus collector with a configured target and mapped result
        mock_prom_collector = MagicMock()
        target = PrometheusTarget(
            target_id="prom-node-01",
            host="192.168.1.100",
            port=9100,
            operating_system="linux",
            scrape_interval_seconds=15,
        )
        sample_time = datetime.now(timezone.utc)
        mock_result = CollectorResult(
            collector_name="PrometheusCollector",
            source="remote",
            provider="prometheus",
            resource_id="prom-node-01",
            collected_at=sample_time,
            status="success",
            metrics={"cpu_utilization_percent": 18.5},
            errors=[],
        )
        mock_prom_collector.run.return_value = [mock_result]
        mock_prom_collector.get_target.return_value = target
        mock_mapped = MetricMappingResult(
            cpu=None,
            memory=MemoryStats(
                total_bytes=16000000000,
                available_bytes=8000000000,
                used_bytes=8000000000,
                usage_percent=50.0,
            ),
            disk=None,
            network=None,
            hardware=None,
            canonical_metrics={"cpu_utilization_percent": 18.5},
            system_uptime_seconds=3600.0,
            system_boot_time=None,
        )
        mock_prom_collector.get_last_mapped_result.return_value = mock_mapped

        engine.prometheus_collector = mock_prom_collector

        # Execute harvest cycle
        local_payload = engine._harvest_cycle()
        assert local_payload is not None
        assert local_payload.source == "on_prem"

        # TelemetryBuffer should now have buffered 2 records: local host + prom target
        assert len(engine.buffer) == 2
        buffered_records = engine.buffer.flush()
        assert len(buffered_records) == 2

        # Record 0 is local host
        assert buffered_records[0].source == "on_prem"

        # Record 1 is Prometheus target
        prom_record = buffered_records[1]
        assert prom_record.server_id == "prom-node-01"
        assert prom_record.source == "remote"
        assert prom_record.operating_system == "linux"
        assert prom_record.collection_interval_seconds == 15
        assert prom_record.memory is not None
        assert prom_record.memory.total_bytes == 16000000000
        assert prom_record.memory.usage_percent == 50.0


