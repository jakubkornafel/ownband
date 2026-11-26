"""One small HTTP server for everything: the dashboard, the exported data and the Coach API.

    ownband serve [--host 127.0.0.1] [--port 8799]

  /            -> dashboard/ (static files)
  /data/*.json -> $OWNBAND_EXPORT_DIR
  /api/status  -> Coach status (GET)
  /api/chat    -> Coach chat, Server-Sent Events (POST)

It binds to 127.0.0.1 by default. Put it behind a private network layer (e.g. Tailscale) rather than
exposing it to the internet: there is no authentication, by design, because the data is yours alone.

Because any web page open in a browser on the same machine can send requests to localhost, every request
is checked against an allowlist of Host names (defence against DNS rebinding), cross-origin requests are
rejected (Origin must be absent or allowed; no CORS headers are ever sent) and POST /api/chat requires
``Content-Type: application/json`` (a simple cross-site form cannot send it without a CORS preflight).
Extra names, e.g. the private hostname a reverse proxy forwards, go in OWNBAND_ALLOWED_HOSTS.
"""
from __future__ import annotations

import functools
import json
import os
import sys
from datetime import datetime
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import unquote, urlsplit

from . import APP_NAME, config
from .coach import server as coach

DASHBOARD_DIR = Path(os.environ.get("OWNBAND_DASHBOARD_DIR", Path(__file__).resolve().parents[2] / "dashboard"))
DATA_FILES = {"nights.json", "days.json", "meta.json"}
LOCAL_NAMES = ("127.0.0.1", "localhost", "[::1]", "::1")


def _split_host(value: str) -> tuple[str, str | None]:
    """'Example.org:8450' -> ('example.org', '8450'); handles bracketed IPv6."""
    value = value.strip().lower().rstrip(".")
    if value.startswith("["):
        host, _, rest = value.partition("]")
        return host + "]", rest[1:] if rest.startswith(":") else None
    if value.count(":") == 1:
        host, port = value.split(":")
        return host, port
    return value, None


def host_allowed(value: str | None, cfg=None) -> bool:
    """True when a Host (or Origin netloc) names this server: localhost on any port, or a configured name.

    OWNBAND_ALLOWED_HOSTS entries may be ``name`` (any port) or ``name:port``.
    """
    if not value:
        return False
    cfg = cfg or config.get()
    host, port = _split_host(value)
    if host in LOCAL_NAMES:
        return True
    for entry in cfg.allowed_hosts:
        e_host, e_port = _split_host(entry)
        if host == e_host and (e_port is None or e_port == port):
            return True
    return False


def origin_allowed(origin: str | None, cfg=None) -> bool:
    """No Origin header (same-origin GET, curl) is fine; otherwise it must name an allowed host."""
    if origin is None:
        return True
    if origin == "null":
        return False
    parts = urlsplit(origin)
    return parts.scheme in ("http", "https") and host_allowed(parts.netloc, cfg)


class Handler(SimpleHTTPRequestHandler):
    server_version = f"{APP_NAME}/1"
    extensions_map = {**SimpleHTTPRequestHandler.extensions_map,
                      ".webmanifest": "application/manifest+json", ".js": "text/javascript",
                      ".woff2": "font/woff2", ".svg": "image/svg+xml"}

    def end_headers(self):
        p = self.path.split("?")[0]
        if p.endswith((".json", "sw.js", ".html")) or p.endswith("/"):
            self.send_header("Cache-Control", "no-cache")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        super().end_headers()

    def translate_path(self, path):
        p = unquote(path.split("?")[0].split("#")[0])
        if p.startswith("/data/") and p[6:] in DATA_FILES:
            return str(config.get().export_dir / p[6:])
        return super().translate_path(path)

    def _json(self, code, obj):
        body = json.dumps(obj).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _guard(self) -> bool:
        """Reject foreign Host / Origin before doing anything. Returns True when the request may proceed."""
        if not host_allowed(self.headers.get("Host")):
            log(f"403 host not allowed: {self.headers.get('Host')!r} (add it to OWNBAND_ALLOWED_HOSTS if it is yours)")
            self._json(403, {"error": "host not allowed"})
            return False
        if not origin_allowed(self.headers.get("Origin")):
            self._json(403, {"error": "origin not allowed"})
            return False
        return True

    def do_HEAD(self):
        if self._guard():
            super().do_HEAD()

    def do_GET(self):
        if not self._guard():
            return
        if self.path.split("?")[0] == "/api/status":
            return self._json(200, coach.status())
        if self.path.startswith("/api/"):
            return self._json(404, {"error": "not found"})
        return super().do_GET()

    def do_POST(self):
        if not self._guard():
            return
        if self.path.split("?")[0] != "/api/chat":
            return self._json(404, {"error": "not found"})
        ctype = (self.headers.get("Content-Type") or "").split(";")[0].strip().lower()
        if ctype != "application/json":
            return self._json(415, {"error": "Content-Type must be application/json"})
        try:
            n = int(self.headers.get("Content-Length", "0"))
            if n > 400_000:
                return self._json(413, {"error": "too large"})
            body = json.loads(self.rfile.read(n) or b"{}")
            history = coach.clean_history(body.get("messages") or [])
            lang = body.get("lang") if body.get("lang") in coach.LANG_NAMES else "en"
        except (ValueError, TypeError, AttributeError) as e:
            return self._json(400, {"error": str(e)})
        if not coach.active_provider():
            return self._json(503, {"error": "not_configured"})
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream; charset=utf-8")
        self.send_header("Cache-Control", "no-cache, no-transform")
        self.send_header("X-Accel-Buffering", "no")
        self.end_headers()

        def send(event, data):
            head = f"event: {event}\n" if event else ""
            self.wfile.write(f"{head}data: {json.dumps(data, ensure_ascii=False)}\n\n".encode())
            self.wfile.flush()

        try:
            coach.chat(history, lang, send)
            log(f"chat ok turns={len(history)}")
        except (BrokenPipeError, ConnectionResetError):
            pass

    def log_message(self, *args):
        pass


def log(msg: str) -> None:
    print(f"{datetime.now().isoformat(timespec='seconds')} {msg}", file=sys.stderr, flush=True)


def make_server(host: str, port: int) -> ThreadingHTTPServer:
    return ThreadingHTTPServer((host, port), functools.partial(Handler, directory=str(DASHBOARD_DIR)))


def serve(host: str | None = None, port: int | None = None) -> None:
    cfg = config.get()
    host, port = host or cfg.host, port or cfg.port
    log(f"{APP_NAME} on http://{host}:{port}  dashboard={DASHBOARD_DIR}  data={cfg.export_dir}  "
        f"coach={coach.active_provider()}")
    make_server(host, port).serve_forever()
