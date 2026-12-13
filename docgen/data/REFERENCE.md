# Datasets, Metrics & Charts

[Home](../../README.md) · **English** · [Русский](REFERENCE.ru.md)

Load structured data from inline JSON, CSV, JSON, or Excel, compute unit-checked metrics, and render 17+ chart types or offline Mermaid diagrams (flowcharts, sequence, ER) — shared identically across Word documents, PowerPoint decks, and standalone chart projects.

**On this page:**
[Quick example](#quick-example) · [Input data](#input-data) · [Metrics & units](#metrics) · [Chart types & bindings](#resource-bindings) · [Chart appearance](#chart-appearance) · [Mermaid flowcharts](#mermaid-flowcharts) · [Batch export](#batch-export)

---

## Quick example

Save this standalone chart project as `charts.json` and run `docgen charts export charts.json --format svg`. Open `output/charts/chart-001.svg` to see the grouped bar chart with the calculated percentage change (`-37.8%`) automatically placed in its title.

```json
{
  "kind": "charts",
  "output": "output/charts",
  "datasets": {
    "results": {
      "columns": ["method", "before", "after"],
      "rows": [["A", 120, 80], ["B", 150, 90], ["C", 180, 110]]
    }
  },
  "units": {"results.before": "ms", "results.after": "ms"},
  "metrics": {
    "before": {"operation": "mean", "source": "results.before"},
    "after": {"operation": "mean", "source": "results.after", "round": 2},
    "change": {"operation": "percent_change", "source": "before", "other": "after", "round": 1}
  },
  "chart_style": {
    "palette": ["#1B587C", "#1B967A"],
    "font_size_pt": 12,
    "figsize": [8, 4.5],
    "dpi": 200
  },
  "resources": {
    "tables": [{"id": "results-table", "dataset": "results"}],
    "figures": [
      {
        "type": "grouped_bar",
        "id": "performance",
        "dataset": "results",
        "labels": "method",
        "series": {"Before": "before", "After": "after"},
        "title": "Mean change {{metric:change}}%",
        "options": {"ylabel": "Time, ms", "grid": true, "value_suffix": " ms"}
      }
    ]
  }
}
```

> [!TIP]
> **Reuse in DOCX and PPTX:** Copy `datasets`, `metrics`, `units`, `resources`, `variables`, and `chart_style` directly into `document.json` or `presentation.json` (each accepts either an inline object or a path to a JSON file). All nested file paths resolve from the root configuration directory and must stay inside it.

---

## Input data

Each named entry under `datasets` must form a non-empty rectangular table with unique, non-empty headers. Dataset and metric IDs may contain letters, digits, underscores, and hyphens. Cell values are strings or finite numbers (numeric strings are also accepted by calculations and charts).

| Source type | Example under `datasets` | Notes |
|---|---|---|
| **Inline** | `{"columns": ["x", "y"], "rows": [[1, 2]]}` | Row values follow column order |
| **CSV** | `{"path": "data/results.csv", "delimiter": ";"}` | UTF-8 (optional BOM), first row = headers. Delimiters: `,` (default), `;`, tab, `\|` |
| **JSON** | `{"path": "data/results.json"}` | Either `{"columns", "rows"}` or an array of objects with matching keys |
| **Excel (`.xlsx`)** | `{"path": "data/results.xlsx", "sheet": "Results"}` | Uses active sheet if omitted; reads cached formula values; dates become ISO strings |
| **Filtered / grouped view** | `{"source": "results", "where": {"method": "A"}, "sort_by": "after"}` | Filters, aggregates, and sorts another dataset |

### Grouped views

Create a derived table as another entry in `datasets`. This view computes the mean `after` value per `method` and sorts groups from highest to lowest:

```json
{
  "source": "results",
  "group_by": ["method"],
  "aggregates": {
    "mean_after": {"operation": "mean", "column": "after", "round": 2}
  },
  "sort_by": "mean_after",
  "descending": true
}
```

- `where` matches rows where **all** specified columns equal the given displayed text.
- Sorting is numeric whenever the entire sort column is numeric, otherwise lexical; groups keep first-occurrence order unless sorted.
- Omit `group_by` with `aggregates` to produce a single summary row.

---

## Metrics

Reference calculated values anywhere in prose, chart titles, or slides using placeholders:

| Placeholder | Output | Notes |
|---|---|---|
| `{{metric:change}}` | `-37.8` | Keeps underlying numeric value for downstream formulas |
| `{{metric:change\|comma}}` | `-37,8` | Decimal comma display (useful for Russian/European text) |
| `{{metric:delta\|+comma:.1f}}` | `+12,3` | Combinable safe modifiers: `+` (explicit plus), `comma` (decimal comma), `space` (`\u00a0` thousands separator), and `.Nf` (fixed decimals `0`–`15`) |
| `{{metric:total\|space:comma:.2f}}` | `12\u00a0345,60` | Non-breaking space thousands separator with fixed precision |
| `{{author.name}}` or `{{var:author.name}}` | Variable value | Nested dot paths into `variables` |
| `{{upper:title}}` | Uppercase string | Uppercase transform for variables |

### Supported operations

| Category | Fields | Operations |
|---|---|---|
| **Column aggregates** | `source: "dataset.column"`, optional `where`, optional `round` | `sum`, `count`, `mean`, `median`, `min`, `max` (`count` allows empty selections and returns `0`; others reject empty selections) |
| **Binary math** | `source` (A) and `other` (B) — numbers or metric names, optional `round` | `add`, `subtract`, `multiply`, `divide`, `percent` ($100 \times A / B$), `percent_change` ($100 \times (B - A) / A$) |

- The first dot in `"dataset.column"` separates the dataset name from the column name (column names themselves may contain spaces and dots).
- `round` accepts `0`–`15` decimal places and rounds before downstream calculations.
- Forward references between metrics work; cycles, unknown references, division by zero, and non-finite results fail validation.

### Units

Map columns to unit names in `units` (for example `{"results.before": "ms", "results.after": "ms"}`):
- Views inherit column units automatically (except `count`).
- When both operands carry units, `add`, `subtract`, `percent`, and `percent_change` **require identical units** — incompatible units fail validation before rendering.
- Percentage results carry unit `%`; a ratio of like units is dimensionless.
- Run `docgen inspect ./report --json` to inspect resolved values and `metric_units`. Add unit labels explicitly in prose and axis titles.

---

## Resource bindings

Give every entry in `resources.tables` or `resources.figures` a unique `id` within its list, then insert it in any document block or slide via `"ref": "<id>"`.

- **Dataset-backed tables:** Set `"dataset"` and omit `"rows"`. Optionally pick/reorder columns with `"columns"` and override display headers with `"headers"`.
- **Dataset-backed charts:** Supply column names instead of literal arrays. In `series`, keys are legend labels and values are column names (or inline arrays).
- **Static images:** Add `{"type": "image", "id": "photo", "path": "assets/photo.png"}` to `resources.figures`. PNG and JPEG work in both Word and PowerPoint (Word images require positive DPI).

### Chart gallery

![Gallery of 8 chart types rendered directly by docgen Matplotlib renderers](../../assets/charts-gallery.png)

### Complete figure type reference

| `type` | Required fields | Best for / Notes |
|---|---|---|
| `bar`, `horizontal_bar`, `line` | `labels`, `values` | Category comparisons or trends with one series |
| `area` | `labels`, `values` | Trend line with shaded fill down to zero |
| `waterfall` | `labels`, `values` | Signed sequential deltas from zero in input order |
| `pareto` | `labels`, `values` | Descending bars + cumulative % line (nonnegative values, positive total) |
| `pie`, `donut` | `labels`, `values` | Part-to-whole shares (nonnegative counts, positive total) |
| `grouped_bar`, `stacked_bar`, `multi_line` | `labels`, `series` | Multiple series per category (`multi_line` also supports native editable Word/PowerPoint charts) |
| `combo` | `labels`, `bars`, `line` | Bars + line overlay; optional `bar_label`, `line_label`, `options.secondary_ylabel`, `options.secondary_ylim` for a secondary Y axis |
| `scatter` | `x`, `y` | Paired numeric observations |
| `histogram` | `values`, optional `bins` | Numeric distribution (`10` bins by default) |
| `boxplot` | `series` | Named numeric samples (inline arrays may differ in length) |
| `heatmap` | `rows`, `columns`, `values` | Numeric matrix (with `dataset`: row label column + list of numeric columns; omit `values`) |
| `gantt` | `labels`, `starts`, `durations` | Task schedules with numeric starts and positive durations |
| `auto` | `dataset`, `purpose` | Deterministic chart selection by analytical intent (see below) |
| `structure` | `nodes`, `connections`, `options` | Directed graph with `manual`, `tree`, `grid`, or `force` layout |
| `sequence`, `er` | `participants`/`events` or `entities`/`relations` | Offline sequence and entity-relationship diagrams (authored directly or parsed from `mermaid`) |
| `mermaid` | `source` or `path` | Offline import for `flowchart`/`graph`, `sequenceDiagram`, and `erDiagram` (see [Mermaid flowcharts](#mermaid-flowcharts)) |

#### Deterministic `auto` chart selection

| `purpose` | Chosen chart | Columns used |
|---|---|---|
| `comparison` | `bar` (2 cols) or `grouped_bar` (3+ cols) | First column = labels, remaining columns = values |
| `trend` | `line` | First two columns (labels, values) |
| `composition` | `pie` | First two columns (labels, values) |
| `relationship` | `scatter` | First two columns (both must be numeric) |
| `distribution` | `histogram` | Final column |

---

## Chart appearance

Set shared chart styling via `chart_style` (inline object or JSON file path such as `styles/charts.json` in the `research` starter). Per-figure `options` override shared defaults.

| Goal | Properties |
|---|---|
| Canvas size & crispness | `figsize` (width, height in inches), `dpi` |
| Typography | `font_name`, `font_size_pt` |
| Colors | `palette`, `background_color`, `foreground_color` (text, axes, and connectors — ideal for dark backgrounds) |
| Monochrome / transparency | `monochrome` (overrides explicit `colors` and `palette`), `transparent` |
| Axes & grid | `xlabel`, `ylabel`, `grid`, increasing `xlim` / `ylim` pairs (`combo` also accepts `secondary_ylabel`, `secondary_ylim`) |
| Reference lines & error bars | `reference_lines` (`[{axis: "y" \| "x", value, label, color, style, width}]`) and `error_bars` (list for `bar`/`line`; per-series map for `grouped_bar`/`multi_line`) |
| Value annotations | `show_values`, `value_decimals`, `value_suffix` |
| Legends (multi-series charts) | `legend`: `"best"`, `"off"`, or corner name such as `"upper left"` |
| Pie & donut options | `show_percentages`, `start_angle`, `minimum_label_percent` |

> [!NOTE]
> Color precedence: `monochrome` > explicit figure `colors` > `chart_style.palette`. Pareto charts use the second palette color for the cumulative line. Native editable Office charts (`"native": true` in Word or `"type": "chart"` in PowerPoint) also honor the palette for supported types.

---

## Mermaid flowcharts

Render flowcharts, sequence diagrams, and ER diagrams cleanly to PNG or SVG **without JavaScript, Node.js, or a browser** — `docgen` parses documented subsets directly into its `structure`, `sequence`, and `er` Matplotlib renderers:

![Mermaid JSON resource definition and rendered Matplotlib flowchart output](../../assets/mermaid-flowchart.png)

```json
{"type": "mermaid", "id": "flow", "source": "flowchart LR\nA[Input] --> B{Validate}\nB -->|Yes| C((Render))\nB -->|No| D[Report]"}
```

- **Flowcharts (`flowchart` / `graph`):** Direction `LR`, `TD`, or `TB`; newline or `;` separators; plain node IDs; rectangles `[Text]`, circles `((Text))`, diamonds `{Text}`; chained arrows `-->` with optional plain-text labels `-->|Label|`; standalone nodes.
- **Sequence diagrams (`sequenceDiagram`):** `participant` / `actor` declarations (with optional `as Alias`), solid (`->>`, `->`) and dashed (`-->>`, `-->`) messages including self-messages, and `Note left of` / `Note right of` / `Note over` (1 or 2 participants).
- **Entity-relationship diagrams (`erDiagram`):** Entity blocks with typed attributes (`PK`, `FK`, `UK`, optional quoted comment) and crow's-foot relationships (`||--o{`, `}|..|{`, `o|--||`, etc.) with solid `--` or dashed `..` connectors and labels.
- **External files:** Use `"path": "diagrams/flow.mmd"` for UTF-8 `.mmd` or `.mermaid` files.
- **Not supported:** Other Mermaid diagram languages (`classDiagram`, `stateDiagram`, etc.), custom CSS styles, HTML labels, directives (`%%{...}%%`), and click actions. For custom coordinates or complex graphs, use a manual `structure` figure.

---

## Batch export

Inspect available renderers or export charts without needing Word or PowerPoint installed:

```bash
docgen charts list
docgen describe chart line
docgen charts export charts.json --format svg
docgen charts export project.json -o ./figures
docgen charts export document.json -o ./figure.png
```

- Passing a **directory** checks for `charts.json` first, then `project.json`, `document.json`, or `presentation.json`.
- Office projects skip static `image` resources and export identical shared charts once. Standalone `kind: "charts"` projects reject static images.
- Default output directory is `output/charts/` (`chart-001.png`, `chart-002.png`, or `.svg` with `--format svg`). For a single chart, `-o ./figure.svg` or `-o ./figure.png` writes directly to that filename.
- In HTML previews (`docgen preview` / `--html`), expand the data drawer beneath any built-in chart to inspect exact tabular values and toggle comparison bars.

---

**See also:** [DOCX Editable Charts](../document/REFERENCE.md#equations-and-editable-charts) · [PPTX Charts & Grids](../presentation/REFERENCE.md#editable-charts-and-compositions) · [Custom Chart SDK](../interfaces/SDK.md)
