# Presentation workflows

[Home](../../README.md) · [Русский](REFERENCE.ru.md)

Run `docgen init ./slides --kind presentation`, edit `slides/presentation.json` and run
`docgen build ./slides`. The starter writes `slides/presentation.pptx`. Run `docgen check ./slides`
to flag possible overflow and overlaps. Long text does not split into extra slides.

[Fonts and layout](#fonts-and-layout) · [Charts](#editable-charts-and-compositions) · [Linked slides](#linking-a-deck-to-a-document) · [PowerPoint templates](#using-an-existing-deck)

## Choose a slide

List slides in order in `slides`, either inline or in a separate JSON file. Use
`docgen describe slide two_column` to see the fields for one type.
Each item in a bulleted list makes one paragraph. Use `\n` inside an item for a line break.

| Content | Slide types |
|---|---|
| Opening, agenda and closing | `title`, `contents`, `sources`, `thanks` |
| Text and lists | `text`, `bullets`, `two_column`, `quote` |
| [Tables, pictures and charts](../data/REFERENCE.md#resource-bindings) | `table`, `figure`, `chart`, `gallery`, `charts` |
| [Key numbers and milestones](#metrics-timelines-and-comparison-grids) | `metrics`, `steps`, `timeline` |
| [Custom layouts](#editable-charts-and-compositions) | `composition` |
| [Document content](#linking-a-deck-to-a-document) | `linked`, `outline` |

## Fonts and layout

Edit `styles/presentation.json` or set `style_profile` directly in your presentation.
The [default profile](../config/defaults/presentation.json) includes every text role
and layout box. This example left-aligns slide titles and gives them the accent color.

```json
{
  "kind": "presentation_style",
  "font_name": "Verdana",
  "accent_color": "#245B85",
  "styles": {"title": {"color_role": "accent", "alignment": "left"}},
  "layout": {"content": {"x": 0.08, "width": 0.84}}
}
```

Set `color_role` to `text`, `title` or `accent` to follow the matching palette color.
A fixed `color` like `"#324152"` takes priority. Set it to `null` to follow the palette again.
Use `cover_title` for the first slide and `closing_title` for a closing slide.

Positions and dimensions in `layout` are fractions of the slide width and height.
Boxes must fit on the slide. Set `content_with_subtitle` for slides with a subtitle and
`column_gap` for the space between columns. Table column widths scale to the box.
Images are centered and keep their proportions.

Text roles inherit the profile's font and palette unless overridden. Changing one setting
keeps the other defaults for that role or box. Use `text_margin_inches` for padding in text
boxes and cells, `bullet` for the list marker and `table_header_fill_color` and
`table_cell_fill_color` for cell backgrounds. Slide dimensions are in inches (1–56)
and font sizes are in points (1–4000).

## Editable charts and compositions

This complete project creates a title slide and a chart with commentary. PowerPoint can
edit the data in the embedded workbook. Labels and series names are stored as literal text.

<details>
<summary>Chart and commentary · complete presentation.json</summary>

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

Every slide accepts optional `notes` and a positive integer `duration_seconds`. Duration
sets the automatic advance time during the slide show. Omit it for manual advancement.

For a full-slide editable chart use `{"type":"chart","ref":"time"}`. The available chart
resources are `bar`, `horizontal_bar`, `grouped_bar`, `stacked_bar`, `line`, `scatter`,
`pie` and `donut`. Colors follow the monochrome setting, explicit colors and palette.
Native charts support numeric axis bounds (`xlim` or `ylim`), axis labels and gridlines.
Bars and lines can show values with `value_decimals` and `value_suffix`. Set
`"legend": "off"` in `options` to hide the legend on grouped or stacked bars.
Native charts use Office rendering. For Matplotlib-specific options, visual consistency
or other chart types, use `{"type":"figure","ref":"time"}` to embed the rendered image.

The built-in composition layouts are `single` with slot `content`, and `two-columns` with
slots `left` and `right`. Use a slot once at most. Each slot takes a `text` (with optional
`role` of `body`, `column_title`, `subtitle` or `caption`), `bullets`, `figure`, `chart`,
`table`, `metric`, `step` or `quote` component. To position a caption separately add a text component.
Define additional named slots in a profile, in fractions of the entire slide.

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

## Metrics, timelines and comparison grids

This deck has two editable charts, a summary with a plotted result and a timeline.
Replace literal values with `{{metric:name}}` for a calculated measure or `{{name}}` for a variable.

<details>
<summary>Examples of six slide types · complete presentation.json</summary>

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

- `metrics` takes a finite number or display string in `value`, a `label` and optional `detail`.
- `steps` numbers each `title` automatically. `timeline` requires a `label` such as a date on each
  item. Both support `detail`. The `step` component in a composition uses an explicit label.
- `quote` takes the exact `text` to display, including any quotation marks, and optional `attribution`.
- `gallery` uses `items` with `ref` and optional `caption` to place images or rendered charts.
  Images fit inside the available space with their aspect ratio preserved. A `charts` item uses an
  editable chart by default. Choose `"native": false` on an item for static rendering, including
  charts such as histograms. Omitting `caption` uses the figure caption or title. An empty string hides it.
- `columns` overrides the grid size on any of these slides except `quote`. Items fill rows left
  to right. Defaults in `layout.presets` are `metrics_columns` (3), `steps_columns` (4 for both
  steps and timelines), `media_columns` (2 for charts and galleries). `gap_x`, `gap_y` and
  `caption_height` are fractions of the full slide width or height.
- The text roles are `metric_value`, `metric_label`, `metric_detail`, `step_label`, `step_title`,
  `step_detail`, `quote` and `attribution`. Override typography in `styles`. Set local boxes of
  the same names or `step_rule` in `layout.presets`, in fractions of the enclosing cell or slot.
  The root profile's `accent_color` controls step rules and the default color of metric values,
  step labels and attributions. Explicit role colors take precedence.

PowerPoint and HTML preserve [merged table cells](../document/REFERENCE.md#merged-cells-and-continuation-tables).

## Linking a deck to a document

`source_document` points to a source JSON project. A linked build reads the resolved
content directly. There is no need to build the Word file first. In `document.json`,
assign an ID to the list of goals and the role `result` to a paragraph.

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

In `presentation.json`, link the list by ID and include all paragraphs marked as results.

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

`linked` looks up a stable ID. A paragraph becomes a text slide, a list becomes bullets,
a heading becomes a title, and figures and tables retain their resource references. A
content section collects its headings, paragraphs and list entries as bullets, falling
back to the section title when there are none. Resources default to those of the source
document when the presentation provides no resource catalog. Use an explicit `title`
to override the generated title.

A `text` or `bullets` slide can instead specify `source` such as `"document.goals"` in place
of `text` or `items`. The source must produce the chosen slide type. `outline` expands
all matching roles in document order. Omit `roles` to include all supported elements
with an ID or a role. Mark the intended level of detail to avoid including both a
section summary and its constituent paragraphs. No automatic rewriting or splitting occurs.

## Using an existing deck

Set `base_template` to a local `.pptx` file. Its slides are kept and the generated slides
are appended. Save a copy without sample slides when only the masters are needed. The
base deck determines the slide size and background. Set `template_layout` on a slide to
the unique name of a PowerPoint layout. Matching title and body placeholders receive
text, with profile boxes as the fallback. Choose an output path distinct from the template.

Use `template_bindings` on a built-in slide to assign regions explicitly. For example, the
following slide uses the layout named `Two Content`. The chart goes in the left content
placeholder and the observation goes in the right one. Use the placeholder index
(`p:ph/@idx` in the layout XML) or its exact name in the layout, which can differ from
the name generated on an individual slide.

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

Region names match content fields such as `title`, `text`, `items` for a list, `ref` for media or a
table, `caption`, `lines` for cover details and `left_title` in a two-column layout. For single-region
composition components use the slot name or `components.0`. For nested content or preset grids
use a zero-based path such as `components.1.label`, `items.0.value` or `items.1.ref`. Each placeholder
can be assigned once. Missing, ambiguous and incompatible matches fail validation before writing.
An object placeholder accepts text, pictures, charts or tables. A picture placeholder keeps
the whole picture visible. A template with a resized page can have placeholders extending
off the edge. Generated content uses the visible area of the placeholder.

`docgen check` compares the resolved regions, including bound placeholders, for overlaps. It
estimates wrapped text height from available font metrics, spacing, padding and table cell sizes.
Install the presentation fonts locally for best results. Substituted fonts, existing slides and
master graphics require inspection in PowerPoint. HTML includes only generated slides.

For custom slide types, see the [component SDK](../interfaces/SDK.md).
