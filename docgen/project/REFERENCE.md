# Projects, Shared Data, Styles & PDF

[Home](../../README.md) · **English** · [Русский](REFERENCE.ru.md)

Organize a Word report and a PowerPoint deck in one workspace, reuse templates and style profiles via inheritance, and export PDFs with LibreOffice or Microsoft Office.

**On this page:**
[Create a paired workspace](#create-a-paired-workspace) · [Workspace anatomy](#workspace-anatomy) · [Style profiles & inheritance](#style-profiles-and-inheritance) · [Reusing projects & templates](#reusing-projects-and-templates) · [Build, validate & inspect](#build-validate-and-inspect) · [PDF](#pdf)

---

## Create a paired workspace

After [installing docgen](../../README.md#installation), scaffold a paired report + presentation project in a new or empty directory:

```bash
docgen init ./report --template research
docgen build ./report --html
```

Open `report/output/` to inspect `report.docx`, `slides.pptx`, and two self-contained HTML previews. To rebuild automatically whenever you save a file, run:

```bash
docgen watch ./report --html
```

![Paired workspace workflow: shared CSV and JSON generating DOCX and PPTX](../../assets/showcase-overview.png)

---

## Workspace anatomy

A paired project uses `project.json` as a manifest connecting a document configuration and a presentation configuration:

```mermaid
flowchart TB
    P["project.json<br/>(workspace manifest)"] --> D["document.json"]
    P --> S["presentation.json"]
    V["variables.json"] --> D
    C["resources/results.csv<br/>metrics.json · objects.json"] --> D
    ST["styles/document.json<br/>styles/charts.json"] --> D
    D -. "source_document<br/>(shared text, tables, charts, metrics)" .-> S
    PS["styles/presentation.json"] --> S
```

| File in `report/` | Responsibility |
|---|---|
| `project.json` | Connects `document.json` and `presentation.json`; optional default `exports` |
| `variables.json` | Shared title, author, and custom fields used in both targets |
| `structure.json` | Base section order and numbering inherited via `template` |
| `content/intro.json`, `results.json`, `conclusion.json` | Document chapters, lists, and table/figure placements |
| `content/slides.json` | Slide sequence and links (`linked` / `source`) to document blocks |
| `resources/results.csv` | Tabular numbers feeding tables, charts, and calculated metrics |
| `resources/metrics.json`, `resources/objects.json` | Metric formulas, table definitions, and chart configurations |
| `document.json`, `presentation.json` | Entry configs tying together styles, rules, resources, and output paths |

### Try a live edit

1. Change any number in the `after` column of `resources/results.csv`, then rebuild — both the Word table and the chart on slide 4 update together.
2. Edit the paragraph with `"id": "summary"` in `content/conclusion.json` — the closing slide updates automatically.

> [!NOTE]
> Slides read `document.json` directly without building `.docx` first. If you rename block IDs (`aim`, `goals`, `summary`), update their references in `content/slides.json` and run `docgen validate ./report`.

---

## Style profiles and inheritance

Design lives in `report/styles/`:
- `styles/document.json` — [Word page geometry and paragraph styles](../document/REFERENCE.md#page-and-text-styles)
- `styles/presentation.json` — [PowerPoint fonts, colors, and layout grid](../presentation/REFERENCE.md#fonts-and-layout)
- `styles/charts.json` — [Matplotlib chart palette and DPI](../data/REFERENCE.md#chart-appearance)

### Partial overrides

A style profile only needs its `kind` and the properties you want to change. Unspecified properties keep their neutral defaults. For example, replacing `styles/document.json` with the snippet below restyles level-1 headings while preserving everything else:

```json
{
  "kind": "document_style",
  "styles": {
    "heading_1": {"font_name": "Verdana", "color": "#245B85"}
  }
}
```

### Layered inheritance with `extends`

To build variants on top of a shared base style, rename `styles/presentation.json` to `styles/base.json` and create a new `styles/presentation.json` extending it:

```json
{
  "kind": "presentation_style",
  "extends": "styles/base.json",
  "accent_color": "#245B85",
  "styles": {
    "title": {"color_role": "accent", "alignment": "left"}
  }
}
```

> [!TIP]
> **How paths and merging work:**
> - Paths in `template`, `extends`, and `style_profile` resolve relative to the target config's directory (here `report/`) and cannot escape it.
> - Objects merge recursively; arrays are replaced as a whole.
> - Run `docgen inspect ./report --json` to trace exactly which file supplied every style value (`style_sources`).

In the [interactive editors](../interfaces/INTERACTIVE.md), pick a format and open **Оформление** to edit styles directly — press `Ctrl+S` to save, `F6` to check, and `F5` to build.

---

## Reusing projects and templates

| Reuse scenario | How to do it |
|---|---|
| Share visual design only | Copy `styles/*.json` into another project (or reference via `extends`) |
| Clone an entire starter project | `docgen init ./new-report --from ./report` |
| List built-in and plugin starters | `docgen templates list` |
| Inherit project structure/settings | Set `"template": "base.json"` in `document.json` or `presentation.json` |
| Start from an existing Office file | Set `base_template` for [Word](../document/REFERENCE.md#existing-word-templates) or [PowerPoint](../presentation/REFERENCE.md#using-an-existing-deck) |

> [!IMPORTANT]
> `docgen init --from` copies the source directory as-is (including any previous `output/` files). Clean old outputs first if you do not want them copied. The destination must lie outside the source folder; symlinks and special files are rejected.

---

## Build, validate and inspect

| Task | Command |
|---|---|
| Validate JSON syntax, files, paths, and links | `docgen validate ./report` |
| Run editorial rules, typography, and slide overflow checks | `docgen check ./report` |
| Inspect resolved config, computed metrics, units, and `style_sources` | `docgen inspect ./report --json` |
| Build only one target from a paired workspace | `docgen build ./report --only presentation` |
| Write a single output outside the workspace | `docgen build ./report --only document -o ./result.docx` |
| Export HTML previews, check report, and PNG charts together | `docgen build ./report --html --report --charts` |
| Inspect accepted JSON fields for any schema or component | `docgen schema document` · `docgen describe slide composition` |

### Default workspace exports

Add `"exports"` to `project.json` to generate extra artifacts on every `docgen build`:

```json
{
  "kind": "project",
  "document": "document.json",
  "presentation": "presentation.json",
  "exports": ["html", "report"]
}
```

### Path safety & draft builds

- Configured inputs and `output` paths must remain inside the target configuration's directory.
- Only an explicit `-o` / `--output` flag on a single-target build may point outside the workspace.
- Drafts with **editorial warnings or rule violations** (`docgen check`) can still be built; invalid JSON, missing files, or broken references (`docgen validate`) stop the build before writing anything.

> [!WARNING]
> **`docgen check ./report --fix` edits your source JSON files in place** to normalize spacing in paragraphs and lists (add `--typography` for Russian quotes, dashes, and number formatting). Review `git diff` before keeping changes. See [Validation, Rules & Layout Checks](../checks/REFERENCE.md) for details.

---

## PDF

Exporting `.pdf` files and running `docgen check --layout` requires either **LibreOffice** or **Microsoft Office on macOS**. Run `docgen doctor` first — it checks what is installed without launching any application or triggering permission prompts:

```bash
docgen doctor
docgen build ./report --pdf --report
docgen check ./report --layout
```

### Engine selection & priority

| Priority | Mechanism | Behavior |
|---|---|---|
| 1 (highest) | `--engine auto \| libreoffice \| microsoft` | Explicit CLI flag for this invocation |
| 2 | `DOCGEN_PDF_ENGINE` environment variable | Default engine across commands |
| 3 | `DOCGEN_SOFFICE` environment variable | Explicit LibreOffice binary path (selects `libreoffice` when no engine is set) |
| 4 (fallback) | Default `auto` | Prefers Microsoft Word & PowerPoint independently on macOS; falls back to LibreOffice when an app is missing or macOS Automation is unavailable |

### Engine-specific setup

- **LibreOffice (`--engine libreoffice`):** runs headlessly in the background on Linux, macOS, and Windows. Set `DOCGEN_SOFFICE` if `soffice` is not on your `PATH`.
- **Microsoft Office on macOS (`--engine microsoft`):**
  1. Sign in to Microsoft Word / PowerPoint on macOS.
  2. Under **System Settings → Privacy & Security → Automation**, allow your terminal or editor to control Word and PowerPoint.
  3. When Office prompts **Grant File Access**, approve the offered `~/Library/Caches/docgen/word-pdf` or `powerpoint-pdf` directory. Keep those folders so macOS remembers your grant on future builds.

> [!NOTE]
> Use the **same PDF engine and installed fonts** for both `--pdf` export and `--layout` checks so page counts match. If PDF conversion fails, any previously generated output files remain intact.

---

**Next steps:** [DOCX Authoring Guide](../document/REFERENCE.md) · [PPTX Presentation Guide](../presentation/REFERENCE.md) · [Data & Charts](../data/REFERENCE.md) · [Validation & Rules](../checks/REFERENCE.md)
