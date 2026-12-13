"""Build and validate independent inputs or a manifest without depending on the CLI."""

from dataclasses import replace
from pathlib import Path
import re

from pydantic import ValidationError

from docgen.config.loader import LoadedProject, load_project
from docgen.config.paths import (
    ConfigLoadError,
    resolve_project_output,
    resolve_project_path,
)
from docgen.config.project import BuildOptions, Workspace
from docgen.io import staged_outputs
from docgen.project.files import inherit, read_json, validation_error

_TARGET_NAME = re.compile(r"^[\w-]+$")


def find_source(source: Path, only: str | None = None) -> Path:
    source = Path(source).resolve()
    if not source.is_dir():
        return source
    if (source / "project.json").is_file():
        return resolve_project_path(source, Path("project.json"))
    if only:
        names = [only] if _TARGET_NAME.fullmatch(only) else []
    else:
        names = ["document", "presentation"]
    options = [source / f"{name}.json" for name in names if (source / f"{name}.json").is_file()]
    if len(options) != 1:
        raise ConfigLoadError("pass a config file or create project.json to select targets")
    return resolve_project_path(source, options[0])


def _peek_kind(path: Path) -> str:
    raw = read_json(path)
    if not isinstance(raw, dict):
        raise ConfigLoadError(f"configuration root must be an object: {path}")
    kind = raw.get("kind")
    if kind is None and "template" in raw:
        kind = inherit(path.parent, raw, "template", (path,)).get("kind")
    if not isinstance(kind, str) or kind not in ("document", "presentation"):
        raise ConfigLoadError(f"unsupported project kind: {kind!r}")
    return kind


def _validate_workspace_outputs(projects: list[LoadedProject]) -> None:
    seen_outputs: dict[Path, str] = {}
    outputs: list[Path] = []
    exports = frozenset().union(*(project.exports for project in projects))
    for project in projects:
        out = project.output_path()
        if out in seen_outputs:
            raise ConfigLoadError(
                f"duplicate output path across targets {seen_outputs[out]!r} and {project.target_name!r}: {out}"
            )
        seen_outputs[out] = project.target_name
        outputs.append(out)
        for kind, suffix in (("html", ".html"), ("pdf", ".pdf")):
            if kind in exports:
                extra = resolve_project_output(project.root, out.with_suffix(suffix))
                if extra in seen_outputs:
                    raise ConfigLoadError(
                        f"duplicate {kind} output path across targets {seen_outputs[extra]!r} and {project.target_name!r}: {extra}"
                    )
                seen_outputs[extra] = project.target_name
        if "speech" in exports and project.config.kind == "presentation":
            speech_docx = resolve_project_output(project.root, out.with_name(f"{out.stem}-speech.docx"))
            if speech_docx in seen_outputs:
                raise ConfigLoadError(
                    f"duplicate speech output path across targets {seen_outputs[speech_docx]!r} and {project.target_name!r}: {speech_docx}"
                )
            seen_outputs[speech_docx] = project.target_name
            if "html" in exports:
                speech_html = resolve_project_output(project.root, speech_docx.with_suffix(".html"))
                if speech_html in seen_outputs:
                    raise ConfigLoadError(
                        f"duplicate speech html output path across targets {seen_outputs[speech_html]!r} and {project.target_name!r}: {speech_html}"
                    )
                seen_outputs[speech_html] = project.target_name
    output_set = set(seen_outputs)
    for project in projects:
        if project.config.base_template in output_set:
            raise ConfigLoadError("base_template cannot also be the output")


def load_targets(
    source: Path,
    only: str | None = None,
    *,
    charts_only=False,
    tool: str | None = None,
    options: BuildOptions | None = None,
) -> list[LoadedProject]:
    source_was_dir = Path(source).is_dir()
    source = find_source(source, only or tool)
    raw = read_json(source)
    if isinstance(raw, dict) and raw.get("kind") == "project":
        try:
            workspace = Workspace.model_validate(raw)
        except ValidationError as error:
            raise validation_error(source, error) from error
        entries = workspace.target_entries()
        resolved = {name: resolve_project_path(source.parent, path) for name, path in entries.items()}
        if len(set(resolved.values())) != len(resolved):
            raise ConfigLoadError("duplicate target configuration path in project")
        if workspace.targets is None:
            effective = only or tool
            if tool and only and only != tool:
                raise ConfigLoadError(f"project has no {only} target for {tool}")
            selected = [
                (name, path) for name, path in resolved.items() if not effective or effective == name
            ]
        else:
            if only is not None:
                if only in resolved:
                    if tool is not None and _peek_kind(resolved[only]) != tool:
                        raise ConfigLoadError(f"target {only!r} must have kind {tool!r}")
                    selected = [(only, resolved[only])]
                elif only in ("document", "presentation"):
                    if tool is not None and only != tool:
                        raise ConfigLoadError(f"expected a {tool} target")
                    selected = [(name, path) for name, path in resolved.items() if _peek_kind(path) == only]
                else:
                    raise ConfigLoadError(f"project has no {only} target")
            elif tool is not None:
                selected = [(name, path) for name, path in resolved.items() if _peek_kind(path) == tool]
            else:
                selected = list(resolved.items())
        if not selected:
            raise ConfigLoadError(f"project has no {only or tool} target")
        ws_profile = workspace.profiles.get(options.profile) if (options and options.profile) else None
        result = []
        for name, path in selected:
            loaded = load_project(
                path,
                charts_only=charts_only,
                options=options,
                workspace_profile=ws_profile,
            )
            if workspace.targets is None and loaded.config.kind != name:
                raise ConfigLoadError(f"{entries[name]} must have kind {name!r}")
            if tool is not None and loaded.config.kind != tool:
                raise ConfigLoadError(f"target {name!r} must have kind {tool!r}")
            result.append(replace(loaded, name=name, exports=frozenset(workspace.exports)))
        _validate_workspace_outputs(result)
        return result
    project = load_project(source, charts_only=charts_only, options=options)
    if tool and tool != project.config.kind:
        raise ConfigLoadError(f"expected a {tool} project")
    if only and only != project.config.kind:
        if source_was_dir and only == source.stem:
            return [replace(project, name=only)]
        raise ConfigLoadError(f"expected a {only} project")
    return [project]


def generate(project: LoadedProject, target: Path):
    if project.config.kind == "document":
        try:
            from .document import DocumentGenerator
        except ModuleNotFoundError as error:
            name = error.name or ""
            if name in {"docx", "docgen.document"} or name.startswith(("docx.", "docgen.document.")):
                raise ImportError(
                    "DOCX generation requires python-docx; install docgen[document], docgen[all], or docgen-doc"
                ) from error
            raise

        return DocumentGenerator(project).generate(target)
    try:
        from .presentation import PresentationGenerator
    except ModuleNotFoundError as error:
        name = error.name or ""
        if name in {"pptx", "docgen.presentation"} or name.startswith(("pptx.", "docgen.presentation.")):
            raise ImportError(
                "PPTX generation requires python-pptx; install docgen[presentation], docgen[all], or docgen-slides"
            ) from error
        raise

    return PresentationGenerator(project).generate(target)


def _cache_ctx(no_cache: bool):
    from contextlib import nullcontext

    if not no_cache:
        return nullcontext()
    try:
        from .diagrams.cache import use_chart_cache
    except ModuleNotFoundError:
        return nullcontext()
    return use_chart_cache(False)


def build(
    source: Path,
    only: str | None = None,
    output: Path | None = None,
    *,
    pdf=False,
    html=False,
    report=False,
    charts=False,
    speech=False,
    release_manifest=False,
    update_fields=False,
    engine=None,
    tool: str | None = None,
    options: BuildOptions | None = None,
) -> list[Path]:
    projects = load_targets(source, only, tool=tool, options=options)
    with _cache_ctx(bool(options and options.no_cache)):
        return build_loaded(
            projects,
            output,
            pdf=pdf,
            html=html,
            report=report,
            charts=charts,
            speech=speech,
            release_manifest=release_manifest,
            update_fields=update_fields,
            engine=engine,
        )


def build_loaded(
    projects,
    output=None,
    *,
    pdf=False,
    html=False,
    report=False,
    charts=False,
    speech=False,
    release_manifest=False,
    update_fields=False,
    engine=None,
):
    if not projects:
        raise ValueError("no targets to build")
    exports = frozenset().union(*(p.exports for p in projects))
    explicit_speech = bool(speech)
    pdf = pdf or "pdf" in exports
    html = html or "html" in exports
    report = report or "report" in exports
    charts = charts or "charts" in exports
    speech = speech or "speech" in exports
    manifest = bool(release_manifest) or "manifest" in exports
    update_fields = bool(update_fields) or "update_fields" in exports
    if explicit_speech and not any(p.config.kind == "presentation" for p in projects):
        raise ValueError("speech export requires a presentation target")
    if output and len(projects) > 1:
        raise ValueError("select --only <target> when using -o")
    targets = [p.output_path(output) for p in projects]
    if any(p.config.base_template in targets for p in projects):
        raise ValueError("base_template cannot also be the output")
    if (
        pdf
        or html
        or report
        or charts
        or manifest
        or update_fields
        or (speech and any(p.config.kind == "presentation" for p in projects))
    ):
        return _build_extras(
            projects,
            targets,
            pdf,
            html,
            report,
            charts,
            speech,
            manifest,
            engine,
            update_fields=update_fields,
        )
    if len(projects) == 1:
        return [generate(projects[0], targets[0])]
    with staged_outputs(targets) as paths:
        for project, path in zip(projects, paths):
            generate(project, path)
    return targets


def _build_extras(projects, targets, pdf, html, report, charts, speech, manifest, engine, *, update_fields=False):
    import json

    from .checks import check
    from .checks.layout import layout_issues
    from .export import render_html, report_html
    from .pdf import resolve

    outputs = list(targets)
    if pdf:
        renderers = {p.source: resolve(p.config.output.suffix.lower(), engine) for p in projects}
    elif update_fields:
        renderers = {p.source: resolve(".docx", engine) for p in projects if p.config.kind == "document"}
    else:
        renderers = {}
    derived = {}
    speech_projects = {}
    documents = {p.source: p for p in projects if p.config.kind == "document"}
    if speech:
        from .speech import speech_document_project
    for p, path in zip(projects, targets):
        configured = path == resolve_project_output(p.root, p.config.output)
        for enabled, suffix in ((pdf, ".pdf"), (html, ".html")):
            if enabled:
                extra = path.with_suffix(suffix)
                if configured:
                    extra = resolve_project_output(p.root, extra)
                derived[path, suffix] = extra
                outputs.append(extra)
        if speech and p.config.kind == "presentation":
            speech_docx = path.with_name(f"{path.stem}-speech.docx")
            if configured:
                speech_docx = resolve_project_output(p.root, speech_docx)
            derived[path, "speech_docx"] = speech_docx
            outputs.append(speech_docx)
            speech_projects[path] = speech_document_project(p, speech_docx, documents=documents)
            if html:
                speech_html = speech_docx.with_suffix(".html")
                if configured:
                    speech_html = resolve_project_output(p.root, speech_html)
                derived[path, "speech_html"] = speech_html
                outputs.append(speech_html)
    root = targets[0].parent
    configured_first = targets[0] == resolve_project_output(projects[0].root, projects[0].config.output)
    boundary = projects[0].root if configured_first else None
    charts_to_write = []
    if charts:
        from .charts import chart_paths, project_charts

        charts_to_write = project_charts(projects)
        chart_targets = chart_paths(root / "charts", len(charts_to_write), root=boundary)
        outputs.extend(chart_targets)
    report_path = None
    if report:
        raw_report = root / "validation-report.html"
        report_path = (
            resolve_project_output(boundary, raw_report)
            if boundary is not None
            else raw_report.resolve(strict=False)
        )
        outputs.append(report_path)
    manifest_path = None
    if manifest:
        raw_manifest = root / "release-manifest.json"
        manifest_path = (
            resolve_project_output(boundary, raw_manifest)
            if boundary is not None
            else raw_manifest.resolve(strict=False)
        )
        outputs.append(manifest_path)
    with staged_outputs(outputs) as paths:
        staged = dict(zip(outputs, paths))
        pages = {}
        issues = []
        for project, output in zip(projects, targets):
            generate(project, staged[output])
            if html:
                staged[derived[output, ".html"]].write_text(render_html(project), encoding="utf-8")
            if (output, "speech_docx") in derived:
                speech_project = speech_projects[output]
                generate(speech_project, staged[derived[output, "speech_docx"]])
                if (output, "speech_html") in derived:
                    staged[derived[output, "speech_html"]].write_text(
                        render_html(speech_project), encoding="utf-8"
                    )
            if report:
                issues.extend(check(project))
            if pdf:
                renderer = renderers[project.source]
                text = renderer.convert(
                    staged[output],
                    staged[derived[output, ".pdf"]],
                    sync_fields=(project.config.kind == "document"),
                )
                pages[project.source] = len(text)
                if report:
                    issues.extend(layout_issues(project, text, renderer=renderer))
            elif update_fields and project.config.kind == "document":
                renderers[project.source].sync_fields(staged[output])
        if charts_to_write:
            from .diagrams import DiagramRegistry

            for item, path in zip(charts_to_write, chart_targets):
                DiagramRegistry.export(item, staged[path])
        if report_path is not None:
            labels = {source: renderer.label for source, renderer in renderers.items()}
            staged[report_path].write_text(report_html(issues, projects, pages, labels), encoding="utf-8")
        if manifest_path is not None:
            import os
            from .bundle import build_release_manifest

            file_pairs = [(out, staged[out]) for out in outputs if out != manifest_path]
            if configured_first:
                roots = [p.root.resolve(strict=False) for p in projects]
                try:
                    base_root = Path(os.path.commonpath([str(r) for r in roots]))
                except ValueError:
                    base_root = projects[0].root
            else:
                base_root = root
            manifest_data = build_release_manifest(
                projects,
                file_pairs,
                base_root,
                target_outputs=targets,
            )
            staged[manifest_path].write_text(
                json.dumps(manifest_data, ensure_ascii=False, indent=2) + "\n",
                encoding="utf-8",
            )
    return outputs
