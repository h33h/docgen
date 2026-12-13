# CLI, Component Packages, MCP & Extensions

[Home](../../README.md) · **English** · [Русский](AUTOMATION.ru.md)

Integrate `docgen` into scripts, CI pipelines, minimal single-format deployments, local AI/MCP workflows, and custom Python check or starter packages.

**On this page:**
[Command line](#command-line) · [Separate component packages](#separate-packages) · [Local MCP server](#mcp) · [Editing project content via MCP](#editing-project-content) · [Installed extensions](#installed-extensions)

---

## Command line

Run `docgen <command> --help` for full flags on any command (or `python -m docgen` when `docgen` is not on your `PATH`).

### Installation extras

| Extra | Command (from repo root) | Included capabilities |
|---|---|---|
| Base | `python -m pip install .` | Core loader, validation, charts (`docgen charts`), HTML preview, TUI/GUI |
| `document` | `python -m pip install '.[document]'` | Base + Word (`.docx`) generator (`python-docx`, `XlsxWriter`) |
| `presentation` | `python -m pip install '.[presentation]'` | Base + PowerPoint (`.pptx`) generator (`python-pptx`, `XlsxWriter`) |
| `math` | `python -m pip install '.[math]'` | LaTeX-to-Office-Math conversion (`latex2mathml`, `mathml2omml`) |
| `highlight` | `python -m pip install '.[highlight]'` | Syntax highlighting for DOCX/PPTX/HTML code listings (`Pygments`) |
| `mcp` | `python -m pip install '.[mcp]'` | Local stdio MCP server (`docgen mcp`) |
| `all` | `python -m pip install '.[all]'` | All of the above |

### Scripting, `--json`, profiles, caching & release outputs

`validate`, `check`, `inspect`, `inspect-template`, `extract-style`, `preview`, `build`, `bundle`, `doctor`, and `engines list` support `--json` for structured stdout output.

- **Profiles, tags & variables:** Pass `--profile <name>`, repeatable `--tag <tag>`, `--exclude-tag <tag>`, and `--var KEY=VALUE` (including nested dotted keys) to `build`, `preview`, `check`, `validate`, `inspect`, `watch`, `serve`, and `bundle` without modifying source files on disk.
- **Reproducible bundling & release manifests:** Run `docgen bundle ./report -o ./archive.zip [--only <target>]` to package a project and all tracked inputs (`project.dependencies`) with zip-slip protection, and `docgen build ./report --release-manifest` (or `"manifest"` in `Workspace.exports`) to atomically write `release-manifest.json` containing sizes, SHA-256 checksums, `docgen` version, active profile, and computed metrics.
- **Chart render cache:** Rendered PNG/SVG charts are cached locally by content SHA-256 (override directory via `DOCGEN_CACHE_DIR`; pass `--no-cache` to `build`, `preview`, `check`, `watch`, `serve`, or `charts export` to force re-rendering).
- **Onboarding commands:** `docgen extract-style <template.docx|pptx> [-o style.json]` extracts validated style profiles; `docgen import docx <file.docx> -o <dir>` and `docgen import markdown <file.md> -o <dir>` convert existing drafts into validated projects.
- **Live preview server:** `docgen serve [config] [--host 127.0.0.1] [--port 8765] [--speech] [--open]` serves in-memory tabs over stdlib HTTP + SSE with strict CSP.

| Exit code | Meaning |
|---|---|
| `0` | Success (no validation or rule errors) |
| `1` | Validation, check, runtime, or I/O error (diagnostics written to `stderr`, or `stdout` with `--json`) |
| `2` | Invalid CLI syntax (`argparse`) |

---

## Separate packages

For minimal environments needing only one format, download the matching same-version component wheels from [GitHub Releases](https://github.com/h33h/docgen/releases) into a folder (e.g. `./wheels`) and install in a **fresh virtual environment** separate from the monolithic `docgen` package (they share the `docgen.*` namespace):

```bash
python -m pip install --find-links ./wheels ./wheels/docgen_slides-*.whl
docgen-slides build ./report
```

| Wheel | Entry point | Dependencies & scope |
|---|---|---|
| `docgen-core` | `docgen` | Config loader, validation, rules, CLI & editors |
| `docgen-charts` | `docgen-charts` | `docgen-core` + Matplotlib chart renderers (`docgen-charts export ./report --format svg`) |
| `docgen-doc` | `docgen-doc` | `docgen-charts` + DOCX generator & HTML preview |
| `docgen-slides` | `docgen-slides` | `docgen-charts` + PPTX generator & HTML preview (reads linked `document.json` without `docgen-doc`!) |

Both `docgen-doc` and `docgen-slides` can be installed side-by-side in the same component environment.

---

## MCP

Install the `mcp` extra, place only the projects you want accessible inside a dedicated root folder, and configure your MCP client to launch `docgen` over stdio:

```bash
docgen mcp --root ./projects
```

> [!IMPORTANT]
> **Security model:**
> - Local stdio only — no network port, external model, or API key is used.
> - All paths are resolved relative to `--root`; parent traversal (`..`) and symlink escapes are rejected.
> - No arbitrary `-o` paths, shell commands, or Python execution are exposed.
> - Builds overwrite configured outputs and editing tools modify referenced project files; choose `--root` according to data sensitivity.

### Available MCP tools

| Category | Tool | Purpose |
|---|---|---|
| **Discovery & setup** | `list_templates()` | List built-in and explicitly allowlisted `docgen.templates` starters |
| | `get_schema(kind)` | Return full JSON Schema for `project`, `document`, `presentation`, `chart`, `charts`, `document_style`, `presentation_style`, or `rules` |
| | `describe_component(category, name)` | Compact JSON Schema for a single `block`, `section`, `slide`, `component`, or `chart` (with pruned `$defs`) |
| | `create_project(path, kind, template)` | Initialize a new or empty directory (`kind` defaults to `"document"`) |
| **Inspect & build** | `read_project(path)` | Read validated target JSON and computed metrics (including named targets) |
| | `validate_project(path)` | Validate configs and inputs without writing files |
| | `check_document(path, layout, typography, engine)` | Return structured rule, typography, overflow, and optional rendered PDF layout issues |
| | `render_preview_pages(path, target, pages, engine, output_dir, dpi)` | Render DOCX pages or PPTX slides to PNG images (up to 20 pages per call, within a private temp dir or workspace-relative `output_dir` under `--root`) |
| | `build_project(path, only)` | Build all targets or one chosen target name / format |
| | `build_document(path)` / `build_presentation(path)` | Build DOCX or PPTX targets |
| **Structured editing** | `read_collection(collection, path, target, parent)` | Read raw editable items, source file path, and current `revision` |
| | `edit_collection(collection, operation, path, target, parent, index, item, destination, revision)` | Insert, update, replace, move, or remove an item |
| | `read_config_field(field, path, target, key_path)` | Read `variables`, `datasets`, `metrics`, `units`, `footnotes`, `style_profile`, `rules`, or `profiles` (including nested `key_path` and external JSON files) with `revision` |
| | `edit_config_field(field, value, operation, path, target, key_path, revision)` | `set`, `merge`, or `delete` a config field or nested path with `revision` check |
| | `batch_edit(operations, path, revisions)` | Transactionally apply a sequence of collection and config-field edits across one or more files with single whole-project validation and atomic `staged_outputs` |
| | `add_section`, `add_block`, `update_block`, `add_chart`, `add_slide` | Convenience write helpers with optimistic `revision` checks and optional `target` |

---

## Editing project content

Every MCP edit follows a strict **read → validate in memory → atomic write** loop with optimistic concurrency via `revision`:

```mermaid
sequenceDiagram
    participant Client as MCP Client
    participant Server as docgen mcp
    participant Disk as Project Files
    Client->>Server: read_collection("blocks", parent=0)
    Server-->>Client: items + file path + revision
    Client->>Server: update_block(..., revision)
    Server->>Server: Verify revision & validate entire project
    alt Valid
      Server->>Disk: Atomic replace of single source file
      Server-->>Client: Updated result
    else Stale revision or invalid project
      Server-->>Client: Diagnostic error (disk untouched)
    end
```

### Example call sequence

```python
view = await client.call_tool("read_collection", {"path": "paper", "collection": "blocks", "parent": 0})
result = await client.call_tool("update_block", {
    "path": "paper", "section": 0, "index": 0,
    "changes": {"text": "Updated introduction."},
    "revision": view.structured_content["revision"],
})

# Atomic multi-file batch edit (add chart + referencing slide + variable together)
batch = await client.call_tool("batch_edit", {
    "path": "report",
    "revisions": {charts["source"]: charts["revision"], slides["source"]: slides["revision"]},
    "operations": [
        {"collection": "charts", "target": "document", "operation": "add",
         "item": {"id": "speedup", "type": "bar", "labels": ["Old", "New"], "values": [100, 40]}},
        {"collection": "slides", "target": "presentation", "operation": "add",
         "item": {"type": "figure", "ref": "speedup", "title": "Speedup"}},
    ],
})
```

### Collection & operation rules

- **Target scope:** Pass the directory containing `project.json` for paired projects so preflight checks both targets (passing a single JSON file checks only that target; default `path` is the workspace root).
- **Supported collections (0-based indexes):** `sections`, `blocks` (`parent` = section index), `glossary` (`parent` = glossary section index), `slides`, `components` (`parent` = source slide index), `charts` (`resources.figures`, including images), `tables`, and `references`. Edit shared resources through the document that owns them.
- **`edit_collection` operations:**
  - `add`: appends by default, or inserts before `index`
  - `update`: merges top-level keys from `item`
  - `replace`: replaces the entire object at `index`
  - `move`: moves the item to final position `destination` in the same list
  - `remove`: deletes the item (remove references before deleting resources or blocks linked by slides)
- **External & inherited files:** Referenced JSON files and inherited lists are edited in place at their nearest defining file. External Markdown chapters appear as a single item at index `0` where only `text` is editable. Re-read the collection after every write to get the new `revision`.

---

## Installed extensions

Third-party Python extensions are **disabled by default**. Enable trusted packages explicitly by setting `DOCGEN_PLUGINS` to a comma-separated allowlist of exact installed **distribution names** (normalized by Python packaging rules; project JSON files can never enable plugins on their own).

Declare entry points in your extension package's `pyproject.toml`:

```toml
[project.entry-points."docgen.checks"]
editorial = "report_tools:review"

[project.entry-points."docgen.templates"]
annual-report = "report_tools:starter"
```

Implement the callbacks in `report_tools.py`:

```python
from pathlib import Path
from docgen.checks import Issue

def review(project):
    if project.config.kind == "presentation" and len(project.config.slides) > 20:
        yield Issue(
            code="deck_length",
            source=str(project.source),
            path="slides",
            message="Consider shortening the presentation.",
        )

def starter():
    return {
        "path": Path(__file__).parent / "annual-report",
        "description": "Annual report starter with shared styles and rules",
    }
```

Run with the allowlist enabled:

```bash
DOCGEN_PLUGINS=report-tools docgen check ./project
docgen plugins list
```

> [!WARNING]
> **Trust boundary:** `DOCGEN_PLUGINS` controls discovery only — enabled plugins run with your full local user permissions. Start `docgen mcp` in a clean environment without `DOCGEN_PLUGINS` if you want built-in checks only.

- Check callbacks receive a `LoadedProject` and yield `Issue` objects (or matching dicts).
- Template callbacks take no arguments and return either a directory `Path` of regular files (no symlinks or special files), `(path, description)`, or `{"path": path, "description": "..."}`. Combine `docgen.templates` with `"extends"` in `styles/*.json` and `rules/*.json` to distribute university or organization kits cleanly outside the core `docgen` repository (see [Creating an external university template package](../project/REFERENCE.md#reusing-projects-and-templates)).
- Duplicate entry-point names in a group fail discovery. `docgen plugins list` reads metadata only without importing plugin code.
- To register custom typed **blocks, sections, slides, or charts**, see the [Component SDK](SDK.md).

---

**Next steps:** [Component SDK (API 1)](SDK.md) · [Validation & Rules](../checks/REFERENCE.md) · [Terminal & Desktop Editors](INTERACTIVE.md)
