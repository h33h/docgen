# Datasets, calculations and charts

A document, presentation or standalone chart project can share the same local `datasets`, `metrics`, `resources`, `variables` and `chart_style` objects. Each field can also name a local JSON file containing that object. File names resolve from the root configuration directory, including paths inside imported JSON. Absolute paths and symlinks cannot escape that root.

## Complete example

Save as `charts.json` and run `docgen charts export charts.json --format svg`. For use in a document or presentation, copy the data and resource fields into the project and insert the resources by ID. The paragraph `Mean after treatment: {{metric:after}} ms` and a slide using the same placeholder will share the computed value.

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

## Input data

Dataset and metric IDs consist of letters, digits, underscores or hyphens. The first dot in a metric source separates the dataset from the column. Column names may contain spaces and dots. Data must form a non-empty rectangular table with unique non-empty headers. Cell values are text or finite numbers. Calculations and numeric charts also accept numeric strings.

| Source | Example | Notes |
|---|---|---|
| Inline | `{"columns":["x","y"],"rows":[[1,2]]}` | Rows follow column order |
| CSV | `{"path":"data/results.csv","delimiter":";"}` | UTF-8, optional BOM, first row contains headers. Delimiters include comma by default, semicolon, tab and vertical bar |
| JSON | `{"path":"data/results.json"}` | Inline table or array of objects with the same keys |
| XLSX | `{"path":"data/results.xlsx","sheet":"Results"}` | Uses the active worksheet if omitted. Reads cached values only. Blank cells become empty strings. Dates are ISO strings |
| View | `{"source":"results","where":{"method":"A"},"sort_by":"after"}` | Filters and optionally aggregates another dataset, then sorts its result |

A grouped view is another entry in `datasets`. This example computes a mean per method and sorts the resulting groups by decreasing mean.

```json
{
  "source": "results",
  "group_by": ["method"],
  "aggregates": {"mean_after": {"operation": "mean", "column": "after", "round": 2}},
  "sort_by": "mean_after",
  "descending": true
}
```

A `where` object requires all named columns to match the supplied values by displayed text. Rows in groups preserve first occurrence order unless sorted. Sorting is numeric when the entire sort column is numeric, otherwise lexical. Use `aggregates` without `group_by` for one summary row.

## Metrics

Aggregate operations accept `source: "dataset.column"` and optional `where`. Supported operations are `sum`, `count`, `mean`, `median`, `min` and `max`. Count returns the number of matching rows, including zero. Other aggregates reject empty selections.

Binary operations use `source` and `other`. Each operand is a number or a metric name. For operands A and B the supported operations are `add`, `subtract`, `multiply`, `divide`, `percent` (100 × A / B) and `percent_change` (100 × (B − A) / A). The optional `round` applies 0–15 decimal places before downstream calculations. Forward references work. Unknown dependencies, cycles, division by zero and non-finite results fail validation.

### Units

`units` maps dataset columns to unit names. Views retain units for matching columns and aggregates other than `count`. When both operands have units, `add`, `subtract`, `percent` and `percent_change` require identical units. Convert values before loading them. The calculated percentage unit is `%`. A ratio of like units is dimensionless. `docgen inspect PROJECT --json` exposes `metric_units` alongside the numeric results. Write unit labels explicitly in prose and axis titles.

## Resource bindings

A table can specify `dataset`, optional `columns` for projection and reordering, and optional `headers` for display. Omit its literal `rows`. A figure with `dataset` replaces its inline arrays with column names. A `series` maps legend labels to numeric arrays or column names.

| Figure type | Fields | Meaning |
|---|---|---|
| `bar`, `horizontal_bar`, `line` | `labels`, `values` | Categories with one numeric series |
| `area` | `labels`, `values` | Line with shaded area down to zero |
| `waterfall` | `labels`, `values` | Signed increments from zero, in input order |
| `pareto` | `labels`, `values` | Descending bars with a cumulative percentage line. Requires nonnegative values and a positive total |
| `pie`, `donut` | `labels`, `values` | Nonnegative counts with a positive total |
| `grouped_bar`, `stacked_bar` | `labels`, `series` | One number per category for each series |
| `scatter` | `x`, `y` | Paired numeric values |
| `histogram` | `values`, optional `bins` | Numeric distribution, 10 bins by default |
| `boxplot` | `series` | Named samples, which can differ in length in inline data |
| `heatmap` | `rows`, `columns`, `values` | Inline row labels, column labels and numeric matrix. With `dataset`, specify the row label column and the list of numeric columns, omit `values` |
| `gantt` | `labels`, `starts`, `durations` | Task labels, numeric starts and positive durations |
| `auto` | `dataset`, `purpose` | Deterministic selection as described below |
| `structure` | `nodes`, `connections`, `options` | Directed node graph with manual, tree, grid and force layouts |
| `mermaid` | `source` or `path` | Restricted flowchart import |

For `auto`, `comparison` selects a bar chart for two columns or grouped bars for more columns. The first column holds labels. `trend` and `composition` use the first two columns as labels and values in a line or pie chart. `relationship` uses the first two numeric axes in column order. `distribution` uses the final column for a histogram.

## Chart appearance

Set `chart_style` per project and override individual properties in a figure's `options`. The available shared properties are `figsize` in inches, `dpi`, `font_name`, `font_size_pt`, `palette`, `background_color`, `transparent` and `monochrome`. Monochrome takes precedence over explicit category or series `colors`, which in turn override the palette. These settings apply to Matplotlib output. Native PowerPoint charts have their own rendering capabilities.

Cartesian charts accept `xlabel`, `ylabel`, `grid`, `show_values`, increasing `xlim` and `ylim` pairs, `value_decimals` and `value_suffix`. For charts with multiple bars per category set `legend` to `best`, `off` or a corner such as `upper left`. Pie and donut charts support `show_percentages`, `start_angle` and `minimum_label_percent`.

## Mermaid flowcharts

```json
{"type":"mermaid","id":"flow","source":"flowchart LR\nA[Input] --> B{Validate}\nB -->|Yes| C((Render))\nB -->|No| D[Report]"}
```

Use a `graph` or `flowchart` header and a direction of `LR`, `TD` or `TB`. Separate statements with newlines or semicolons. Use plain node IDs, rectangles, circles, diamonds and arrows with optional plain-text labels. Chained arrows and standalone nodes are allowed. A `path` can point to UTF-8 `.mmd` or `.mermaid` files. The parser converts this subset to a structure diagram without calling JavaScript, a browser or an external process. Other diagram languages, styles, HTML, directives and interactive actions are unsupported. For precise placement or complex graphs use a manual `structure` resource.

## Batch export

```bash
docgen charts list
docgen charts export charts.json --format svg
docgen charts export project.json -o ./figures
docgen charts export document.json -o ./figure.png
```

The exporter accepts standalone charts, document, presentation and workspace configurations. Office projects skip static images. Identical charts shared by linked targets export once. A directory input selects `charts.json` first, then uses ordinary project discovery. The default destination is `output/charts`. A standalone chart project can set `output` to a project-local directory. Batch names follow insertion order (`chart-001.png`, `chart-002.png`, and so on). The explicit `-o` option can select a directory outside the project or a single PNG or SVG file for one chart. A single file extension selects its format. Rendering completes before replacing existing batch outputs.
