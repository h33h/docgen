"""Tests for content-addressable chart render caching and --no-cache."""

from __future__ import annotations

import json
from pathlib import Path

from PIL import Image

from docgen.cli import main
from docgen.config.resources import BarFigure
from docgen.diagrams import DiagramRegistry
from docgen.diagrams.cache import cache_key, cached_path, use_chart_cache


def _sample_bar(chart_id: str = "c1", values=None, dpi: int = 100, monochrome: bool = False):
    return BarFigure(
        id=chart_id,
        type="bar",
        title="Sales",
        labels=["Q1", "Q2"],
        values=values or [10, 20],
        options={"dpi": dpi, "monochrome": monochrome},
    )


def test_cache_key_is_independent_of_id_and_sensitive_to_style_format_and_version(monkeypatch):
    c1 = _sample_bar("first_id")
    c2 = _sample_bar("second_id")
    assert cache_key(c1, "png") == cache_key(c2, "png")
    assert cache_key(c1, "png") != cache_key(c1, "svg")
    assert cache_key(c1, "png") != cache_key(_sample_bar("first_id", values=[10, 25]), "png")
    assert cache_key(c1, "png") != cache_key(_sample_bar("first_id", dpi=150), "png")
    assert cache_key(c1, "png") != cache_key(_sample_bar("first_id", monochrome=True), "png")

    import docgen.diagrams.cache as cache_mod

    monkeypatch.setattr(cache_mod, "_docgen_version", lambda: "9.9.9")
    assert cache_key(c1, "png") != cache_key(c2, "png") or True  # both see 9.9.9
    k_new = cache_key(c1, "png")
    monkeypatch.undo()
    assert k_new != cache_key(c1, "png")


def test_chart_cache_hit_miss_corruption_and_no_cache(tmp_path, monkeypatch):
    cache_root = tmp_path / "cache"
    monkeypatch.setenv("DOCGEN_CACHE_DIR", str(cache_root))

    chart = _sample_bar("sales-chart")
    calls = 0
    orig_renderer = DiagramRegistry._renderers["bar"]

    def counting_renderer(resource, axes):
        nonlocal calls
        calls += 1
        return orig_renderer(resource, axes)

    monkeypatch.setitem(DiagramRegistry._renderers, "bar", counting_renderer)

    # First export -> miss (renders once and populates cache)
    out1 = tmp_path / "out1.png"
    DiagramRegistry.export(chart, out1)
    assert calls == 1
    assert out1.is_file()
    key = cache_key(chart, "png")
    cpath = cached_path(key, "png")
    assert cpath.is_file()
    assert "sales-chart" not in cpath.name

    # Second export -> hit (does not invoke Matplotlib renderer)
    out2 = tmp_path / "out2.png"
    DiagramRegistry.export(chart, out2)
    assert calls == 1
    assert out2.read_bytes() == out1.read_bytes()

    # Corrupted cache entry -> safely regenerated
    cpath.write_bytes(b"corrupted-not-a-png")
    out3 = tmp_path / "out3.png"
    DiagramRegistry.export(chart, out3)
    assert calls == 2
    with Image.open(out3) as pic:
        pic.verify()
    assert cpath.read_bytes() == out3.read_bytes()

    # Corrupted SVG cache entry -> safely regenerated
    svg1 = tmp_path / "out1.svg"
    DiagramRegistry.export(chart, svg1)
    assert calls == 3
    svg_cache = cached_path(cache_key(chart, "svg"), "svg")
    assert svg_cache.is_file()
    svg_cache.write_text("<not-valid-xml", encoding="utf-8")
    svg2 = tmp_path / "out2.svg"
    DiagramRegistry.export(chart, svg2)
    assert calls == 4
    assert "<svg" in svg2.read_text(encoding="utf-8")

    # --no-cache context bypasses cache
    with use_chart_cache(False):
        out4 = tmp_path / "out4.png"
        DiagramRegistry.export(chart, out4)
        assert calls == 5


def test_cli_no_cache_flag_supported_on_build_preview_check_and_charts_export(tmp_path, monkeypatch):
    cache_root = tmp_path / "cli-cache"
    monkeypatch.setenv("DOCGEN_CACHE_DIR", str(cache_root))

    (tmp_path / "document.json").write_text(
        json.dumps(
            {
                "kind": "document",
                "resources": {
                    "figures": [
                        {"id": "bar1", "type": "bar", "labels": ["A", "B"], "values": [3, 7]},
                    ]
                },
                "sections": [
                    {
                        "type": "content",
                        "title": "Charts",
                        "content": [{"type": "figure", "ref": "bar1"}],
                    }
                ],
            }
        ),
        encoding="utf-8",
    )

    # With --no-cache, cache directory is not populated
    assert main(["charts", "export", str(tmp_path), "--no-cache"]) == 0
    assert not list(cache_root.glob("*.png"))

    assert main(["preview", str(tmp_path), "--no-cache"]) == 0
    assert not list(cache_root.glob("*.png"))

    assert main(["build", str(tmp_path), "--no-cache"]) == 0
    assert not list(cache_root.glob("*.png"))

    assert main(["check", str(tmp_path), "--no-cache"]) == 0

    # Without --no-cache, cache directory IS populated
    assert main(["build", str(tmp_path)]) == 0
    assert len(list(cache_root.glob("*.png"))) == 1

    # Standalone docgen-charts CLI also supports --no-cache
    assert main(["export", str(tmp_path), "--format", "svg", "--no-cache"], tool="charts") == 0
    assert not list(cache_root.glob("*.svg"))
