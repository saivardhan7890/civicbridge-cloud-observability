"""Privacy-safe HTTP metrics. Never label raw URLs, IDs, cookies or emails."""
import os
import time

from flask import Response, g, request
from prometheus_client import CollectorRegistry, Counter, Histogram, generate_latest, CONTENT_TYPE_LATEST, multiprocess


def register_metrics(app, private_only=False):
    # Each local test/app gets its own registry; Gunicorn workers write shared mmap
    # files when PROMETHEUS_MULTIPROC_DIR is set before importing prometheus_client.
    standard_registry = CollectorRegistry()
    requests = Counter(
        "civicbridge_http_requests_total", "Completed HTTP responses",
        ["method", "route", "status"], registry=standard_registry,
    )
    durations = Histogram(
        "civicbridge_http_request_duration_seconds", "Flask HTTP response duration",
        ["method", "route"], registry=standard_registry,
        buckets=(.005, .01, .025, .05, .1, .25, .5, 1, 2.5, 5, 10, 30),
    )

    @app.before_request
    def begin_metrics():
        g.metric_start = time.perf_counter()

    @app.after_request
    def finish_metrics(response):
        if request.endpoint == "metrics_endpoint":
            return response
        rule = request.url_rule.rule if request.url_rule else "unmatched"
        method = request.method if request.method in {"GET", "POST", "HEAD", "OPTIONS", "PUT", "PATCH", "DELETE"} else "OTHER"
        requests.labels(method, rule, str(response.status_code)).inc()
        durations.labels(method, rule).observe(max(0, time.perf_counter() - getattr(g, "metric_start", time.perf_counter())))
        return response

    @app.get("/metrics", endpoint="metrics_endpoint")
    def metrics_endpoint():
        # Production /metrics is also blocked on the public Nginx port. Its
        # private listener writes this marker and a loopback forwarded address.
        if private_only and (request.remote_addr not in {"127.0.0.1", "::1"} or request.headers.get("X-Civic-Metrics") != "1"):
            return Response("Not found", status=404, mimetype="text/plain")
        registry = standard_registry
        if os.environ.get("PROMETHEUS_MULTIPROC_DIR"):
            registry = CollectorRegistry()
            multiprocess.MultiProcessCollector(registry)
        return Response(generate_latest(registry), content_type=CONTENT_TYPE_LATEST)
