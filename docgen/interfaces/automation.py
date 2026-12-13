"""Optional, local Model Context Protocol adapter for the project services."""

import atexit
from functools import wraps
from pathlib import Path
import shutil
from tempfile import TemporaryDirectory, mkdtemp
from typing import Any, Literal

from PIL import Image

from docgen.application import build, generate, load_targets
from docgen.config.paths import resolve_project_output, resolve_project_path
from docgen.config.schema import describe, schema
from docgen.pdf import ENGINES
from docgen.pdf.rasterize import rasterize_pdf as _rasterize_pdf
from docgen.project.files import read_json
from docgen.project.starters import TEMPLATES, init_project

from .editing import (
    Collection,
    ConfigField,
    ConfigFieldName,
    FieldOperation,
    Operation,
    Subject,
    apply_batch,
)

Target = str
Result = dict[str, Any]
MAX_PREVIEW_PAGES = 20


def create_server(root: Path):
    """Expose project operations below an existing directory over local stdio."""
    try:
        from mcp.server.mcpserver import MCPServer
        from mcp.server.mcpserver.exceptions import ToolError
        from mcp.types import ToolAnnotations
    except ImportError as error:
        raise RuntimeError("install docgen[mcp] to enable the MCP server") from error

    root = root.resolve(strict=True)
    if not root.is_dir():
        raise ValueError(f"MCP project root must be a directory: {root}")

    server = MCPServer(
        name="docgen",
        instructions=(
            "Use workspace-relative paths. Read a collection or config field before editing and pass its revision. "
            "Use describe_component for compact per-type schemas and batch_edit for transactional multi-file edits. "
            "Indexes are zero-based. Edits replace project sources. Build replaces configured outputs."
        ),
    )
    read = ToolAnnotations(readOnlyHint=True, openWorldHint=False)
    create = ToolAnnotations(readOnlyHint=False, destructiveHint=False, openWorldHint=False)
    write = ToolAnnotations(readOnlyHint=False, destructiveHint=True, openWorldHint=False)

    def sanitize_error(message: str) -> str:
        root_str = str(root)
        if root_str in message:
            message = message.replace(root_str + "/", "").replace(root_str + "\\", "").replace(root_str, ".")
        return message

    def tool(annotations):
        def register(handler):
            @wraps(handler)
            def invoke(*args, **kwargs):
                try:
                    return handler(*args, **kwargs)
                except (OSError, RuntimeError, ValueError, ImportError) as error:
                    raise ToolError(sanitize_error(str(error))) from error

            server.tool(annotations=annotations)(invoke)
            return handler

        return register

    def workspace_path(name: str, *, new: bool = False) -> Path:
        path = Path(name)
        if not name.strip() or path.is_absolute() or ".." in path.parts:
            raise ValueError("use a workspace-relative path without '..'")
        if new:
            return resolve_project_output(root, path)
        source = resolve_project_path(root, path)
        if not source.is_dir() and not (source.suffix.lower() == ".json" and source.is_file()):
            raise ValueError("select a project directory or a .json configuration")
        return source

    def relative_source(source: str | Path) -> str:
        resolved = Path(source).resolve(strict=False)
        return str(resolved.relative_to(root)) if resolved.is_relative_to(root) else Path(source).name

    @tool(read)
    def list_templates() -> Result:
        """List built-in and explicitly allowlisted plugin templates available for create_project."""
        from docgen.plugins import template_catalog

        plugin_labels = {key: label for key, (_, label) in template_catalog().items()}
        return {"templates": TEMPLATES | plugin_labels}

    @tool(read)
    def get_schema(
        kind: Literal[
            "project",
            "document",
            "presentation",
            "chart",
            "charts",
            "document_style",
            "presentation_style",
            "rules",
        ]
    ) -> Result:
        """Get the JSON Schema generated from the installed Pydantic contracts."""
        return schema(kind)

    @tool(read)
    def describe_component(
        category: Literal["block", "section", "slide", "component", "chart"],
        name: str,
    ) -> Result:
        """Get a compact JSON Schema for one block, section, slide, slide component, or chart type."""
        return describe(category, name)

    @tool(create)
    def create_project(
        path: str,
        kind: Literal["document", "presentation", "project"] = "document",
        template: str | None = None,
    ) -> Result:
        """Initialize a new or empty project directory using an optional built-in or plugin template."""
        from docgen.plugins import templates as plugin_templates

        if template is not None and template not in TEMPLATES and template not in plugin_templates():
            raise ValueError("unknown template, use list_templates")
        source = init_project(workspace_path(path, new=True), kind, template)
        return {"source": str(source.relative_to(root))}

    @tool(read)
    def read_project(path: str = ".") -> Result:
        """Read validated target configurations and their computed metrics."""
        projects = load_targets(workspace_path(path))
        return {
            "projects": [
                {
                    "target": project.target_name,
                    "kind": project.config.kind,
                    "source": str(project.source.relative_to(root)),
                    "config": read_json(project.source),
                    "metrics": project.metrics,
                }
                for project in projects
            ]
        }

    @tool(read)
    def read_collection(
        collection: Subject, path: str = ".", target: Target | None = None, parent: int | None = None
    ) -> Result:
        """Return source items and revision. Parent is the section index for blocks or slide index for components."""
        selected = Collection.open(workspace_path(path), collection, target, parent)
        return {
            "source": str(selected.path.relative_to(root)),
            "revision": selected.revision,
            "target": selected.project.target_name,
            "items": selected.items,
        }

    @tool(write)
    def edit_collection(
        collection: Subject,
        operation: Operation,
        path: str = ".",
        target: Target | None = None,
        parent: int | None = None,
        index: int | None = None,
        item: dict[str, Any] | None = None,
        destination: int | None = None,
        revision: str | None = None,
    ) -> Result:
        """Edit source items after checking the project. Add appends by default, update merges top-level keys,
        replace sets the entire object, move uses the final destination index, remove deletes the item.
        For a Markdown chapter update text at index 0. Use the latest read_collection revision."""
        selected = Collection.open(workspace_path(path), collection, target, parent)
        position = selected.apply(operation, index, item, destination=destination, revision=revision)
        return {"source": str(selected.path.relative_to(root)), "index": position, "operation": operation}

    @tool(read)
    def read_config_field(
        field: ConfigFieldName,
        path: str = ".",
        target: Target | None = None,
        key_path: str | None = None,
    ) -> Result:
        """Read variables, datasets, metrics, units, footnotes, style_profile, rules, or profiles with revision tracking.
        Supports dot-separated nested key_path and external linked JSON files."""
        selected = ConfigField.open(workspace_path(path), field, target, key_path)
        return {
            "source": str(selected.path.relative_to(root)),
            "revision": selected.revision,
            "target": selected.project.target_name,
            "field": field,
            "key_path": key_path,
            "value": selected.value,
        }

    @tool(write)
    def edit_config_field(
        field: ConfigFieldName,
        value: Any = None,
        operation: FieldOperation = "set",
        path: str = ".",
        target: Target | None = None,
        key_path: str | None = None,
        revision: str | None = None,
    ) -> Result:
        """Edit variables, datasets, metrics, units, footnotes, style_profile, rules, or profiles with revision verification.
        Validates the entire project before atomic save."""
        selected = ConfigField.open(workspace_path(path), field, target, key_path)
        selected.apply(operation, value, revision=revision)
        return {
            "source": str(selected.path.relative_to(root)),
            "target": selected.project.target_name,
            "field": field,
            "key_path": key_path,
            "operation": operation,
        }

    @tool(write)
    def batch_edit(
        operations: list[dict[str, Any]],
        path: str = ".",
        revisions: dict[str, str] | None = None,
    ) -> Result:
        """Transactionally apply multiple collection and config-field edits across one or more files.
        Validates the combined project state once and commits atomically via staged_outputs."""
        return apply_batch(workspace_path(path), operations, revisions, root=root)

    @tool(write)
    def add_section(
        section: dict[str, Any],
        path: str = ".",
        target: Target | None = None,
        index: int | None = None,
        revision: str | None = None,
    ) -> Result:
        """Insert a document section. Omit index to append."""
        return edit_collection("sections", "add", path, target, index=index, item=section, revision=revision)

    @tool(write)
    def add_block(
        section: int,
        block: dict[str, Any],
        path: str = ".",
        target: Target | None = None,
        index: int | None = None,
        revision: str | None = None,
    ) -> Result:
        """Insert a JSON block in the specified document section. Omit index to append."""
        return edit_collection(
            "blocks", "add", path, target, parent=section, index=index, item=block, revision=revision
        )

    @tool(write)
    def update_block(
        section: int,
        index: int,
        changes: dict[str, Any],
        path: str = ".",
        target: Target | None = None,
        revision: str | None = None,
    ) -> Result:
        """Update supplied fields in a document block. Other fields, including its ID, stay intact."""
        return edit_collection(
            "blocks", "update", path, target, parent=section, index=index, item=changes, revision=revision
        )

    @tool(write)
    def add_chart(
        chart: dict[str, Any],
        path: str = ".",
        target: Target | None = None,
        index: int | None = None,
        revision: str | None = None,
    ) -> Result:
        """Insert a chart resource. Reference its ID in a block or slide in a separate edit or batch_edit."""
        return edit_collection("charts", "add", path, target, index=index, item=chart, revision=revision)

    @tool(write)
    def add_slide(
        slide: dict[str, Any],
        path: str = ".",
        target: Target | None = None,
        index: int | None = None,
        revision: str | None = None,
    ) -> Result:
        """Insert a typed slide. Omit index to append."""
        return edit_collection("slides", "add", path, target, index=index, item=slide, revision=revision)

    @tool(read)
    def validate_project(path: str = ".") -> Result:
        """Check structure, inputs, paths and references without writing outputs."""
        target = workspace_path(path)
        try:
            projects = load_targets(target)
        except (OSError, ValueError, RuntimeError, ImportError) as error:
            return {"valid": False, "error": sanitize_error(str(error))}
        return {"valid": True, "targets": [project.target_name for project in projects]}

    @tool(read)
    def check_document(
        path: str = ".",
        layout: bool = False,
        typography: bool = False,
        engine: str | None = None,
    ) -> Result:
        """Run quality checks against all targets, optionally including typography and rendered PDF layout checks."""
        from docgen.checks import check

        if engine is not None and engine not in ENGINES:
            raise ValueError(f"Unknown PDF engine {engine!r}. Choose from {', '.join(ENGINES)}.")
        projects = load_targets(workspace_path(path))
        issues = [
            {
                "target": project.target_name,
                **issue.model_dump(mode="json"),
                "source": relative_source(issue.source),
            }
            for project in projects
            for issue in check(project, typography=typography)
        ]
        if layout:
            from docgen.checks.layout import inspect_layout

            target_by_source = {str(project.source): project.target_name for project in projects}
            for issue in inspect_layout(projects, engine=engine):
                issues.append(
                    {
                        "target": target_by_source.get(issue.source, "unknown"),
                        **issue.model_dump(mode="json"),
                        "source": relative_source(issue.source),
                    }
                )
        return {"issues": issues}

    @tool(create)
    def render_preview_pages(
        path: str = ".",
        target: Target | None = None,
        pages: list[int] | None = None,
        engine: str | None = None,
        output_dir: str | None = None,
        dpi: int = 150,
    ) -> Result:
        """Render DOCX pages or PPTX slides to PNG images for visual layout inspection without modifying outputs."""
        from docgen.pdf import resolve

        if engine is not None and engine not in ENGINES:
            raise ValueError(f"Unknown PDF engine {engine!r}. Choose from {', '.join(ENGINES)}.")
        if type(dpi) is not int or dpi < 72 or dpi > 300:
            raise ValueError("dpi must be an integer between 72 and 300")
        if pages is not None:
            if not isinstance(pages, list) or not pages:
                raise ValueError("pages must be a non-empty list of 1-based page numbers")
            if any(type(p) is not int or p < 1 for p in pages):
                raise ValueError("page numbers must be positive integers")
            deduped = list(dict.fromkeys(pages))
            if len(deduped) > MAX_PREVIEW_PAGES:
                raise ValueError(f"at most {MAX_PREVIEW_PAGES} pages can be rendered per request")
            pages = deduped

        projects = load_targets(workspace_path(path), target)
        if len(projects) > 1:
            raise ValueError("specify target when project has multiple targets")
        project = projects[0]

        in_workspace = output_dir is not None
        dest_dir: Path | None = None
        if output_dir is not None:
            dest_dir = workspace_path(output_dir, new=True)
            if dest_dir.exists() and not dest_dir.is_dir():
                raise ValueError(f"output_dir must be a directory: {output_dir}")

        created_temp = False
        with TemporaryDirectory(prefix="docgen-render-") as work_dir:
            work_office = Path(work_dir) / project.config.output.name
            work_pdf = work_office.with_suffix(".pdf")
            renderer = resolve(work_office.suffix.lower(), engine)
            generate(project, work_office)
            pdf_pages = renderer.convert(work_office, work_pdf)
            total_pages = len(pdf_pages)
            if pages is None:
                selected_pages = list(range(1, min(total_pages, MAX_PREVIEW_PAGES) + 1))
                truncated = total_pages > MAX_PREVIEW_PAGES
            else:
                for num in pages:
                    if num > total_pages:
                        raise ValueError(f"page {num} out of range (1..{total_pages})")
                selected_pages = pages
                truncated = False
            if dest_dir is None:
                dest_dir = Path(mkdtemp(prefix="docgen-preview-"))
                created_temp = True
                atexit.register(shutil.rmtree, dest_dir, True)
            else:
                dest_dir.mkdir(parents=True, exist_ok=True)
            try:
                png_paths = _rasterize_pdf(work_pdf, selected_pages, dest_dir, dpi=dpi)
            except Exception:
                if created_temp:
                    shutil.rmtree(dest_dir, ignore_errors=True)
                raise

        rendered_entries = []
        for num, png_path in zip(selected_pages, png_paths):
            with Image.open(png_path) as pic:
                width, height = pic.size
            rendered_entries.append(
                {
                    "page": num,
                    "path": str(png_path.relative_to(root)) if in_workspace else str(png_path),
                    "width": width,
                    "height": height,
                }
            )
        return {
            "target": project.target_name,
            "kind": project.config.kind,
            "total_pages": total_pages,
            "rendered_pages": selected_pages,
            "truncated": truncated,
            "directory": str(dest_dir.relative_to(root)) if in_workspace else str(dest_dir),
            "pages": rendered_entries,
        }

    @tool(write)
    def build_project(path: str = ".", only: Target | None = None) -> Result:
        """Build configured outputs, optionally selecting a single target or format."""
        outputs = build(workspace_path(path), only)
        return {"outputs": [str(output.relative_to(root)) for output in outputs]}

    @tool(write)
    def build_document(path: str = ".") -> Result:
        """Build the DOCX target at the configured project-relative path."""
        return build_project(path, "document")

    @tool(write)
    def build_presentation(path: str = ".") -> Result:
        """Build the PPTX target at the configured project-relative path."""
        return build_project(path, "presentation")

    return server
