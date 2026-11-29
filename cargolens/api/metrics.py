"""Prometheus metrics, on their own port (CARGOLENS_METRICS_PORT) so the load balancer can never reach them.

Argo Rollouts judges the canary pods' error rate and latency from these. Route templates, not raw URLs, are the
labels, so shipment IDs never reach the monitoring system.
"""

from __future__ import annotations

from prometheus_client import Counter, Gauge, Histogram, start_http_server

REQUESTS = Counter("cargolens_http_requests_total", "API requests", ["route", "method", "status"])
LATENCY = Histogram("cargolens_http_request_seconds", "API request duration", ["route"],
                    buckets=(0.025, 0.05, 0.1, 0.25, 0.5, 1, 2.5, 5, 10))
DECISIONS = Counter("cargolens_decisions_total", "Officer decisions", ["risk_model", "action"])
MODEL = Gauge("cargolens_risk_model_info", "The risk model this pod serves", ["risk_model"])
METHODS = {"GET", "HEAD", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"}

_running: list[int] = []


def start(port: int, risk_model: str) -> None:
    MODEL.labels(risk_model).set(1)
    if port and not _running:
        start_http_server(port)
        _running.append(port)


def observe(route: str, method: str, status: int, seconds: float) -> None:
    # A client can send any method name: unknown ones share a label, so they cannot grow the metrics without limit
    REQUESTS.labels(route, method if method in METHODS else "other", str(status)).inc()
    LATENCY.labels(route).observe(seconds)
