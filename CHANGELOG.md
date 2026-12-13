# Changelog

## [1.3.0](https://github.com/h33h/docgen/releases/tag/v1.3.0) · 2026-12-13

Multi-target project workspaces for complete defense/publication kits, defense speech generation, richer PPTX authoring & Office template inspection, automatic long-table break computation, Windows Microsoft Office COM PDF export, and MCP 2.0.

### Highlights

- **Multi-target `project.json` workspaces** — Extended `Workspace` with optional `targets: dict[Key, Path]` (e.g. `thesis`, `slides`, `handout`, `abstract`) alongside backwards-compatible `document`/`presentation` manifests. Updated `load_targets`, CLI `--only` (accepts target names or `document`/`presentation`), `inspect`, `watch` (rebuilds only affected targets), HTML reports, TUI/Tk editors, and MCP. Enabled `source_document` inheritance on secondary `document` targets as well as presentations (inheriting `variables`, `datasets`, `metrics`, `units`, `resources`, and `references` with cycle detection and cross-target output/path collision checks).
- **Defense speech export (`--speech` / `"speech"`)** — Added editable `.docx` and HTML speech generation from `PresentationConfig` via `docgen build --speech`, `docgen preview --speech`, or `Workspace.exports: ["speech"]`. Outputs total slide count and cumulative presentation duration in the header, per-slide headings with timing intervals from `duration_seconds` (e.g. `Слайд 3 · 01:15–02:00`), and speaker `notes` styled with the linked `DocumentStyleProfile` (or neutral defaults) via lazy `python-docx` import. Added `RuleSet.require_slide_notes` to warn in `docgen check` when slides lack speaker notes.
- **PPTX authoring enhancements & Office template inspection** — Added `markup: "markdown"` to `TextSlide`, `BulletsSlide`, `TwoColumnSlide`, `TextComponent`, `BulletsComponent`, and `QuoteSlide`/`QuoteComponent` with native run rendering (bold, italic, inline code, safe hyperlinks, single-paragraph bullets with soft breaks), span-aware overflow checks, and HTML preview. Extended `PresentationStyleProfile` with `slide_number`, `footer`, and `logo` (with project-root enforcement and image preflight) plus neutral defaults. Added `section_divider` slides, `from_document: true` on `ContentsSlide` (level-1 headings) and `SourcesSlide` (cited bibliography), native PowerPoint OMML `formula` slides and components (`unicode`/`latex`), and `docgen inspect-template <path.docx|pptx> [--json]` to inspect PPTX layouts/placeholders and DOCX styles/`{{content}}` markers.
- **Automatic table break solver (`--fix-tables`)** — Added `docgen check --layout --fix-tables` to detect `table_continuation` issues after PDF pagination, iteratively compute minimal valid `break_before_rows` without splitting vertical cell `merges`, and atomically update inline or external JSON sources via `save_candidate` with full project revalidation.
- **Microsoft Office PDF engine on Windows** — Extended `docgen/pdf/microsoft.py` for `sys.platform == "win32"` using PowerShell COM automation (`Word.Application` and `PowerPoint.Application`) with explicit `try/finally` cleanup, timeouts, private temporary copies, atomic output replacement, and registry/standard-path discovery in `docgen doctor` without launching Office applications.
- **AI / MCP 2.0 & template plugin improvements** — Added `describe_component(category, name)` (compact per-type schema with pruned `$defs`), revision-checked `read_config_field` / `edit_config_field` for `variables`, `datasets`, `metrics`, `units`, `footnotes`, `style_profile`, and `rules` (including nested key paths and external JSON files), transactional multi-file `batch_edit(operations, path, revisions)` using `staged_outputs`, `check_document(path, layout, typography, engine)`, and `render_preview_pages(path, target, pages, ...)` with explicit page limits and `--root` protection. Enhanced `docgen.templates` entry points with optional descriptions and MCP support.

## [1.2.0](https://github.com/h33h/docgen/releases/tag/v1.2.0) · 2026-12-13

Bibliography 2.0, GOST-grade tables and composite figures, glossary & abbreviation checking, pluralized counters and metric formatters, stricter editorial checks, and research charts with offline Mermaid sequence/ER diagrams.

### Highlights

- **Bibliography 2.0 & external reference importers** — Directly attach `.bib` (BibTeX), `.ris`, or `.csl.json` (CSL-JSON) files in `references` (with project-root confinement and `watch` dependency tracking), or convert them into editable JSON with `docgen import references <input> -o <output.json>`. Added structured source types `conference`, `law`, and `patent`, and extended `web` with optional `authors`, `year`, and `site`. Extended `BibliographyStyle` with `sort_citations`, `collapse_ranges` (collapsing `{{cite:a;b;c}}` to `[1–3]` while preserving page locators `@45`), `max_authors` / `et_al_label`, and `citation_style: "numeric" | "author_year"`.
- **GOST tables & composite figures (`figure_group`)** — Extended `TableBlock` with `number_columns` (`1, 2, 3, ...` column-number row), `repeat_column_numbers` (repeating only the column-number row on continuation pages instead of the full header, with merge index alignment), and `note` (kept with the table via `keep_with_next` and styled via `note`). Added `FigureGroupBlock` (`type: "figure_group"`) for multi-column subfigure grids with customizable subfigure alphabets, shared numbering, group (`{{ref:group}}`) and per-subfigure (`{{ref:sub-a}}`) cross-references, `note` on `FigureBlock` and `FigureGroupBlock`, DOCX/HTML/Tk rendering, and full `mentions_before` / `require_figure_captions` support.
- **Glossary section & abbreviation checks** — Added `GlossarySection` (`type: "glossary"`) with inline or external JSON `entries`, `sort` (`"alphabetical"` / `"none"`), and `layout` (`"list"` / `"table"`) in DOCX, HTML, and Tk previews, plus `glossary` text style. Added `check_abbreviations` and `ignore_abbreviations` in `RuleSet` to detect uppercase abbreviations neither listed in `glossary` nor expanded at first mention.
- **Counter pluralization & safe metric formatters** — Added `{{count:figures|plural:...}}` supporting 2-form (English) and 3-form (Russian/Belarusian/Ukrainian) plural rules with strict argument validation. Extended `{{metric:...}}` modifiers with decimal precision (`.Nf`), decimal comma (`comma`), non-breaking space thousands separator (`space` — `\u00a0`), and explicit plus (`+`), combinable safely (e.g. `{{metric:delta|+comma:.1f}}`) while keeping backwards compatibility with `{{metric:x|comma}}`.
- **Expanded quality rules** — Added `headings.min_subsections` (flags sections subdivided into fewer than N subsections) and `headings.forbid_consecutive` (flags adjacent headings without intervening content), plus `RuleSet.forbid_unused` (`["references", "tables", "figures", "footnotes"]`) to report unused sources, resources, and footnotes as errors.
- **Research charts & offline Mermaid sequence/ER diagrams** — Added `multi_line` (Matplotlib PNG/SVG + native editable DOCX and PPTX charts) and `combo` (bars + line with optional `secondary_ylabel` / `secondary_ylim` secondary Y axis). Extended `ChartOptions` with `reference_lines` (horizontal/vertical lines with labels and styles) and `error_bars` (validated pre-render for `bar`, `grouped_bar`, `line`, `multi_line`). Extended the pure-Python offline Mermaid parser and Matplotlib renderers with `sequenceDiagram` and `erDiagram` support without Node.js or a browser.

## [1.1.0](https://github.com/h33h/docgen/releases/tag/v1.1.0) · 2026-12-13

Universal authoring primitives for academic papers, theses, and technical reports without manual `.docx` post-editing.

### Highlights

- **Inline formatting, citations, footnotes, and math in table cells** — `TableResource` and `TableBlock` now accept optional `markup: "markdown"` and `math: "unicode" | "latex"` (with block-level inheritance/override and pre-render validation). Table headers and cells participate in reading-order traversal for `{{cite:...}}`, `{{ref:...}}`, and `{{footnote:...}}`, render natively in DOCX and HTML previews while keeping styles and alignments, and Markdown pipe tables preserve inline markup instead of flattening to plain text.
- **Code / listing blocks (`code`)** — Added `CodeBlock` with inline `code` or project-local `content_file`, `language`, `caption`, `line_numbers`, `lines_per_page`, and `break_before_lines`. Added listing numbering (`numbering.listings`, `listing_label`, `listing_continuation_label`), `{{count:listings}}`, `require_mentions`/`mentions_before` and `limits` (`listings`) support, `code` and `listing_caption` styles, DOCX/HTML rendering, and standard Markdown fenced code blocks.
- **Formatted formula explanations** — Extended `FormulaBlock` with `punctuation` (`","`, `"."`, `";"`), `explanations_prefix`, `explanations_markup`, and `explanations_math`, plus the `formula_explanation` style. First explanation lines align with hanging indent and tab stops (CSS Grid in HTML) so every symbol aligns vertically, and all explanation lines support inline Markdown, math, references, citations, and footnotes.
- **Flexible lists and punctuation rules** — Extended `DocumentListStyle` with `number_format` (`"decimal"` / `"letter"`), custom `letter_alphabet`, `letter_suffix`, and per-level `levels` (`0`–`8`), plus `NumberedListBlock.format` override. Added optional `list_punctuation` rule in `RuleSet` to validate lowercase starts, `;` on non-final items, and `.` on final items (with nested list awareness).
- **Headings, appendices, and TOC improvements** — Added `all_caps` (`<w:caps/>` in OOXML and `text-transform: uppercase` in HTML) on `DocumentTextStyle`, `chapter_prefix` and `appendix_in_toc` (Word `TC` field + `\f` switch, cached TOC entries, and HTML preview) on `DocumentNumbering`, and `appendix_status` on `ContentSection` (validated for `role == "appendix"`).
- **Extended `--typography --fix` for non-breaking spaces and Markdown** — Automatically inserts `\u00a0` for initials (`А. А. Иванов`), abbreviations (`рис.`, `табл.`, `с.`, `г.`, `гг.`, `т. е.`, `т. д.`, `и др.`), `№`, and `§` while protecting placeholders, inline math, code, and URLs; safely rewrites linked `.md` files without altering fenced code/math blocks, headings, tables, or URLs.
- **IDE `$schema` support and atomic schema export** — Allowed optional `"$schema"` on root configuration contracts (`ProjectBase`, `Workspace`, `ChartsConfig`, `DocumentStyleProfile`, `PresentationStyleProfile`, `RuleSet`) while keeping `extra="forbid"` strict everywhere, and added `docgen schema <kind> -o <path>` (including `document_style`, `presentation_style`, and `rules`).

## [1.0.0](https://github.com/h33h/docgen/releases/tag/v1.0.0) · 2026-12-12

First stable release under the MIT license. Requires Python 3.10 or later.

### Highlights since 1.0.0rc1

- **Generic starters and editable style profiles** — Built-in starters are now `document`, `presentation`, and `research`, each with editable JSON profiles under `styles/` (including `styles/charts.json` for chart palettes and DPI). Reuse any local starter with `docgen init ./new --from ./starter`. Slide text roles can follow palette colors via `color_role`, and new paired projects write `output/slides.pptx`.
- **Restructured English and Russian documentation** — Consistent guides across `README.md`, `README.ru.md`, and `docgen/*/*.md` (including a dedicated validation/rules guide and rendered visual examples in `assets/`).
- **CLI and packaging improvements** — Fixed `docgen-charts --version` and `--help`, `docgen validate` on standalone `charts.json` directories, `docgen describe chart` / `docgen schema chart` for `mermaid` and `auto`, `docgen inspect` on symlinked or `..` dependency paths, `MANIFEST.in` source archive completeness (`assets/` and `LICENSE`), and clearer error messages when optional Office or Tk extras are missing.
- **Validation, checks, and watcher hardening** — Enforced pre-render bounds on paragraph spacing, DOCX core metadata length, JSON `NaN`/`Infinity`, form cell padding, and extreme chart data/ranges; prevented `--typography --fix` quote corruption across placeholders/Markdown/multiline math; stopped `docgen watch` from looping on persistent errors; tightened `staged_outputs` duplicate detection and rollback; fixed macOS Automation `AECreateDesc` 16-bit return typing; and sanitized host paths in MCP `check_document`.
- **Office generator fixes** — Loaded PPTX `base_template` via bytes only; fixed native PPTX scatter connecting lines and integer suffix formatting (`General"%"`); added DOCX native chart axis limits and number formats; handled DOCX templates without `Table Grid`/`Normal Table` styles and `exclude_roles` section breaks; fixed `show_on_first_page` with section overrides; prevented double variable interpolation on inherited linked resources; and closed password-only credential URL bypasses in Markdown links.

## [1.0.0rc1](https://github.com/h33h/docgen/releases/tag/v1.0.0-rc.1) · 2026-12-12

First public release candidate. Requires Python 3.10 or later.

### New

- Build a Word document and its PowerPoint deck from a shared project or use each generator independently.
- Share data, references and calculated values across outputs.
- Edit content in the terminal or desktop interface. Use the CLI or local MCP server for automation.
- Export charts, HTML previews, validation reports and PDFs. Use `docgen doctor` to check for LibreOffice or Microsoft Office on macOS.
- Extend the generators through the component SDK. Install the full package or separate core, charts, document and presentation wheels.

### Migrating from the initial checkout

- Set `kind` on each configuration. Move `formatting` and `theme` settings to the appropriate `style_profile`. Check each typed slide against `docgen schema presentation`.
- Install the `all` extra to use both Office formats. The base install provides the shared CLI and charts.

### Known limitations

- Pagination depends on the rendering application and installed fonts. Refresh the table of contents after manually editing a document.
