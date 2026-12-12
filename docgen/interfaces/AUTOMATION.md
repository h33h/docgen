# Local automation

## MCP

Install the optional `mcp` extra and register the `docgen` executable with the client as a local stdio server. Point the server at a dedicated workspace directory containing only projects that the client should access. Launch the server with `docgen mcp --root ./projects`. No network listener, model or API key is required. The server allows relative paths within its root and rejects parent traversal and symlink escapes. Builds can write only configured outputs. Editing tools can replace referenced source files inside that project. The MCP tools expose no arbitrary `-o`, shell command or Python expression.

| Tool | Purpose |
|---|---|
| `list_templates()` | List built-in starters |
| `get_schema(kind)` | Retrieve the project, document, presentation, chart or standalone charts schema |
| `create_project(path, kind, template)` | Initialize a new or empty directory. The default kind is `document` |
| `read_project(path)` | Read validated target JSON and computed metrics |
| `validate_project(path)` | Return `valid` and targets or a diagnostic, without generating files |
| `check_document(path)` | Return structured issues for all selected targets |
| `build_project(path, only)` | Generate all targets or one selected format |
| `build_document(path)` | Generate the document target |
| `build_presentation(path)` | Generate the presentation target |
| `read_collection(collection, path, target, parent)` | Read editable source items, their file and revision |
| `edit_collection(collection, operation, path, target, parent, index, item, destination, revision)` | Insert, change, move or remove an item |
| `add_section(section, path, index, revision)` | Insert a DOCX section |
| `add_block(section, block, path, index, revision)` | Insert a block in a JSON chapter |
| `update_block(section, index, changes, path, revision)` | Change only the given block fields |
| `add_chart(chart, path, target, index, revision)` | Add a shared figure resource |
| `add_slide(slide, path, index, revision)` | Insert a PPTX slide |

Paths for existing projects default to the workspace root. Building replaces an existing configured output. The server returns project data to its caller, so choose the workspace and client according to the sensitivity of the material.

### Editing project content

Open the manifest directory for linked projects so the preflight checks both targets. A path to an individual configuration scopes validation to that target. Use `read_collection` to see the raw list before interpolation, numbering or outline expansion. All positions are zero-based. Supported collections are `sections`, `blocks`, `slides`, `components`, `charts` (the `resources.figures` array, including images), `tables` and `references`. Set `parent` to the section index for blocks or the source slide index for composition components. For resources, `target` defaults to the first target. Edit linked resources through their owning document.

For example, after creating a document at `paper`, call these tools in order. Supply the returned revision from each read when making the corresponding write.

```python
view = await client.call_tool("read_collection", {"path": "paper", "collection": "blocks", "parent": 0})
result = await client.call_tool("update_block", {
    "path": "paper", "section": 0, "index": 0,
    "changes": {"text": "Updated introduction."},
    "revision": view.structured_content["revision"],
})
```

The optional revision prevents applying stale positions after the source changed. Read the collection again after each edit. Every edit revalidates the open project in memory and atomically saves a single source file. Referenced JSON files are edited in place, including the nearest defining template for inherited lists. Other projects sharing a file are outside the selected manifest. External Markdown chapters expose one item at index 0. Only its `text` is editable.

For `edit_collection`, `add` appends by default or inserts before `index`. `update` merges the top-level keys supplied in `item`, while `replace` uses that entire object. `move` uses `destination` as the final position in the same list. `remove` deletes the selected item. Add resources before referencing them, and remove references before deleting resources. For linked presentations, a document block ID can already be in use by a slide.

## Installed extensions

Python extensions run as trusted local code. They are disabled by default. To enable them, set `DOCGEN_PLUGINS` to a comma-separated allowlist of exact installed **distribution** names. Distribution names use Python's case and punctuation normalization. Project JSON cannot enable code or supply import paths.

An extension package can declare these groups in its own `pyproject.toml`.

```toml
[project.entry-points."docgen.checks"]
editorial = "report_tools:review"

[project.entry-points."docgen.templates"]
annual-report = "report_tools:starter"
```

The implementation can return issues and a directory included in that distribution.

```python
from pathlib import Path
from docgen.checks import Issue

def review(project):
    if project.config.kind == "presentation" and len(project.config.slides) > 20:
        yield Issue(code="deck_length", source=str(project.source), path="slides",
                    message="Consider shortening the presentation.")

def starter():
    return Path(__file__).parent / "annual-report"
```

Check callbacks receive a resolved `LoadedProject` and return an iterable of `Issue` objects or matching dictionaries. Template callbacks take no arguments and return a directory of ordinary files and directories. Symlinks and special files are rejected. Duplicate names in an entry point group fail discovery. The distribution name may differ from the import name.

```bash
DOCGEN_PLUGINS=report-tools docgen check ./project
```

Use a clean environment when starting an MCP server that should use only built-in checks. The allowlist controls discovery, it does not sandbox a trusted plugin.

The [component SDK](SDK.md) shows how to register typed blocks, sections, slides and chart renderers. Run `docgen plugins list` to read registration metadata without importing the factories.
