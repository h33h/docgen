# DOCX Authoring Guide

[Home](../../README.md) · **English** · [Русский](REFERENCE.ru.md)

Build editable Word (`.docx`) documents backed by native Word paragraph styles, automatic numbering and cross-references, structured forms, merged continuation tables, Office Math equations, Markdown chapters, footnotes, bibliographies, and reusable Word templates.

```bash
docgen init ./paper
docgen build ./paper
```

Open `paper/document.docx`, edit `paper/document.json`, and rebuild. Set `output` to change the target filename and `metadata` for Word document properties (`title`, `author`, `keywords`).

![Rendered DOCX showcase: numbered headings, merged table, formula, chart, editable signature form, footnotes, and bibliography](../../assets/document-preview.png)

**On this page:**
[Sections & blocks](#sections-and-blocks) · [Page & text styles](#page-and-text-styles) · [Numbering & cross-references](#stable-ids-numbering-and-cross-references) · [Pages, forms & TOC](#pages-forms-and-contents) · [Merged & continuation tables](#merged-cells-and-continuation-tables) · [Equations & editable charts](#equations-and-editable-charts) · [Markdown chapters](#markdown-chapters) · [Footnotes](#footnotes) · [Bibliography](#bibliography) · [Existing Word templates](#existing-word-templates)

---

## Sections and blocks

List sections in reading order inside `sections`:

| Section `type` | Purpose | Key fields |
|---|---|---|
| `content` | Chapter or body section | `title`, optional `id` / `role`, and **exactly one** of `content` (block array) or `content_file` (`.json` or `.md`) |
| `toc` | Word Table of Contents field | Optional `title`, `min_level`, `max_level`, `page_break_before` |
| `list_of_figures`, `list_of_tables`, `list_of_listings` | Word lists of figures, tables, and listings | Optional `title`, `include_in_toc` (`false` default), `page_break_before`; bookmarks captions and builds cached `PAGEREF` entries |
| `glossary` | Abbreviations and glossary list/table | Optional `title`, `entries` (inline `[{term, definition}]` or JSON file path), `sort: "alphabetical" \| "none"`, `layout: "list" \| "table"` |
| `bibliography` | Cited sources list | Optional `title`, `prefix` (e.g. `"[{number}] "`) |

```json
{"type": "content", "title": "Results", "content_file": "content/results.md", "page_break_before": true}
```

### Supported block types

| Block `type` | Required / main fields | Notes |
|---|---|---|
| `paragraph` | `text` | Supports `markup: "markdown"`, `math`, `{{ref:...}}`, `{{pageref:...}}`, `{{cite:...}}`, `{{footnote:...}}` |
| `heading` | `text`, `level` (`1`–`6`) | Optional `numbered`, `include_in_toc`, `alignment` |
| `bullet_list`, `numbered_list` | `items` (list of strings) | Nested levels `0`–`8`; numbered lists support `start` and `format: "decimal" \| "letter"` |
| `blockquote` | `text` | Indented quote with left accent rule, optional `attribution`, `markup`, `math` |
| `callout` | `text` or `content` | Highlighted alert box with `variant` (`"note" \| "tip" \| "important" \| "warning" \| "caution"`), optional `title`, `markup`, `math` |
| `table`, `figure` | `ref` (resource ID) | Matches `resources.tables` or `resources.figures`; tables support `markup`, `math`, `number_columns`, `repeat_column_numbers`, and `note`; figures support `note` |
| `figure_group` | `subfigures` (2+ items) | Multi-column subfigure grid (`columns`, `alphabet`, `caption`, `note`) with shared figure numbering and group/subfigure `{{ref:...}}` targets |
| `code` | `code` or `content_file` | Code listing with optional `language`, `caption`, `line_numbers`, `lines_per_page`, `break_before_lines`, and optional Pygments syntax highlighting |
| `form` | `rows` | Editable grid/borderless layout table with `column_span`, `row_span`, `markup`, `math`, and cell `image` (see [Pages, forms & TOC](#pages-forms-and-contents)) |
| `formula` | `expression` | Editable Office Math object with optional `punctuation`, `explanations_prefix`, `explanations_markup`, `explanations_math` |
| `page_break` | *(type only)* | Inserts an explicit Word page break |

> [!TIP]
> Run `docgen describe block code` (or any block name) to inspect every accepted field. Insert document totals dynamically anywhere in text using `{{count:figures}}`, `{{count:tables}}`, `{{count:formulas}}`, `{{count:listings}}`, `{{count:references}}`, or `{{count:appendices}}` — optionally with pluralization (`{{count:figures|plural:figure,figures}}` for English or 3 forms for Russian/Belarusian/Ukrainian, e.g. `{{count:figures|plural:рисунок,рисунка,рисунков}}`). Root config files also accept `"$schema"` for IDE autocompletion (`docgen schema document -o document.schema.json`).

---

## Page and text styles

Edit `styles/document.json` (or embed `style_profile` directly in `document.json`). See the [default document profile](../config/defaults/document.json) for all semantic roles and neutral defaults.

This concise profile overrides only the body font, level-1 heading, and table header fill:

```json
{
  "kind": "document_style",
  "styles": {
    "body": {"font_name": "Verdana", "font_size_pt": 11},
    "heading_1": {"font_size_pt": 18, "color": "#245B85"}
  },
  "tables": {"header_fill_color": "#E7EFF5"}
}
```

### How style inheritance works

- **Word paragraph styles & localized names:** `docgen` maps roles (`body`, `heading_1`–`heading_6`, `list`, `table_header`, `table_cell`, `table_caption`, `figure`, `figure_caption`, `listing_caption`, `code`, `form`, `formula`, `formula_explanation`, `toc_entry`, `appendix_label`, `bibliography`, `glossary`, `note`, `footnote`, `page_number`, `header`, `footer`, `blockquote`, `blockquote_attribution`, `callout`, `callout_title`) to real Word styles rather than hardcoded inline formatting. Each role supports `all_caps` (OOXML `<w:caps/>` and CSS `text-transform: uppercase`) and either multiplier `line_spacing` or point-based `line_spacing_pt` + `line_spacing_rule: "exact" | "at_least"` (default `"exact"` when `line_spacing_pt` is set; `figure` and `formula` default to single spacing `1` so images and tall equations are never clipped under exact body spacing). Use `style_locale: "en" | "ru"` (default `"en"`) and/or `style_names` on `DocumentStyleProfile` to localize or customize non-built-in Word style names (built-in `Normal` and `Heading 1`–`6` are localized automatically by Word).
- **Headers & footers (`header` / `footer`):** Configure three zones (`left`, `center`, `right`, supporting multi-line `\n` text) with variables (`{{var:...}}`), dynamic fields (`{{field:page}}`, `{{field:page_count}}`), an optional project-local `logo` (`path`, `position`, `width_cm`, `height_cm` with path-safety and image validation), optional per-zone `style` overrides, optional separator line (`border_color`, `border_width_pt`), `show_on_first_page`, a dedicated `first` band for page 1 only (e.g. city/year in a title-page footer when `page_number.show_on_first_page: false`), and `different_odd_even` (with explicit `even` zones or automatic left/right mirroring via `<w:evenAndOddHeaders/>`). Active primary bands cannot occupy the same band as `page_number.position`, except in sections where `page.show_number: false` (or `first` when `page_number.show_on_first_page: false`).
- **Blockquotes, callouts & code blocks:** Configure `blockquote` (`indent_cm`, `border_color`, `border_width_pt`, `background_color`, `padding_cm`), `callout` (`indent_cm`, `border_width_pt`, `padding_cm`, plus per-variant `note`/`tip`/`important`/`warning`/`caution` colors), and `code` (`background_color`, `border_color`, `border_width_pt`, `padding_cm`, `syntax_highlight: true`, `syntax_theme: "light" | "dark" | "monochrome"`).
- **Tables 2.0 (`tables`):** Choose `borders: "grid" | "none" | "booktabs"` (top, header-bottom, and table-bottom rules without vertical grid lines), plus optional `border_color`, `border_width_pt`, `header_fill_color`, `zebra_fill_color`, and `cell_padding_cm`.
- **Partial overrides:** Omitted fields keep their role defaults. Set a secondary role property to `null` (for example `"heading_1": {"font_size_pt": null}`) to inherit from `body`.
- **Priority:** Explicit block settings take priority over resource settings, which take priority over the profile (for example, figure width checks block → resource → profile).
- **Flow control:** Use `keep_with_next` (keep heading glued to next paragraph), `keep_together` (prevent splitting a paragraph across pages), and `widow_control` (avoid single orphan/widow lines).
- **Lists:** Configure `indent_cm`, `level_indent_cm`, `hanging_cm`, `bullet`, `number_format` (`"decimal"` or `"letter"`), `number_suffix`, `letter_alphabet`, `letter_suffix`, and per-level overrides in `levels` (`"0"`–`"8"`) under `lists`.

---

## Stable IDs, numbering and cross-references

Assign a unique `id` (letters, digits, underscores, dots, or hyphens) to any section or block, then insert `{{ref:id}}` in prose. `docgen` recalculates all numbers and appendix letters at build time — including forward references.

In the complete example below, the same table resource (`times`) is placed twice and receives distinct labels: **Table 1.1 – First run** and **Table A.1 – Raw data**.

<details>
<summary><strong>Complete example: numbering &amp; cross-references (document.json)</strong></summary>

```json
{
  "kind": "document",
  "numbering": {
    "headings": true,
    "figures": "chapter",
    "tables": "chapter",
    "formulas": "global",
    "figure_label": "Figure",
    "table_label": "Table",
    "appendix_label": "Appendix",
    "alphabet": "ABCDEFGHIJKLMNOPQRSTUVWXYZ",
    "separator": " – "
  },
  "resources": {
    "tables": [{"id": "times", "headers": ["Method", "ms"], "rows": [["A", "15"]]}]
  },
  "sections": [
    {"type": "toc"},
    {"type": "content", "role": "intro", "title": "Introduction", "content": [
      {"type": "paragraph", "text": "See Table {{ref:first-run}} and Appendix {{ref:details}}."}
    ]},
    {"type": "content", "role": "chapter", "id": "results", "title": "Results", "content": [
      {"type": "heading", "level": 2, "text": "Measurements"},
      {"type": "table", "id": "first-run", "ref": "times", "caption": "First run"}
    ]},
    {"type": "content", "role": "appendix", "id": "details", "title": "Details",
     "title_alignment": "center", "page_break_before": true, "content": [
      {"type": "table", "id": "repeat", "ref": "times", "caption": "Raw data"}
    ]}
  ]
}
```

</details>

### Numbering rules at a glance

| Setting | Accepted values | Behavior |
|---|---|---|
| `numbering.headings` | `true` / `false` | Numbers headings and titled content sections with no role or with `chapter` / `appendix` roles. Override per item via `numbered`. Numbered child headings require a numbered parent |
| `chapter_prefix`, `appendix_in_toc` | `string` (default `""`), `bool` (default `false`) | Prepends `chapter_prefix` (e.g. `"CHAPTER "`) to level-1 chapter headings; `appendix_in_toc: true` includes the appendix label (`Appendix A`) in Word TOC and HTML preview |
| `appendix_status` | Optional string on `content` section (`role: "appendix"`) | Renders a status line (e.g. `"(mandatory)"` or `"(informative)"`) using the `appendix_label` style |
| `figures`, `tables`, `formulas`, `listings` | `"off"` (default), `"global"`, `"chapter"` | Appendices reset their own object counters (`A.1`, `B.1`, ...). Set `single_global: true` to number a lone object outside appendices as `1` |
| Labels & alphabet | `figure_label`, `table_label`, `table_continuation_label`, `listing_label`, `listing_continuation_label`, `appendix_label`, `alphabet`, `subfigure_alphabet`, `subfigure_label_suffix`, `subfigure_ref_separator`, `separator` | Defaults are Russian (`Рисунок`, `Таблица`, `Листинг`, `Приложение`, Cyrillic alphabets). Override them together for English or other languages |
| `{{ref:id}}` & `link_references` | Any section/block ID (or resource ID for a single placement); `numbering.link_references: true` | Inserts only the number or appendix letter — keep words like `"Table "` in surrounding text. With `link_references: true`, renders internal `<w:hyperlink w:anchor="...">` links in DOCX and `<a href="#...">` links in HTML |
| `{{pageref:id}}` | Any section/block ID (or unique resource ID) | Inserts the target's page number via Word bookmark + `PAGEREF` field (preserved in PDF layout export) and an anchor link in HTML; validated before rendering |

> [!TIP]
> Give reused placements explicit block `id` values instead of relying on the resource ID. Use `role` (e.g. `intro`, `chapter`, `appendix`, `finding`) to tag sections and blocks for [quality checks](../checks/REFERENCE.md) and [linked presentations](../presentation/REFERENCE.md#linking-a-deck-to-a-document).

---

## Pages, forms and contents

Control physical Word sections (page size, landscape sheets, custom margins, hidden or restarted page numbers) via a section's `page` object, and build structured title pages or sign-off sheets with `form` blocks.

<details>
<summary><strong>Complete example: forms, page numbering &amp; landscape A3 sheet (document.json)</strong></summary>

```json
{
  "kind": "document",
  "style_profile": {
    "kind": "document_style",
    "page_number": {"position": "footer"},
    "styles": {"form": {"font_size_pt": 12}, "toc_entry": {"line_spacing": 1.5}}
  },
  "sections": [
    {"type": "content", "page": {"show_number": false, "start": 1}, "content": [
      {"type": "form", "widths": [2, 1, 2], "padding_cm": 0.1,
       "row_heights_cm": [2.4, 1.2], "rows": [
        [{"text": "Title", "column_span": 3, "bold": true, "alignment": "center", "vertical_alignment": "center"}],
        [{"text": "Author"}, {"text": "", "signature_line": true}, {"text": "Alex Smith", "alignment": "right"}]
      ]}
    ]},
    {"type": "content", "page": {"show_number": false}, "content": [
      {"type": "form", "borders": "grid", "widths": [1, 3], "rows": [
        [{"text": "Date"}, {"text": "Assignment"}],
        [{"text": ""}, {"text": "Collect results"}]
      ]}
    ]},
    {"type": "content", "page": {"start": 2}, "title": "Abstract", "include_in_toc": false,
     "content": [{"type": "paragraph", "text": "Last page {{field:page_count}}."}]},
    {"type": "toc", "page_break_before": true},
    {"type": "content", "title": "Data", "page": {"size": "A3", "orientation": "landscape"},
     "content": [{"type": "paragraph", "text": "Measurements"}]}
  ]
}
```

</details>

### Page layout & TOC reference

| Task | Configuration |
|---|---|
| Show page numbers | Set `page_number.position` to `"footer"` or `"header"` in `style_profile` |
| Start a new Word section | Add `page: {...}` to a section (supersedes `page_break_before`). Use `page: {}` to restore profile defaults and continue numbering |
| Hide or restart page numbers | Set `page.show_number: false` for that Word section, or `page.start: <N>` on a later section |
| Change size, orientation, margins | `page.size` (`"A3"`, `"A4"`, `"LETTER"`), `page.orientation` (`"portrait"`, `"landscape"`), `page.margins` (`left_cm`, `right_cm`, `top_cm`, `bottom_cm`), `page.header_distance_cm`, `page.footer_distance_cm` |
| Override headers/footers per section | Set `page.header` / `page.footer` on a section (`enabled: false` disables the band for that Word section; omit fields to inherit from `style_profile`; allowed in the same band as `page_number.position` when `page.show_number: false`, e.g. a title-page footer with city and year) |
| Add lists of figures, tables, listings | Insert `{"type": "list_of_figures"}`, `{"type": "list_of_tables"}`, or `{"type": "list_of_listings"}` in `sections` (bookmarks captions and generates cached `PAGEREF` entries) |
| Hide heading from TOC | Set `include_in_toc: false` — preserves full visual styling while setting Word outline level `9` |
| Align a section title only | Set `title_alignment` on the `content` section (appendix labels keep their own style) |
| Insert dynamic page counts | `{{field:page_count}}` (logical page of the last paragraph) or `{{field:pages}}` (Word `NUMPAGES`, may count implicit blank pages). HTML shows `…` |

> [!NOTE]
> Word's Table of Contents and `{{pageref:...}}` are live Word fields. Run `docgen build ./project --update-fields` (or `docgen build ./project --pdf`, or add `"update_fields"` to `Workspace.exports`) with Word or LibreOffice installed to write calculated cached page numbers directly into the `.docx` so they display immediately without updating fields on open. In LibreOffice PDF conversion, page-level `vertical_alignment` (`top` / `center` / `bottom`) may be ignored; prefer explicit `form` `row_heights_cm`, cell `vertical_alignment`, or a title-page `page.footer` for bottom-anchored elements like city/year.

### Structured forms (`form` block)

A `form` renders as an editable Word table with `borders: "none"` by default (`borders: "grid"` draws borders).
- **Table options:** `width_cm`, `alignment`, `padding_cm`, `widths` (relative column weights), `row_heights_cm` (one height per row or `null` for auto), `height_rule` (`"at_least"` default, or `"exact"` which may clip overflowing text), plus default `markup: "markdown"` and `math: "unicode" | "latex"`.
- **Cell options:** `text` (default `""`), `alignment`, `vertical_alignment` (`top` / `center` / `bottom`), `bold`, `italic`, `font_size_pt`, `space_before_pt`, `space_after_pt`, `column_span`, `row_span` (disjoint and rectangular across rows, validated pre-render), `markup`, `math`, `image` (local image path or figure resource ID with optional `image_width_cm` / `image_height_cm`, path-safety and image preflight), and `signature_line: true` (draws a clean bottom signature rule).

---

## Merged cells and continuation tables

Tables support header and body cell merges plus explicit page breaks that repeat headers and insert continuation captions with the original table number.

<details>
<summary><strong>Complete example: merged cells &amp; table page break (document.json)</strong></summary>

```json
{
  "kind": "document",
  "numbering": {"tables": "global", "table_label": "Table", "table_continuation_label": "Continued table"},
  "resources": {"tables": [{
    "id": "results",
    "caption": "Measured times",
    "headers": ["Group", "Time in ms", ""],
    "rows": [["A", "15", "18"], ["", "17", "20"], ["B", "29", "21"]],
    "merges": [
      {"row": 0, "column": 1, "column_span": 2},
      {"row": 1, "column": 0, "row_span": 2}
    ]
  }]},
  "sections": [{"type": "content", "content": [
    {"type": "paragraph", "text": "See Table {{ref:results}}."},
    {"type": "table", "ref": "results", "rows_per_page": 2,
     "column_alignments": ["left", "right", "right"]}
  ]}]
}
```

</details>

- **Inline formatting & dataset formatting (`column_formats`):** Set optional `markup: "markdown"` and/or `math: "unicode" | "latex"` on `TableResource` or override them on `TableBlock`. Headers and cells participate in reading-order resolution for `{{cite:...}}`, `{{ref:...}}`, `{{pageref:...}}`, and `{{footnote:...}}`. On `DatasetTable`, set `column_formats: {"col": {"precision": 2, "comma": true, "space": true, "plus": true, "prefix": "", "suffix": "%"}}` to format numeric columns without altering raw dataset values used by metrics and charts.
- **Publication table styling:** Set `style_profile.tables.borders: "booktabs"` for classic horizontal-only rules (top, below header, bottom), plus `border_color`, `border_width_pt`, `zebra_fill_color`, and `cell_padding_cm` (reflected in DOCX OOXML, HTML CSS, and Tk preview).
- **GOST column numbering & table notes:** Set `number_columns: true` on `TableBlock` to insert a centered `1, 2, 3, ...` row beneath the header; add `repeat_column_numbers: true` to repeat only the column-number row (instead of the full header) after `Продолжение таблицы N` on continuation pages. Add `note` for a note below the table kept attached to the last row (`note` style).
- **Composite figures (`figure_group`):** Group 2+ figure resources in a `columns` grid (e.g. `1×2` or `2×2`) with local subfigure captions (`а)`, `б)`, `в)` or custom `alphabet`), shared figure numbering (`Рисунок 2.1 – ...`), optional `note`, and cross-references to both the group (`{{ref:group}}`) and individual subfigures (`{{ref:sub-a}}`). Single `figure` blocks also accept `note`.
- **Merge coordinates:** Zero-based across the full table **including the header row** (if present). Place the cell text in the top-left cell and supply `""` in covered cells. Spans default to `1`, must be disjoint, and cannot cross between header and body.
- **Explicit multi-page splits:** Use `rows_per_page` (fixed batch size of data rows per page) **or** `break_before_rows` (strictly increasing zero-based body row indexes excluding headers, e.g. `[2]`). Breaks cannot split a merged cell. Every fragment repeats headers and displays `table_continuation_label` with the table's number.
- Automatic page overflow between explicit breaks is handled by Word (which can repeat headers without adding continuation captions — `docgen check --layout` detects this).

---

## Equations and editable charts

Insert native Office Math equations (block or inline) and Excel-backed editable Word charts directly from JSON.

<details>
<summary><strong>Complete example: equation &amp; editable chart (document.json)</strong></summary>

```json
{
  "kind": "document",
  "numbering": {"formulas": "global"},
  "resources": {"figures": [
    {"type": "bar", "id": "durations", "labels": ["A", "B"], "values": [15, 21]}
  ]},
  "sections": [{"type": "content", "content": [
    {"type": "paragraph", "math": "unicode", "text": "Compare \\(x < y\\) with ({{ref:energy}})."},
    {"type": "formula", "id": "energy", "expression": "E = mc²", "explanations": ["m — mass"]},
    {"type": "figure", "native": true, "ref": "durations", "width_inches": 5}
  ]}]
}
```

</details>

### Office Math (`formula` & inline `math`)

| Mode | Usage | Requirements |
|---|---|---|
| Linear Unicode (default) | `{"type": "formula", "expression": "E = mc²"}` or paragraph `"math": "unicode"` with `\\(...\\)` | Built-in |
| LaTeX math subset | `{"type": "formula", "format": "latex", "expression": "\\frac{a}{b} = \\sqrt{x^2+y^2}"}` or paragraph `"math": "latex"` | Install `.[math]` extra (`all` includes it). No TeX binary required |

- LaTeX expressions are limited to 4,096 characters; custom macros and external TeX commands are unsupported. HTML previews render expressions as plain text.
- **Formula punctuation & explanations:** Set `punctuation` (`","`, `"."`, `";"`), `explanations_prefix` (e.g. `"where "` — aligns all explanation symbols vertically via hanging indent and tab stops), `explanations_markup`, and `explanations_math`. Explanations use the `formula_explanation` style and support `{{ref:...}}`, `{{cite:...}}`, and `{{footnote:...}}`.
- **Code listings (`code` block) & syntax highlighting:** Provide inline `code` or a project-local `content_file`, plus optional `language`, `caption`, `line_numbers: true`, and pagination via `lines_per_page` or `break_before_lines`. Styled via `code` and `listing_caption`, and numbered via `numbering.listings`. Set `style_profile.code.syntax_highlight: true` (with `syntax_theme: "light" | "dark" | "monochrome"`, `background_color`, `border_color`) and install `.[highlight]` (`Pygments`, included in `.[all]`) for colored runs in DOCX and `<span>` tokens in HTML — without `Pygments` or for unknown languages, `docgen` falls back deterministically to monochrome plain text.

### Editable charts (`"native": true`) & vector SVG (`"vector": true`)

Set `"native": true` on a `figure` block to embed a native Word chart with an editable spreadsheet workbook instead of a static PNG, or set `"vector": true` (or `chart_style.vector: true`, or point an image figure to a `.svg` file) to embed sanitized SVG (`<asvg:svgBlip>`) with an automatic PNG fallback.
- **Supported native types:** `bar`, `horizontal_bar`, `line`, `multi_line`, `area`, `pie`, `donut`, `grouped_bar`, `stacked_bar`, `combo` (with secondary axis), `scatter`.
- Preserves data, axis labels, `xlim`/`ylim`, gridlines, palette, value/percentage labels (`value_decimals`, `value_suffix`), `legend: "off"`, and aspect ratio from `options.figsize`.
- Omit `"native"` (default PNG, or `"vector": true` for SVG+PNG) for Matplotlib-specific rendering (`reference_lines`, `error_bars`, `bands`, `annotations`, `xscale`/`yscale`) or chart types outside the native set (such as `radar`, `stacked_horizontal_bar`, `stacked_bar_100`, `multi_scatter`, `heatmap`, `waterfall`, `pareto`, `gantt`, `sequence`, `er`, `class`, `state`, or `mermaid`).

---

## Markdown chapters

Point a `content` section's `content_file` to a local `.md` or `.markdown` file to write long prose naturally:

````markdown
## Measurements

**Method A** used *three* trials in `batch-1`. See the [dataset](https://example.org/data).

1. Prepare
   - Calibrate
   - Record settings
2. Measure

| Method | Time |
|:-------|-----:|
| A      |   17 |
| B      |   29 |

```math
\frac{17}{29}
```
````

### Supported Markdown features & directives

| Syntax | Result in DOCX |
|---|---|
| Headings `#`–`######`, bold `**`, italic `*`, strikethrough `~~`, superscript `^`, subscript `~`, inline code `` ` ``, HTTP(S) links | Styled Word headings and inline runs (`run.font.strike`, `superscript`, `subscript`; configured via `style_profile.inline`: `code_font_name`, `link_color`, `link_underline`) |
| Blockquotes (`> ...`) & GitHub alerts (`> [!NOTE]`, `[!TIP]`, `[!IMPORTANT]`, `[!WARNING]`, `[!CAUTION]`) | `blockquote` and `callout` blocks styled via `style_profile.blockquote` / `callout` with full `{{cite}}`, `{{ref}}`, `{{pageref}}`, `{{footnote}}`, and `--typography --fix` support |
| Nested bullet & numbered lists (levels `0`–`8`) | Numbered lists resume properly after nested items (one paragraph per list item) |
| Pipe tables with alignment markers | Shared table resource named `md-<section>-<table>` with `markup: "markdown"` preserving inline formatting (1-based; prefer `{{table:id}}` for stable IDs when reordering sections) |
| Standalone directives `{{figure:id}}`, `{{figure:id\|Caption}}`, `{{table:id}}`, `{{table:id\|Caption}}`, `{{page_break}}` | Inserts project resources (with optional per-placement caption) or page breaks (`---` horizontal rules also create page breaks) |
| Fenced `math` / `latex` or `math-unicode` | Native Office Math block (`math`/`latex` requires `.[math]`) |
| Fenced code blocks (` ```python `, ` ``` `, etc.) | `code` block styled with `style_profile.styles.code` (never executed) |

> [!TIP]
> **Inline Markdown inside JSON:** Add `"markup": "markdown"` to any JSON `paragraph`, `heading`, list, `blockquote`, `callout`, `form`, table resource/block, or formula `explanations_markup` for bold, italic, strikethrough (`~~`), superscript (`^`), subscript (`~`), inline code, and HTTP(S) links. Keep each `{{var}}`, `{{ref:...}}`, or `{{cite:...}}` inside a single formatting span. Raw HTML is treated as plain text and links are never fetched during builds.

---

## Footnotes

Define footnotes in `footnotes` (an inline `{id: text}` object or path to a JSON file) and insert `{{footnote:id}}` inside paragraphs, list items, table cells, or formula explanations (outside math expressions).

<details>
<summary><strong>Complete example: footnote with citation (document.json)</strong></summary>

```json
{
  "kind": "document",
  "footnotes": {"method": "See the original method {{cite:paper@21}}."},
  "bibliography_style": {
    "templates": {"article": "{authors} ({year}). {title}. {journal}, {issue}, {pages}."},
    "author_separator": " & ",
    "page_label": "p. "
  },
  "references": [
    {"id": "paper", "type": "article", "authors": ["A. Baker", "B. Evans"], "title": "Timing",
     "journal": "Measurements", "year": 2024, "issue": "5(20)", "pages": "20–30"}
  ],
  "sections": [
    {"type": "content", "content": [{"type": "paragraph", "text": "Repeated measurements{{footnote:method}}."}]},
    {"type": "bibliography"}
  ]
}
```

</details>

- Each marker creates a real Word footnote numbered automatically by Word.
- Footnote text supports `{{cite:...}}` and `{{ref:...}}`; nested footnotes and page fields inside footnotes are unsupported.
- HTML previews collect linked footnotes at the bottom of the document; linked presentation slides strip footnote markers cleanly.

---

## Bibliography

Add sources to `references` (an inline JSON array, a project-local `.json` file, or an external `.bib` BibTeX, `.ris`, or `.csl.json` file tracked automatically by `docgen watch`), cite them with `{{cite:id}}` (or multi-citations like `{{cite:a;b@45}}` and indirect citations like `{{cite:via:c@12–13}}`), and include a `bibliography` section. You can also convert `.bib`, `.ris`, or `.csl.json` into editable JSON with `docgen import references ./refs.bib -o ./references.json`. Only cited sources appear in the bibliography, and repeated citations reuse the same number.

<details>
<summary><strong>Complete example: language-grouped citations (document.json)</strong></summary>

```json
{
  "kind": "document",
  "bibliography_style": {"order": "appearance", "language_order": ["ru", "en"]},
  "references": [
    {"id": "a", "text": "Ready-made citation.", "language": "en"},
    {"id": "b", "type": "book", "title": "Название", "authors": ["Автор А. А."],
     "city": "Минск", "publisher": "Книга", "year": 2024, "pages": 135, "language": "ru"},
    {"id": "c", "type": "web", "title": "Источник", "url": "https://example.org/study",
     "accessed": "2025-01-21", "language": "ru"}
  ],
  "sections": [
    {"type": "content", "content": [
      {"type": "paragraph", "text": "См. {{cite:a;b@45}} и {{cite:via:c@12–13}}."}
    ]},
    {"type": "bibliography", "title": "Источники"}
  ]
}
```

</details>

That example renders: `См. [3; 1, с. 45] и [цит. по: 2, с. 12–13].`

### Ordering, presets, bilingual locales & formatting (`bibliography_style`)

`bibliography_style` accepts an inline object or path to a JSON profile:
- **International presets (`preset`):** Choose `"gost"`, `"apa7"`, `"ieee"`, `"harvard"`, or `"vancouver"` to populate ready-to-use templates, citation punctuation, `citation_style`, `et_al_label`, and `page_label`. Any explicit fields set in `bibliography_style` override the preset cleanly.
- **Bilingual `locale_overrides`:** Map language codes (e.g. `"ru"`, `"en"`) to `BibliographyLocaleStyle` (`page_label`, `pages_prefix`, `pages_suffix`, `accessed_label`, `volume_label`, `issue_label`, `patent_label`, `ipc_label`, `author_separator`, `max_authors`, `et_al_label`, `date_format`, `templates`) so one document formats Russian entries with `С.`, `с.`, `[и др.]`, `дата обращения:` and English entries with `P.`, `p.`, `et al.`, `accessed:`.
- **Ordering:** `"order": "appearance"` (default, first-use order) or `"alphabetical"` (case-insensitive sort within each language group).
- **Language grouping (choose one):**
  - `language_order`: e.g. `["ru", "en"]` — each language forms its own sequential group.
  - `language_groups`: e.g. `[["be", "ru", "uk"], ["en", "de", "fr"]]` — sorts languages *together* within each group. Unlisted languages follow at the end; each language may appear once.
- **Inline & narrative citations:** Set `citation_style: "numeric"` (default) or `"author_year"` (with automatic `2024a`/`2024b` disambiguation), `sort_citations: true` to sort multi-citations, `collapse_ranges: true` to collapse 3+ consecutive page-less numbers (`{{cite:a;b;c}}` → `[1–3]`, keeping `@45` page locators separate), `max_authors` / `et_al_label` (default `" [и др.]"`), and customize `page_label`, `via_label`, `citation_open`, `citation_close`, and `citation_separator`. Use `{{cite:id|narrative}}` (or `{{cite:id@45|narrative}}`) for narrative in-text citations such as `Smith (2024)` / `Иванов (2024)` in `author_year` mode.
- **Entry prefix:** Set `prefix` on the `bibliography` section (e.g. `"[{number}] "`). Only `{number}` is allowed; escape literal braces as `{{` and `}}`.
- **Custom templates:** Provide `templates` per structured reference type using simple named placeholders from the table below. Optional `repository_url` (HTTP/S) appends the repository URL if not already present.

<details>
<summary><strong>Complete example: publication layout, lists, callout, booktabs &amp; bilingual APA7 (document.json)</strong></summary>

```json
{
  "kind": "document",
  "variables": {"doc_title": "Publication Report"},
  "numbering": {
    "headings": true,
    "tables": "global",
    "listings": "global",
    "table_label": "Table",
    "listing_label": "Listing",
    "link_references": true
  },
  "style_profile": {
    "kind": "document_style",
    "header": {
      "left": "{{var:doc_title}}",
      "right": "Page {{field:page}} of {{field:page_count}}",
      "show_on_first_page": false,
      "border_color": "#CBD5E1"
    },
    "tables": {"borders": "booktabs", "border_color": "#334155", "zebra_fill_color": "#F8FAFC", "cell_padding_cm": 0.12},
    "code": {"background_color": "#F8FAFC", "border_color": "#CBD5E1", "syntax_highlight": true, "syntax_theme": "light"}
  },
  "datasets": {
    "bench": {"columns": ["method", "delta"], "rows": [["Baseline", 12.345], ["Optimized", -4.5]]}
  },
  "resources": {
    "tables": [{
      "id": "perf",
      "dataset": "bench",
      "headers": ["Method", "Delta"],
      "caption": "Performance summary",
      "column_formats": {"delta": {"precision": 1, "plus": true, "suffix": "%"}}
    }]
  },
  "bibliography_style": {
    "preset": "apa7",
    "locale_overrides": {"ru": {"page_label": "с. ", "et_al_label": " и др."}}
  },
  "references": [
    {"id": "smith", "type": "article", "authors": ["J. Smith"], "title": "Fast pipelines", "journal": "Systems",
     "year": 2024, "volume": 12, "issue": "3", "pages": "10–18", "doi": "10.1000/sys.2024", "language": "en"},
    {"id": "ivanov", "type": "book", "authors": ["А. А. Иванов"], "title": "Алгоритмы",
     "city": "Минск", "publisher": "Наука", "year": 2023, "pages": 240, "isbn": "978-5-00000-000-0", "language": "ru"}
  ],
  "sections": [
    {"type": "list_of_tables"},
    {"type": "list_of_listings"},
    {"type": "content", "id": "overview", "title": "Overview", "content": [
      {"type": "paragraph", "markup": "markdown",
       "text": "{{cite:smith|narrative}} compares ~~old~~ O(n^2^) and H~2~O; see Table {{ref:perf-tbl}} on p. {{pageref:perf-tbl}} and {{cite:ivanov@15}}."},
      {"type": "blockquote", "text": "Measure before optimizing.", "attribution": "Engineering maxim"},
      {"type": "callout", "variant": "tip", "title": "Reproducibility",
       "text": "Keep raw CSV numbers untouched and format display cells via column_formats."},
      {"type": "table", "id": "perf-tbl", "ref": "perf"},
      {"type": "code", "id": "snippet", "language": "python", "caption": "Helper", "line_numbers": true,
       "code": "def scale(x):\n    return x * 2\n"}
    ]},
    {"type": "bibliography"}
  ]
}
```

</details>

### Reference types & required fields

An unstructured entry `{"id": "a", "text": "Ready-made description."}` is rendered verbatim. Structured entries require `id`, `type`, and the fields below (plus optional `language`, `repository_url`, and `doi`, as well as optional `volume`, `edition`, `isbn`, `issn` where applicable — all preserved when importing `.bib`, `.ris`, or `.csl.json`):

| `type` | Required fields (and optional bibliographic metadata) |
|---|---|
| `book` | `authors`, `title`, `city`, `publisher`, `year`, `pages` (optional: `volume`, `edition`, `isbn`, `doi`) |
| `web` | `title`, `url`, `accessed` (optional: `authors`, `year`, `site`, `doi`) |
| `article` | `authors`, `title`, `journal`, `year`, `pages`, plus `issue` and/or `volume` (optional: `issn`, `doi`) |
| `conference` | `authors`, `title`, `proceedings`, `city`, `year`, `pages` (optional: `volume`, `isbn`, `issn`, `doi`) |
| `chapter` | `authors`, `title`, `book_title`, `city`, `publisher`, `year`, `pages` (optional: `volume`, `edition`, `isbn`, `doi`) |
| `thesis` | `authors`, `title`, `degree`, `institution`, `city`, `year`, `pages` (optional: `doi`) |
| `standard` | `designation`, `title`, `city`, `publisher`, `year`, `pages` (optional: `edition`, `isbn`, `doi`) |
| `law` | `title`, `kind`, `number`, `adopted`, `source` (optional: `url`, `accessed`, `doi`) |
| `patent` | `authors`, `title`, `number`, `country`, `year` (optional: `ipc`, `doi`) |

> [!NOTE]
> `authors` is a string array joined by `author_separator` (truncated after `max_authors` with `et_al_label`). `accessed` (and ISO `adopted` dates) use ISO format (`"2025-01-21"`) and render according to `date_format` (`DD.MM.YYYY` by default / GOST; `YYYY-MM-DD` in `apa7`/`ieee`/`harvard`/`vancouver` presets, overridable per locale). `pages` is a string range (`"21–23"`) for `article`, `conference`, and `chapter`, and a positive integer for other types. Always review bibliography formatting against your organization's specific guidelines before submission.

---

## Existing Word templates

Reuse an existing corporate or academic `.docx` shell via `base_template` (pointing to a project-local `.docx` and writing to a separate `output` path):

1. **Single insertion point:** Put one standalone paragraph containing `{{content}}` in the template body to insert all sections there.
2. **Multiple named slots:** Instead of `{{content}}`, place standalone paragraphs like `{{content:intro}}`, `{{content:chapter}}`, and `{{content:bibliography}}` in the exact order of your JSON sections (existing paragraphs, tables, and section breaks may appear between slots; do not mix named and unnamed markers).
3. **Slot matching:** Set `template_slot` on each section explicitly, or let `docgen` match automatically by `id` → `role` → `type`. Several consecutive sections can target one slot. Missing, extra, duplicate, or out-of-order markers fail validation.
4. **Template variables:** Use `{{author.name}}`, `{{var:author.name}}`, `{{upper:title}}`, or `{{metric:average}}` in body paragraphs, tables, headers, and footers (if Word splits a placeholder across runs, replacement keeps the first run's formatting).

> [!TIP]
> Omit `style_profile` when you want generated content to inherit your template's built-in Word styles and page margins untouched. Supplying an explicit `style_profile` updates those Word styles for generated content and may also affect surrounding paragraphs sharing the same style names. HTML previews display generated content only.

---

**Next steps:** [Datasets & Charts](../data/REFERENCE.md) · [Link a Presentation to this Document](../presentation/REFERENCE.md#linking-a-deck-to-a-document) · [Rules & Layout Checks](../checks/REFERENCE.md)
