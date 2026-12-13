# docgen

**English** · [Русский](README.ru.md)

Generate structured DOCX documents and PPTX presentations from validated JSON configurations.
Keep reports, slide decks, tables, charts, and calculated metrics synchronized from a single local source — without needing Microsoft Office or LibreOffice installed to build `.docx` and `.pptx` files.

![docgen single-source workflow: CSV and JSON building a linked Word report and PowerPoint slide](assets/showcase-overview.png)

## Why docgen?

- **One source of truth** — share CSV/TSV/JSON/Excel datasets (with declarative joins, computed columns, predicate filters, and statistical metrics like `{{metric:change|+comma:.1f}}` and `percentile`), tables, charts, bibliographies (`.bib`, `.ris`, `.csl.json`), and text blocks across multi-target kits (thesis, slides, handout, abstract, and speaker speech).
- **Native, editable Office files** — produces real `.docx` (Word paragraph styles, custom headers/footers, lists of figures/tables/listings, callouts & blockquotes, syntax-highlighted code listings, booktabs/zebra tables, clickable cross-references & `{{pageref:id}}`, Office Math equations, footnotes, editable charts including `area`/`combo`, vector SVG `<asvg:svgBlip>`, rich forms, international & bilingual Bibliography 3.0) and `.pptx` (typed slide layouts including `code` with syntax highlighting, slide `variant` palettes & cards, nested/numbered lists, Tables 2.0, Markdown runs, OMML formulas, slide citations synced with `source_document`, navigation chrome with progress bar & section header, embedded workbooks, vector SVG, speaker notes).
- **Strict validation before rendering** — every configuration is checked against Pydantic schemas with `extra="forbid"`, path boundary enforcement, reference verification, and optional editorial/layout rules.
- **Built for both humans and automation** — import existing `.docx`/`.md` drafts (`docgen import`), extract style profiles from Office templates (`docgen extract-style`), edit visually in the terminal (`docgen ui`) or desktop app (`docgen gui`), live-preview in the browser (`docgen serve`), filter editions with build profiles/tags/`--var`, package reproducible `.zip` bundles (`docgen bundle`), and automate via CLI `--json`, `--release-manifest`, local MCP, and Python plugins.

```mermaid
flowchart LR
    A["Sources<br/>JSON · Markdown · CSV · XLSX"] --> B["Validate &amp; Resolve<br/>Schemas · Metrics · Refs · Units"]
    B --> C["report.docx<br/>Styled Word file"]
    B --> D["slides.pptx<br/>Linked slide deck"]
    B --> E["Charts<br/>PNG &amp; SVG"]
    B --> F["HTML Preview<br/>&amp; Check Report"]
    C -. "optional PDF engine" .-> G["PDF &amp; Layout Checks"]
    D -. "optional PDF engine" .-> G
```

## Installation

Requires **Python 3.10+** in a virtual environment. Run from the repository root:

```bash
python -m pip install '.[all]'
```

| Install option | Command / Source | Includes |
|---|---|---|
| Full local install | `python -m pip install '.[all]'` | Word, PowerPoint, charts, LaTeX math, Pygments syntax highlighting, local MCP server |
| Single Office engine | `python -m pip install '.[document]'` or `'.[presentation]'` | One Office generator + shared charts and CLI (add `'.[document,highlight]'` for code highlighting) |
| Prebuilt release wheels | [GitHub Releases](https://github.com/h33h/docgen/releases) | Full package or standalone component wheels (`docgen-doc`, `docgen-slides`, `docgen-charts`) |

> [!WARNING]
> **Do not run `pip install docgen` from PyPI.** The `docgen` name on PyPI belongs to an unrelated project. Install from a local clone or download release wheels from [GitHub Releases](https://github.com/h33h/docgen/releases).

## Quick start

Pick a new or empty directory and generate a complete paired report + slide deck:

```bash
docgen init ./report --template research
docgen build ./report
```

This creates **`report/output/report.docx`** and **`report/output/slides.pptx`** from one shared project.

Try changing `title` in `report/variables.json` or any number in `report/resources/results.csv`, then run `docgen build ./report` again — the document, table, chart, calculated metrics, and slides all update together.

### Where to edit in `report/`

| What you want to change | File in `report/` | Guide |
|---|---|---|
| Shared title and author | `variables.json` | [Projects & Workflow](docgen/project/REFERENCE.md) |
| Report chapters and slide deck | `content/` | [Word](docgen/document/REFERENCE.md) · [PowerPoint](docgen/presentation/REFERENCE.md) |
| Numbers for tables, charts & metrics | `resources/results.csv` | [Data & Charts](docgen/data/REFERENCE.md) |
| Fonts, margins, and slide geometry | `styles/document.json`, `styles/presentation.json` | [DOCX Styles](docgen/document/REFERENCE.md#page-and-text-styles) · [PPTX Layout](docgen/presentation/REFERENCE.md#fonts-and-layout) |
| Chart palette and resolution | `styles/charts.json` | [Chart Styling](docgen/data/REFERENCE.md#chart-appearance) |

> [!TIP]
> Prefer a visual editor? Launch the terminal workspace with `docgen ui ./report` or the desktop window with `docgen gui ./report`.

## Common commands

| Goal | Command |
|---|---|
| Start a standalone Word document | `docgen init ./paper` |
| Start a standalone presentation | `docgen init ./slides --kind presentation` |
| Validate schemas, files, and links | `docgen validate ./report` |
| Run quality checks and overflow detection | `docgen check ./report` |
| Generate self-contained HTML previews | `docgen preview ./report` |
| Start local live-reload browser preview server | `docgen serve ./report --open --speech` |
| Rebuild automatically on every save | `docgen watch ./report --html` |
| Extract style profile JSON from an Office template | `docgen extract-style ./template.docx -o ./styles/document.json` |
| Import an existing `.docx` or `.md` draft into a project | `docgen import docx ./draft.docx -o ./project` · `docgen import markdown ./book.md -o ./project` |
| Build a filtered edition with a profile, tags, or variables | `docgen build ./report --profile public --var edition=2026` |
| Export PDF (via LibreOffice or Microsoft Office on macOS/Windows) | `docgen build ./report --pdf` |
| Populate cached TOC & `PAGEREF` page numbers inside `.docx` | `docgen build ./report --update-fields` |
| Generate defense speech DOCX from presentation notes | `docgen build ./report --speech --html` |
| Package project & tracked inputs into a reproducible `.zip` | `docgen bundle ./report -o ./report-src.zip` |
| Write `release-manifest.json` with SHA-256 checksums & metrics | `docgen build ./report --release-manifest` |
| Auto-compute `break_before_rows` for overflowing tables | `docgen check ./report --layout --fix-tables` |
| Inspect layouts/placeholders or styles/markers in Office templates | `docgen inspect-template ./template.pptx --json` |
| Export standalone SVG/PNG charts | `docgen charts export ./report --format svg` |
| Convert BibTeX / RIS / CSL-JSON to JSON | `docgen import references ./refs.bib -o ./references.json` |
| Export JSON Schema for IDE autocomplete (`$schema`) | `docgen schema document -o ./schemas/document.schema.json` |
| Inspect fields for any block, slide, component, or chart | `docgen describe slide composition` |

<details>
<summary><strong>Start from scratch with minimal JSON files</strong></summary>

You do not need a starter template to build files. Create **`document.json`** and run `docgen build document.json` to produce `document.docx`:

```json
{
  "kind": "document",
  "sections": [
    {
      "type": "content",
      "content": [
        {"type": "paragraph", "text": "Processing took 80 seconds."}
      ]
    }
  ]
}
```

Create **`presentation.json`** and run `docgen build presentation.json` to produce `presentation.pptx`:

```json
{
  "kind": "presentation",
  "title": "Results",
  "slides": [
    {"type": "text", "title": "Timing", "text": "Processing took 80 seconds."}
  ]
}
```

To build both together with one command, place **`project.json`** in the same directory and run `docgen build .`:

```json
{
  "kind": "project",
  "document": "document.json",
  "presentation": "presentation.json"
}
```

Want a single paragraph edit to update both files automatically? See [Linking a deck to a document](docgen/presentation/REFERENCE.md#linking-a-deck-to-a-document).

</details>

## Documentation

| Category | Guide | What it covers |
|---|---|---|
| **Workspace** | [Projects, Styles & PDF](docgen/project/REFERENCE.md) | Paired & multi-target `project.json` workspaces, build `profiles`/tags/`--var`, `extract-style`, `import docx`/`markdown`, live `serve`, `bundle` & `--release-manifest`, chart render cache, speech export, `extends` & `docgen.templates`, PDF engines |
| **Word (DOCX)** | [DOCX Authoring Guide](docgen/document/REFERENCE.md) | Sections (`content`, `toc`, `list_of_figures`/`tables`/`listings`, `glossary`, `bibliography`), blocks (`blockquote`, `callout`, `figure_group`, `code` with syntax highlighting), headers/footers, typography profiles, clickable `{{ref}}`/`{{pageref}}`, rich forms, Tables 2.0 (`booktabs`/zebra/`column_formats`), Office Math, Markdown (`~~strike~~`/`^sup^`/`~sub~`), footnotes, Bibliography 3.0 presets & locales, Word templates |
| **PowerPoint (PPTX)** | [PPTX Presentation Guide](docgen/presentation/REFERENCE.md) | Slide catalog (`code`, `section_divider`, `formula`), `variant` palettes & cards, nested/numbered lists, Tables 2.0, slide `{{cite:...}}`, navigation chrome (`progress_bar`, `section_header`, slide numbers/footer/logo), fractional grid, editable charts (`area`, `combo`) & vector SVG, `from_document` contents/sources, template inspection |
| **Data & Visuals** | [Data, Metrics & Charts](docgen/data/REFERENCE.md) | Inline/CSV/TSV/JSON/Excel datasets, joins, `computed_columns`, predicate `where`, `limit`, `stdev`/`variance`/`percentile` metrics, 21+ chart types (`radar`, `stacked_horizontal_bar`, `stacked_bar_100`, `multi_scatter`, `combo`, log scales, bands, annotations, vector SVG), offline Mermaid 2.0 (`flowchart` subgraphs, `sequenceDiagram` blocks/activations, `erDiagram`, `classDiagram`, `stateDiagram-v2`), batch export |
| **Quality** | [Validation, Rules & Layout Checks](docgen/checks/REFERENCE.md) | `validate` vs `check`, declarative `rules` (including `require_slide_notes`), page/word limits, Russian typography & `--fix`, PDF `--layout` & `--fix-tables`, HTML reports |
| **Editors** | [Terminal & Desktop Editors](docgen/interfaces/INTERACTIVE.md) | `docgen ui` (Textual TUI) and `docgen gui` (Tk desktop app), named targets & build profiles, v1.1–v1.5 presets, typography/table/speech actions, clickable issue navigation |
| **Automation** | [CLI, Component Packages & MCP](docgen/interfaces/AUTOMATION.md) | Machine-readable `--json` CLI, standalone wheels, local MCP 2.0 (`describe_component`, `batch_edit`, `render_preview_pages`), external `docgen.templates` & check plugins |
| **Extending** | [Component SDK (API 1)](docgen/interfaces/SDK.md) | Register custom typed blocks, sections, slides, and Matplotlib chart renderers |
| **Releases** | [Changelog](CHANGELOG.md) | Version history and breaking changes |
