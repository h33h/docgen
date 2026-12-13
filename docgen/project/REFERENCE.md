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
| `variables.json` | Shared title, author, and custom fields used in both targets (including DOCX headers/footers and PPTX footers) |
| `structure.json` | Base section order and numbering inherited via `template` |
| `content/intro.json`, `results.json`, `conclusion.json` | Document chapters, lists, and table/figure placements |
| `content/slides.json` | Slide sequence and links (`linked` / `source`) to document blocks |
| `resources/results.csv` | Tabular numbers feeding tables, charts, and calculated metrics |
| `resources/metrics.json`, `resources/objects.json` | Metric formulas, table definitions (including declarative `column_formats`), and chart configurations |
| `document.json`, `presentation.json` | Entry configs tying together styles, rules, resources, and output paths |

### Multi-target workspaces (`targets`)

When a project produces a full publication or defense kit — for example, a thesis, slides, handout, and abstract — declare named targets in `project.json` using `targets` instead of `document`/`presentation`:

```json
{
  "kind": "project",
  "targets": {
    "thesis": "thesis.json",
    "slides": "slides.json",
    "handout": "handout.json",
    "abstract": "abstract.json"
  },
  "exports": ["html", "speech", "report"]
}
```

- Secondary documents (`handout.json`, `abstract.json`) and presentations (`slides.json`) can set `"source_document": "thesis.json"` to inherit `variables`, `datasets`, `metrics`, `units`, `resources`, and `references` from one canonical source.
- `--only` accepts either a target name (`--only handout`, `--only slides`) or a format kind (`--only document`, `--only presentation`).
- `docgen watch` tracks per-target dependencies and rebuilds only affected targets when an input changes.
- Output path collisions and `source_document` cycles are rejected before rendering.

### Defense speech export (`--speech`)

Pass `--speech` to `docgen build` / `docgen watch` / `docgen preview` / `docgen serve` (or add `"speech"` to `Workspace.exports`) to generate an editable `<slides>-speech.docx` (and `<slides>-speech.html` when `--html` is enabled) from every presentation target:

- Header displays total slide count and cumulative presentation duration.
- Each slide heading prints its number, cumulative timing interval from `duration_seconds` (e.g. `Слайд 3 · 01:15–02:00`), and slide title, followed by its speaker `notes`.
- Uses the linked `source_document`'s `DocumentStyleProfile` (or neutral defaults) and imports `python-docx` lazily.

### Build profiles, tags & variable overrides

Keep multiple editions (e.g. public vs internal, short vs full) in a single source project without duplicating files:

- Add optional `"tags": ["public", "short"]` to any DOCX section, block, or PPTX slide.
- Define named `"profiles"` in `project.json` or any target config (`include_tags`, `exclude_tags`, `variables`; conflicting tags are rejected before rendering):

```json
{
  "kind": "project",
  "document": "document.json",
  "presentation": "presentation.json",
  "profiles": {
    "public": {
      "include_tags": ["public"],
      "exclude_tags": ["internal"],
      "variables": {"edition": "Public 2026"}
    }
  }
}
```

- Pass `--profile <name>`, repeatable `--tag <tag>`, `--exclude-tag <tag>`, and `--var KEY=VALUE` (with dot-separated nested keys like `--var author.name=Alice`) to `build`, `preview`, `check`, `validate`, `inspect`, `watch`, `serve`, or `bundle`.
- Tag filtering runs before numbering, counts, and citation resolution without modifying files on disk; referencing a filtered-out `{{ref:...}}` or filtering out all sections/slides produces a clear error.

### Live-reload browser preview (`docgen serve`)

Start a local zero-dependency preview server bound to `127.0.0.1` by default:

```bash
docgen serve ./report --host 127.0.0.1 --port 8765 --speech --open
```

The server renders all tabs strictly in memory with a locked-down CSP (`document`, `presentation`/named targets, optional `speech`, `report`, and `metrics`), displays live build/validation errors, and automatically reloads the active tab over Server-Sent Events whenever a watched input changes.

### Onboarding from existing files (`extract-style` & `import`)

| Task | Command |
|---|---|
| Extract a validated DOCX or PPTX style profile | `docgen extract-style ./template.docx -o ./styles/document.json` · `docgen extract-style ./deck.pptx -o ./styles/presentation.json` |
| Import an existing `.docx` draft into an editable project | `docgen import docx ./draft.docx -o ./project` |
| Split a Markdown document by `# Heading` into a project | `docgen import markdown ./book.md -o ./project` |

`extract-style` validates the extracted `DocumentStyleProfile` or `PresentationStyleProfile` before atomic saving (clamping PPTX placeholder geometry into `SlideBox` `layout.compositions`). `import docx` extracts headings, inline formatting, lists, merged tables, and embedded images into `assets/`; `import markdown` splits by level-1 headings outside fenced blocks and copies local images safely inside the source directory while rejecting `..` and symlink escapes.

### Try a live edit

1. Change any number in the `after` column of `resources/results.csv`, then rebuild — both the Word table and the chart on slide 4 update together.
2. Edit the paragraph with `"id": "summary"` in `content/conclusion.json` — the closing slide updates automatically.

> [!NOTE]
> Slides read `document.json` directly without building `.docx` first. If you rename block IDs (`aim`, `goals`, `summary`), update their references in `content/slides.json` and run `docgen validate ./report`.

---

## Style profiles and inheritance

Design lives in `report/styles/`:
- `styles/document.json` — [Word page geometry, headers/footers, tables, code highlighting, and paragraph styles](../document/REFERENCE.md#page-and-text-styles)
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
| Inspect styles/markers or layouts/placeholders of an Office file | `docgen inspect-template ./template.docx` · `docgen inspect-template ./template.pptx --json` |
| Inherit project structure/settings | Set `"template": "base.json"` in `document.json` or `presentation.json` |
| Start from an existing Office file | Set `base_template` for [Word](../document/REFERENCE.md#existing-word-templates) or [PowerPoint](../presentation/REFERENCE.md#using-an-existing-deck) |

### Creating an external university or organization template package (`docgen.templates` + `extends`)

`docgen` intentionally keeps built-in templates neutral (`document`, `presentation`, `research`). Package institution-specific styles, GOST rules, Word/PowerPoint `base_template` files, and multi-target defense kits in a separate Python package exposing a `docgen.templates` entry point:

1. **Lay out a self-contained starter directory** inside your package (no symlinks), using `"extends"` inside `styles/*.json` and `rules/*.json` to layer department overrides over shared university defaults:

   ```text
   my_university_kit/
   ├── __init__.py
   └── starter/
       ├── project.json          # multi-target kit: thesis + slides + handout + abstract
       ├── thesis.json           # style_profile: "styles/thesis.json", rules: ["rules/department.json"]
       ├── slides.json           # source_document: "thesis.json"
       ├── handout.json          # source_document: "thesis.json"
       ├── styles/
       │   ├── university-base.json   # shared fonts, margins, numbering
       │   └── thesis.json            # {"kind": "document_style", "extends": "styles/university-base.json", ...}
       └── rules/
           ├── university-rules.json  # shared limits, headings, punctuation
           └── department.json        # {"extends": "rules/university-rules.json", ...}
   ```

2. **Register the starter in `pyproject.toml`** and return its path (optionally with a description):

   ```toml
   [project.entry-points."docgen.templates"]
   university-diploma = "my_university_kit:starter"
   ```

   ```python
   from pathlib import Path

   def starter():
       return {
           "path": Path(__file__).parent / "starter",
           "description": "University diploma kit (thesis, slides, handout, speech)",
       }
   ```

3. **Install and allowlist explicitly** via `DOCGEN_PLUGINS`:

   ```bash
   python -m pip install ./my-university-kit
   DOCGEN_PLUGINS=my-university-kit docgen templates list
   DOCGEN_PLUGINS=my-university-kit docgen init ./my-thesis --template university-diploma
   ```

See [Installed extensions](../interfaces/AUTOMATION.md#installed-extensions) for plugin trust boundaries and pairing templates with custom `docgen.checks`.

> [!IMPORTANT]
> `docgen init --from` copies the source directory as-is (including any previous `output/` files). Clean old outputs first if you do not want them copied. The destination must lie outside the source folder; symlinks and special files are rejected.

---

## Build, validate and inspect

| Task | Command |
|---|---|
| Validate JSON syntax, files, paths, and links | `docgen validate ./report` |
| Run editorial rules, typography, and slide overflow checks | `docgen check ./report` |
| Inspect resolved config, computed metrics, units, and `style_sources` | `docgen inspect ./report --json` |
| Build only one target or format from a workspace | `docgen build ./report --only slides` · `docgen build ./report --only document` |
| Write a single output outside the workspace | `docgen build ./report --only document -o ./result.docx` |
| Export HTML previews, defense speech, check report, PNG charts, and release manifest | `docgen build ./report --html --speech --report --charts --release-manifest` |
| Package a project and all tracked inputs into a reproducible `.zip` | `docgen bundle ./report -o ./report-src.zip` |
| Bypass the content-addressable chart render cache (`DOCGEN_CACHE_DIR`) | `docgen build ./report --no-cache` · `docgen charts export ./report --no-cache` |
| Inspect accepted JSON fields for any schema or component | `docgen schema document` · `docgen describe slide composition` |

### Default workspace exports & release manifest

Add `"exports"` (`html`, `pdf`, `report`, `charts`, `speech`, `manifest`, `update_fields`) to `project.json` to generate extra artifacts on every `docgen build`:

```json
{
  "kind": "project",
  "document": "document.json",
  "presentation": "presentation.json",
  "exports": ["html", "report", "manifest"]
}
```

Passing `--release-manifest` (or including `"manifest"` in `exports`) atomically writes `release-manifest.json` alongside the outputs with file paths, byte sizes, SHA-256 checksums, `docgen` version, active profile/tags, and computed metrics. Chart renders are cached locally by content SHA-256 (set `DOCGEN_CACHE_DIR` to customize the cache location, or pass `--no-cache` to bypass).

### Path safety & draft builds

- Configured inputs and `output` paths must remain inside the target configuration's directory.
- Only an explicit `-o` / `--output` flag on a single-target build may point outside the workspace.
- Drafts with **editorial warnings or rule violations** (`docgen check`) can still be built; invalid JSON, missing files, or broken references (`docgen validate`) stop the build before writing anything.

> [!WARNING]
> **`docgen check ./report --fix` edits your source JSON and connected `.md` files in place** to normalize spacing in paragraphs, lists, `blockquote`, and `callout` blocks (add `--typography` for Russian quotes, dashes, non-breaking spaces, and number formatting while leaving fenced code, math blocks, tables, and URLs untouched). Review `git diff` before keeping changes. See [Validation, Rules & Layout Checks](../checks/REFERENCE.md) for details.

---

## PDF

Exporting `.pdf` files and running `docgen check --layout` requires either **LibreOffice** or **Microsoft Office on macOS or Windows**. Run `docgen doctor` first — it checks what is installed without launching any application or triggering permission prompts:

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
| 4 (fallback) | Default `auto` | Prefers Microsoft Word & PowerPoint independently on macOS and Windows; falls back to LibreOffice when an app is missing or macOS Automation is unavailable |

### Engine-specific setup

- **LibreOffice (`--engine libreoffice`):** runs headlessly in the background on Linux, macOS, and Windows. Set `DOCGEN_SOFFICE` if `soffice` is not on your `PATH`.
- **Microsoft Office on macOS (`--engine microsoft`):**
  1. Sign in to Microsoft Word / PowerPoint on macOS.
  2. Under **System Settings → Privacy & Security → Automation**, allow your terminal or editor to control Word and PowerPoint.
  3. When Office prompts **Grant File Access**, approve the offered `~/Library/Caches/docgen/word-pdf` or `powerpoint-pdf` directory. Keep those folders so macOS remembers your grant on future builds.
- **Microsoft Office on Windows (`--engine microsoft`):**
  1. Install Microsoft Word and/or PowerPoint locally. `docgen doctor` discovers `WINWORD.EXE` and `POWERPNT.EXE` from the Windows Registry (`App Paths`) and standard Office directories without launching applications.
  2. Conversion runs via PowerShell COM automation (`Word.Application` / `PowerPoint.Application`) against private temporary copies, refreshes Word TOC/page fields, explicitly closes and quits in `try/finally` with a timeout, and replaces the target PDF atomically.

> [!NOTE]
> Use the **same PDF engine and installed fonts** for both `--pdf` export and `--layout` checks so page counts match. If PDF conversion fails, any previously generated output files remain intact.

---

**Next steps:** [DOCX Authoring Guide](../document/REFERENCE.md) · [PPTX Presentation Guide](../presentation/REFERENCE.md) · [Data & Charts](../data/REFERENCE.md) · [Validation & Rules](../checks/REFERENCE.md)
