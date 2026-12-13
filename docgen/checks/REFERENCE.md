# Validation, Rules & Layout Checks

[Home](../../README.md) · **English** · [Русский](REFERENCE.ru.md)

Enforce structural requirements, word/page budgets, heading conventions, spacing/typography standards, and rendered PDF layout verification — all declaratively via JSON, without executing user code.

**On this page:**
[Validation vs. checks](#validation-vs-checks) · [Declarative rules](#declarative-rules) · [Limits & page budgets](#limits-and-page-budgets) · [Typography & auto-fix](#typography-and-auto-fix) · [PDF layout checks](#pdf-layout-checks) · [HTML validation report](#html-validation-report)

---

## Validation vs. checks

`docgen` separates hard structural integrity from editorial quality rules:

| Command | What it verifies | Blocks `docgen build`? |
|---|---|---|
| `docgen validate ./report` | JSON syntax, strict Pydantic schemas (`extra="forbid"`), path boundaries, missing images/datasets, metric units, broken `{{ref:...}}` / `{{cite:...}}` / `ref` links | **Yes** — build stops before writing files |
| `docgen check ./report` | Everything in `validate` **plus** `rules` profiles, spacing/typography warnings, and slide text overflow/overlap estimates | **No** — drafts with rule issues can still be built |
| `docgen check ./report --layout` | Everything in `check` **plus** actual rendered PDF inspection (page limits, `text_pages`, orphan headings, table continuations, missing slide text) | **No** — returns exit code `1` on errors for CI |

```bash
docgen validate ./report
docgen check ./report --json
docgen check ./report --layout --engine auto
```

---

## Declarative rules

Attach one or more rule profiles in `rules` on `document.json` or `presentation.json`. Each item can be an **inline object** or a **path to an external JSON file** (which may itself inherit another rule file via `"extends"`).

<details>
<summary><strong>Example rules.json for a structured report</strong></summary>

```json
{
  "required_variables": ["title", "author.name"],
  "required_sections": ["intro", "chapter", "conclusion"],
  "order": ["intro", "chapter", "conclusion"],
  "require_mentions": true,
  "mentions_before": true,
  "require_figure_captions": true,
  "minimum_image_dpi": 150,
  "minimum_font_pt": 11,
  "headings": {
    "hierarchy": true,
    "initial_capital": true,
    "no_final_period": true,
    "min_lines_after": 3,
    "min_subsections": 2,
    "forbid_consecutive": true
  },
  "list_punctuation": true,
  "check_abbreviations": true,
  "ignore_abbreviations": ["PDF", "HTML"],
  "forbid_unused": ["references", "tables", "figures", "footnotes"],
  "section_rules": {
    "intro": {"unique": true, "title": true, "uppercase_blocks": ["keywords"]},
    "chapter": {"new_page": true, "title": true, "required_blocks": ["summary"]}
  },
  "limits": [
    {"measure": "words", "role": "intro", "minimum": 150, "maximum": 600, "severity": "warning"},
    {"measure": "citations", "minimum": 5, "severity": "error"},
    {"measure": "text_pages", "minimum": 10, "exclude_roles": ["appendix"], "severity": "error"}
  ]
}
```

</details>

### Top-level rule options

| Field | Applies to | What it checks |
|---|---|---|
| `required_variables` | DOCX, PPTX | Variable paths (e.g. `"author.name"`) that must be non-empty |
| `required_sections` | DOCX | Section roles (or section types) that must appear at least once |
| `order` | DOCX | Relative order in which named section roles must appear (no duplicates) |
| `section_rules` | DOCX | Per-role constraints keyed by section role (see below) |
| `headings` | DOCX | Heading casing, trailing punctuation, level jumps, subsection counts, consecutive headings, and trailing lines after headings |
| `list_punctuation` | DOCX | `true` or `{lowercase_start, item_semicolon, final_period}` — checks list item lowercase starts, `;` on non-final items, and `.` on the final item (nested lists aware) |
| `check_abbreviations`, `ignore_abbreviations` | DOCX | Flags 2+ uppercase abbreviations not defined in a `glossary` section and not expanded inline at first mention |
| `forbid_unused` | DOCX, PPTX | Subset of `["references", "tables", "figures", "footnotes"]` (`tables` / `figures` also work in PPTX) — reports declared but unused items as errors |
| `require_mentions` | DOCX | Every placed table, figure (`figure` / `figure_group`), and code listing must be referenced via `{{ref:...}}` |
| `mentions_before` | DOCX | First `{{ref:...}}` mention must appear **before** the table, figure (`figure` / `figure_group`), or code listing placement |
| `require_figure_captions` | DOCX | Every `figure` or `figure_group` block (or its resource) must have a non-empty caption |
| `minimum_image_dpi` | DOCX | Embedded raster images must meet a minimum DPI |
| `minimum_font_pt` | DOCX, PPTX | Prevents overly small text sizes in styles |
| `require_slide_notes` | PPTX | Emits a warning (`missing_slide_notes`) for every slide missing speaker `notes` (useful when generating defense speeches with `--speech`) |
| `style` | DOCX, PPTX | Required subset of `style_profile` values to verify against the resolved profile |
| `limits` | DOCX, PPTX | Minimum and/or maximum bounds on counts, words, slides, duration, or pages |

### `headings` options

| Property | Default | Effect |
|---|---|---|
| `hierarchy` | `false` | Rejects skipped heading levels (e.g. jumping directly from level 1 to level 4) |
| `initial_capital` | `false` | Requires headings to start with an uppercase letter |
| `no_final_period` | `false` | Flags headings ending with a period (`.`) |
| `min_lines_after` | `3` | Used during `--layout` to flag headings left near the bottom of a page with too few body lines beneath them |
| `min_subsections` | `null` | Minimum number of subsections (`>= 2`) whenever a heading is subdivided (for example, flags a lone `1.1` without `1.2`) |
| `forbid_consecutive` | `false` | Flags two consecutive headings with no intervening content |

### `section_rules.<role>` options

| Property | Effect |
|---|---|
| `unique` | Role may appear at most once in the document |
| `title` | Section must have a non-empty `title` |
| `new_page` | Section (after the first) must set `page_break_before: true` or `page` |
| `required_blocks` | List of block roles (or block types) that must exist inside the section |
| `uppercase_blocks` | Block roles whose text must be uppercase |
| `last_block` | Required block role/type for the final block in the section |
| `show_number`, `start` | Required `page.show_number` or `page.start` setting on the section |

---

## Limits and page budgets

Each item in `limits` specifies a `measure`, at least one of `minimum` or `maximum`, and an optional `severity` (`"error"` by default, or `"warning"`).

| `measure` | Target | Scope filters allowed | Notes |
|---|---|---|---|
| `sections` | DOCX | `role` | Counts matching sections |
| `characters`, `words`, `keywords` | DOCX | `role`, `block_role` | Counts text content in matching sections/blocks |
| `tables`, `figures`, `formulas`, `listings` | DOCX | `role`, `block_role` | Counts placed objects |
| `citations` | DOCX | Whole document | Counts cited bibliography entries |
| `pages` | DOCX (`--layout`) | `role` | Actual rendered PDF pages |
| `text_pages` | DOCX (`--layout`) | `role`, `exclude_roles` | Rendered PDF pages from a temporary build **excluding figures, tables, and `exclude_roles` sections** |
| `slides` | PPTX | Whole deck | Total number of slides |
| `seconds` | PPTX | Whole deck | Sum of slide `duration_seconds` values |

> [!TIP]
> `pages` and `text_pages` are evaluated only when `--layout` is passed (or when building with `--pdf --report`). Measuring `text_pages` builds a temporary stripped DOCX in a scratch directory and never touches your real output file.

---

## Typography and auto-fix

`docgen check` automatically flags spacing inconsistencies (double spaces, stray spaces before punctuation, etc.). Two optional flags extend this behavior:

```bash
# Check Russian quotes («»), dashes (—), and non-breaking spaces (units, initials, abbreviations, №, §)
docgen check ./report --typography

# Automatically rewrite source JSON and Markdown prose/lists to fix spacing
docgen check ./report --fix

# Apply both spacing and Russian typography fixes in place (JSON and linked .md files)
docgen check ./report --fix --typography
```

With `--typography`, `docgen` inserts non-breaking spaces (`\u00a0`) for initials (`А. А. Иванов`), abbreviations (`рис.`, `табл.`, `с.`, `г.`, `гг.`, `т. е.`, `т. д.`, `и др.`), symbols `№` and `§`, and numeric units while preserving placeholders `{{...}}`, inline math, code, and URLs. On linked `.md` files, fenced code blocks, math blocks, headings, tables, and URLs are never altered.

> [!WARNING]
> `--fix` **modifies your source JSON and Markdown files directly**. Always review changes (for example with `git diff`) before committing or publishing.

---

## PDF layout checks

Static validation cannot see how Word or PowerPoint actually wraps text onto pages. Run `--layout` to render temporary PDFs via your configured [PDF engine](../project/REFERENCE.md#pdf) and inspect the real output:

```bash
docgen check ./report --layout
docgen check ./report --layout --engine libreoffice
docgen check ./report --layout --fix-tables
```

What `--layout` inspects:
- **DOCX:**
  - `pages` and `text_pages` limits from `rules`
  - Empty pages with no extractable text (`empty_page`)
  - Orphan headings near the bottom of a page (`short_after_heading`, governed by `headings.min_lines_after`)
  - Multi-page tables whose header repeated automatically without a continuation caption (`table_continuation`) — pass `--fix-tables` to iteratively compute the minimal valid `break_before_rows` (never splitting vertical `merges`) and atomically update the source JSON via `save_candidate`
- **PPTX:**
  - Rendered slide count matching the model (`page_count`)
  - Every non-media text region appearing in the rendered slide PDF (`missing_text`, catching clipped or hidden overflow)

---

## HTML validation report

Pass `--report` during `docgen build` (or add `"report"` to `exports` in `project.json`) to generate a readable `validation-report.html` alongside your outputs:

```bash
docgen build ./report --pdf --report
```

![Validation report HTML showing errors, warnings, rule codes, and JSON paths](../../assets/validation-report.png)

Every card displays its severity (`Ошибка` / `Предупреждение`), rule code (e.g. `heading_period`, `figure_caption`, `limit.words`), actionable message, source filename, and exact JSON path.

---

**See also:** [Projects & PDF Engines](../project/REFERENCE.md#pdf) · [DOCX Authoring Guide](../document/REFERENCE.md) · [CLI & Automation](../interfaces/AUTOMATION.md)
