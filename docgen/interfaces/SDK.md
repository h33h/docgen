# Component SDK (API 1)

[Home](../../README.md) · **English** · [Русский](SDK.ru.md)

Extend `docgen` with your own strictly typed DOCX blocks, DOCX sections, PPTX slides, or Matplotlib chart renderers using standard Python entry points and `docgen.sdk.Component`.

*(For custom quality checks and starter project directories, see [Installed extensions](AUTOMATION.md#installed-extensions).)*

**On this page:**
[Build a custom block in 3 steps](#build-a-custom-block-in-3-steps) · [Component contract](#component-contract) · [Validation, preview & safety rules](#validation-preview-and-safety-rules)

---

## Build a custom block in 3 steps

Create an empty directory for your plugin package and add the three files below.

### 1. Declare the entry point (`pyproject.toml`)

```toml
[build-system]
requires = ["setuptools>=68"]
build-backend = "setuptools.build_meta"

[project]
name = "report-blocks"
version = "1.0"
requires-python = ">=3.10"

[project.entry-points."docgen.blocks"]
alert = "report_blocks:alert"

[tool.setuptools]
py-modules = ["report_blocks"]
```

### 2. Define the component factory (`report_blocks.py`)

Your factory receives the category's strict base model from `docgen` and returns a `Component`:

```python
from typing import Literal
from docgen.sdk import Component

def alert(base):
    class Alert(base):
        type: Literal["alert"]
        text: str

    def validate(node, config):
        if not node.text.strip():
            raise ValueError("Enter the alert text")

    def preview(node):
        return "Note! " + node.text

    def render(node, context):
        context.doc.add_paragraph(preview(node))

    return Component(Alert, render, preview=preview, validate=validate)
```

### 3. Install, allowlist & test (`document.json`)

Save a sample `document.json` alongside your package:

```json
{
  "kind": "document",
  "sections": [
    {"type": "content", "content": [{"type": "alert", "text": "Check the units of measurement."}]}
  ]
}
```

Install the package into an environment with the DOCX generator and enable it explicitly via `DOCGEN_PLUGINS`:

```bash
python -m pip install .
export DOCGEN_PLUGINS=report-blocks
docgen plugins list
docgen describe block alert
docgen validate document.json
docgen build document.json --html
```

> [!WARNING]
> **Security:** Only allowlist trusted distributions in `DOCGEN_PLUGINS`. Enabled plugins execute with your local user permissions. A project JSON file can never enable extensions on its own. After changing `DOCGEN_PLUGINS` (comma-separated distribution names), restart the CLI, interactive editor, or MCP server.

---

## Component contract

| Entry point group | `render` signature | What `render` must do |
|---|---|---|
| `docgen.blocks` | `render(node, context)` | Insert a Word block into `context.doc` |
| `docgen.sections` | `render(node, context)` | Write a Word section into `context.doc` |
| `docgen.slides` | `render(node, context)` | Create **exactly one** slide using `context.factory` and return it (or `None`) |
| `docgen.charts` | `render(node, axes)` | Draw onto the provided Matplotlib `Axes`; `docgen` saves the PNG or SVG |

### Tips for slides and charts

- **Slides (`docgen.slides`):** For a simple text slide with `title` and `text`, return `context.factory.add_text_slide(node.title, node.text)`.
- **Charts (`docgen.charts`):** Type numeric arrays with Pydantic `FiniteFloat` (for example `points: list[FiniteFloat]`) and plot on `axes` (e.g. `axes.plot(node.points, "o")`). Custom charts render as PNG/SVG figures; native Office charts support only the built-in native types.

---

## Validation, preview and safety rules

- **Type naming:** Declare a single `type: Literal["name"]` matching the entry-point key. Names must match `[a-z][a-z0-9_-]*`. Duplicate names and overriding built-in types are rejected. Chart models reserve the `dataset` field.
- **Strict schemas & lazy imports:** Keep `extra="forbid"` (inherited from `base`). CLI `schema` and `describe` commands introspect your model automatically. Import format-specific libraries (`docx`, `pptx`, `matplotlib`) **inside** `render` so models remain loadable in single-engine environments.
- **Custom validation (`validate(node, config)`):** Optional callback executed after data and reference resolution, before any output file is written. Raise `ValueError` for invalid configurations. Resolve project-local files with `resolve_project_path` from `docgen.config.paths` anchored at the project root.
- **HTML preview (`preview(node)`):** Optional callback returning plain text for blocks, sections, and slides (`docgen` HTML-escapes it automatically). If omitted, HTML preview renders the type name in brackets.
- **API versioning:** `Component.api_version` defaults to `1`. `docgen plugins list` reads registration metadata without importing factory code.

For working examples covering all four categories (`blocks`, `sections`, `slides`, `charts`), inspect the [component SDK integration tests](../../tests/test_component_sdk.py).

---

**See also:** [CLI, MCP & Check/Template Extensions](AUTOMATION.md#installed-extensions) · [DOCX Authoring Guide](../document/REFERENCE.md) · [PPTX Presentation Guide](../presentation/REFERENCE.md)
