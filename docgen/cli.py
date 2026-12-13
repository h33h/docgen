"""Noninteractive and standalone entry points for the local publishing tools."""

from __future__ import annotations

import argparse
import json
import sys
from contextlib import nullcontext
from pathlib import Path

from . import __version__
from .pdf import ENGINES

KINDS = ("document", "presentation")


def _chart_cache_ctx(no_cache: bool):
    if not no_cache:
        return nullcontext()
    try:
        from .diagrams.cache import use_chart_cache
    except ModuleNotFoundError:
        return nullcontext()
    return use_chart_cache(False)


def create_parser(tool=None) -> argparse.ArgumentParser:
    def add_config(command):
        command.add_argument("config", type=Path, nargs="?", default=Path("."), help="project directory or JSON file")

    def add_chart_actions(subparsers):
        subparsers.add_parser("list", help="show available chart types")
        export = subparsers.add_parser("export", help="save charts as PNG or SVG")
        add_config(export)
        export.add_argument("--format", choices=["png", "svg"], default=None)
        export.add_argument("-o", "--output", type=Path, help="directory or file for a single chart")
        export.add_argument("--no-cache", action="store_true", help="bypass local chart render cache")

    parser = argparse.ArgumentParser(
        prog={"document": "docgen-doc", "presentation": "docgen-slides", "charts": "docgen-charts"}.get(
            tool, "docgen"
        ),
        description=(
            "List or export charts from validated local sources."
            if tool == "charts"
            else "Build documents and presentations from validated local sources."
        ),
    )
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    if tool == "charts":
        actions = parser.add_subparsers(dest="action", title="commands", metavar="COMMAND")
        add_chart_actions(actions)
        return parser
    commands = parser.add_subparsers(dest="command", title="commands", metavar="COMMAND")
    doctor = commands.add_parser("doctor", help="show installed PDF engines and selection per format")
    doctor.add_argument("--json", action="store_true")
    engines = commands.add_parser("engines", help="list PDF engines")
    engines.add_argument("action", choices=["list"])
    engines.add_argument("--json", action="store_true")
    init = commands.add_parser("init", help="create an editable project")
    init.add_argument("path", type=Path, help="new or empty project directory")
    init.add_argument("--kind", choices=[tool] if tool else [*KINDS, "project"], default=tool or "document")
    starter = init.add_mutually_exclusive_group()
    starter.add_argument("--template", help="starter name from 'docgen templates list'")
    starter.add_argument(
        "--from", dest="from_path", type=Path, help="copy an editable local project directory"
    )
    templates = commands.add_parser("templates", help="show the catalog of editable projects")
    templates.add_argument("action", choices=["list"], default="list", nargs="?")
    schema_parser = commands.add_parser("schema", help="print or write a JSON Schema generated from the models")
    schema_parser.add_argument(
        "kind",
        choices=[*KINDS, "project", "chart", "charts", "document_style", "presentation_style", "rules"],
    )
    schema_parser.add_argument("-o", "--output", type=Path, help="write JSON Schema to a file")
    describe = commands.add_parser("describe", help="print schema for one renderer")
    describe.add_argument("category", choices=("block", "section", "slide", "component", "chart"))
    describe.add_argument("name")
    inspect_tpl = commands.add_parser(
        "inspect-template", help="inspect DOCX styles/markers or PPTX layouts/placeholders"
    )
    inspect_tpl.add_argument("template_path", type=Path, help="path to .docx or .pptx template file")
    inspect_tpl.add_argument("--json", action="store_true", help="write machine-readable JSON output")
    extract_style = commands.add_parser(
        "extract-style", help="extract a validated style profile JSON from a DOCX or PPTX template"
    )
    extract_style.add_argument("template_path", type=Path, help="path to .docx or .pptx template file")
    extract_style.add_argument("-o", "--output", type=Path, help="write style profile JSON to a file")
    extract_style.add_argument("--json", action="store_true", help="write machine-readable JSON output")
    charts = commands.add_parser("charts", help="list or export charts")
    actions = charts.add_subparsers(dest="action", required=True)
    add_chart_actions(actions)
    if tool in (None, "document"):
        importer = commands.add_parser(
            "import", help="import external references, DOCX documents, or Markdown files"
        )
        import_actions = importer.add_subparsers(dest="import_kind", required=True)
        import_refs = import_actions.add_parser("references", help="import .bib, .ris or .csl.json references")
        import_refs.add_argument("input", type=Path, help="source .bib, .ris or .csl.json file")
        import_refs.add_argument("-o", "--output", type=Path, help="write editable JSON references to a file")
        import_refs.add_argument("--format", choices=["bib", "ris", "csl"], default=None)
        import_docx = import_actions.add_parser("docx", help="import an existing .docx file into a docgen project")
        import_docx.add_argument("input", type=Path, help="source .docx file")
        import_docx.add_argument("-o", "--output", type=Path, required=True, help="new or empty project directory")
        import_md = import_actions.add_parser("markdown", help="split a Markdown file into a docgen project")
        import_md.add_argument("input", type=Path, help="source .md file")
        import_md.add_argument("-o", "--output", type=Path, required=True, help="new or empty project directory")
    if not tool:
        server = commands.add_parser("mcp", help="serve local MCP tools over stdio")
        server.add_argument("--root", type=Path, default=Path("."))
        plugins = commands.add_parser("plugins", help="show explicitly enabled extensions")
        plugins.add_argument("action", choices=["list"])
    for name, mode in (("ui", "terminal"), ("gui", "desktop")):
        interface = commands.add_parser(name, help=f"open the {mode} project editor")
        add_config(interface)
    for command, help_text in (
        ("inspect", "show resolved configuration, metrics and dependencies"),
        ("watch", "rebuild targets as their inputs change"),
        ("serve", "run a local live-reload HTML preview server"),
        ("preview", "write self-contained HTML without generating Office files"),
        ("build", "build one or both targets"),
        ("bundle", "package a project and all tracked inputs into a reproducible .zip"),
        ("check", "inspect content and evaluate requirement profiles"),
        ("validate", "validate configuration and all inputs without writing files"),
    ):
        sub = commands.add_parser(command, help=help_text)
        add_config(sub)
        _add_build_options(sub)
        if command not in {"watch", "serve"}:
            sub.add_argument("--json", action="store_true", help="write machine-readable diagnostics")
        group = sub.add_mutually_exclusive_group()
        group.add_argument(
            "--only",
            default=None,
            help="select one target name or format (document/presentation)",
        )
        if not tool:
            group.add_argument("--all", action="store_true", help="select the entire manifest (default)")
        if command in {"check", "watch", "build"}:
            sub.add_argument("--engine", choices=ENGINES, help="PDF engine for export or layout checks")
        if command in {"build", "preview", "check", "watch", "serve"}:
            sub.add_argument("--no-cache", action="store_true", help="bypass local chart render cache")
        if command == "serve":
            sub.add_argument("--host", default="127.0.0.1", help="bind host (default: 127.0.0.1)")
            sub.add_argument("--port", type=int, default=8765, help="bind port (default: 8765)")
            sub.add_argument("--open", action="store_true", help="open preview URL in default browser")
            sub.add_argument(
                "--speech",
                action="store_true",
                help="include defense speech preview tab for presentations",
            )
        if command == "check":
            sub.add_argument("--layout", action="store_true", help="inspect rendered PDF pages")
            sub.add_argument(
                "--typography", action="store_true", help="include Russian quotes, dashes and unit spacing"
            )
            sub.add_argument("--fix", action="store_true", help="rewrite spacing in JSON and Markdown source files")
            sub.add_argument(
                "--fix-tables",
                action="store_true",
                help="compute break_before_rows for overflowing tables via PDF layout inspection",
            )
        if command in {"watch", "build"}:
            sub.add_argument("--html", action="store_true", help="write HTML previews")
            sub.add_argument("--pdf", action="store_true", help="export PDF using a local Office application")
            sub.add_argument(
                "--update-fields",
                action="store_true",
                help="populate cached page numbers in DOCX TOC and page-reference fields via local Office engine",
            )
            sub.add_argument(
                "--speech",
                action="store_true",
                help="write defense speech DOCX from presentation notes",
            )
        if command == "preview":
            sub.add_argument(
                "--speech",
                action="store_true",
                help="also write HTML preview of defense speech from presentations",
            )
        if command == "build":
            sub.add_argument("-o", "--output", type=Path, help="DOCX or PPTX file for a single target")
            sub.add_argument("--report", action="store_true", help="write validation-report.html")
            sub.add_argument("--charts", action="store_true", help="save charts as separate PNG files")
            sub.add_argument(
                "--release-manifest",
                action="store_true",
                help="write release-manifest.json with checksums, version, profile, and metrics",
            )
        if command == "bundle":
            sub.add_argument("-o", "--output", type=Path, required=True, help="output .zip archive path")
    return parser


def _add_build_options(command) -> None:
    command.add_argument("--profile", default=None, help="named build profile from project.json or target config")
    command.add_argument(
        "--tag",
        dest="tags",
        action="append",
        default=[],
        metavar="TAG",
        help="include tagged nodes/slides (repeatable)",
    )
    command.add_argument(
        "--exclude-tag",
        dest="exclude_tags",
        action="append",
        default=[],
        metavar="TAG",
        help="exclude tagged nodes/slides (repeatable)",
    )
    command.add_argument(
        "--var",
        dest="vars",
        action="append",
        default=[],
        metavar="KEY=VALUE",
        help="override a variable at build time, supporting dotted nested keys (repeatable)",
    )


def _build_options(args):
    from .config.project import BuildOptions, parse_var_overrides

    profile = getattr(args, "profile", None)
    tags = tuple(getattr(args, "tags", ()) or ())
    exclude_tags = tuple(getattr(args, "exclude_tags", ()) or ())
    var_pairs = getattr(args, "vars", ()) or ()
    no_cache = bool(getattr(args, "no_cache", False))
    if not (profile or tags or exclude_tags or var_pairs or no_cache):
        return None
    variables = parse_var_overrides(var_pairs) if var_pairs else {}
    return BuildOptions(
        profile=profile,
        include_tags=tags,
        exclude_tags=exclude_tags,
        variables=variables,
        no_cache=no_cache,
    )


def _print(data):
    print(json.dumps(data, ensure_ascii=False, indent=2, default=str))


def main(argv: list[str] | None = None, *, tool: str | None = None) -> int:
    parser = create_parser(tool)
    args = parser.parse_args(argv)
    if tool == "charts":
        if args.action is None:
            parser.print_help()
            return 0
        args.command = "charts"
    elif args.command is None and not (sys.stdin.isatty() and sys.stdout.isatty()):
        parser.print_help()
        return 0

    try:
        if args.command in {"doctor", "engines"}:
            from .pdf import doctor

            info = doctor()
            if args.json:
                _print(info)
            else:
                for ext, status in info.items():
                    print(f"{ext.upper()} → {status['selected'] or 'no PDF engine'}")
                    for name in ENGINES[1:]:
                        print(f"  {name}: {status[name] or 'not found'}")
                    if status["automation"]:
                        print(f"  macOS Automation: {status['automation']}")
                if any(status["automation"] for status in info.values()):
                    print("Detection does not open files. Use --engine microsoft to request macOS Automation access.")
                else:
                    print("Detection does not open Office applications.")
            return 0

        if args.command == "inspect-template":
            path = args.template_path
            suffix = path.suffix.lower()
            if suffix == ".pptx":
                if tool == "document":
                    raise ValueError("docgen-doc only inspects .docx templates")
                try:
                    from .presentation.template import inspect_template as inspect_pptx
                except ModuleNotFoundError as error:
                    name = error.name or ""
                    if name in {"pptx", "docgen.presentation"} or name.startswith(("pptx.", "docgen.presentation.")):
                        raise ImportError(
                            "PPTX template inspection requires python-pptx; install docgen[presentation] or docgen-slides"
                        ) from error
                    raise
                info = inspect_pptx(path)
            elif suffix == ".docx":
                if tool == "presentation":
                    raise ValueError("docgen-slides only inspects .pptx templates")
                try:
                    from .document.templates import inspect_template as inspect_docx
                except ModuleNotFoundError as error:
                    name = error.name or ""
                    if name in {"docx", "docgen.document"} or name.startswith(("docx.", "docgen.document.")):
                        raise ImportError(
                            "DOCX template inspection requires python-docx; install docgen[document] or docgen-doc"
                        ) from error
                    raise
                info = inspect_docx(path)
            else:
                raise ValueError(f"inspect-template requires a .docx or .pptx file: {path}")
            if args.json:
                _print(info)
            elif info["kind"] == "pptx":
                print(
                    f"PPTX template: {info['path']} "
                    f"({info['slide_width_inches']} × {info['slide_height_inches']} in)"
                )
                for layout in info["layouts"]:
                    print(f"[{layout['index']}] {layout['name']}")
                    for ph in layout["placeholders"]:
                        box = ph["box"]
                        box_str = (
                            f"x={box['x']}, y={box['y']}, w={box['width']}, h={box['height']}"
                            if box
                            else "no geometry"
                        )
                        print(f"  idx={ph['idx']}  name={ph['name']!r}  type={ph['type']}  box=({box_str})")
            else:
                print(f"DOCX template: {info['path']}")
                print("Content markers:")
                if info["content_markers"]:
                    for item in info["content_markers"]:
                        slot = item["slot"] or "default"
                        print(f"  {item['marker']} (slot: {slot}, paragraph {item['paragraph_index']})")
                else:
                    print("  (none)")
                print(
                    f"Paragraph styles ({len(info['paragraph_styles'])}): "
                    + ", ".join(info["paragraph_styles"])
                )
                print(f"Table styles ({len(info['table_styles'])}): " + ", ".join(info["table_styles"]))
            return 0

        if args.command == "extract-style":
            from .io import atomic_save

            path = args.template_path
            suffix = path.suffix.lower()
            if suffix == ".pptx":
                if tool == "document":
                    raise ValueError("docgen-doc only extracts styles from .docx templates")
                try:
                    from .presentation.style_extract import extract_pptx_style
                except ModuleNotFoundError as error:
                    name = error.name or ""
                    if name in {"pptx", "docgen.presentation"} or name.startswith(("pptx.", "docgen.presentation.")):
                        raise ImportError(
                            "PPTX style extraction requires python-pptx; install docgen[presentation] or docgen-slides"
                        ) from error
                    raise
                extracted = extract_pptx_style(path)
            elif suffix == ".docx":
                if tool == "presentation":
                    raise ValueError("docgen-slides only extracts styles from .pptx templates")
                try:
                    from .document.style_extract import extract_docx_style
                except ModuleNotFoundError as error:
                    name = error.name or ""
                    if name in {"docx", "docgen.document"} or name.startswith(("docx.", "docgen.document.")):
                        raise ImportError(
                            "DOCX style extraction requires python-docx; install docgen[document] or docgen-doc"
                        ) from error
                    raise
                extracted = extract_docx_style(path)
            else:
                raise ValueError(f"extract-style requires a .docx or .pptx file: {path}")
            data = extracted.model_dump(mode="json", by_alias=True, exclude_none=True)
            type(extracted).model_validate(data)
            if args.output is not None:
                target = args.output.resolve(strict=False)
                if target.exists() and target.is_dir():
                    raise ValueError(f"extract-style output must be a file: {target}")
                payload = json.dumps(data, ensure_ascii=False, indent=2) + "\n"
                written = atomic_save(lambda name: Path(name).write_text(payload, encoding="utf-8"), target)
                if args.json:
                    _print({"output": str(written), "kind": data["kind"], "profile": data})
                else:
                    print(written)
            else:
                _print(data)
            return 0

        if args.command == "plugins":
            from .plugins import describe

            _print(describe())
            return 0

        if args.command == "charts":
            if args.action == "list":
                from .diagrams import DiagramRegistry

                print(*DiagramRegistry.types(), sep="\n")
            else:
                from .charts import export_charts

                print(*export_charts(args.config, args.output, args.format, no_cache=args.no_cache), sep="\n")
            return 0

        if args.command == "import":
            if args.import_kind == "references":
                from .io import atomic_save
                from .project.bibliography_import import load_references_file

                entries = load_references_file(args.input, fmt=args.format)
                if args.output is not None:
                    target = args.output.resolve(strict=False)
                    if target.exists() and target.is_dir():
                        raise ValueError(f"import output must be a file: {target}")
                    payload = json.dumps(entries, ensure_ascii=False, indent=2) + "\n"
                    written = atomic_save(lambda name: Path(name).write_text(payload, encoding="utf-8"), target)
                    print(written)
                else:
                    _print(entries)
            elif args.import_kind == "docx":
                try:
                    from .document.docx_import import import_docx
                except ModuleNotFoundError as error:
                    name = error.name or ""
                    if name in {"docx", "docgen.document"} or name.startswith(("docx.", "docgen.document.")):
                        raise ImportError(
                            "DOCX import requires python-docx; install docgen[document], docgen[all], or docgen-doc"
                        ) from error
                    raise
                print(import_docx(args.input, args.output))
            elif args.import_kind == "markdown":
                from .project.markdown_import import import_markdown

                print(import_markdown(args.input, args.output))
            return 0

        if args.command == "templates":
            from .plugins import template_catalog
            from .project.starters import templates_for

            plugin_labels = {key: label for key, (_, label) in template_catalog().items()}
            for key, name in (templates_for(tool) | plugin_labels).items():
                print(f"{key:22} {name}")
            return 0

        from .application import build, load_targets

        if args.command in (None, "ui", "gui"):
            if args.command == "gui":
                try:
                    from .interfaces.desktop import run
                except ModuleNotFoundError as error:
                    if error.name in {"tkinter", "_tkinter"}:
                        raise ImportError(
                            "Tk desktop interface requires tkinter; install Python Tk support or use 'docgen ui'"
                        ) from error
                    raise
            else:
                from .interfaces.interactive import run
            return run(getattr(args, "config", Path(".")), tool)
        elif args.command == "watch":
            from .watch import watch

            with _chart_cache_ctx(args.no_cache):
                return watch(
                    args.config,
                    args.only,
                    html=args.html,
                    pdf=args.pdf,
                    update_fields=args.update_fields,
                    speech=args.speech,
                    engine=args.engine,
                    prog=parser.prog,
                    tool=tool,
                    options=_build_options(args),
                )
        elif args.command == "serve":
            from .serve import serve

            return serve(
                args.config,
                only=args.only,
                host=args.host,
                port=args.port,
                open_browser=args.open,
                speech=args.speech,
                tool=tool,
                options=_build_options(args),
            )
        elif args.command == "init":
            from .project.starters import copy_project, init_project

            if args.from_path:
                print(copy_project(args.from_path, args.path, only=tool))
            else:
                print(init_project(args.path, args.kind, args.template, tool=tool))
        elif args.command == "mcp":
            from .interfaces.automation import create_server

            create_server(args.root).run(transport="stdio")
        elif args.command == "describe":
            from .config.schema import describe

            _print(describe(args.category, args.name))
        elif args.command == "inspect":
            options = _build_options(args)
            projects = load_targets(args.config, args.only, tool=tool, options=options)
            result = {
                p.target_name: {
                    "config": p.config.model_dump(mode="json", by_alias=True),
                    "metrics": p.metrics,
                    "metric_units": p.metric_units,
                    "style_sources": p.style_sources,
                    "profile": p.active_profile,
                    "tags": {"include": list(p.include_tags), "exclude": list(p.exclude_tags)},
                    "inputs": sorted(str(path.relative_to(p.root)) for path in p.dependencies),
                }
                for p in projects
            }
            if args.json:
                _print(result)
            else:
                for name, info in result.items():
                    print(f"{name} → {info['config']['output']}")
                    if info["profile"]:
                        print(f"Profile: {info['profile']}")
                    print("Inputs", *info["inputs"], sep="\n  ")
                    for key, value in info["metrics"].items():
                        unit = info["metric_units"].get(key, "")
                        print(f"  {key} = {value} {unit}".rstrip())
        elif args.command == "schema":
            from .config.schema import schema
            from .io import atomic_save

            result = schema(args.kind)
            if args.output is not None:
                target = args.output.resolve(strict=False)
                if target.exists() and target.is_dir():
                    raise ValueError(f"schema output must be a file: {target}")
                payload = json.dumps(result, ensure_ascii=False, indent=2) + "\n"
                written = atomic_save(lambda name: Path(name).write_text(payload, encoding="utf-8"), target)
                print(written)
            else:
                _print(result)
        elif args.command in ("build", "preview"):
            options = _build_options(args)
            with _chart_cache_ctx(args.no_cache):
                if args.command == "preview":
                    from .export import preview_targets

                    results = preview_targets(
                        load_targets(args.config, args.only, tool=tool, options=options),
                        speech=args.speech,
                    )
                else:
                    results = build(
                        args.config,
                        args.only,
                        args.output,
                        pdf=args.pdf,
                        update_fields=args.update_fields,
                        engine=args.engine,
                        html=args.html,
                        charts=args.charts,
                        report=args.report,
                        speech=args.speech,
                        release_manifest=args.release_manifest,
                        tool=tool,
                        options=options,
                    )
            if args.json:
                _print({"outputs": results, "errors": []})
            else:
                print(*results, sep="\n")
        elif args.command == "bundle":
            from .bundle import bundle_project

            options = _build_options(args)
            written, files = bundle_project(
                args.config, args.output, only=args.only, tool=tool, options=options
            )
            if args.json:
                _print({"output": str(written), "files": files, "errors": []})
            else:
                print(written)
        elif args.command == "check":
            from .checks import check
            from .checks.spacing import fix_spacing

            options = _build_options(args)
            with _chart_cache_ctx(args.no_cache):
                projects = load_targets(args.config, args.only, tool=tool, options=options)
                fixed = list(fix_spacing(projects, args.typography)) if args.fix else []
                if fixed:
                    projects = load_targets(args.config, args.only, tool=tool, options=options)
                if args.fix_tables:
                    from .checks.tables import fix_tables

                    table_fixed = fix_tables(
                        args.config, projects, engine=args.engine, only=args.only, tool=tool, options=options
                    )
                    for path in table_fixed:
                        if path not in fixed:
                            fixed.append(path)
                    if table_fixed:
                        projects = load_targets(args.config, args.only, tool=tool, options=options)
                issues = [i for p in projects for i in check(p, typography=args.typography)]
                if args.layout or args.fix_tables:
                    from .checks.layout import inspect_layout

                    issues.extend(inspect_layout(projects, engine=args.engine))
            errors = [i for i in issues if i.severity == "error"]
            if args.json:
                _print(
                    {
                        "valid": not errors,
                        "errors": [i.model_dump() for i in errors],
                        "fixed": fixed,
                        "warnings": [i.model_dump() for i in issues if i.severity == "warning"],
                    }
                )
            else:
                for path in fixed:
                    print(f"fixed {path}")
                for i in issues:
                    print(f"{i.severity} [{i.code}] {i.source} {i.path}: {i.message}")
                print(f"{len(errors)} errors, {len(issues) - len(errors)} warnings")
            return int(bool(errors))
        elif args.command == "validate":
            from .project.files import read_json

            chart_source = None
            if not args.only:
                if args.config.is_dir() and (args.config / "charts.json").is_file():
                    chart_source = args.config / "charts.json"
                elif args.config.is_file():
                    raw = read_json(args.config)
                    if isinstance(raw, dict) and raw.get("kind") == "charts":
                        chart_source = args.config
            if chart_source is not None:
                from .charts import validate_charts

                validate_charts(chart_source.resolve())
                inputs = [chart_source.resolve()]
            else:
                options = _build_options(args)
                inputs = [p.source for p in load_targets(args.config, args.only, tool=tool, options=options)]
            if args.json:
                _print({"valid": True, "inputs": inputs, "errors": []})
            else:
                for source in inputs:
                    print(f"OK  {source}")
        return 0
    except (OSError, RuntimeError, ValueError, ImportError) as error:
        if getattr(args, "json", False):
            _print({"valid": False, "errors": [{"message": str(error)}]})
        else:
            print(f"{parser.prog}: error: {error}", file=sys.stderr)
        return 1


def entrypoint() -> None:
    raise SystemExit(main())


def document_entrypoint() -> None:
    raise SystemExit(main(tool="document"))


def presentation_entrypoint() -> None:
    raise SystemExit(main(tool="presentation"))


def chart_entrypoint() -> None:
    raise SystemExit(main(tool="charts"))
