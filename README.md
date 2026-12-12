# docgen

Generate structured DOCX documents and PPTX presentations from validated JSON configurations.

`docgen` builds a single document, a standalone slide deck or a pair with shared content and data. Start with the [Russian project walkthrough](docgen/project/REFERENCE.md) or the [interactive guide](docgen/interfaces/INTERACTIVE.md).

## What it does

- [Documents](docgen/document/REFERENCE.md) support editable forms, footnotes, chapters, formulas, appendices, cross-references, citations, page numbering and named Word template slots.
- [Presentations](docgen/presentation/REFERENCE.md) support typed slides, layouts, template placeholders, editable charts, notes, timings and links to selected document blocks.
- [Data and charts](docgen/data/REFERENCE.md) share CSV, JSON and XLSX inputs, units, calculations, tables and 16 chart types across outputs.
- Check content against local requirements, preview HTML, export PDF and rebuild changed targets automatically.
- Edit sections, blocks, slides, charts and references with F4 in the terminal or desktop app. The [local MCP server](docgen/interfaces/AUTOMATION.md) provides the same editing service.
- Add template packages and checks, or register new blocks, sections, slides and charts through the [component SDK](docgen/interfaces/SDK.md).

## Installation

Use Python 3.10 or newer in a fresh virtual environment. Download the main wheel from [the first release candidate](https://github.com/h33h/docgen/releases/tag/v1.0.0-rc.1) and run the following command from the download directory. The package named `docgen` on PyPI belongs to a different project.

```bash
python -m pip install "./docgen-1.0.0rc1-py3-none-any.whl[all]"
docgen --version
```

See the [changelog](CHANGELOG.md) for migration notes. To install from a checkout or extracted source archive, run this in the project root.

```bash
python -m pip install '.[all]'
```

For one Office format install `'.[document]'` or `'.[presentation]'`. The base install supports charts and the common CLI. Add `math` for LaTeX conversion or `mcp` for the local server. `all` includes both Office backends and both optional integrations.

PDF export and page checks use [a local Office application](#pdf-rendering). Generating DOCX, PPTX, charts and HTML works without one. The desktop interface requires Python with Tk. Install the fonts used by your style profiles on the rendering machine.

For development:

```bash
python -m pip install -e '.[dev]'
python -m pytest
```

### Separate distributions

For deployments with independent engines, run the wheel builder from the checkout with `uv` and the development dependencies installed. Use a fresh environment for the split wheels. The monolithic `docgen` package owns the same import paths and cannot coexist with those wheels.

```bash
python tools/build_packages.py --out dist/components
python -m venv .venv-slides
.venv-slides/bin/python -m pip install --find-links dist/components dist/components/docgen_slides-*.whl
.venv-slides/bin/docgen-slides build ./report
```

`docgen-core` owns the contracts, project loader, templates, interfaces and CLI. `docgen-charts` adds Matplotlib renderers and batch export. Both `docgen-doc` and `docgen-slides` depend on the matching chart and core versions. Install both engine wheels together for one interactive CLI. The slides engine can read a linked document without the Word engine. The charts wheel works without either Office engine.

## Quick start

Run `docgen` in an interactive terminal to create or open a project. With redirected input or output it prints help. For a linked pair, start with the research template and inspect the shared data.

```bash
docgen init ./report --template research
docgen ui ./report
docgen inspect ./report
docgen check ./report
docgen build ./report --html --report --charts
docgen-slides build ./report
docgen-doc build ./report
```

The starter `vsu/diploma-work@1` includes editable sample content, university-specific requirements and a defense deck. Its short conclusion and single source demonstrate checks that need attention before submission.

Run `docgen templates list` for the full catalog, including `vsu/diploma-project@1`, `vsu/coursework@1`, `vsu/essay@1` and `vsu/master-thesis@1`. To reuse a local starter run `docgen init ./new-work --from ./starter`. This validates and copies the whole directory, including any outputs it contains. The destination must be empty or new and outside the starter. Symlinks and special files are rejected.

Create and build a minimal document:

```bash
docgen init ./my-document
docgen build ./my-document/document.json
```

Create and build a presentation:

```bash
docgen init ./my-slides --kind presentation
docgen build ./my-slides/presentation.json
```

Override the output path with `-o`:

```bash
docgen build ./my-document/document.json -o ./result.docx
```

## Linked projects

An optional `project.json` manifest selects the targets to build together. Omit `exports` to generate only the Office files by default.

```json
{
  "kind": "project",
  "document": "document.json",
  "presentation": "presentation.json",
  "exports": ["html", "report"]
}
```

Use `source_document` in the presentation to reuse variables, computed metrics, resources and selected blocks from a document. The manifest alone does not link their content. Both targets can also run independently. Use `--only document` or `--only presentation` to select one target. An explicit `-o` applies to a single target and may point outside the project. A multi-file build stages all outputs before replacement and rolls back replacements on write errors.

- Use `template` for project defaults and `extends` inside a style profile. Both point to local JSON of the same kind. Objects merge recursively and arrays replace inherited arrays. `base_template` selects a real DOCX or PPTX file.
- Each target resolves paths against its own JSON directory. `variables`, `datasets`, `metrics`, `units`, `resources`, `chart_style`, `references`, `footnotes`, `bibliography_style` and `slides` can be inline or supplied as JSON files where supported.
- Use `{{author.name}}` or `{{var:author.name}}` for a variable, `{{upper:title}}` for uppercase and `{{metric:change}}` for a computed value. The document also supports `{{count:figures}}`, `{{count:tables}}`, `{{count:formulas}}`, `{{count:references}}` and `{{count:appendices}}`.
- `{{metric:change|comma}}` displays a decimal comma in prose, slides or a Word template while keeping the metric numeric for calculations.
- `rules` accepts a list of objects or paths to requirement files. Rules can inherit via `extends`. Use `required_variables`, `required_sections`, `order`, `section_rules`, `headings`, `mentions_before`, `require_figure_captions`, `style` and `limits` to express expectations separately from the rendered style. See the [example rules](docgen/project/templates/vsu/requirements.json).

## Document configuration

A minimal `document.json`:

```json
{
  "kind": "document",
  "output": "result.docx",
  "sections": [
    {
      "type": "content",
      "title": "Overview",
      "content": [
        {"type": "paragraph", "text": "Hello."}
      ]
    }
  ]
}
```

Unknown fields and invalid combinations are rejected. Relative paths are resolved from the directory containing the root configuration and cannot escape it.

### Sections

Documents contain an ordered `sections` array with three section types:

- `content` renders an optional title and content blocks;
- `toc` inserts a Word table-of-contents field;
- `bibliography` lists cited sources in first-use order by default.

A `content` section must provide exactly one of:

- `content`: an inline array of blocks;
- `content_file` accepts a path to the same JSON array or a Markdown chapter. Markdown supports formatted paragraphs, headings, nested lists, HTTP(S) links, inline code, pipe tables, math fences, horizontal rules for page breaks and standalone `{{figure:id}}`, `{{table:id}}` and `{{page_break}}` directives.

Example external section:

```json
{
  "type": "content",
  "title": "Results",
  "level": 1,
  "content_file": "content/results.json",
  "page_break_before": true
}
```

### Content blocks

The supported block types are listed below.

- `paragraph`: text, alignment, bold, italic and spacing;
- `heading`: text, level 1–6, alignment and TOC inclusion;
- `bullet_list`: non-empty list of strings with indentation level 0–8;
- `numbered_list`: non-empty list with indentation level 0–8 and optional `start`; each block starts an independent list;
- `table` references an editable table with optional merged cells and column alignment. Choose `rows_per_page` or `break_before_rows` to repeat headers with numbered continuation captions.
- `figure`: a figure resource `ref` and optional width override;
- `form` creates editable rows and cells for covers, signatures and forms.
- `formula` inserts an editable Office equation.
- `page_break`: an explicit page break.

Example content file:

```json
[
  {"type": "heading", "text": "Measurements", "level": 2},
  {"type": "paragraph", "text": "The result is reproducible {{cite:source-a}}."},
  {"type": "table", "ref": "measurements"},
  {"type": "figure", "ref": "trend"},
  {"type": "page_break"}
]
```

### Resources

Tables and figures live in the root `resources` object and have unique IDs:

```json
{
  "resources": {
    "tables": [
      {
        "id": "measurements",
        "headers": ["Sample", "Value"],
        "rows": [["A", "10"], ["B", "14"]],
        "caption": "Measurements"
      }
    ],
    "figures": [
      {
        "id": "trend",
        "type": "bar",
        "labels": ["A", "B"],
        "values": [10, 14],
        "caption": "Measured values"
      }
    ]
  }
}
```

An `image` uses a project-relative `path`. For chart types run `docgen charts list`. Use `docgen describe chart line` to inspect one model. Export images with `docgen-charts export ./report --format svg`.

Chart values must be finite numbers, and category colors must be valid Matplotlib colors. Pie values must be nonnegative with at least one positive value. Generated PNG filenames are internal and independent of resource IDs.

Image files are decoded before rendering to check for corruption and support in the selected output format. DOCX images must have positive effective DPI. Use PNG or JPEG for images shared between DOCX and PPTX projects; unsupported formats such as WebP are rejected.

### Citations and bibliography

References accept user-formatted text or structured `book`, `web`, `article`, `chapter`, `thesis` and `standard` entries with optional `repository_url`. Use `bibliography_style` for templates and language grouping. Use `{{footnote:id}}` in paragraphs and lists to insert editable Word footnotes from `footnotes`. The [authoring guide](docgen/document/REFERENCE.md) covers grouped citations, page references and sorting.

```json
{
  "references": [
    {"id": "source-a", "text": "Author. Source title. 2025."}
  ],
  "sections": [
    {
      "type": "content",
      "content": [
        {"type": "paragraph", "text": "A claim {{cite:source-a}}."}
      ]
    },
    {"type": "bibliography", "title": "Sources"}
  ]
}
```

The first citation becomes `[1]`; repeated citations retain their number. Only used references are rendered.

Citations are collected from all content before rendering, so the bibliography can appear anywhere in the document. A bibliography `prefix` supports only the `{number}` field, for example `"[{number}] "`; escape literal braces as `{{` and `}}`.

### DOCX style profiles

`style_profile` accepts a project-relative JSON path or an inline profile object. Without it, a neutral profile uses A4, 2 cm margins, Arial 11 pt, 1.15 line spacing and no page number. `docgen init` creates an editable profile in `styles/document.json` and links it from the project configuration.

```json
{
  "kind": "document",
  "style_profile": "styles/document.json",
  "sections": [
    {"type": "content", "content": [{"type": "paragraph", "text": "Document body."}]}
  ]
}
```

For example, `styles/document.json` can contain:

```json
{
  "kind": "document_style",
  "page": {
    "size": "A4",
    "margins": {"left_cm": 3, "right_cm": 1.5, "top_cm": 2, "bottom_cm": 2}
  },
  "page_number": {"position": "footer", "show_on_first_page": false, "start": 1},
  "styles": {
    "body": {
      "font_name": "Times New Roman",
      "font_size_pt": 14,
      "alignment": "justify",
      "line_spacing": 1.5,
      "first_line_indent_cm": 1.25
    },
    "heading_1": {"font_size_pt": 16, "alignment": "center"},
    "figure_caption": {"font_size_pt": 12, "alignment": "center"},
    "table_caption": {"alignment": "left"},
    "bibliography": {"first_line_indent_cm": 0},
    "page_number": {"alignment": "right"}
  },
  "tables": {"borders": "grid", "header_fill_color": "#E5E7EB"},
  "figures": {"width_inches": 6, "alignment": "center"}
}
```

Text roles include `body`, `heading_1` through `heading_6`, `list`, `table_header`, `table_cell`, `table_caption`, `figure_caption`, `bibliography`, `page_number`, `toc_entry`, `form`, `formula` and `appendix_label`. Each role supports font name, size in points, `#RRGGBB` color, bold, italic, alignment, line spacing, first-line indent in cm, paragraph spacing in points, `keep_with_next`, `keep_together`, `widow_control` and `page_break_before`.

Partial role overrides retain that role's neutral defaults. Unspecified secondary font and paragraph properties inherit the body style through Word styles. Explicit paragraph bold/italic/alignment/spacing and heading alignment take precedence over the profile. Headings excluded from the TOC retain their heading appearance.

`page` supports A3, A4 and LETTER, portrait/landscape, four margins and header/footer distances in cm. `lists` controls `indent_cm`, `level_indent_cm`, `hanging_cm`, `bullet` and `number_suffix`. `tables.borders` is `grid` or `none`. Figure width precedence is block override, resource override, then profile default; these width settings apply to DOCX.

Profiles contain appearance only. They do not add a title page, chapters or any coursework/thesis structure. The same profile can be referenced by multiple project JSON files within the project root. Unknown keys, invalid values, wrong profile kinds and paths escaping the root are rejected. The previous `formatting` and `theme` fields are no longer accepted.

Metadata supports `title`, `author`, `subject`, `keywords`, `comments` and `category` as DOCX properties.

## Presentation configuration

A minimal `presentation.json`:

```json
{
  "kind": "presentation",
  "title": "Demo",
  "slides": [
    {"type": "title"},
    {"type": "text", "title": "One", "text": "Hello."}
  ]
}
```

Slide types are `title`, `contents`, `text`, `bullets`, `two_column`, `table`, `figure`, `chart`, `metrics`, `steps`, `timeline`, `quote`, `gallery`, `charts`, `composition`, `linked`, `outline`, `sources` and `thanks`. Table and figure slides reference the same typed resources used by documents. Use `template_bindings` with a PPTX base template to place regions into named or numbered placeholders.

Figure slides center the entire image inside the available area while preserving its aspect ratio.

Text roles style the surrounding text and captions; charts retain the colors and options defined in their resources.

### PPTX style profiles

`style_profile` accepts an inline object or a project-relative path such as `styles/presentation.json`. `docgen init --kind presentation` creates and links that file. A profile example:

```json
{
  "kind": "presentation_style",
  "slide_width_inches": 13.333,
  "slide_height_inches": 7.5,
  "font_name": "Arial",
  "background_color": "#F8FAFC",
  "text_color": "#1E293B",
  "title_color": "#0F172A",
  "styles": {
    "title": {"font_size_pt": 28, "alignment": "left"},
    "body": {"font_size_pt": 22},
    "caption": {"font_size_pt": 14}
  },
  "layout": {
    "content": {"x": 0.08, "y": 0.22, "width": 0.84, "height": 0.6}
  }
}
```

Text roles are `title`, `body`, `subtitle`, `bullets`, `column_title`, `table_header`, `table_cell`, `caption`, `cover_title`, `cover_details`, `closing_title` and `closing_subtitle`. Each role supports font name, size in points, color, bold, italic, alignment, line spacing and spacing after paragraphs. Font name and color inherit the profile's font and text/title palette unless explicitly supplied. Partial overrides retain the other role defaults.

Layout boxes use fractions of the slide width and height: `x`, `y`, `width`, `height`. Boxes are `title`, `subtitle`, `content`, `content_with_subtitle`, `caption`, `cover_title`, `cover_details`, `closing_title` and `closing_subtitle`. `column_gap`, `column_title_height` and `column_title_gap` also use slide fractions. Boxes must fit within the slide. Slide dimensions support 1–56 inches; font sizes support 1–4000 pt.

`text_margin_inches` controls padding inside text boxes and table cells. `bullet` sets the list marker. `table_header_fill_color` and `table_cell_fill_color` set cell backgrounds. Table resource column widths are scaled proportionally to the profile's content box. Images fit the content box while preserving aspect ratio. Text and tables still need to be kept short enough to fit their areas; the renderer does not automatically split slides.

## PDF rendering

```bash
docgen doctor
docgen init ./diploma --template vsu/diploma-work@1
docgen build ./diploma --pdf --report --engine auto
docgen check ./diploma --layout --engine libreoffice
docgen build ./diploma --only document --pdf --engine microsoft
```

`docgen doctor` (also `docgen engines list`) shows application paths, the default engine per format and the macOS Automation status. Add `--json` for scripts. Discovery opens no projects or applications. It cannot verify licensing or a successful export. The permission status can be unavailable until the application is running.

- `auto` selects each format independently. It prefers Microsoft Word for DOCX and PowerPoint for PPTX on macOS. It uses LibreOffice when the corresponding app is missing or macOS reports denied, pending or missing consent and LibreOffice is available.
- `microsoft` requires the corresponding desktop applications on macOS. On the first export, allow your terminal or launcher to control Word and PowerPoint. Review permissions under **System Settings → Privacy & Security → Automation**. Sign in to Office and dismiss any first-run dialogs before automated builds.
- `libreoffice` runs a local LibreOffice installation headlessly with an isolated user profile. This is suitable for unattended builds. Set `DOCGEN_SOFFICE` to the executable if it is outside the standard locations.

An explicit `--engine` overrides `DOCGEN_PDF_ENGINE`. If neither is set, `DOCGEN_SOFFICE` selects LibreOffice for existing setups. Otherwise the default is `auto`. This also applies to PDF exports requested by `project.json`. In the export dialog (F8), choose the engine for one build or keep the environment default.

On macOS, each Microsoft application can also ask for permission to write its PDF. In **Grant File Access**, select the dedicated folder offered by docgen and click **Grant Access**. Word uses `~/Library/Caches/docgen/word-pdf` and PowerPoint uses `~/Library/Caches/docgen/powerpoint-pdf`. Docgen removes the temporary PDFs on success and on error. Keep these folders in place to reuse each grant. Using a different launcher or clearing the cache may trigger another prompt.

Docgen renders temporary copies locally. Each target uses the same engine for the full document and its `text_pages` proof. The HTML report records the engine alongside the page count. Once a conversion starts, a failure stops the build and preserves existing outputs. To retry with another engine, choose it explicitly. Use the same engine and fonts for the final export and page checks.

## CLI reference

```text
docgen templates list
docgen doctor [--json]
docgen engines list [--json]
docgen init PATH [--kind document|presentation|project] [--template NAME | --from DIRECTORY]
docgen ui [PATH]
docgen gui [PATH]
docgen validate [PATH] [--json]
docgen inspect [PATH] [--json]
docgen check [PATH] [--layout] [--engine auto|microsoft|libreoffice] [--fix] [--typography] [--json]
docgen preview [PATH] [--json]
docgen build [PATH] [--only document|presentation] [-o OUTPUT] [--pdf] [--engine auto|microsoft|libreoffice] [--html] [--report] [--charts] [--json]
docgen watch [PATH] [--html] [--pdf] [--engine auto|microsoft|libreoffice]
docgen charts list
docgen charts export [PATH] [--format png|svg] [-o DIRECTORY]
docgen schema document|presentation|project|chart|charts
docgen describe block|section|slide|chart NAME
docgen plugins list
docgen mcp --root PATH
docgen --help
docgen --version
python -m docgen ...
```

`validate` resolves the input graph without writing files, including standalone `charts.json` files. `inspect --json` includes resolved project content, `metric_units` and `style_sources`. `check` adds editorial diagnostics and rule checks. `--layout` inspects temporary PDFs for page limits, short text after headings, repeated table headers without a continuation label and missing slide text. A `text_pages` limit triggers another render without figures and tables and can omit section roles via `exclude_roles`.

`--fix` rewrites spacing in JSON paragraphs and list items, including external JSON chapters. Add `--typography` for Russian quotes, dashes, nonbreaking spaces and decimal commas in measurements. Review changes in version control.

`build` validates inputs and allows drafts with unmet editorial requirements. `--report` creates `validation-report.html` and includes page diagnostics when combined with `--pdf`. `preview` writes standalone HTML. `watch` runs until interrupted and tracks referenced inputs. Success returns 0, validation, check or generation errors return 1 and CLI syntax errors return 2.

## Development

Runtime code is in `docgen/`; automated tests are in `tests/`.

```bash
python -m pip install -e '.[dev]'
python -m pytest -q
python -m compileall -q docgen
```

See `AGENTS.md` for architecture, change routing and repository-specific agent guidance.

On macOS with Office installed and Automation enabled, run `DOCGEN_TEST_MICROSOFT=1 python -m pytest -q tests/test_pdf_engines.py -k microsoft_exports` to test both desktop applications. The regular suite exercises the Microsoft adapter with simulated AppleScript results.

## Known limitations

- Word or LibreOffice may need to refresh the TOC field after opening a DOCX.
- OOXML tests cannot guarantee visual layout; inspect formatting changes in an office application.
- HTML previews approximate the Office layout. Page checks depend on the chosen PDF engine, fonts and heading recognition. Slide checks estimate overflow and overlap.
- Markdown, Mermaid and LaTeX support is limited to the documented subsets. Raw HTML rendering is unavailable.
- Word may wrap long tables at additional positions. Set explicit breaks for numbered continuation captions. LibreOffice can ignore vertical alignment of entire Word pages. Prefer cell alignment and row heights for exact forms.
- Rules and structured references assist with review. Verify institution-specific formatting and sources manually.
