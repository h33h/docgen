"""Local live-reload HTTP + SSE preview server using only Python's standard library."""

from __future__ import annotations

import ipaddress
import json
import queue
import socket
import sys
import threading
import time
import webbrowser
from contextlib import nullcontext
from dataclasses import dataclass
from datetime import datetime, timezone
from html import escape
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import unquote, urlsplit

from .checks import check
from .config.project import BuildOptions
from .export import render_html, report_html
from .watch import Watcher

_SHELL_CSP = (
    "default-src 'none'; style-src 'unsafe-inline'; script-src 'unsafe-inline'; "
    "connect-src 'self'; frame-src 'self'; img-src data:"
)
_TAB_CSP = "default-src 'none'; img-src data:; style-src 'unsafe-inline'"
_API_CSP = "default-src 'none'"


@dataclass(frozen=True)
class PreviewSnapshot:
    version: int
    ok: bool
    error: str | None
    updated_at: str
    profile: str | None
    tabs: list[dict[str, str]]
    pages: dict[str, str]
    errors: int
    warnings: int

    def status_dict(self) -> dict:
        return {
            "version": self.version,
            "ok": self.ok,
            "error": self.error,
            "updated_at": self.updated_at,
            "profile": self.profile,
            "tabs": self.tabs,
            "errors": self.errors,
            "warnings": self.warnings,
        }


def _metrics_html(projects, issues, options: BuildOptions | None) -> str:
    sections: list[str] = []
    for p in projects:
        cfg = p.config
        if cfg.kind == "document":
            detail = (
                f"Sections: {len(cfg.sections)} · Tables: {len(cfg.resources.tables)} · "
                f"Figures: {len(cfg.resources.figures)} · References: {len(cfg.references)}"
            )
        else:
            duration = sum(s.duration_seconds or 0 for s in cfg.slides)
            detail = (
                f"Slides: {len(cfg.slides)} · Tables: {len(cfg.resources.tables)} · "
                f"Figures: {len(cfg.resources.figures)}"
                + (f" · Duration: {duration // 60}:{duration % 60:02d}" if duration else "")
            )
        rows = "".join(
            f"<tr><td>{escape(str(k))}</td><td><code>{escape(str(v))}</code></td>"
            f"<td>{escape(str(p.metric_units.get(k, '')))}</td></tr>"
            for k, v in p.metrics.items()
        )
        metrics_table = (
            f"<table><thead><tr><th>Metric</th><th>Value</th><th>Unit</th></tr></thead>"
            f"<tbody>{rows}</tbody></table>"
            if rows
            else "<p class='muted'>No computed metrics.</p>"
        )
        deps_count = len(p.dependencies)
        sections.append(
            f"<section class='card'>"
            f"<h2>{escape(p.target_name)} <small>({escape(cfg.kind)} · {escape(p.source.name)})</small></h2>"
            f"<p>{escape(detail)} · Tracked inputs: {deps_count}</p>"
            f"{metrics_table}</section>"
        )
    profile_info = ""
    if options and (options.profile or options.include_tags or options.exclude_tags):
        parts = []
        if options.profile:
            parts.append(f"Profile: <b>{escape(options.profile)}</b>")
        if options.include_tags:
            parts.append(f"Include tags: <code>{escape(', '.join(options.include_tags))}</code>")
        if options.exclude_tags:
            parts.append(f"Exclude tags: <code>{escape(', '.join(options.exclude_tags))}</code>")
        profile_info = f"<p class='banner'>{' · '.join(parts)}</p>"
    err_count = sum(1 for i in issues if i.severity == "error")
    warn_count = len(issues) - err_count
    body = (
        f"<main><h1>Project Metrics &amp; Summary</h1>"
        f"<p>Errors: <b>{err_count}</b> · Warnings: <b>{warn_count}</b></p>"
        f"{profile_info}{''.join(sections)}</main>"
    )
    return (
        "<!doctype html><html><head><meta charset='utf-8'>"
        "<meta name='viewport' content='width=device-width, initial-scale=1'>"
        f"<meta http-equiv='Content-Security-Policy' content=\"{_TAB_CSP}\">"
        "<title>Docgen · Metrics</title>"
        "<style>"
        "body{margin:0;padding:1.5rem 2vw;background:#f0f3f5;color:#142d3e;font:15px/1.5 system-ui}"
        "main{max-width:60rem;margin:0 auto}"
        ".card{background:#fff;border:1px solid #d5e0e5;border-radius:8px;padding:1rem 1.25rem;margin:1rem 0}"
        "h2{margin:.1rem 0 .4rem;font-size:1.15rem}h2 small{color:#526b7a;font-weight:400}"
        "table{width:100%;border-collapse:collapse;margin-top:.75rem}"
        "th,td{border:1px solid #dbe5e8;padding:.4rem .65rem;text-align:left}"
        "th{background:#e8f1f3}.muted{color:#5a707d}.banner{background:#e6f4f1;padding:.5rem .8rem;border-radius:6px}"
        "</style></head><body>"
        f"{body}</body></html>"
    )


def _shell_html(initial: PreviewSnapshot) -> str:
    status_json = (
        json.dumps(initial.status_dict(), ensure_ascii=False)
        .replace("<", "\\u003c")
        .replace("\u2028", "\\u2028")
        .replace("\u2029", "\\u2029")
    )
    return f"""<!doctype html>
<html>
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="{_SHELL_CSP}">
<title>docgen · Live Preview</title>
<style>
*{{box-sizing:border-box}}
html,body{{margin:0;padding:0;height:100%;font:14px/1.4 system-ui,-apple-system,sans-serif;background:#101923;color:#e4ecf7}}
body{{display:flex;flex-direction:column}}
header{{display:flex;align-items:center;gap:.5rem;padding:.5rem .9rem;background:#1b2b3c;border-bottom:1px solid #2b4259;flex-wrap:wrap}}
.brand{{font-weight:700;color:#77dfcc;margin-right:.5rem}}
nav{{display:flex;gap:.35rem;flex-wrap:wrap;flex:1}}
nav button{{border:1px solid #35506b;background:#152331;color:#d6e4f2;padding:.35rem .75rem;border-radius:5px;cursor:pointer;font-size:13px}}
nav button:hover{{background:#21364b}}
nav button.active{{background:#196c65;border-color:#60c6b6;color:#fff;font-weight:600}}
#status{{font-size:12px;padding:.25rem .6rem;border-radius:999px;background:#163d3a;color:#77dfcc;white-space:nowrap}}
#status.error{{background:#4d1e24;color:#ffb4b4}}
#error-banner{{display:none;background:#4d1e24;color:#ffd6d6;padding:.6rem 1rem;border-bottom:1px solid #8a343f;white-space:pre-wrap;font-family:ui-monospace,monospace;font-size:13px;max-height:30vh;overflow:auto}}
#error-banner.visible{{display:block}}
iframe{{flex:1;width:100%;border:0;background:#f0f3f5}}
</style>
</head>
<body>
<header>
  <span class="brand">docgen</span>
  <nav id="tabs"></nav>
  <span id="status">Loading…</span>
</header>
<div id="error-banner"></div>
<iframe id="viewer" title="Preview"></iframe>
<script>
(function() {{
  var state = {status_json};
  var activeTab = null;
  var nav = document.getElementById('tabs');
  var viewer = document.getElementById('viewer');
  var statusEl = document.getElementById('status');
  var errorEl = document.getElementById('error-banner');

  function selectTab(id, forceReload) {{
    if (!id) return;
    activeTab = id;
    var buttons = nav.querySelectorAll('button');
    for (var i = 0; i < buttons.length; i++) {{
      buttons[i].className = buttons[i].dataset.tab === id ? 'active' : '';
    }}
    var url = '/tab/' + encodeURIComponent(id) + '?v=' + encodeURIComponent(String(state.version));
    if (forceReload || viewer.getAttribute('src') !== url) {{
      viewer.setAttribute('src', url);
    }}
  }}

  function renderUI(forceReload) {{
    nav.textContent = '';
    var tabs = state.tabs || [];
    var hasActive = false;
    for (var i = 0; i < tabs.length; i++) {{
      var t = tabs[i];
      var btn = document.createElement('button');
      btn.type = 'button';
      btn.dataset.tab = t.id;
      btn.textContent = t.label;
      btn.addEventListener('click', (function(tid) {{
        return function() {{ selectTab(tid, false); }};
      }})(t.id));
      nav.appendChild(btn);
      if (t.id === activeTab) hasActive = true;
    }}
    if (!hasActive && tabs.length > 0) {{
      activeTab = tabs[0].id;
    }}
    if (state.ok) {{
      statusEl.className = '';
      var msg = 'OK · ' + state.errors + ' err / ' + state.warnings + ' warn';
      if (state.profile) msg = '[' + state.profile + '] ' + msg;
      statusEl.textContent = msg;
      errorEl.className = '';
      errorEl.textContent = '';
    }} else {{
      statusEl.className = 'error';
      statusEl.textContent = 'Validation error';
      errorEl.className = 'visible';
      errorEl.textContent = state.error || 'Unknown error';
    }}
    if (activeTab) {{
      selectTab(activeTab, forceReload);
    }}
  }}

  renderUI(true);

  var es = new EventSource('/events');
  es.addEventListener('reload', function(ev) {{
    try {{
      state = JSON.parse(ev.data);
      renderUI(true);
    }} catch (e) {{}}
  }});
  es.addEventListener('status', function(ev) {{
    try {{
      state = JSON.parse(ev.data);
      renderUI(false);
    }} catch (e) {{}}
  }});
}})();
</script>
</body>
</html>
"""


class _ThreadingServer(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True


class _ThreadingServerV6(_ThreadingServer):
    address_family = socket.AF_INET6


def _is_ipv6(host: str) -> bool:
    try:
        return isinstance(ipaddress.ip_address(host.strip("[]")), ipaddress.IPv6Address)
    except ValueError:
        return False


def _is_loopback(host: str) -> bool:
    cleaned = host.strip().strip("[]").lower()
    if cleaned == "localhost":
        return True
    try:
        return ipaddress.ip_address(cleaned).is_loopback
    except ValueError:
        return False


class PreviewServer:
    """In-memory live-reload HTML preview server backed by Watcher and SSE."""

    def __init__(
        self,
        source: Path,
        *,
        only: str | None = None,
        host: str = "127.0.0.1",
        port: int = 8765,
        speech: bool = False,
        tool: str | None = None,
        options: BuildOptions | None = None,
        poll_interval: float = 0.4,
    ):
        self.source = Path(source)
        self.only = only
        self.host = host
        self.requested_port = int(port)
        self.speech = bool(speech)
        self.tool = tool
        self.options = options
        self.poll_interval = max(0.02, float(poll_interval))

        self.watcher = Watcher(
            self.source,
            self.only,
            speech=self.speech,
            tool=self.tool,
            options=self.options,
        )
        self._lock = threading.RLock()
        self._stop_event = threading.Event()
        self._clients: set[queue.Queue[str | None]] = set()
        self._snapshot = PreviewSnapshot(
            version=0,
            ok=False,
            error="Initializing…",
            updated_at=datetime.now(timezone.utc).isoformat(timespec="seconds"),
            profile=options.profile if options else None,
            tabs=[],
            pages={},
            errors=0,
            warnings=0,
        )
        self._httpd: _ThreadingServer | None = None
        self._http_thread: threading.Thread | None = None
        self._watch_thread: threading.Thread | None = None
        self.port: int = self.requested_port

    @property
    def url(self) -> str:
        host = f"[{self.host.strip('[]')}]" if _is_ipv6(self.host) else self.host
        return f"http://{host}:{self.port}/"

    @property
    def snapshot(self) -> PreviewSnapshot:
        with self._lock:
            return self._snapshot

    def _cache_ctx(self):
        if self.options and self.options.no_cache:
            try:
                from .diagrams.cache import use_chart_cache
            except ModuleNotFoundError:
                return nullcontext()
            return use_chart_cache(False)
        return nullcontext()

    def _render_projects(self, projects) -> PreviewSnapshot:
        tabs: list[dict[str, str]] = []
        pages: dict[str, str] = {}
        exports = frozenset().union(*(p.exports for p in projects))
        include_speech = self.speech or "speech" in exports
        documents = {p.source: p for p in projects if p.config.kind == "document"}
        pres_projects = [p for p in projects if p.config.kind == "presentation"]

        with self._cache_ctx():
            reserved = {"report", "metrics"}
            if include_speech and pres_projects:
                if len(pres_projects) == 1:
                    reserved.add("speech")
                else:
                    reserved.update(f"{p.target_name}-speech" for p in pres_projects)

            def _alloc_tab(base: str, prefix: str = "target:") -> str:
                candidate = base if base not in reserved and base not in pages else f"{prefix}{base}"
                suffix = 2
                while candidate in pages:
                    candidate = f"{prefix}{base}-{suffix}"
                    suffix += 1
                return candidate

            for p in projects:
                tab_id = _alloc_tab(p.target_name)
                label = (
                    f"{p.target_name} (DOCX)"
                    if p.config.kind == "document"
                    else f"{p.target_name} (PPTX)"
                )
                tabs.append({"id": tab_id, "label": label, "kind": p.config.kind})
                pages[tab_id] = render_html(p)

            if include_speech and pres_projects:
                from .speech import speech_document_project

                for p in pres_projects:
                    base_speech = "speech" if len(pres_projects) == 1 else f"{p.target_name}-speech"
                    tab_id = base_speech if base_speech not in pages else _alloc_tab(base_speech, "speech:")
                    label = "Speech" if len(pres_projects) == 1 else f"{p.target_name} speech"
                    speech_docx = p.config.output.with_name(f"{p.config.output.stem}-speech.docx")
                    speech_proj = speech_document_project(p, speech_docx, documents=documents)
                    tabs.append({"id": tab_id, "label": label, "kind": "speech"})
                    pages[tab_id] = render_html(speech_proj)

            issues = [issue for p in projects for issue in check(p)]
            err_count = sum(1 for i in issues if i.severity == "error")
            warn_count = len(issues) - err_count

            tabs.append({"id": "report", "label": f"Report ({err_count}/{warn_count})", "kind": "report"})
            pages["report"] = report_html(issues, projects, {})

            tabs.append({"id": "metrics", "label": "Metrics", "kind": "metrics"})
            pages["metrics"] = _metrics_html(projects, issues, self.options)

        with self._lock:
            next_version = self._snapshot.version + 1
            return PreviewSnapshot(
                version=next_version,
                ok=True,
                error=None,
                updated_at=datetime.now(timezone.utc).isoformat(timespec="seconds"),
                profile=self.options.profile if self.options else None,
                tabs=tabs,
                pages=pages,
                errors=err_count,
                warnings=warn_count,
            )

    def refresh(self) -> bool:
        """Check watched inputs via Watcher; re-render and broadcast SSE if anything changed."""
        try:
            changed, projects = self.watcher.poll_loaded()
        except (OSError, ValueError, RuntimeError, ImportError) as error:
            with self._lock:
                prev = self._snapshot
                if not prev.ok and prev.error == str(error):
                    return False
                updated = PreviewSnapshot(
                    version=prev.version + 1,
                    ok=False,
                    error=str(error),
                    updated_at=datetime.now(timezone.utc).isoformat(timespec="seconds"),
                    profile=self.options.profile if self.options else None,
                    tabs=prev.tabs,
                    pages=prev.pages,
                    errors=prev.errors,
                    warnings=prev.warnings,
                )
                self._snapshot = updated
            self._broadcast("reload", updated.status_dict())
            return True

        if not changed:
            return False

        try:
            updated = self._render_projects(projects)
        except (OSError, ValueError, RuntimeError, ImportError) as error:
            with self._lock:
                prev = self._snapshot
                updated = PreviewSnapshot(
                    version=prev.version + 1,
                    ok=False,
                    error=str(error),
                    updated_at=datetime.now(timezone.utc).isoformat(timespec="seconds"),
                    profile=self.options.profile if self.options else None,
                    tabs=prev.tabs,
                    pages=prev.pages,
                    errors=prev.errors,
                    warnings=prev.warnings,
                )
        with self._lock:
            self._snapshot = updated
        self._broadcast("reload", updated.status_dict())
        return True

    def _subscribe(self) -> queue.Queue[str | None]:
        q: queue.Queue[str | None] = queue.Queue(maxsize=32)
        with self._lock:
            self._clients.add(q)
        return q

    def _unsubscribe(self, q: queue.Queue[str | None]) -> None:
        with self._lock:
            self._clients.discard(q)

    def _broadcast(self, event: str, payload: dict) -> None:
        frame = f"event: {event}\ndata: {json.dumps(payload, ensure_ascii=False)}\n\n"
        with self._lock:
            clients = list(self._clients)
        for q in clients:
            try:
                q.put_nowait(frame)
            except queue.Full:
                try:
                    q.get_nowait()
                    q.put_nowait(frame)
                except (queue.Empty, queue.Full):
                    pass

    def _watch_loop(self) -> None:
        while not self._stop_event.wait(self.poll_interval):
            self.refresh()

    def _make_handler(self):
        server_ref = self

        class Handler(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"
            timeout = 10.0

            def log_message(self, format: str, *args) -> None:  # noqa: A002
                return

            def _send_bytes(
                self,
                status: int,
                content_type: str,
                body: bytes,
                *,
                csp: str,
                head_only: bool = False,
            ) -> None:
                self.send_response(status)
                self.send_header("Content-Type", content_type)
                self.send_header("Content-Length", str(len(body)))
                self.send_header("Cache-Control", "no-store")
                self.send_header("X-Content-Type-Options", "nosniff")
                self.send_header("X-Frame-Options", "SAMEORIGIN")
                self.send_header("Referrer-Policy", "no-referrer")
                self.send_header("Content-Security-Policy", csp)
                self.end_headers()
                if not head_only:
                    self.wfile.write(body)

            def _handle_get(self, head_only: bool = False) -> None:
                parsed = urlsplit(self.path)
                route = parsed.path

                if route == "/":
                    snap = server_ref.snapshot
                    data = _shell_html(snap).encode("utf-8")
                    self._send_bytes(
                        HTTPStatus.OK,
                        "text/html; charset=utf-8",
                        data,
                        csp=_SHELL_CSP,
                        head_only=head_only,
                    )
                    return

                if route == "/api/status":
                    snap = server_ref.snapshot
                    data = json.dumps(snap.status_dict(), ensure_ascii=False).encode("utf-8")
                    self._send_bytes(
                        HTTPStatus.OK,
                        "application/json; charset=utf-8",
                        data,
                        csp=_API_CSP,
                        head_only=head_only,
                    )
                    return

                if route.startswith("/tab/"):
                    tab_id = unquote(route[len("/tab/") :])
                    if not tab_id or "/" in tab_id or "\\" in tab_id or ".." in tab_id:
                        self._send_bytes(
                            HTTPStatus.NOT_FOUND,
                            "text/plain; charset=utf-8",
                            b"Not found",
                            csp=_API_CSP,
                            head_only=head_only,
                        )
                        return
                    html = server_ref.snapshot.pages.get(tab_id)
                    if html is None:
                        self._send_bytes(
                            HTTPStatus.NOT_FOUND,
                            "text/plain; charset=utf-8",
                            b"Not found",
                            csp=_API_CSP,
                            head_only=head_only,
                        )
                        return
                    self._send_bytes(
                        HTTPStatus.OK,
                        "text/html; charset=utf-8",
                        html.encode("utf-8"),
                        csp=_TAB_CSP,
                        head_only=head_only,
                    )
                    return

                if route == "/events" and not head_only:
                    self.close_connection = True
                    self.connection.settimeout(None)
                    self.send_response(HTTPStatus.OK)
                    self.send_header("Content-Type", "text/event-stream; charset=utf-8")
                    self.send_header("Cache-Control", "no-cache")
                    self.send_header("Connection", "close")
                    self.send_header("X-Content-Type-Options", "nosniff")
                    self.send_header("Content-Security-Policy", _API_CSP)
                    self.end_headers()
                    q = server_ref._subscribe()
                    try:
                        initial = server_ref.snapshot.status_dict()
                        frame = f"event: status\ndata: {json.dumps(initial, ensure_ascii=False)}\n\n"
                        self.wfile.write(frame.encode("utf-8"))
                        self.wfile.flush()
                        idle_ticks = 0
                        while not server_ref._stop_event.is_set():
                            try:
                                msg = q.get(timeout=0.5)
                            except queue.Empty:
                                idle_ticks += 1
                                if idle_ticks >= 10:
                                    idle_ticks = 0
                                    self.wfile.write(b": keepalive\n\n")
                                    self.wfile.flush()
                                continue
                            idle_ticks = 0
                            if msg is None:
                                break
                            self.wfile.write(msg.encode("utf-8"))
                            self.wfile.flush()
                    except (BrokenPipeError, ConnectionResetError, OSError):
                        pass
                    finally:
                        server_ref._unsubscribe(q)
                    return

                self._send_bytes(
                    HTTPStatus.NOT_FOUND,
                    "text/plain; charset=utf-8",
                    b"Not found",
                    csp=_API_CSP,
                    head_only=head_only,
                )

            def do_GET(self) -> None:  # noqa: N802
                self._handle_get(head_only=False)

            def do_HEAD(self) -> None:  # noqa: N802
                self._handle_get(head_only=True)

        return Handler

    def start(self) -> PreviewServer:
        self.refresh()
        bind_host = self.host.strip("[]")
        server_cls = _ThreadingServerV6 if _is_ipv6(bind_host) else _ThreadingServer
        self._httpd = server_cls((bind_host, self.requested_port), self._make_handler())
        self.port = int(self._httpd.server_address[1])
        self._http_thread = threading.Thread(
            target=self._httpd.serve_forever,
            kwargs={"poll_interval": 0.1},
            daemon=True,
        )
        self._watch_thread = threading.Thread(target=self._watch_loop, daemon=True)
        self._http_thread.start()
        self._watch_thread.start()
        return self

    def stop(self) -> None:
        self._stop_event.set()
        with self._lock:
            clients = list(self._clients)
        for q in clients:
            try:
                q.put_nowait(None)
            except queue.Full:
                pass
        if self._httpd is not None:
            self._httpd.shutdown()
            self._httpd.server_close()
            self._httpd = None
        if self._http_thread is not None:
            self._http_thread.join(timeout=2.0)
            self._http_thread = None
        if self._watch_thread is not None:
            self._watch_thread.join(timeout=2.0)
            self._watch_thread = None

    def __enter__(self) -> PreviewServer:
        return self.start()

    def __exit__(self, exc_type, exc, tb) -> None:
        self.stop()


def serve(
    source: Path,
    *,
    only: str | None = None,
    host: str = "127.0.0.1",
    port: int = 8765,
    open_browser: bool = False,
    speech: bool = False,
    tool: str | None = None,
    options: BuildOptions | None = None,
) -> int:
    """Run the local preview server until interrupted with Ctrl+C."""
    if not _is_loopback(host):
        print(
            f"docgen: warning: binding preview server to non-loopback address {host!r} exposes local previews without authentication",
            file=sys.stderr,
            flush=True,
        )
    with PreviewServer(
        source,
        only=only,
        host=host,
        port=port,
        speech=speech,
        tool=tool,
        options=options,
    ) as server:
        print(f"Serving preview at {server.url} (Ctrl+C to stop)", flush=True)
        if open_browser:
            webbrowser.open(server.url)
        try:
            while True:
                time.sleep(0.5)
        except KeyboardInterrupt:
            return 0
