"""GreenOps Internal Prometheus Metrics Exposition Server.

Provides a lightweight, zero-dependency HTTP server exposing local agent telemetry
and system health metrics in standard Prometheus exposition format (text/plain; version=0.0.4)
at the `/metrics` endpoint.
"""

from __future__ import annotations

import json
import logging
import threading
import time
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, HTTPServer
from typing import Any, Dict, Optional, Tuple

logger = logging.getLogger("greenops.monitoring.services.metrics_server")


class _PrometheusMetricsHandler(BaseHTTPRequestHandler):
    """HTTP request handler generating Prometheus exposition responses."""

    server: "PrometheusHTTPServer"  # Type hint for parent server reference

    def do_GET(self) -> None:
        """Handle incoming HTTP GET requests for /metrics and /health."""
        if self.path == "/metrics":
            exposition = self.server.metrics_server.render_exposition()
            content = exposition.encode("utf-8")
            self.send_response(HTTPStatus.OK)
            self.send_header("Content-Type", "text/plain; version=0.0.4; charset=utf-8")
            self.send_header("Content-Length", str(len(content)))
            self.end_headers()
            self.wfile.write(content)
        elif self.path in ("/health", "/healthz", "/"):
            data = json.dumps(
                {
                    "status": "healthy",
                    "service": "greenops-metrics-server",
                    "uptime_seconds": round(time.time() - self.server.metrics_server.start_time, 2),
                }
            ).encode("utf-8")
            self.send_response(HTTPStatus.OK)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)
        else:
            self.send_response(HTTPStatus.NOT_FOUND)
            self.send_header("Content-Type", "text/plain")
            self.end_headers()
            self.wfile.write(b"Not Found\n")

    def log_message(self, format: str, *args: Any) -> None:
        """Suppress standard BaseHTTPRequestHandler stderr logging."""
        logger.debug("MetricsServer request: " + format, *args)


class PrometheusHTTPServer(HTTPServer):
    """Custom HTTPServer holding a reference to the PrometheusMetricsServer."""

    def __init__(
        self,
        server_address: Tuple[str, int],
        metrics_server: "PrometheusMetricsServer",
    ) -> None:
        super().__init__(server_address, _PrometheusMetricsHandler)
        self.metrics_server = metrics_server


class PrometheusMetricsServer:
    """Thread-safe Prometheus /metrics exposition server."""

    def __init__(self, host: str = "0.0.0.0", port: int = 9101) -> None:
        self.host = host
        self.port = port
        self.start_time = time.time()
        self._lock = threading.Lock()
        self._server: Optional[PrometheusHTTPServer] = None
        self._thread: Optional[threading.Thread] = None
        self.is_running = False

        # Metrics cache
        self._collections_total: int = 0
        self._buffer_depth: int = 0
        self._outbox_pending: int = 0
        self._latest_metrics: Dict[str, Any] = {}

    def update_sample(
        self,
        sample: Any,
        buffer_depth: int = 0,
        outbox_pending: int = 0,
    ) -> None:
        """Update cached metrics with the latest telemetry harvest sample."""
        with self._lock:
            self._collections_total += 1
            self._buffer_depth = max(0, buffer_depth)
            self._outbox_pending = max(0, outbox_pending)

            if sample is not None:
                # CPU
                if hasattr(sample, "cpu") and sample.cpu:
                    self._latest_metrics["cpu_usage_percent"] = getattr(sample.cpu, "usage_percent", None)
                    self._latest_metrics["cpu_logical_cores"] = getattr(sample.cpu, "logical_cores", None)
                    self._latest_metrics["cpu_physical_cores"] = getattr(sample.cpu, "physical_cores", None)

                # Memory
                if hasattr(sample, "memory") and sample.memory:
                    self._latest_metrics["memory_usage_percent"] = getattr(sample.memory, "usage_percent", None)
                    self._latest_metrics["memory_used_bytes"] = getattr(sample.memory, "used_bytes", None)
                    self._latest_metrics["memory_total_bytes"] = getattr(sample.memory, "total_bytes", None)

                # Disk
                if hasattr(sample, "disk") and sample.disk:
                    self._latest_metrics["disk_usage_percent"] = getattr(sample.disk, "usage_percent", None)
                    self._latest_metrics["disk_used_bytes"] = getattr(sample.disk, "used_bytes", None)
                    self._latest_metrics["disk_total_bytes"] = getattr(sample.disk, "total_bytes", None)

                # Network
                if hasattr(sample, "network") and sample.network:
                    self._latest_metrics["network_tx_throughput_bps"] = getattr(sample.network, "tx_throughput_bps", None)
                    self._latest_metrics["network_rx_throughput_bps"] = getattr(sample.network, "rx_throughput_bps", None)
                    self._latest_metrics["network_bytes_sent"] = getattr(sample.network, "bytes_sent", None)
                    self._latest_metrics["network_bytes_recv"] = getattr(sample.network, "bytes_recv", None)

    def render_exposition(self) -> str:
        """Render metrics in official Prometheus text exposition format."""
        now = time.time()
        uptime = round(now - self.start_time, 2)
        lines = []

        # Agent health
        lines.append("# HELP greenops_agent_up Operational state of GreenOps monitoring agent (1 = UP).")
        lines.append("# TYPE greenops_agent_up gauge")
        lines.append("greenops_agent_up 1")

        lines.append("# HELP greenops_agent_uptime_seconds Total runtime of the monitoring agent in seconds.")
        lines.append("# TYPE greenops_agent_uptime_seconds counter")
        lines.append(f"greenops_agent_uptime_seconds {uptime}")

        lines.append("# HELP greenops_agent_collections_total Total metric collection cycles executed.")
        lines.append("# TYPE greenops_agent_collections_total counter")
        with self._lock:
            lines.append(f"greenops_agent_collections_total {self._collections_total}")
            lines.append("# HELP greenops_agent_buffer_depth Current records buffered in memory.")
            lines.append("# TYPE greenops_agent_buffer_depth gauge")
            lines.append(f"greenops_agent_buffer_depth {self._buffer_depth}")

            lines.append("# HELP greenops_agent_outbox_pending Current records pending in local durable outbox.")
            lines.append("# TYPE greenops_agent_outbox_pending gauge")
            lines.append(f"greenops_agent_outbox_pending {self._outbox_pending}")

            # System telemetry metrics
            for metric_key, val in self._latest_metrics.items():
                if val is not None:
                    prom_name = f"greenops_{metric_key}"
                    lines.append(f"# HELP {prom_name} Telemetry metric {metric_key}.")
                    lines.append(f"# TYPE {prom_name} gauge")
                    lines.append(f"{prom_name} {val}")

        lines.append("")  # Trailing newline required by Prometheus exposition spec
        return "\n".join(lines)

    def start(self) -> bool:
        """Start the metrics exposition HTTP server in a background daemon thread."""
        if self.is_running:
            logger.warning("Prometheus metrics server is already running.")
            return True

        try:
            self._server = PrometheusHTTPServer((self.host, self.port), self)
            self._thread = threading.Thread(
                target=self._server.serve_forever,
                name="GreenOpsPrometheusMetricsServer",
                daemon=True,
            )
            self._thread.start()
            self.is_running = True
            logger.info("Prometheus metrics server active at http://%s:%d/metrics", self.host, self.port)
            return True
        except Exception as exc:
            logger.error("Failed to start Prometheus metrics server on %s:%d: %s", self.host, self.port, exc)
            self.is_running = False
            return False

    def stop(self) -> None:
        """Stop the metrics server and release network sockets."""
        if not self.is_running or not self._server:
            return

        logger.info("Shutting down Prometheus metrics server...")
        try:
            self._server.shutdown()
            self._server.server_close()
        except Exception as exc:
            logger.debug("Error during metrics server shutdown: %s", exc)
        finally:
            self.is_running = False
            self._server = None
