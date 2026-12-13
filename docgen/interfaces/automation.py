"""Optional, local Model Context Protocol adapter for the project services."""

from functools import wraps
from pathlib import Path
from typing import Any, Literal

from docgen.application import build, load_targets
from docgen.config.paths import resolve_project_output, resolve_project_path
from docgen.config.schema import schema
from docgen.project.files import read_json
from docgen.project.starters import TEMPLATES, init_project

from .editing import Collection, Operation, Subject

Target = Literal["document", "presentation"]
Result = dict[str, Any]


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
            "Use workspace-relative paths. Read a collection before editing and pass its revision. "
            "Indexes are zero-based. Edits replace project sources. Build replaces configured outputs."
        ),
    )
    read = ToolAnnotations(readOnlyHint=True, openWorldHint=False)
    create = ToolAnnotations(readOnlyHint=False, destructiveHint=False, openWorldHint=False)
    write = ToolAnnotations(readOnlyHint=False, destructiveHint=True, openWorldHint=False)

    def tool(annotations):
        def register(handler):
            @wraps(handler)
            def invoke(*args, **kwargs):
                try:
                    return handler(*args, **kwargs)
                except (OSError, RuntimeError, ValueError, ImportError) as error:
                    raise ToolError(str(error)) from error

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

    @tool(read)
    def list_templates() -> Result:
        """List built-in project templates available for create_project."""
        return {"templates": TEMPLATES}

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

    @tool(create)
    def create_project(
        path: str,
        kind: Literal["document", "presentation", "project"] = "document",
        template: str | None = None,
    ) -> Result:
        """Initialize a new or empty project directory using an optional built-in template."""
        if template is not None and template not in TEMPLATES:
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
            "target": selected.project.config.kind,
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

    @tool(write)
    def add_section(
        section: dict[str, Any], path: str = ".", index: int | None = None, revision: str | None = None
    ) -> Result:
        """Insert a document section. Omit index to append."""
        return edit_collection("sections", "add", path, index=index, item=section, revision=revision)

    @tool(write)
    def add_block(
        section: int,
        block: dict[str, Any],
        path: str = ".",
        index: int | None = None,
        revision: str | None = None,
    ) -> Result:
        """Insert a JSON block in the specified document section. Omit index to append."""
        return edit_collection(
            "blocks", "add", path, parent=section, index=index, item=block, revision=revision
        )

    @tool(write)
    def update_block(
        section: int, index: int, changes: dict[str, Any], path: str = ".", revision: str | None = None
    ) -> Result:
        """Update supplied fields in a document block. Other fields, including its ID, stay intact."""
        return edit_collection(
            "blocks", "update", path, parent=section, index=index, item=changes, revision=revision
        )

    @tool(write)
    def add_chart(
        chart: dict[str, Any],
        path: str = ".",
        target: Target | None = None,
        index: int | None = None,
        revision: str | None = None,
    ) -> Result:
        """Insert a chart resource. Reference its ID in a block or slide in a separate edit."""
        return edit_collection("charts", "add", path, target, index=index, item=chart, revision=revision)

    @tool(write)
    def add_slide(
        slide: dict[str, Any], path: str = ".", index: int | None = None, revision: str | None = None
    ) -> Result:
        """Insert a typed slide. Omit index to append."""
        return edit_collection("slides", "add", path, index=index, item=slide, revision=revision)

    @tool(read)
    def validate_project(path: str = ".") -> Result:
        """Check structure, inputs, paths and references without writing outputs."""
        target = workspace_path(path)
        try:
            projects = load_targets(target)
        except (OSError, ValueError, RuntimeError, ImportError) as error:
            return {"valid": False, "error": str(error)}
        return {"valid": True, "targets": [project.config.kind for project in projects]}

    @tool(read)
    def check_document(path: str = ".") -> Result:
        """Run quality checks against all targets and return structured issues."""
        from docgen.checks import check

        def relative_source(source: str) -> str:
            resolved = Path(source).resolve(strict=False)
            return str(resolved.relative_to(root)) if resolved.is_relative_to(root) else Path(source).name

        projects = load_targets(workspace_path(path))
        return {
            "issues": [
                {
                    "target": project.config.kind,
                    **issue.model_dump(mode="json"),
                    "source": relative_source(issue.source),
                }
                for project in projects
                for issue in check(project)
            ]
        }

    @tool(write)
    def build_project(path: str = ".", only: Target | None = None) -> Result:
        """Build configured outputs, optionally selecting a single format."""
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
