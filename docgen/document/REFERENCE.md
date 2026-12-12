# DOCX authoring guide

[Home](../../README.md) · [Русский](REFERENCE.ru.md)

Run `docgen init ./paper`, edit `paper/document.json` and run `docgen build ./paper`. The starter writes `paper/document.docx`. Set `output` to change the file name. Use `metadata` for Word properties such as `title`, `author` and `keywords`.

[Styles](#page-and-text-styles) · [Numbering](#stable-ids-numbering-and-cross-references) · [Pages](#pages-forms-and-contents) · [Tables](#merged-cells-and-continuation-tables) · [Equations](#equations-and-editable-charts) · [Markdown](#markdown-chapters) · [Footnotes](#footnotes) · [Sources](#bibliography) · [Word templates](#existing-word-templates)

## Sections and blocks

List sections in reading order in `sections`. Use `content` for a chapter, `toc` for a table of contents and `bibliography` for cited sources. Each content section takes either a `content` array or a `content_file` path to the same JSON array or a [Markdown chapter](#markdown-chapters).

```json
{"type": "content", "title": "Results", "content_file": "content/results.md", "page_break_before": true}
```

| Block | What to supply |
|---|---|
| `paragraph`, `heading` | `text`. Headings also need a `level` from 1 to 6 |
| `bullet_list`, `numbered_list` | An array of strings in `items`. Each numbered block starts at 1 unless you set `start` |
| `table`, `figure` | A `ref` matching an ID in `resources.tables` or `resources.figures` |
| `form` | Editable [rows and cells](#pages-forms-and-contents) |
| `formula` | An [equation](#equations-and-editable-charts) in `expression` |
| `page_break` | Just the block type |

Use `docgen describe block paragraph` to see options for a block. For document totals, insert `{{count:figures}}`, `{{count:tables}}`, `{{count:formulas}}`, `{{count:references}}` or `{{count:appendices}}` in the text.

## Page and text styles

Edit `styles/document.json` or set `style_profile` directly in your document. The
[default profile](../config/defaults/document.json) shows every role. This shorter
profile changes the body font, headings and table header fill.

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

Omitted properties keep their role defaults. Set a secondary text property to `null` to inherit it from `body`, for example `"heading_1": {"font_size_pt": null}`. Explicit block settings take priority. For a figure, Word uses the first width specified on the block, the resource or the profile.

Use `keep_with_next` to keep a heading with its paragraph, `keep_together` to avoid splitting a paragraph and `widow_control` to avoid isolated lines. In `lists`, set `indent_cm`, `level_indent_cm` and `hanging_cm` for indentation, and `bullet` or `number_suffix` for markers. The starter profile shows the available roles and their defaults.

## Stable IDs, numbering and cross-references

This self-contained project puts a forward reference in an introduction and generates the referenced table in a numbered chapter.

<details>
<summary>Numbering and cross-references · complete document.json</summary>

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

The two placements of `times` receive different labels, **Table 1.1 – First run** and **Table A.1 – Raw data**. IDs are unique across blocks and sections. They may contain letters, digits, underscores, dots and hyphens. An optional `role` identifies meaning for checks and linked presentations. A single unlabelled table or figure placement can also be referenced by its resource ID. Prefer explicit IDs when reusing resources.

- `headings` enables numbering on headings and titled content sections with no role or with `chapter` or `appendix` roles. Set `numbered` on a heading or content section to override this. Numbered child headings require a numbered parent. TOC inclusion is controlled independently by `include_in_toc`.
- Each of `figures`, `tables` and `formulas` accepts `off` (default), `global` or `chapter`. A numbered appendix resets its own object counters. With `single_global: true`, a single object of a given kind outside an appendix receives number 1. An explicit block caption overrides the resource caption.
- Default labels are `Рисунок`, `Таблица` and `Приложение`. The default appendix alphabet is `АБВГДЕЖИКЛМНПРСТУФХЦШЩЭЮЯ`. Override the labels and alphabet together for other languages.
- `{{ref:id}}` inserts a number or appendix letter. Keep wording and punctuation in the surrounding text. References and citations work in paragraph and heading text, lists, titles, form cells, captions and formula explanations. Numbering is recomputed at build time.

## Pages, forms and contents

Enable a header or footer in the style profile to display page numbers. A section's optional `page` starts a physical Word section and supersedes `page_break_before`. The first section configures the initial sheet. Omitting `page` continues the current Word section. Using `page: {}` returns to the profile layout and continues numbering.

<details>
<summary>Forms, page numbers and a landscape sheet · complete document.json</summary>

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

- `show_number: false` hides the number throughout that Word section. Use `start` on a later section to exclude intervening sheets from the count. Available sizes are `A3`, `A4`, `LETTER`. Orientations are `portrait` and `landscape`.
- A section's `page.margins` overrides individual `left_cm`, `right_cm`, `top_cm` and `bottom_cm` values. Its `vertical_alignment` may be `top`, `center` or `bottom`. Some LibreOffice versions ignore vertical page placement during PDF conversion. Use form row heights and vertical cell alignment for precise positioning.
- A form is an editable table with `borders` set to `none` by default. Use `width_cm` for a narrower table, `alignment` for its horizontal position, and `padding_cm` for the cell insets. The optional `widths` are relative column weights. Each row must span the same total number of columns.
- Cells support `text`, `alignment`, `bold`, `italic`, `font_size_pt`, `space_before_pt` and `space_after_pt`. Cell overrides produce reusable Word paragraph styles. Set `column_span` to combine horizontal cells, `signature_line` to draw a bottom edge and `vertical_alignment` to align the text within a cell.
- Use one `row_heights_cm` value per row. Set an entry to `null` to size that row automatically. The default `height_rule` is `at_least`. The alternative `exact` can clip text that exceeds the fixed height.
- In ordinary paragraphs, `{{field:page_count}}` points to the last paragraph's logical page number. `{{field:pages}}` uses Word's NUMPAGES field, which may include implicit blank pages after a page-number restart. HTML shows an ellipsis for both.
- Refresh the table of contents in Word or LibreOffice if page numbers are missing or out of date. Set `include_in_toc` to `false` to hide a heading from the contents while keeping its style.
- Use `title_alignment` on a content section to align only its title. The appendix label retains its own style.

## Merged cells and continuation tables

<details>
<summary>Merged cells and a page break · complete document.json</summary>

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

Merge coordinates count from zero, including the optional header row. The top-left cell holds the value. Supply empty strings in other cells of the merged rectangle. Each span defaults to 1. Regions must be disjoint, fit the table, and remain within the header or body.

On the document block, `rows_per_page` starts a new table on a new page after each batch of data rows. Alternatively set `break_before_rows` to increasing zero-based body indexes, excluding headers. In this example `[2]` places the third data row on a new page. Breaks cannot split a merge. Every fragment repeats the header. Each continuation caption uses the original table's number. Automatic overflow between explicit breaks still follows the office application's layout and can repeat headers without adding continuation captions.

## Equations and editable charts

<details>
<summary>An equation and a chart · complete document.json</summary>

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

Formula blocks and opt-in inline expressions use editable Office Math objects. The default block format is `unicode` for linear input. For fractions, powers and roots install the `math` extra and use, for example, `{"type":"formula","format":"latex","expression":"\\frac{a}{b} = \\sqrt{x^2+y^2}"}`. Inline expressions use `math: "latex"` on the paragraph. This is a subset of LaTeX math, with a 4096-character limit per expression. Macros and external commands are unsupported. The application does not invoke TeX. HTML previews show the expression as text.

Set `native: true` on a figure block for an editable chart with an embedded workbook. This supports `bar`, `horizontal_bar`, `line`, `pie`, `donut`, `grouped_bar`, `stacked_bar` and `scatter`. Native charts follow Office rendering conventions. Use the default PNG output for Matplotlib-specific details. Native charts preserve data, axis titles, palette, value or percentage labels, and the aspect ratio given by `options.figsize`.

## Markdown chapters

Use `content_file` with a local `.md` or `.markdown` file. The following input generates a heading, formatted prose, nested lists, a shared table and a native Office equation.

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

Numbered and bulleted lists support levels 0 through 8. A numbered list resumes after nested items. Keep one paragraph per list item. Pipe tables use plain cell text and respect header alignment markers. Each table becomes a shared resource named `md-<section>-<table>`. Both numbers start at 1. The section count includes all project sections. Reordering sections can change these IDs. Prefer explicit `{{table:id}}` directives for stable IDs.

On separate lines use `{{figure:id}}`, `{{table:id}}` and `{{page_break}}` to insert existing resources and page breaks. Horizontal rules also produce page breaks. Math fences labelled `math` and `latex` require the `math` extra, while `math-unicode` accepts linear expressions directly. Unsupported fenced blocks raise errors. Use a project image resource for pictures.

JSON paragraphs, headings and lists support opt-in `"markup": "markdown"` for inline bold, italics, code and absolute HTTP(S) links. Keep each substitution, citation or reference inside one formatting span. Raw HTML is treated as text. The renderer never fetches a link. The DOCX style profile's `inline` object controls `code_font_name`, `link_color` and `link_underline`.

## Footnotes

Set `footnotes` to an object mapping IDs to text or a path to a JSON file containing that object. Place `{{footnote:id}}` markers in paragraphs and lists outside math expressions. Each occurrence creates a new editable Word footnote. Word manages its visible number. Note text accepts citations and numbered references. Nested notes and page fields in footnotes are unsupported. The HTML preview collects linked notes after the document. Linked presentation text omits footnote markers.

<details>
<summary>A footnote with a citation · complete document.json</summary>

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

## Bibliography

Add a source to `references` and cite it with `{{cite:id}}`. Repeated citations keep their number. Only cited sources appear in the bibliography, even when it precedes the chapters. To format the entry number, set the bibliography section's `prefix` to a string such as `"[{number}] "`. Only `{number}` is supported. Escape literal braces as `{{` and `}}`.

<details>
<summary>Citations grouped by language · complete document.json</summary>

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

This renders `См. [3; 1, с. 45] и [цит. по: 2, с. 12–13].` Unlisted languages follow the explicitly listed groups. By default all used references are in a single group in first-use order. Use `order: "alphabetical"` for case-insensitive sorting by the formatted entry within each group. Override `page_label`, `via_label`, `citation_open`, `citation_close` and `citation_separator` to change inline citations.

Use `"language_groups": [["be", "ru", "uk"], ["en", "de", "fr"]]` to keep first-use or alphabetical order across multiple languages in each group. Choose either `language_order` or `language_groups`. A language can appear only once. An optional HTTP(S) `repository_url` on a source appends the repository address unless already present in the formatted description.

`bibliography_style` accepts an inline object or a path to an external JSON profile. Each optional `templates` entry supplies a format string for one structured reference type. Supply `id`, `type`, all required fields in the appropriate row, and optionally `language`. An unstructured `{"id":"a","text":"Ready-made description."}` is used verbatim.

| Type | Required source fields and available placeholders |
|---|---|
| `book` | `authors`, `title`, `city`, `publisher`, `year`, `pages` |
| `web` | `title`, `url`, `accessed` |
| `article` | `authors`, `title`, `journal`, `year`, `issue`, `pages` |
| `chapter` | `authors`, `title`, `book_title`, `city`, `publisher`, `year`, `pages` |
| `thesis` | `authors`, `title`, `degree`, `institution`, `city`, `year`, `pages` |
| `standard` | `designation`, `title`, `city`, `publisher`, `year`, `pages` |

`authors` is a list of strings joined with `author_separator`. `accessed` uses an ISO date in JSON and appears as `DD.MM.YYYY`. For articles and chapters use a page or range string such as `"21"` or `"21–23"`. Other page counts are positive integers. Format strings accept simple named fields only. Check institutional punctuation and bibliographic conventions before submission.

## Existing Word templates

Set `base_template` to a project-local DOCX with one standalone `{{content}}` body paragraph to insert all sections together. Alternatively use named slots such as `{{content:intro}}`, `{{content:chapter}}` and `{{content:bibliography}}`. Each marker must occupy a separate body paragraph. Existing paragraphs, tables and Word section breaks can appear between slots.

For each project section, specify `template_slot` explicitly or let the loader match its `id`, then `role`, then `type` against the named slots. A single slot can receive several consecutive sections. Place slots in the order of the sections in the JSON file. Missing, surplus, duplicate and reordered markers fail validation. Do not mix named and unnamed markers.

Use `{{author.name}}`, `{{var:author.name}}`, `{{upper:title}}` or `{{metric:average}}` in body paragraphs, tables, headers and footers. If Word splits a variable into several runs, its replacement takes the first run's formatting. Other runs remain intact.

Without an explicit style profile, generated text reuses the template's existing styles and page layout. An explicit profile applies its styles and layout to the generated portion and can affect surrounding paragraphs that use the same Word styles. Supply a separate output path. HTML previews show the generated content only.
