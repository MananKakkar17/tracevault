"""Running it in public: request ids, a JSON access log, metrics and security headers.

Nothing here records who asked what (the audit log does that) and nothing records request
bodies, cookies or query strings, so a password or a token cannot end up in a log file.
"""

import json
import logging
import re
import threading
import time
import uuid
from collections.abc import Callable
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.responses import PlainTextResponse

log = logging.getLogger("tracevault.access")

# One policy for the whole site. Scripts and styles only from this site; inline style
# attributes are allowed because React and the animation library set them.
CSP = "; ".join(
    [
        "default-src 'self'",
        "script-src 'self'",
        "style-src 'self'",
        "style-src-attr 'unsafe-inline'",
        "img-src 'self' data:",
        "font-src 'self'",
        "connect-src 'self'",
        "object-src 'none'",
        "base-uri 'none'",
        "form-action 'self'",
        "frame-ancestors 'none'",
    ]
)

SECURITY_HEADERS = {
    "Content-Security-Policy": CSP,
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
    "Referrer-Policy": "no-referrer",
    "Permissions-Policy": "camera=(), microphone=(), geolocation=(), payment=(), usb=()",
    "Cross-Origin-Opener-Policy": "same-origin",
    "Cross-Origin-Resource-Policy": "same-origin",
}
HSTS = "max-age=31536000; includeSubDomains"

_REQUEST_ID = re.compile(r"^[A-Za-z0-9-]{8,64}$")
_QUIET = frozenset({"/api/health", "/api/ready"})
BUCKETS = (0.05, 0.1, 0.25, 0.5, 1.0, 2.5, 5.0, 10.0, 30.0)  # seconds


class JsonFormatter(logging.Formatter):
    """One JSON object per line, which hosting dashboards can search and filter."""

    FIELDS = ("request_id", "method", "path", "status", "ms")

    def format(self, record: logging.LogRecord) -> str:
        data = {
            "time": self.formatTime(record, "%Y-%m-%dT%H:%M:%S%z"),
            "level": record.levelname,
            "logger": record.name,
            "message": record.getMessage(),
        }
        data.update({k: getattr(record, k) for k in self.FIELDS if hasattr(record, k)})
        if record.exc_info:
            data["exception"] = self.formatException(record.exc_info)
        return json.dumps(data)


def configure_logging(*, as_json: bool) -> None:
    handler = logging.StreamHandler()
    handler.setFormatter(
        JsonFormatter() if as_json else logging.Formatter("%(levelname)s %(name)s: %(message)s")
    )
    logging.basicConfig(level=logging.INFO, handlers=[handler], force=True)
    logging.getLogger("httpx").setLevel(logging.WARNING)
    logging.getLogger("uvicorn.access").disabled = True  # replaced by our own access log


def client_address(request: Request, hops: int) -> str:
    """Who is asking. Behind `hops` trusted proxies each one appends the address it saw, so the
    visitor is `hops` entries from the right; anything further left could be made up."""
    if hops > 0:
        parts = [
            p.strip() for p in request.headers.get("x-forwarded-for", "").split(",") if p.strip()
        ]
        if len(parts) >= hops:
            return parts[-hops]
    return request.client.host if request.client else "unknown"


def memory_mb() -> float | None:
    """Resident memory on Linux (where the free host limits it); None elsewhere."""
    try:
        for line in Path("/proc/self/status").read_text().splitlines():
            if line.startswith("VmRSS:"):
                return round(int(line.split()[1]) / 1024, 1)
    except OSError:
        pass
    return None


class Metrics:
    """Counts and timings held in memory. They restart from zero when the server restarts."""

    def __init__(self) -> None:
        self.started = time.time()
        self._lock = threading.Lock()
        self._requests: dict[tuple[str, str, int], int] = {}
        self._timings: dict[str, list[float]] = {}  # route -> bucket counts, then sum

    def record(self, method: str, route: str, status: int, seconds: float) -> None:
        with self._lock:
            key = (method, route, status)
            self._requests[key] = self._requests.get(key, 0) + 1
            timing = self._timings.setdefault(route, [0.0] * (len(BUCKETS) + 2))
            for i, bound in enumerate(BUCKETS):
                if seconds <= bound:
                    timing[i] += 1
            timing[len(BUCKETS)] += 1  # every request, the "+Inf" bucket
            timing[len(BUCKETS) + 1] += seconds

    def _p95(self, route: str) -> float | None:
        """The smallest bucket bound that 95% of this route's requests fit in."""
        timing = self._timings.get(route)
        if not timing or not timing[len(BUCKETS)]:
            return None
        for i, bound in enumerate(BUCKETS):
            if timing[i] >= 0.95 * timing[len(BUCKETS)]:
                return bound
        return float("inf")

    def summary(self) -> dict:
        with self._lock:
            total = sum(self._requests.values())
            server_errors = sum(n for (_, _, s), n in self._requests.items() if s >= 500)
            asks = sum(n for (_, r, _), n in self._requests.items() if r == "/api/ask")
            p95 = self._p95("/api/ask")
        return {
            "uptime_seconds": int(time.time() - self.started),
            "requests": total,
            "server_errors": server_errors,
            "questions": asks,
            "question_p95_seconds": None if p95 in (None, float("inf")) else p95,
            "memory_mb": memory_mb(),
        }

    def prometheus(self) -> str:
        """The same numbers in the text format that Prometheus and Grafana Cloud read."""
        lines = [
            "# TYPE tracevault_requests_total counter",
        ]
        with self._lock:
            for (method, route, status), n in sorted(self._requests.items()):
                labels = f'method="{method}",route="{route}",status="{status}"'
                lines.append(f"tracevault_requests_total{{{labels}}} {n}")
            lines.append("# TYPE tracevault_request_seconds histogram")
            for route, t in sorted(self._timings.items()):
                for i, bound in enumerate(BUCKETS):
                    labels = f'route="{route}",le="{bound}"'
                    lines.append(f"tracevault_request_seconds_bucket{{{labels}}} {int(t[i])}")
                count = int(t[len(BUCKETS)])
                lines.append(
                    f'tracevault_request_seconds_bucket{{route="{route}",le="+Inf"}} {count}'
                )
                lines.append(
                    f'tracevault_request_seconds_sum{{route="{route}"}} {t[len(BUCKETS) + 1]:.4f}'
                )
                lines.append(f'tracevault_request_seconds_count{{route="{route}"}} {count}')
        lines.append("# TYPE tracevault_uptime_seconds gauge")
        lines.append(f"tracevault_uptime_seconds {int(time.time() - self.started)}")
        rss = memory_mb()
        if rss is not None:
            lines.append("# TYPE tracevault_memory_megabytes gauge")
            lines.append(f"tracevault_memory_megabytes {rss}")
        return "\n".join(lines) + "\n"


def install(
    app: FastAPI,
    metrics: Metrics,
    *,
    hsts: bool,
    checks: dict[str, Callable[[], object]] | None = None,
    metrics_token: str | None = None,
) -> None:
    """Add request ids, the access log, metrics, headers, /api/ready and /api/metrics."""

    @app.middleware("http")
    async def observe(request: Request, call_next):
        asked = request.headers.get("x-request-id", "")
        request_id = asked if _REQUEST_ID.match(asked) else uuid.uuid4().hex[:16]
        started = time.perf_counter()
        status = 500
        try:
            response = await call_next(request)
            status = response.status_code
        finally:
            seconds = time.perf_counter() - started
            route = getattr(request.scope.get("route"), "path", "unmatched")
            metrics.record(request.method, route, status, seconds)
            if request.url.path not in _QUIET:
                log.info(
                    "%s %s %s",
                    request.method,
                    request.url.path,
                    status,
                    extra={
                        "request_id": request_id,
                        "method": request.method,
                        "path": request.url.path,  # never the query string
                        "status": status,
                        "ms": round(seconds * 1000),
                    },
                )
        response.headers["X-Request-ID"] = request_id
        for name, value in SECURITY_HEADERS.items():
            response.headers[name] = value
        if hsts:
            response.headers["Strict-Transport-Security"] = HSTS
        # Pages and answers are never cached; the static files set their own rule.
        response.headers.setdefault("Cache-Control", "no-store")
        return response

    @app.get("/api/ready")
    def ready():
        failed = []
        for name, check in (checks or {}).items():
            try:
                check()
            except Exception:  # noqa: BLE001 - any failure means "not ready"
                failed.append(name)
        if failed:
            # Which part is down is useful; why is not, and could name a host.
            return PlainTextResponse("not ready: " + ", ".join(failed), status_code=503)
        return PlainTextResponse("ready")

    @app.get("/api/metrics")
    def scrape(request: Request):
        sent = request.headers.get("authorization", "")
        if not metrics_token or sent != f"Bearer {metrics_token}":
            return PlainTextResponse("Not found.", status_code=404)
        return PlainTextResponse(metrics.prometheus(), media_type="text/plain; version=0.0.4")
