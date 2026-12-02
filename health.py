from __future__ import annotations

import logging
import threading
import time
import urllib.request
from http.server import BaseHTTPRequestHandler, HTTPServer

logger = logging.getLogger(__name__)


class HealthHandler(BaseHTTPRequestHandler):
    """HTTP healthcheck handler for Render.com and cron-job.org pings."""

    def do_HEAD(self) -> None:
        self.send_response(200)
        self.send_header("Content-Type", "text/plain; charset=utf-8")
        self.end_headers()

    def do_GET(self) -> None:
        self.send_response(200)
        self.send_header("Content-Type", "text/plain; charset=utf-8")
        self.end_headers()
        self.wfile.write(b"OK - Homework Bot is running!")

    def log_message(self, format: str, *args: object) -> None:
        pass


def _self_ping_worker(url: str, interval_seconds: int = 240) -> None:
    time.sleep(30)
    while True:
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "HomeworkBot-KeepAlive/1.0"})
            with urllib.request.urlopen(req, timeout=15) as resp:
                logger.info("Keep-alive self-ping ok: status=%s", resp.status)
        except Exception as exc:
            logger.warning("Keep-alive self-ping failed: %s", exc)
        time.sleep(interval_seconds)


def start_health_server(port: int, self_ping_url: str | None = None) -> HTTPServer:
    """Start daemon HTTP healthcheck server (and optional keep-alive self-ping)."""
    server = HTTPServer(("0.0.0.0", port), HealthHandler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    logger.info("Healthcheck server running on 0.0.0.0:%d", port)

    if self_ping_url:
        ping_thread = threading.Thread(
            target=_self_ping_worker, args=(self_ping_url,), daemon=True
        )
        ping_thread.start()

    return server
