# Component SDK · API 1

[Home](../../README.md) · [Русский](SDK.ru.md)

Add a block, section, slide or chart type with a Python package. For project checks and starter directories, see [automation](AUTOMATION.md#installed-extensions).

## Try a custom block

Create a folder and save these files in it. Register the block name in `pyproject.toml`.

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

In `report_blocks.py`, define a factory that receives the base model for this category.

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

Save this as `document.json` to try the block.

```json
{
  "kind": "document",
  "sections": [
    {"type": "content", "content": [{"type": "alert", "text": "Check the units of measurement."}]}
  ]
}
```

Use an environment with the Word generator installed. Enable only trusted distributions. Their code runs with your user permissions.

```bash
python -m pip install .
export DOCGEN_PLUGINS=report-blocks
docgen plugins list
docgen describe block alert
docgen validate document.json
docgen build document.json --html
```

`plugins list` reads registration metadata. Model commands load the enabled factories. Separate distribution names with commas and restart the CLI, editor or MCP server after changing the list. A project cannot enable an extension by itself.

## Component contract

| Entry point group | Callback | What it does |
|---|---|---|
| `docgen.blocks` | `render(node, context)` | Insert a block in `context.doc` |
| `docgen.sections` | `render(node, context)` | Write a Word section to `context.doc` |
| `docgen.slides` | `render(node, context)` | Create exactly one slide using `context.factory` and return it or `None` |
| `docgen.charts` | `render(node, axes)` | Draw on the supplied Matplotlib axes. docgen saves the PNG or SVG |

For a slide with `title` and `text`, return `context.factory.add_text_slide(node.title, node.text)`. For a chart, define `points` with Pydantic `FiniteFloat` items and call `axes.plot(node.points, "o")`. Use these charts as images. Native Office charts have a separate set of supported types.

- Declare one `type: Literal["name"]` matching the entry point. Names must match `[a-z][a-z0-9_-]*`. Duplicate names and built-in overrides are rejected. Charts reserve `dataset`.
- Keep `extra="forbid"`. The CLI generates schemas from the model. Import renderer dependencies inside the callback so the model can load when only the other Office generator is installed.
- Optional `validate(node, config)` runs after data and reference resolution. Raise `ValueError` for invalid input. Resolve project files with `resolve_project_path` from `docgen.config.paths` using the project root.
- Optional `preview(node)` returns plain text for blocks, sections and slides. docgen escapes it for HTML. If omitted, the preview shows the type name in brackets.
- `Component.api_version` defaults to 1. See the [integration tests](../../tests/test_component_sdk.py) for all four categories.
