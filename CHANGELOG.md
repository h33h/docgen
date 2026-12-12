# Changelog

## Unreleased

- The built-in starters are `document`, `presentation` and `research`. Reuse an existing project with `docgen init ./new --from ./starter`.
- Edit the files in `styles/` to customize the output. Slide text can follow a palette color through `color_role`.
- New paired projects write `output/slides.pptx`. Existing projects keep their configured outputs.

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
