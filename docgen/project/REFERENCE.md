# Build a report and slides together

[Home](../../README.md) · [Русский](REFERENCE.ru.md)

After [installation](../../README.md#installation), choose a new or empty folder.

```bash
docgen init ./report --template research
docgen build ./report --html
```

Open `report/output/` to find `report.docx`, `slides.pptx` and two HTML previews. Run `docgen watch ./report --html` to rebuild on save.

## Change the content

| File in `report/` | What it controls |
|---|---|
| `variables.json` | Title and author in both files |
| `structure.json` | Section order and numbering |
| `content/intro.json`, `content/results.json`, `content/conclusion.json` | Text, lists and placement of tables and figures |
| `content/slides.json` | Slide order and links to the document |
| `resources/results.csv` | Values in the table, chart and calculations |
| `resources/metrics.json`, `resources/objects.json` | Calculations, labels and chart types |
| `document.json`, `presentation.json` | Profiles, checks and output paths |

Change a value in the `after` column of `resources/results.csv`. Rebuild and compare the table with the chart on slide four. Edit the paragraph with `"id": "summary"` in `content/conclusion.json` to update the last slide.

Slides read the document JSON directly. If you rename `aim`, `goals` or `summary`, update their references in `content/slides.json`. Run `docgen validate ./report` to check the links.

## Customize the output

Edit `report/styles/` to change [document styles](../document/REFERENCE.md#page-and-text-styles), [slide layouts](../presentation/REFERENCE.md#fonts-and-layout) and [chart colors](../data/REFERENCE.md#chart-appearance).

A style profile can contain just its `kind` and the properties you want to change. To restyle first-level headings, replace `styles/document.json` with this profile.

```json
{
  "kind": "document_style",
  "styles": {"heading_1": {"font_name": "Verdana", "color": "#245B85"}}
}
```

To reuse a base style, rename `styles/presentation.json` to `styles/base.json`. Create a new `styles/presentation.json` with the overrides below. The `extends` path starts at the folder containing the main presentation configuration, here `report/`.

```json
{
  "kind": "presentation_style",
  "extends": "styles/base.json",
  "accent_color": "#245B85",
  "styles": {"title": {"color_role": "accent", "alignment": "left"}}
}
```

Run `docgen inspect ./report --json` to see where each setting came from in `style_sources`. In the [editor](../interfaces/INTERACTIVE.md), choose the format and open **Оформление**. Use Ctrl+S to save, F6 to check and F5 to build.

## Reuse a template

Copy just the style files to reuse a design. To reuse the whole project, run `docgen init ./new-report --from ./report`. This copies all files, including previous builds. Choose a destination outside the starter. Symlinks and special files are rejected.

Run `docgen templates list` for available starters. To start from an existing Office file, set `base_template` in [Word](../document/REFERENCE.md#existing-word-templates) or [PowerPoint](../presentation/REFERENCE.md#using-an-existing-deck).

## Build and check

| Task | Command |
|---|---|
| Check JSON, input files and references | `docgen validate ./report` |
| Also check editorial rules and slide overflow | `docgen check ./report` |
| Build only the slides | `docgen build ./report --only presentation` |
| Save the document elsewhere | `docgen build ./report --only document -o ./result.docx` |
| Add HTML previews, a validation report and PNG charts | `docgen build ./report --html --report --charts` |
| See accepted fields | `docgen schema document` or `docgen describe slide composition` |

Add `"exports": ["html", "report"]` in `project.json` to generate those files on every build. Inputs and configured outputs must stay inside the target configuration directory. For one output, `-o` can point elsewhere.

Use `template` to inherit a project configuration and `extends` to inherit a style profile or a `rules` file. Objects merge recursively and arrays are replaced. You can build drafts with editorial issues. Invalid JSON and broken references stop the build.

**`docgen check ./report --fix` rewrites source JSON** to normalize spacing in paragraphs and lists. Add `--typography` for Russian quotation marks, dashes and number formatting. Review the changes before keeping them.

## PDF

Install LibreOffice or use Microsoft Office on macOS. Run `docgen doctor` to see which application docgen will use for each format without opening either one.

```bash
docgen doctor
docgen build ./report --pdf --report
docgen check ./report --layout
```

`--layout` checks page limits, headings, table continuations and missing slide text. For `text_pages`, docgen builds a temporary copy without figures, tables or sections listed in `exclude_roles`. Use the same engine and fonts for export and layout checks.

- `--engine auto` prefers Word and PowerPoint on macOS, independently for each format. It tries LibreOffice if the relevant app is missing or macOS reports that automation access is unavailable.
- `--engine libreoffice` runs in the background. Set `DOCGEN_SOFFICE` if the executable is outside the standard locations.
- For `--engine microsoft`, sign in to Office on macOS and allow the launcher to control Word and PowerPoint under **Privacy & Security → Automation**. In **Grant File Access**, approve the offered `word-pdf` or `powerpoint-pdf` folder under `~/Library/Caches/docgen/`. Keep the folders to reuse the grants.

`--engine` overrides `DOCGEN_PDF_ENGINE`. With neither set, `DOCGEN_SOFFICE` selects LibreOffice, otherwise the default is `auto`. If conversion fails, previous outputs are preserved. Choose another engine explicitly to retry.
