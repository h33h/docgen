# docgen

**English** · [Русский](README.ru.md)

Generate structured DOCX documents and PPTX presentations from validated JSON configurations.
A report and its slides can share the same text, tables and charts.

## Installation

Use Python 3.10+ in a virtual environment. Run this command from the repository root.

```bash
python -m pip install '.[all]'
```

For a [smaller install](docgen/interfaces/AUTOMATION.md#command-line), choose a single generator. For a packaged release, follow the instructions on [GitHub Releases](https://github.com/h33h/docgen/releases).
**The `docgen` package on PyPI belongs to a different project.**

## Build your first report

Choose a new or empty folder. You can create Word and PowerPoint files without installing Office.

```bash
docgen init ./report --template research
docgen build ./report
```

Open **`report/output/report.docx`** and **`report/output/slides.pptx`**.
Change `title` in `report/variables.json` and run `docgen build ./report` again. Both files get the new title.

| What to change | Where to edit in `report/` |
|---|---|
| Report text and slides | `content/` |
| Numbers in the table and chart | `resources/results.csv` |
| Fonts, margins and slide layout | [styles/document.json](docgen/document/REFERENCE.md#page-and-text-styles) and [styles/presentation.json](docgen/presentation/REFERENCE.md#fonts-and-layout) |
| Chart colors | [styles/charts.json](docgen/data/REFERENCE.md#chart-appearance) |

Prefer an editor? Run `docgen ui ./report` in a terminal or `docgen gui ./report` for a desktop window.

## Common tasks

| Task | Command |
|---|---|
| Start a Word document | `docgen init ./paper` |
| Start a presentation | `docgen init ./slides --kind presentation` |
| Check the project | `docgen check ./report` |
| Preview in HTML | `docgen preview ./report` |
| Rebuild on every save | `docgen watch ./report --html` |
| [Export PDF](docgen/project/REFERENCE.md#pdf) with LibreOffice or Office on macOS | `docgen build ./report --pdf` |

<details>
<summary>Start from your own JSON files</summary>

Save **document.json** and run `docgen build document.json` to create `document.docx`.

```json
{
  "kind": "document",
  "sections": [{"type": "content", "content": [
    {"type": "paragraph", "text": "Processing took 80 seconds."}
  ]}]
}
```

Save **presentation.json** and run `docgen build presentation.json` to create `presentation.pptx`.

```json
{
  "kind": "presentation",
  "title": "Results",
  "slides": [{"type": "text", "title": "Timing", "text": "Processing took 80 seconds."}]
}
```

To build both, put **project.json** in the same folder and run `docgen build .` there.

```json
{"kind": "project", "document": "document.json", "presentation": "presentation.json"}
```

Use [linked slides](docgen/presentation/REFERENCE.md#linking-a-deck-to-a-document) to update both files from one paragraph.

</details>

## Guides

- [Shared data, styles and PDF](docgen/project/REFERENCE.md) · [Terminal and desktop editors](docgen/interfaces/INTERACTIVE.md)
- [Word documents](docgen/document/REFERENCE.md) · [PowerPoint slides](docgen/presentation/REFERENCE.md) · [Data and charts](docgen/data/REFERENCE.md)
- [Automation and MCP](docgen/interfaces/AUTOMATION.md) · [Component SDK](docgen/interfaces/SDK.md) · [Release notes](CHANGELOG.md)
