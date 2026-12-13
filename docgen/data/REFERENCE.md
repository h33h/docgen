# Datasets, Metrics & Charts

[Home](../../README.md) · **English** · [Русский](REFERENCE.ru.md)

Load structured data from inline JSON, CSV, TSV, JSON, or Excel, transform views with predicate filters, joins, and computed columns, compute unit-checked statistical metrics, and render 21+ chart types (including vector SVG in Office) or offline Mermaid 2.0 diagrams (`flowchart`, `sequenceDiagram`, `erDiagram`, `classDiagram`, `stateDiagram-v2`) — shared identically across Word documents, PowerPoint decks, and standalone chart projects.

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
| **CSV / TSV** | `{"path": "data/results.csv", "delimiter": ";"}` or `{"path": "data/results.tsv"}` | UTF-8 (optional BOM), first row = headers. Delimiters: `,` (default for `.csv`), tab (default for `.tsv`), `;`, `\|` |
| **JSON** | `{"path": "data/results.json"}` | Either `{"columns", "rows"}` or an array of objects with matching keys |
| **Excel (`.xlsx`)** | `{"path": "data/results.xlsx", "sheet": "Results"}` | Uses active sheet if omitted; reads cached formula values; dates become ISO strings |
| **Filtered / joined / grouped view** | `{"source": "results", "where": {"after": {"lte": 100}}, "limit": 10}` | Joins, computes columns, filters with predicates, aggregates, sorts, and limits rows |

### Derived views: predicates, joins, computed columns & grouping

Create a derived table as another entry in `datasets`. This view joins metadata, derives a percentage improvement column, filters with declarative predicates, aggregates, sorts, and limits the output:

```json
{
  "source": "results",
  "join": {"right": "meta", "on": "method", "how": "left"},
  "where": {"after": {"lt": 120}, "method": {"in": ["A", "B", "C"]}},
  "group_by": ["method"],
  "aggregates": {
    "mean_before": {"operation": "mean", "column": "before", "round": 2},
    "p95_after": {"operation": "percentile", "column": "after", "p": 95, "round": 2}
  },
  "computed_columns": {
    "saved_pct": {"operation": "percent_change", "left": "mean_before", "right": "p95_after", "round": 1}
  },
  "sort_by": "p95_after",
  "descending": true,
  "limit": 5
}
```

- **Declarative `where` predicates:** Each column accepts either an exact string match (`"method": "A"`) or a strict predicate object combining any of `gt`, `gte`, `lt`, `lte`, `ne`, `in`, and `contains` (all specified conditions must hold; no `eval`). Works on both `DatasetView` and `AggregateMetric`.
- **Joins (`join`):** `{"right": "<dataset>", "on": "<col>" | ["<col1>", "<col2>"], "how": "inner" | "left", "right_suffix": "_right"}` joins two datasets with dependency-graph and cycle validation.
- **Computed columns (`computed_columns`):** Declarative binary operations (`operation`, `left`, `right`, optional `round` — supporting `add`, `subtract`, `multiply`, `divide`, `percent`, `percent_change`) between columns or numeric constants, with division-by-zero, finiteness, and unit compatibility checks.
- **Sorting & `limit`:** Sorting is numeric whenever the entire sort column is numeric, otherwise lexical; groups keep first-occurrence order unless sorted. `limit` (positive integer) caps the resulting rows after sorting. Omit `group_by` with `aggregates` to produce a single summary row.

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
| **Column aggregates** | `source: "dataset.column"`, optional `where`, optional `p` (`0`–`100` for `percentile`), optional `round` | `sum`, `count`, `mean`, `median`, `min`, `max`, `stdev`, `variance`, `first`, `last`, `percentile` (`count` allows empty selections and returns `0`; `stdev`/`variance` require at least 2 numeric observations; `first`/`last` return the first/last non-empty value; others reject empty selections) |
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
- **Static images & vector SVG:** Add `{"type": "image", "id": "photo", "path": "assets/photo.png"}` (or `.svg`) to `resources.figures`. PNG, JPEG, and sanitized `.svg` work in both Word and PowerPoint (Word raster images require positive DPI). Every `.svg` is sanitized before rendering (rejecting `<script>`, `on*` handlers, `javascript:`/`data:` links, `<foreignObject>`, and XML DTD/XXE) and embedded natively via `<asvg:svgBlip>` alongside a PNG fallback.
- **Vector charts (`vector: true`):** Set `"vector": true` on a figure block/slide/component (or globally via `chart_style.vector: true`) to embed Matplotlib charts as crisp native SVG (`<asvg:svgBlip>`) with an automatic Matplotlib PNG fallback in both DOCX and PPTX.

### Chart gallery

![Gallery of 8 chart types rendered directly by docgen Matplotlib renderers](../../assets/charts-gallery.png)

### Complete figure type reference

| `type` | Required fields | Best for / Notes |
|---|---|---|
| `bar`, `horizontal_bar`, `line` | `labels`, `values` | Category comparisons or trends with one series |
| `area` | `labels`, `values` | Trend line with shaded fill down to zero (also supports native editable Word/PowerPoint charts) |
| `waterfall` | `labels`, `values` | Signed sequential deltas from zero in input order |
| `pareto` | `labels`, `values` | Descending bars + cumulative % line (nonnegative values, positive total) |
| `pie`, `donut` | `labels`, `values` | Part-to-whole shares (nonnegative counts, positive total) |
| `grouped_bar`, `stacked_bar`, `stacked_horizontal_bar`, `stacked_bar_100`, `multi_line` | `labels`, `series` | Multiple series per category (`stacked_bar_100` normalizes each bar to 100%; `grouped_bar`, `stacked_bar`, `multi_line` also support native editable Word/PowerPoint charts) |
| `radar` | `labels`, `values` or `series` | Multi-criteria polar spider/radar chart with one or more series (`3+` categories) |
| `combo` | `labels`, `bars`, `line` | Bars + line overlay; optional `bar_label`, `line_label`, `options.secondary_ylabel`, `options.secondary_ylim` for a secondary Y axis (supports native editable DOCX/PPTX charts and `error_bars`) |
| `scatter` | `x`, `y` | Paired numeric observations |
| `multi_scatter` | `series` (`{name: {x, y}}`) | Multiple X/Y scatter series with legend and optional OLS linear regression (`trendline: true`) |
| `histogram` | `values`, optional `bins` | Numeric distribution (`10` bins by default) |
| `boxplot` | `series` | Named numeric samples (inline arrays may differ in length) |
| `heatmap` | `rows`, `columns`, `values` | Numeric matrix (with `dataset`: row label column + list of numeric columns; omit `values`) |
| `gantt` | `labels`, `starts`, `durations` | Task schedules with numeric starts and positive durations |
| `auto` | `dataset`, `purpose` | Deterministic chart selection by analytical intent (see below) |
| `structure` | `nodes`, `connections`, `options` | Directed graph with `manual`, `tree`, `grid`, or `force` layout, `cylinder`/`stadium` shapes, `dashed`/`thick` arrows, and `subgraphs` |
| `sequence`, `er`, `class`, `state` | Typed resource fields | Offline sequence, ER, UML class, and state machine diagrams (authored directly or parsed from `mermaid`) |
| `mermaid` | `source` or `path` | Offline import for `flowchart`/`graph`, `sequenceDiagram`, `erDiagram`, `classDiagram`, and `stateDiagram-v2` (see [Mermaid diagrams](#mermaid-flowcharts)) |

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
| Axes, scales & grid | `xlabel`, `ylabel`, `grid`, `xscale`/`yscale` (`"linear" \| "log"` — validates strictly positive values and limits for `"log"`), `xtick_rotation` (`-90..90`), increasing `xlim` / `ylim` pairs (`combo` also accepts `secondary_ylabel`, `secondary_ylim`) |
| Reference lines, bands, annotations & error bars | `reference_lines` (`[{axis: "y" \| "x", value, label, color, style, width}]`), `annotations` (`[{x, y, text, dx, dy, color, arrow}]` at coordinates or category index), `bands` (`[{lower, upper, label, color, alpha, series}]` confidence bands for `line`/`multi_line`), `error_bars` (list for `bar`/`horizontal_bar`/`line`/`combo`; per-series map for `grouped_bar`/`multi_line`), and `trendline: true` on `multi_scatter` |
| Vector Office embedding | `vector: true` (in `chart_style` or on a DOCX/PPTX figure block/slide) embeds native `<asvg:svgBlip>` alongside a Matplotlib PNG fallback |
| Value annotations | `show_values`, `value_decimals`, `value_suffix` |
| Legends (multi-series charts) | `legend`: `"best"`, `"off"`, or corner name such as `"upper left"` |
| Pie & donut options | `show_percentages`, `start_angle`, `minimum_label_percent` |

> [!NOTE]
> Color precedence: `monochrome` > explicit figure `colors` > `chart_style.palette`. Pareto charts use the second palette color for the cumulative line. Native editable Office charts (`"native": true` in Word or `"type": "chart"` in PowerPoint) also honor the palette for supported types.

---

## Mermaid flowcharts

Render flowcharts, sequence, ER, UML class, and state machine diagrams cleanly to PNG or SVG **without JavaScript, Node.js, or a browser** — `docgen` parses documented subsets directly into its `structure`, `sequence`, `er`, `class`, and `state` Matplotlib renderers:

![Mermaid JSON resource definition and rendered Matplotlib flowchart output](../../assets/mermaid-flowchart.png)

```json
{"type": "mermaid", "id": "flow", "source": "flowchart LR\nA[Input] --> B{Validate}\nB -->|Yes| C((Render))\nB -->|No| D[Report]"}
```

- **Flowcharts (`flowchart` / `graph`):** Direction `LR`, `TD`, or `TB`; newline or `;` separators; `subgraph Title ... end` groups; rectangles `[Text]`, circles `((Text))`, diamonds `{Text}`, cylinders `[(DB)]`, and stadium nodes `([Text])`; solid (`-->`), dashed (`-.->`), and thick (`==>`) arrows with optional labels `-->|Label|`; standalone nodes.
- **Sequence diagrams (`sequenceDiagram`):** `participant` / `actor` declarations (`as Alias`), solid (`->>`, `->`) and dashed (`-->>`, `-->`) messages (including self-messages), `Note left of` / `Note right of` / `Note over`, lifeline activations (`activate`/`deactivate` and `+`/`-` suffixes on arrows), and `alt`/`else`/`opt`/`loop` ... `end` combined fragments.
- **Entity-relationship diagrams (`erDiagram`):** Entity blocks with typed attributes (`PK`, `FK`, `UK`, optional quoted comment) and crow's-foot relationships (`||--o{`, `}|..|{`, `o|--||`, etc.) with solid `--` or dashed `..` connectors and labels.
- **Class diagrams (`classDiagram`):** Class blocks with fields and methods (`+`, `-`, `#`, `~` visibility) and relationships: inheritance (`<|--`/`--|>`), composition (`*--`/`--*`), aggregation (`o--`/`--o`), association (`-->`/`--`), and dependency (`..>`/`<..`). Also authorable directly as `"type": "class"`.
- **State diagrams (`stateDiagram-v2`):** Start/end pseudo-states (`[*]`), simple and composite `state Name { ... }` blocks, transitions with optional labels (`A --> B : event`), and state descriptions (`State : label`). Also authorable directly as `"type": "state"`.
- **External files:** Use `"path": "diagrams/flow.mmd"` for UTF-8 `.mmd` or `.mermaid` files.
- **Not supported:** Other Mermaid diagram languages (`gitGraph`, `journey`, etc.), custom CSS styles, HTML labels, directives (`%%{...}%%`), and click actions. For custom coordinates or complex graphs, use a manual `structure` figure.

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
