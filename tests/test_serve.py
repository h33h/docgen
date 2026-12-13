"""Tests for docgen serve (local live-reload preview HTTP + SSE server)."""

from __future__ import annotations

import json
import threading
import time
import urllib.error
import urllib.request

import pytest

from docgen.cli import create_parser
from docgen.config.project import BuildOptions
from docgen.project.starters import init_project
from docgen.serve import PreviewServer


def _get(url: str):
    req = urllib.request.Request(url, method="GET")
    with urllib.request.urlopen(req, timeout=5) as resp:
        return resp.status, dict(resp.headers.items()), resp.read().decode("utf-8")


def test_serve_cli_parser_defaults_to_localhost():
    parser = create_parser()
    args = parser.parse_args(["serve", "."])
    assert args.command == "serve"
    assert args.host == "127.0.0.1"
    assert args.port == 8765
    assert args.open is False
    assert args.speech is False
    assert args.no_cache is False


def test_serve_renders_tabs_csp_metrics_report_speech_and_blocks_arbitrary_files(tmp_path):
    init_project(tmp_path, "project", "research")

    with PreviewServer(tmp_path, host="127.0.0.1", port=0, speech=True, poll_interval=0.05) as server:
        assert server.port > 0
        assert server.host == "127.0.0.1"

        # Shell page
        status, headers, body = _get(f"{server.url}")
        assert status == 200
        csp = headers.get("Content-Security-Policy", "")
        assert "default-src 'none'" in csp
        assert headers.get("X-Content-Type-Options") == "nosniff"
        assert "EventSource" in body

        # Status API lists document, presentation, speech, report, metrics tabs
        status, headers, raw_status = _get(f"{server.url}api/status")
        assert status == 200
        info = json.loads(raw_status)
        assert info["ok"] is True
        assert info["error"] is None
        tab_ids = [t["id"] for t in info["tabs"]]
        assert "document" in tab_ids
        assert "presentation" in tab_ids
        assert "speech" in tab_ids
        assert "report" in tab_ids
        assert "metrics" in tab_ids

        # Each tab renders valid HTML with strict CSP
        for tab_id in tab_ids:
            st, hdrs, html = _get(f"{server.url}tab/{tab_id}")
            assert st == 200
            assert "default-src 'none'" in hdrs.get("Content-Security-Policy", "")
            assert "<html" in html.lower() or "<!doctype html" in html.lower()

        # Metrics tab contains actual computed metrics from research template
        _, _, metrics_html = _get(f"{server.url}tab/metrics")
        assert "after" in metrics_html

        # Arbitrary local project files or traversal paths MUST return 404
        for forbidden in ("document.json", "project.json", "tab/../document.json", "tab/nonexistent"):
            with pytest.raises(urllib.error.HTTPError) as exc:
                _get(f"{server.url}{forbidden}")
            assert exc.value.code == 404


def test_serve_sse_streams_reload_on_file_edit_and_reports_validation_errors(tmp_path):
    doc_path = tmp_path / "document.json"
    doc_path.write_text(
        json.dumps(
            {
                "kind": "document",
                "variables": {"greeting": "VersionOne"},
                "sections": [
                    {
                        "type": "content",
                        "title": "Demo",
                        "content": [{"type": "paragraph", "text": "{{greeting}}"}],
                    }
                ],
            }
        ),
        encoding="utf-8",
    )

    events: list[tuple[str, dict]] = []
    connected = threading.Event()
    got_reload = threading.Event()
    got_error = threading.Event()

    with PreviewServer(
        doc_path,
        host="127.0.0.1",
        port=0,
        poll_interval=0.05,
        options=BuildOptions(variables={}),
    ) as server:
        def listen():
            with urllib.request.urlopen(f"{server.url}events", timeout=10) as resp:
                assert "text/event-stream" in resp.headers.get("Content-Type", "")
                event_name = "message"
                for raw_line in resp:
                    line = raw_line.decode("utf-8").rstrip("\r\n")
                    if line.startswith("event: "):
                        event_name = line[7:]
                    elif line.startswith("data: "):
                        payload = json.loads(line[6:])
                        events.append((event_name, payload))
                        if event_name == "status":
                            connected.set()
                        elif event_name == "reload":
                            if payload.get("ok"):
                                got_reload.set()
                            else:
                                got_error.set()
                        event_name = "message"
                        if got_reload.is_set() and got_error.is_set():
                            return

        reader = threading.Thread(target=listen, daemon=True)
        reader.start()
        assert connected.wait(timeout=3.0), "SSE client did not receive initial status event"

        # Modify tracked file -> Watcher detects change and broadcasts reload SSE
        time.sleep(0.08)
        doc_path.write_text(
            json.dumps(
                {
                    "kind": "document",
                    "variables": {"greeting": "VersionTwo"},
                    "sections": [
                        {
                            "type": "content",
                            "title": "Demo",
                            "content": [{"type": "paragraph", "text": "{{greeting}}"}],
                        }
                    ],
                }
            ),
            encoding="utf-8",
        )
        assert got_reload.wait(timeout=4.0), "SSE reload event not received after file edit"
        _, _, updated_html = _get(f"{server.url}tab/document")
        assert "VersionTwo" in updated_html

        # Break JSON -> server stays alive and broadcasts validation error status
        time.sleep(0.08)
        doc_path.write_text("{invalid json", encoding="utf-8")
        assert got_error.wait(timeout=4.0), "SSE error event not received after invalid edit"
        _, _, status_body = _get(f"{server.url}api/status")
        status_json = json.loads(status_body)
        assert status_json["ok"] is False
        assert status_json["error"]

        reader.join(timeout=2.0)
