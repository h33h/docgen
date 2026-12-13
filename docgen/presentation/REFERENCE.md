# PPTX Presentation Guide

[Home](../../README.md) · **English** · [Русский](REFERENCE.ru.md)

Generate editable PowerPoint (`.pptx`) decks from strictly typed slide models — with fractional profile-driven layouts, native embedded-workbook charts, multi-slot compositions, KPI/timeline presets, live links to a Word document JSON, and PowerPoint master templates.

```bash
docgen init ./slides --kind presentation
docgen build ./slides
```

Open `slides/presentation.pptx`, edit `slides/presentation.json`, and rebuild. Run `docgen check ./slides` to catch text overflow and overlapping regions before opening PowerPoint.

![Visual showcase of 6 PowerPoint slide types rendered by docgen: metrics, steps, timeline, charts, composition, and quote](../../assets/slides-showcase.png)

**On this page:**
[Choose a slide](#choose-a-slide) · [Fonts & fractional layout](#fonts-and-layout) · [Editable charts & compositions](#editable-charts-and-compositions) · [Metrics, timelines & grids](#metrics-timelines-and-comparison-grids) · [Linking a deck to a document](#linking-a-deck-to-a-document) · [Using an existing deck](#using-an-existing-deck)

---

## Choose a slide

List slides in presentation order inside `slides` (inline array or path to a separate JSON file). Every slide type has a strict schema requiring only its own fields — inspect any type with `docgen describe slide two_column`.

| Purpose | Slide types |
|---|---|
| Opening, section breaks, agenda, references & closing | `title`, `section_divider`, `contents`, `sources`, `thanks` |
| Prose, lists, code, formulas & callouts | `text`, `bullets`, `two_column`, `code`, `formula`, `quote` |
| [Tables, images & charts](../data/REFERENCE.md#resource-bindings) | `table`, `figure`, `chart`, `gallery`, `charts` |
| [KPI cards, processes & roadmaps](#metrics-timelines-and-comparison-grids) | `metrics`, `steps`, `timeline` |
| [Multi-slot custom layouts](#editable-charts-and-compositions) | `composition` |
| [Content synced from a Word document](#linking-a-deck-to-a-document) | `linked`, `outline` |

> [!NOTE]
> - **Nested & numbered lists:** `bullets`, `two_column`, and composition `bullets` accept `"list_style": "bullet" | "numbered"` and items as either plain strings or structured objects `{"text": "...", "level": 0..3}` / nested `"children": [...]`. Each item remains **one paragraph**; insert `\n` inside an item for an internal line break.
> - **Code slides & components:** `{"type": "code", "title": "...", "code": "...", "language": "python", "line_numbers": true, "caption": "..."}` (or `"content_file": "snippets/app.py"` inside project root) highlights syntax lazily via Pygments (with deterministic monospace fallback) and respects `styles.code` plus `code` (`background_color`, `border_color`, `border_width_pt`, `syntax_highlight`, `syntax_theme`).
> - **Tables 2.0:** `table` slides and `table` components support `"markup": "markdown"`, `"math": "unicode" | "latex"` (inline `\(...\)`), `"column_alignments"` (`"left" | "center" | "right"`), `"zebra_fill_color"`, `"highlight_rows"`, and `"highlight_columns"` (indices validated before rendering).
> - **Markdown & OMML:** Set `"markup": "markdown"` on `text`, `bullets`, `two_column`, `quote`, `table`, and composition `text` / `bullets` / `quote` / `table` components for native PPTX runs (**bold**, *italic*, ~~strikethrough~~, ^superscript^, ~subscript~, `code`, safe HTTP(S) hyperlinks) and semantic HTML. Use `section_divider` (`title`, optional `subtitle` and `number`) between major chapters, and `formula` (`expression`, `format: "unicode" | "latex"`, optional `caption` / `explanations`) for native PowerPoint OMML equations.
> - **Slide citations & timing:** When `"source_document"` is linked, slides may contain `{{cite:...}}` tokens resolved in sync with the source bibliography and `{"type": "sources", "from_document": true}`. Every slide also accepts optional `"variant"` (matching a key in `style_profile.variants`), speaker `notes`, and positive integer `duration_seconds` (for timing rules and `docgen build --speech`).
> - Long text is **never split automatically** across extra slides — use `docgen check` to spot overflow early.

---

## Fonts and layout

Edit `styles/presentation.json` (or set `style_profile` inline). See the [default presentation profile](../config/defaults/presentation.json) for every text role and layout box.

![Fractional 0.0–1.0 slide layout coordinates for default regions and custom composition slots](../../assets/slide-layout-grid.png)

This short profile switches to Verdana, left-aligns slide titles in the accent color, and widens the content region:

```json
{
  "kind": "presentation_style",
  "font_name": "Verdana",
  "accent_color": "#245B85",
  "styles": {"title": {"color_role": "accent", "alignment": "left"}},
  "layout": {"content": {"x": 0.08, "width": 0.84}}
}
```

### Style & geometry rules

| Setting | How it works |
|---|---|
| `color_role` vs `color` | `color_role` (`"text"`, `"title"`, or `"accent"`) tracks the profile palette. An explicit hex `color` (e.g. `"#324152"`) overrides it; set `"color": null` to follow the palette again |
| Special title roles | `cover_title` styles the opening `title` slide, `title` styles normal slides, `divider_number` / `divider_title` / `divider_subtitle` style `section_divider`, and `closing_title` styles `thanks` |
| Slide variants (`variants`) | Define named palette overrides in `style_profile.variants` (partial overrides for `background_color`, `text_color`, `title_color`, `accent_color`, `card_fill_color`, `card_border_color`) and select them per slide via `"variant": "dark"` (validated before rendering) |
| Cards | Set `card_fill_color`, `card_border_color`, `card_border_width_pt`, and `card_accent_bar` (neutral off by default) to draw clean rounded/bordered cards behind `metrics`, `steps`, `timeline`, `quote`, and `composition` slots in PPTX, HTML, and Tk |
| Slide chrome (`slide_number`, `footer`, `logo`, `progress_bar`, `section_header`) | Configure `slide_number` (`enabled`, `format: "{number} / {total}"`, `box`, `show_on_first`, `show_on_last`), `footer` (`text`, `box`, ...), `logo` (`path`, `box`, ...), `progress_bar` (`enabled`, `position: "top" \| "bottom"`, `height`, `color`, `track_color`, `show_on_first`, `show_on_last`), and `section_header` (`enabled`, `box`, `show_on_first`, `show_on_last` — automatically inherits the latest `section_divider` title). Style text via `styles.slide_number`, `styles.footer`, and `styles.section_header` |
| Code styling (`styles.code`, `code`) | Configure monospace font/size in `styles.code` and container/highlighting options in `code` (`background_color`, `border_color`, `border_width_pt`, `syntax_highlight`, `syntax_theme`) |
| Fractional boxes (`layout`) | `x`, `y`, `width`, `height` are fractions (`0.0`–`1.0`) of slide width and height and must stay inside the slide. Set `content_with_subtitle` for slides with a subtitle and `column_gap` between columns |
| Partial overrides | Overriding one property on a role or box preserves all other defaults for that role or box |
| Dimensions & padding | `slide_width_inches` / `slide_height_inches` (`1`–`56` in), font sizes (`1`–`4000` pt), `text_margin_inches`, `bullet`, `table_header_fill_color`, `table_cell_fill_color` |
| Media & tables | Images fit centered while preserving aspect ratio (supports PNG, JPEG, and sanitized `.svg` with `<asvg:svgBlip>` + PNG fallback); table column widths scale to the box; [merged table cells](../document/REFERENCE.md#merged-cells-and-continuation-tables), `column_alignments`, `zebra_fill_color`, and row/column highlights are preserved in both PPTX and HTML |

---

## Editable charts and compositions

Combine native PowerPoint charts (editable via embedded Excel workbooks) with bullets, KPIs, tables, or commentary using `composition` slides.

<details>
<summary><strong>Complete example: chart &amp; commentary composition (presentation.json)</strong></summary>

```json
{
  "kind": "presentation",
  "title": "Processing time",
  "resources": {
    "figures": [
      {
        "type": "bar", "id": "time", "title": "Seconds",
        "labels": ["Before", "After"], "values": [120, 80],
        "colors": ["#65758A", "#007562"]
      }
    ]
  },
  "slides": [
    {"type": "title", "notes": "Introduce the test environment.", "duration_seconds": 25},
    {
      "type": "composition", "title": "Processing took 40 seconds less",
      "layout": "two-columns",
      "components": [
        {"type": "chart", "slot": "left", "ref": "time"},
        {"type": "bullets", "slot": "right", "items": ["Same input", "Same machine"]}
      ]
    }
  ]
}
```

</details>

### Native charts vs. rendered figures

| Slide / component | Output in PPTX | Best for |
|---|---|---|
| `{"type": "chart", "ref": "time"}` | Native PowerPoint chart + embedded workbook | `bar`, `horizontal_bar`, `grouped_bar`, `stacked_bar`, `line`, `multi_line`, `area`, `combo` (with secondary axis), `scatter`, `pie`, `donut` — editable in PowerPoint, supports `xlim`/`ylim`, axis titles, gridlines, `value_decimals`, `value_suffix`, and `legend: "off"` |
| `{"type": "figure", "ref": "time", "vector": true}` | High-DPI Matplotlib PNG (or native vector `<asvg:svgBlip>` + PNG fallback when `"vector": true` or `chart_style.vector: true`) | Exact visual parity with Word, Matplotlib-specific options (`reference_lines`, `error_bars`, `bands`, `annotations`, `xscale`/`yscale`), and all chart & Mermaid 2.0 types (`radar`, `stacked_horizontal_bar`, `stacked_bar_100`, `multi_scatter`, `heatmap`, `waterfall`, `pareto`, `gantt`, `sequence`, `er`, `class`, `state`, `mermaid`, etc.) |

### Built-in and custom composition layouts

- **Built-in layouts:** `"single"` (slot: `content`) and `"two-columns"` (slots: `left`, `right`). Each slot may be used at most once.
- **Supported components:** `text` (optional `role`: `body`, `column_title`, `subtitle`, or `caption`, and optional `markup: "markdown"`), `bullets` (`list_style`, nested items, optional `markup: "markdown"`), `code` (`code` or `content_file`, `language`, `line_numbers`, `caption`), `formula` (`expression`, `format`, optional `caption`), `figure` (optional `vector: true`), `chart`, `table` (`markup`, `math`, `column_alignments`, `zebra_fill_color`, `highlight_rows`/`highlight_columns`), `metric`, `step`, and `quote` (optional `markup: "markdown"`).
- **Custom layouts:** Define named fractional grids in `style_profile.layout.compositions` and reference them via `"layout": "wide-plot"`:

```json
{
  "kind": "presentation_style",
  "layout": {
    "compositions": {
      "wide-plot": {
        "plot": {"x": 0.06, "y": 0.22, "width": 0.54, "height": 0.62},
        "summary": {"x": 0.64, "y": 0.22, "width": 0.30, "height": 0.62}
      }
    }
  }
}
```

---

## Metrics, timelines and comparison grids

Build structured executive slides with consistent spacing and palette alignment. Any literal string can be replaced with `{{metric:name}}` or `{{variable}}`.

<details>
<summary><strong>Complete example: all 6 visual slide types shown at the top of this page (presentation.json)</strong></summary>

```json
{
  "kind": "presentation",
  "title": "Pilot",
  "resources": {
    "figures": [
      {"id": "time", "type": "bar", "labels": ["Before", "After"], "values": [102, 60]},
      {"id": "rate", "type": "line", "labels": ["Week 1", "Week 2", "Week 3"], "values": [40, 60, 82]}
    ]
  },
  "style_profile": {
    "kind": "presentation_style",
    "accent_color": "#0E7774",
    "styles": {"metric_value": {"font_size_pt": 34}, "title": {"alignment": "left"}},
    "layout": {"presets": {"gap_x": 0.04, "media_columns": 2}}
  },
  "slides": [
    {"type": "metrics", "title": "Pilot results", "items": [
      {"value": "60 ms", "label": "Response time", "detail": "Previously 102 ms"},
      {"value": "82%", "label": "Completion"},
      {"value": 3, "label": "Weeks"}
    ]},
    {"type": "steps", "title": "Study design", "items": [
      {"title": "Measure", "detail": "Collect a baseline"},
      {"title": "Adjust", "detail": "Cache repeated requests"},
      {"title": "Compare", "detail": "Repeat the same test"}
    ]},
    {"type": "timeline", "title": "Schedule", "items": [
      {"label": "May", "title": "Pilot"},
      {"label": "July", "title": "Launch"}
    ]},
    {"type": "charts", "title": "Pilot results", "items": [
      {"ref": "time", "caption": "Response time in ms"},
      {"ref": "rate", "caption": "Completion in percent"}
    ]},
    {"type": "composition", "title": "Completion", "components": [
      {"type": "metric", "slot": "left", "value": "82%", "label": "Completion"},
      {"type": "chart", "slot": "right", "ref": "rate"}
    ]},
    {"type": "quote", "text": "“The new page loaded quickly.”", "attribution": "Pilot participant"}
  ]
}
```

</details>

| Slide type | Item fields | Default grid / notes |
|---|---|---|
| `metrics` | `value` (number or string), `label`, optional `detail` | `metrics_columns: 3` |
| `steps` | `title`, optional `detail` (auto-numbered `01`, `02`, ...) | `steps_columns: 4` (in a `composition`, the `step` component uses an explicit `label`) |
| `timeline` | `label` (date/phase), `title`, optional `detail` | `steps_columns: 4` |
| `gallery` | `ref` (image or chart), optional `caption` | `media_columns: 2`; preserves image aspect ratios |
| `charts` | `ref`, optional `caption`, optional `"native": false` for static PNG | `media_columns: 2`; omitting `caption` uses figure caption/title, `""` hides it |
| `quote` | `text` (verbatim, including quotation marks), optional `attribution` | Centered full-slide layout |

- **Customizing preset grids:** Override `columns` on any grid slide, or configure `metrics_columns`, `steps_columns`, `media_columns`, `gap_x`, `gap_y`, and `caption_height` under `layout.presets` (in fractions of slide size).
- **Sub-cell boxes & typography:** Style `metric_value`, `metric_label`, `metric_detail`, `step_label`, `step_title`, `step_detail`, `quote`, and `attribution` under `styles`, and adjust their cell-relative boxes (plus `step_rule`) under `layout.presets`. `accent_color` drives step rules and default accent roles.

---

## Linking a deck to a document

Set `"source_document": "document.json"` in `presentation.json` to pull resolved prose, lists, tables, figures, and metrics directly from a Word document JSON — **no prior `.docx` build (or even `python-docx`) is required**.

```mermaid
flowchart LR
    subgraph D["document.json"]
      B1["bullet_list<br/>id: 'goals'"]
      B2["paragraph<br/>role: 'result'"]
      R1["resources &amp; metrics"]
    end
    subgraph P["presentation.json"]
      S1["linked<br/>source: 'goals'"]
      S2["outline<br/>roles: ['result']"]
      S3["Shared tables,<br/>charts &amp; metrics"]
    end
    B1 --> S1
    B2 --> S2
    R1 -. "inherited if omitted" .-> S3
```

**1. Tag elements in `document.json` with stable `id` or `role` values:**

```json
{
  "kind": "document",
  "sections": [
    {"type": "content", "title": "Research", "content": [
      {"type": "bullet_list", "id": "goals", "items": ["Measure", "Compare"]},
      {"type": "paragraph", "role": "result", "text": "Processing took 80 seconds."}
    ]}
  ]
}
```

**2. Reference them in `presentation.json`:**

```json
{
  "kind": "presentation",
  "title": "Research summary",
  "source_document": "document.json",
  "slides": [
    {"type": "title"},
    {"type": "linked", "source": "goals", "title": "Objectives"},
    {"type": "outline", "roles": ["result"]},
    {"type": "thanks"}
  ]
}
```

### Linking modes

| Syntax | Behavior |
|---|---|
| `{"type": "linked", "source": "<id>"}` | Converts a paragraph → text slide, list → bullets (or numbered list), code block → `code` slide, heading → title, formula → formula slide, figure/table → media slide, or section → bulleted summary. Explicit `title` overrides the inferred title |
| `{"type": "bullets", "source": "document.<id>"}` (or `text`) | Binds a typed slide directly to a compatible document block instead of repeating `text` / `items` |
| `{"type": "outline", "roles": ["result"]}` | Expands all elements matching the listed roles in reading order (omitting `roles` includes all supported elements with an ID or role — avoid tagging both a section and its child blocks to prevent duplication) |
| `{"type": "contents", "from_document": true}` | Populates the agenda automatically from level-1 headings in `source_document` |
| `{"type": "sources", "from_document": true}` | Populates the sources slide automatically from cited bibliography entries in `source_document` and slide `{{cite:...}}` references |

> [!TIP]
> If `presentation.json` omits `resources`, it automatically inherits the resource catalog from `source_document`.

---

## Using an existing deck

Point `base_template` to a project-local `.pptx` file and choose a distinct `output` path:

- **Inspecting a template beforehand:** Run `docgen inspect-template ./template.pptx --json` to list every slide layout, its index, and each placeholder's `idx`, `name`, `type`, and fractional `SlideBox` ready to copy into `template_bindings`. (For Word templates, `docgen inspect-template ./template.docx` lists paragraph/table styles and ordered `{{content}}` / `{{content:...}}` markers.)
- **Master preservation:** Existing slides in the base deck are kept and generated slides are appended (remove sample slides from a template copy if you only want its masters/layouts). Slide dimensions and background come from the base template.
- **Selecting layouts (`template_layout`):** Set `template_layout` on a slide to the unique PowerPoint layout name; matching title/body placeholders receive content, falling back to profile boxes.
- **Explicit placeholder bindings (`template_bindings`):** Map region names to a placeholder's XML index (`p:ph/@idx`) or exact layout placeholder name:

```json
{
  "type": "composition",
  "title": "Results",
  "template_layout": "Two Content",
  "template_bindings": {"left": 1, "right": "Content Placeholder 3"},
  "components": [
    {"type": "chart", "slot": "left", "ref": "time"},
    {"type": "text", "slot": "right", "text": "Response time fell by 42 ms."}
  ]
}
```

### Binding rules & layout verification

- **Region paths:** Use field names (`title`, `text`, `items`, `ref`, `caption`, `lines`, `left_title`), slot names or `components.0` for single-region composition items, and zero-based dotted paths (`components.1.label`, `items.0.value`, `items.1.ref`) for nested regions or preset grids.
- **Strict preflight:** Each placeholder can be bound at most once; missing, ambiguous, or incompatible bindings fail validation before writing. Object placeholders accept text, images, charts, or tables; picture placeholders fit the entire image without cropping.
- **Overflow checks:** `docgen check` inspects all resolved regions (including bound placeholders) for overlaps and estimates wrapped text height using installed font metrics. Install presentation fonts locally and verify master graphics / existing template slides in PowerPoint (HTML previews show generated slides only).

---

**Next steps:** [Datasets & Charts](../data/REFERENCE.md) · [Validation & Layout Checks](../checks/REFERENCE.md) · [Custom Slide Types via SDK](../interfaces/SDK.md)
