"""Portable HTML snapshots and validation reports."""

from __future__ import annotations

import re
from base64 import b64encode
from functools import lru_cache
from html import escape
from pathlib import Path
from tempfile import TemporaryDirectory

from PIL import Image

from docgen.config.loader import LoadedProject
from docgen.config.paths import resolve_project_output
from docgen.config.resources import ImageFigure
from docgen.io import atomic_save, staged_outputs
from docgen.resources import ResourceRegistry


def css_string(value: str) -> str:
    """Quote a user string safely in both a style attribute and a style element."""
    escaped = re.sub(r"[^\w .-]", lambda m: f"\\{ord(m[0]):x} ", value)
    return f"'{escaped}'"


def _html(title: str, fragment: str) -> str:
    return f"""<!doctype html>
<html><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; img-src data:; style-src 'unsafe-inline'">
<title>{escape(title)}</title>
<style>body{{margin:0 auto;padding:2vw;background:#f0f3f5;color:#142d3e;font:16px/1.5 system-ui}}</style>
</head><body>{fragment}</body></html>"""


def render_html(project: LoadedProject) -> str:
    if project.config.kind == "document":
        try:
            from .document.preview import render
        except ModuleNotFoundError as error:
            if error.name in {"docgen.document", "docgen.document.preview"}:
                raise ImportError(
                    "DOCX HTML preview requires docgen-doc (or the full docgen package)"
                ) from error
            raise
    else:
        try:
            from .presentation.preview import render
        except ModuleNotFoundError as error:
            if error.name in {"docgen.presentation", "docgen.presentation.preview"}:
                raise ImportError(
                    "PPTX HTML preview requires docgen-slides (or the full docgen package)"
                ) from error
            raise
    resources = ResourceRegistry(project.config.resources)
    with TemporaryDirectory(prefix="docgen-preview-") as directory:

        @lru_cache(maxsize=None)
        def image(ref: str):
            item = resources.figure(ref)
            if isinstance(item, ImageFigure):
                path = item.path
                if path.suffix.lower() == ".svg":
                    from .config.svg import validate_svg

                    return "data:image/svg+xml;base64," + b64encode(validate_svg(path)).decode("ascii")
                with Image.open(path) as pic:
                    mime = pic.get_format_mimetype() or "application/octet-stream"
                return f"data:{mime};base64," + b64encode(path.read_bytes()).decode("ascii")
            from .diagrams import DiagramRegistry

            if getattr(item.options, "vector", False):
                from .config.svg import validate_svg

                svg_path = DiagramRegistry.render_svg(item, Path(directory))
                return "data:image/svg+xml;base64," + b64encode(validate_svg(svg_path)).decode("ascii")
            path = DiagramRegistry.render(item, Path(directory))
            return "data:image/png;base64," + b64encode(path.read_bytes()).decode("ascii")

        return _html(project.source.name, render(project, image))


def preview(project: LoadedProject) -> Path:
    target = resolve_project_output(project.root, project.config.output.with_suffix(".html"))
    text = render_html(project)
    return atomic_save(lambda name: Path(name).write_text(text, encoding="utf-8"), target)


def preview_targets(projects: list[LoadedProject], *, speech: bool = False) -> list[Path]:
    exports = frozenset().union(*(p.exports for p in projects))
    if speech and not any(p.config.kind == "presentation" for p in projects):
        raise ValueError("speech export requires a presentation target")
    include_speech = speech or "speech" in exports
    items: list[tuple[LoadedProject, Path]] = [
        (p, resolve_project_output(p.root, p.config.output.with_suffix(".html"))) for p in projects
    ]
    if include_speech:
        from .speech import speech_document_project

        documents = {p.source: p for p in projects if p.config.kind == "document"}
        for p in projects:
            if p.config.kind == "presentation":
                speech_docx = resolve_project_output(
                    p.root, p.config.output.with_name(f"{p.config.output.stem}-speech.docx")
                )
                speech_html = resolve_project_output(p.root, speech_docx.with_suffix(".html"))
                items.append((speech_document_project(p, speech_docx, documents=documents), speech_html))
    targets = [target for _, target in items]
    if len(targets) == 1:
        text = render_html(items[0][0])
        return [atomic_save(lambda name: Path(name).write_text(text, encoding="utf-8"), targets[0])]
    with staged_outputs(targets) as paths:
        for (project, _), path in zip(items, paths):
            path.write_text(render_html(project), encoding="utf-8")
    return targets


def report_html(issues, projects, pages, engines=None):
    count = sum(i.severity == "error" for i in issues)
    labels = {"warning": "Предупреждение", "error": "Ошибка"}
    rows = "".join(
        f'<li class="{issue.severity}"><b>{labels[issue.severity]} · {escape(issue.code)}</b>'
        f"<p>{escape(issue.message)}</p><small>{escape(Path(issue.source).name)} · "
        f"{escape(issue.path)}</small></li>"
        for issue in issues
    )
    inputs = "".join(
        f"<li>{escape(f'{p.name} ({p.source.name})' if p.name and p.name not in ('document', 'presentation') else p.source.name)} · "
        + (f"{pages[p.source]} стр." if p.source in pages else "проверка исходных данных")
        + (f" · {escape(engines[p.source])}" if engines and p.source in engines else "")
        + "</li>"
        for p in projects
    )
    return _html(
        "Docgen · Проверка",
        f"""<style>main{{max-width:56rem;margin:auto}}
    ol{{padding:0;list-style:none}}ol li{{border-left:4px solid #9a5d15;background:white;
    margin:1em 0;padding:1em}}li.error{{border-color:#b52231}}p{{margin:.3em 0}}
    small{{color:#465761}}li{{overflow-wrap:anywhere}}</style>
    <main><h1>Проверка проекта</h1><ul>{inputs}</ul>
    <p>Ошибок {count} · Предупреждений {len(issues) - count}</p><ol>{rows}</ol></main>""",
    )
