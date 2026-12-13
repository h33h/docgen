"""Drawing helpers for the in-app Tk outline preview."""

from __future__ import annotations

import tkinter as tk
from pathlib import Path
from tempfile import TemporaryDirectory

from PIL import Image, ImageTk

from docgen.components import preview_text
from docgen.config.citations import note_fragments
from docgen.config.document import iter_blocks
from docgen.config.document_style import DocumentStyleProfile
from docgen.config.numbering import plan_document
from docgen.project.citations import CitationRegistry
from docgen.project.markdown import visible_text
from docgen.resources import ResourceRegistry


class Preview(tk.Canvas):
    def __init__(self, parent):
        super().__init__(parent, width=420, height=440, bg="#e4ebf0", highlightthickness=0)
        self.images = []
        self.slots = {}

    def reset(self):
        self.delete("all")
        self.images.clear()
        self.slots.clear()
        self.yview_moveto(0)

    def show(self, collection, project, index):
        self.reset()
        self.resources = ResourceRegistry(project.config.resources)
        self.width = max(220, self.winfo_width() - 24)
        self.height = max(220, self.winfo_height() - 24)
        subject = collection.subject
        config = project.config
        self.profile = config.style_profile
        self.scale = 96 / 72
        if subject in {"slides", "components"}:
            self._slide(config, index, subject == "components")
        else:
            width = self.width - 32
            paper = self._paper = self.create_rectangle(
                12, 12, self.width + 12, self.height + 12, fill="#ffffff", outline=""
            )
            if subject == "charts":
                figure = config.resources.figures[index]
                self._image(figure.id, 28, 28, width, self.height - 32)
                bottom = self.height
            elif subject == "tables":
                bottom = self._table(config.resources.tables[index].id, 28, 28, width)
            elif subject == "references":
                bottom = self._text(
                    config.bibliography_style.format_entry(config.references[index]),
                    28,
                    28,
                    width,
                    "bibliography",
                )
            else:
                number = index if subject == "sections" else collection.parent
                section = config.sections[number]
                self.plan = plan_document(config)
                self.citations = CitationRegistry.from_document(config)
                self.footnotes = config.footnotes
                bottom = 28
                eff_page = next(
                    (config.sections[i].page for i in range(number, -1, -1) if config.sections[i].page is not None),
                    None,
                )
                eff_header = (
                    eff_page.resolve_header(self.profile, first_section=(number == 0))
                    if eff_page
                    else self.profile.header
                )
                eff_footer = (
                    eff_page.resolve_footer(self.profile, first_section=(number == 0))
                    if eff_page
                    else self.profile.footer
                )
                if eff_header.is_active:
                    active_hdr = eff_header.first if (number == 0 and eff_header.has_first) else eff_header
                    bottom = self._band(eff_header, bottom, width, "header", zones=active_hdr)
                if getattr(section, "title", None):
                    title = self._resolve(section.title)
                    is_appendix = section.type == "content" and section.role == "appendix"
                    prefix = self.plan.heading_prefix(section) if section.type == "content" else ""
                    if is_appendix and prefix:
                        bottom = self._text(prefix, 28, bottom, width, "appendix_label")
                    if section.type == "content" and section.appendix_status:
                        bottom = self._text(self._resolve(section.appendix_status), 28, bottom, width, "appendix_label")
                    if prefix and not is_appendix:
                        title = f"{prefix} {title}"
                    level = getattr(section, "level", 1)
                    bottom = self._text(title, 28, bottom, width, f"heading_{level}")
                elif section.type == "content" and section.appendix_status:
                    bottom = self._text(self._resolve(section.appendix_status), 28, bottom, width, "appendix_label")
                if section.type == "bibliography":
                    for n, reference in self.citations.used_entries():
                        value = section.prefix.format(number=n) + self.citations.format_entry(reference)
                        bottom = self._text(value, 28, bottom, width, "bibliography")
                elif section.type == "glossary":
                    entries = section.ordered_entries()
                    if section.layout == "table" and entries:
                        col_w = width / 2
                        for entry in entries:
                            term_text = self._resolve(entry.term)
                            def_text = self._resolve(entry.definition)
                            top = bottom
                            b1 = self._text(term_text, 32, top + 4, col_w - 8, "glossary")
                            b2 = self._text(def_text, 28 + col_w + 4, top + 4, col_w - 8, "glossary")
                            bottom = max(b1, b2)
                            rect = self.create_rectangle(28, top, 28 + width, bottom - 4, outline="#adbec3")
                            self.tag_lower(rect)
                            self.tag_raise(rect, self._paper)
                    else:
                        for entry in entries:
                            value = self._resolve(f"{entry.term} – {entry.definition}")
                            bottom = self._text(value, 28, bottom, width, "glossary")
                elif section.type == "toc":
                    for item in config.sections:
                        if item.type == "content" and item.title and item.include_in_toc:
                            bottom = self._text(self._resolve(item.title), 28, bottom, width, "toc_entry")
                elif section.type in ("list_of_figures", "list_of_tables", "list_of_listings"):
                    for item in config.sections:
                        if item.type != "content":
                            continue
                        for block in iter_blocks(item.content or ()):
                            caption = ""
                            if section.type == "list_of_figures" and block.type == "figure":
                                caption = self.plan.caption(block, self.resources.figure(block.ref).caption)
                            elif section.type == "list_of_figures" and block.type == "figure_group":
                                caption = self.plan.caption(block)
                            elif section.type == "list_of_tables" and block.type == "table":
                                caption = self.plan.caption(block, self.resources.table(block.ref).caption)
                            elif section.type == "list_of_listings" and block.type == "code":
                                caption = self.plan.caption(block)
                            if caption:
                                bottom = self._text(self._resolve(caption), 28, bottom, width, "toc_entry")
                elif (custom := preview_text("section", section)) is not None:
                    bottom = self._text(custom, 28, bottom, width)
                blocks = section.content if section.type == "content" else ()
                if subject == "blocks" and not collection.markdown:
                    blocks = [blocks[index]]
                for block in blocks:
                    bottom = self._block(block, bottom, width)
                if eff_footer.is_active:
                    active_ftr = eff_footer.first if (number == 0 and eff_footer.has_first) else eff_footer
                    bottom = self._band(
                        eff_footer, max(bottom + 8, self.height - 28), width, "footer", zones=active_ftr
                    )
            self.coords(paper, 12, 12, self.width + 12, max(bottom + 18, self.height + 12))
        bounds = self.bbox("all")
        if bounds:
            self.configure(scrollregion=(0, 0, self.width + 24, bounds[3] + 12))

    def _slide(self, config, slide_index: int, show_slots):
        from docgen.config.presentation_layout import chrome_regions, section_titles, slide_regions

        slide = config.slides[slide_index]
        profile = config.style_profile.for_variant(slide.variant)
        self.profile = profile
        scale = min(self.width / profile.slide_width_inches, self.height / profile.slide_height_inches)
        self.scale = scale / 72
        width = scale * profile.slide_width_inches
        height = scale * profile.slide_height_inches
        x0 = (self.width - width) / 2 + 12
        self.create_rectangle(x0, 12, x0 + width, height + 12, fill=profile.background_color, outline="")

        def coords(box):
            return x0 + box.x * width, 12 + box.y * height, box.width * width, box.height * height

        sec_titles = section_titles(config.slides)
        regions = list(slide_regions(config, slide, self.resources))
        chrome = list(
            chrome_regions(profile, slide_index + 1, len(config.slides), section_title=sec_titles[slide_index])
        )
        for region in (*regions, *chrome):
            x, y, w, h = coords(region.box)
            if region.role == "card":
                has_border = bool(profile.card_border_color and profile.card_border_width_pt > 0)
                self.create_rectangle(
                    x,
                    y,
                    x + w,
                    y + h,
                    fill=profile.card_fill_color or "",
                    outline=profile.card_border_color if has_border else "",
                    width=max(1, round(profile.card_border_width_pt)) if has_border else 0,
                )
                if profile.card_accent_bar:
                    bar_h = max(2, min(6, h * 0.08))
                    self.create_rectangle(x, y, x + w, y + bar_h, fill=profile.accent_color, outline="")
            elif region.role == "figure":
                self._image(region.value, x, y, w, h)
            elif region.role == "logo" and region.image_path is not None and region.image_path.is_file():
                self._image_file(region.image_path, x, y, w, h)
            elif region.role == "table":
                self._table(region.value, x, y, w, h, table_options=region.table_options)
            elif region.role in {"rule", "progress_bar", "progress_track"}:
                self.create_rectangle(x, y, x + w, y + h, fill=region.value, outline="")
            elif region.role == "code":
                code_cfg = profile.code
                has_border = bool(code_cfg.border_color and code_cfg.border_width_pt > 0)
                self.create_rectangle(
                    x,
                    y,
                    x + w,
                    y + h,
                    fill=code_cfg.background_color or "",
                    outline=code_cfg.border_color if has_border else "",
                    width=max(1, round(code_cfg.border_width_pt)) if has_border else 0,
                )
                raw_lines = region.value.replace("\r\n", "\n").replace("\r", "\n").splitlines()
                if region.line_numbers and raw_lines:
                    pad = len(str(len(raw_lines)))
                    text = "\n".join(f"{n:>{pad}}  {line}" for n, line in enumerate(raw_lines, 1))
                else:
                    text = region.value
                self.create_text(
                    x + 4,
                    y + 4,
                    width=max(1, w - 8),
                    anchor="nw",
                    justify="left",
                    text=text,
                    **self._appearance("code"),
                )
            else:
                style = getattr(profile.styles, region.role)
                align = style.alignment.value
                align = align if align in ("center", "right") else "left"
                dx, horizontal = {"center": (0.5, ""), "left": (0, "w"), "right": (1, "e")}[align]
                dy, vertical = {"middle": (0.5, ""), "top": (0, "n"), "bottom": (1, "s")}[region.anchor]
                self.create_text(
                    x + dx * w,
                    y + dy * h,
                    width=max(1, w),
                    anchor=vertical + horizontal or "center",
                    justify=align,
                    text=visible_text(region.value, region.markup),
                    **self._appearance(region.role),
                )
        if show_slots:
            for slot, box in profile.layout.slots(slide.layout).items():
                x, y, w, h = coords(box)
                self.slots[slot] = (x, y, x + w, y + h)
                self.create_rectangle(
                    *self.slots[slot], dash=(3, 3), outline="#007975", tags=("slot:" + slot,)
                )

    def _image_file(self, path: Path, x, y, width, height):
        with TemporaryDirectory(prefix="docgen-preview-") as directory:
            target = path
            if path.suffix.lower() == ".svg":
                from docgen.config.svg import rasterize_svg_to_png, validate_svg

                target = rasterize_svg_to_png(validate_svg(path), Path(directory) / "svg.png")
            with Image.open(target) as source:
                source.thumbnail((max(1, int(width)), max(1, int(height))))
                picture = ImageTk.PhotoImage(source, master=self)
        self.images.append(picture)
        self.create_image(x + width / 2, y + height / 2, image=picture)

    def slot_at(self, event):
        x, y = self.canvasx(event.x), self.canvasy(event.y)
        return next((name for name, (l, t, r, b) in self.slots.items() if l <= x <= r and t <= y <= b), None)

    def _image(self, ref, x, y, width, height):
        figure = self.resources.figure(ref)
        with TemporaryDirectory(prefix="docgen-preview-") as directory:
            if figure.type == "image":
                if figure.path.suffix.lower() == ".svg":
                    from docgen.config.svg import rasterize_svg_to_png, validate_svg

                    path = rasterize_svg_to_png(validate_svg(figure.path), Path(directory) / "svg.png")
                else:
                    path = figure.path
            else:
                from docgen.diagrams import DiagramRegistry

                path = DiagramRegistry.render(figure, Path(directory))
            with Image.open(path) as source:
                source.thumbnail((max(1, int(width)), max(1, int(height))))
                picture = ImageTk.PhotoImage(source, master=self)
        self.images.append(picture)
        self.create_image(x + width / 2, y + height / 2, image=picture)

    def _appearance(self, role, max_size=None):
        if isinstance(self.profile, DocumentStyleProfile):
            style = self.profile.styles.resolved(role)
            family, color = style.font_name, style.color
        else:
            style = getattr(self.profile.styles, role)
            family = style.font_name or ("Courier New" if role == "code" else self.profile.font_name)
            color = self.profile.color(role)
        options = {"fill": color}
        if family and style.font_size_pt:
            size = max(5, round(style.font_size_pt * self.scale))
            weight = "bold" if style.bold else "normal"
            slant = "italic" if style.italic else "roman"
            options["font"] = (family, -min(size, max_size or size), weight, slant)
        return options

    def _table(self, ref, x, y, width, height=None, *, block=None, table_options=None):
        data = self.resources.table(ref)
        opt = block if block is not None else table_options
        markup = opt.effective_markup(data) if opt is not None else data.markup
        math = opt.effective_math(data) if opt is not None else data.math
        zebra = getattr(table_options, "zebra_fill_color", None) if table_options is not None else None
        hl_rows = set(getattr(table_options, "highlight_rows", ())) if table_options is not None else set()
        hl_cols = set(getattr(table_options, "highlight_columns", ())) if table_options is not None else set()
        rows = ([data.headers] if data.headers else []) + data.rows
        column_width = width / len(rows[0])
        row_height = height / len(rows) if height else 24
        for ri, row in enumerate(rows):
            top = y + row_height * ri
            header = ri == 0 and bool(data.headers)
            body_idx = ri - int(bool(data.headers))
            if isinstance(self.profile, DocumentStyleProfile):
                tbl_style = self.profile.tables
                base_fill = (
                    tbl_style.header_fill_color
                    if header
                    else (tbl_style.zebra_fill_color if body_idx % 2 == 1 else None)
                )
                outline = (tbl_style.border_color or "#adbec3") if tbl_style.borders == "grid" else ""
            else:
                if header:
                    base_fill = self.profile.table_header_fill_color
                elif body_idx in hl_rows:
                    base_fill = self.profile.highlight_fill_color()
                elif zebra and body_idx % 2 == 1:
                    base_fill = zebra
                else:
                    base_fill = self.profile.table_cell_fill_color
                outline = "#adbec3"
            role = "table_header" if header else "table_cell"
            appearance = self._appearance(role, max(5, int(row_height * 0.7)))
            for ci, value in enumerate(row):
                left = x + ci * column_width
                fill = (
                    self.profile.highlight_fill_color()
                    if (not header and not isinstance(self.profile, DocumentStyleProfile) and ci in hl_cols)
                    else base_fill
                )
                self.create_rectangle(
                    left,
                    top,
                    left + column_width,
                    top + row_height,
                    fill=fill or "",
                    outline=outline,
                )
                cell_text = visible_text(str(value), markup, math)
                if isinstance(self.profile, DocumentStyleProfile) and hasattr(self, "citations"):
                    cell_text = self._resolve(cell_text)
                self.create_text(
                    left + 3,
                    top + row_height / 2,
                    anchor="w",
                    text=cell_text[: max(1, int(column_width / 7))],
                    **appearance,
                )
            if isinstance(self.profile, DocumentStyleProfile) and self.profile.tables.borders == "booktabs":
                rule_color = self.profile.tables.border_color or "#000000"
                if ri == 0:
                    self.create_line(x, top, x + width, top, fill=rule_color, width=2)
                if header:
                    self.create_line(x, top + row_height, x + width, top + row_height, fill=rule_color, width=1)
                if ri == len(rows) - 1:
                    self.create_line(x, top + row_height, x + width, top + row_height, fill=rule_color, width=2)
        return y + len(rows) * row_height + 12

    def _band(self, band, y, width, role, *, zones=None):
        active = zones if zones is not None else band
        if not active.is_active:
            return y

        def render_text(value: str | None) -> str:
            if not value:
                return ""
            return (
                value.replace("{{field:page}}", "1")
                .replace("{{field:page_count}}", "…")
                .replace("{{field:pages}}", "…")
            )

        if role == "footer":
            self.create_line(28, y - 4, 28 + width, y - 4, fill=band.border_color or "#d0d7de")
        appearance = self._appearance(role)
        max_bottom = y + 14
        band_zones = (
            ("left", 28, "nw"),
            ("center", 28 + width / 2, "n"),
            ("right", 28 + width, "ne"),
        )
        for name, x_pos, anchor in band_zones:
            text = render_text(getattr(active, name))
            if active.logo is not None and active.logo.position == name and active.logo.path.is_file():
                with TemporaryDirectory(prefix="docgen-logo-") as logo_tmp:
                    logo_target = active.logo.path
                    if logo_target.suffix.lower() == ".svg":
                        from docgen.config.svg import rasterize_svg_to_png, validate_svg

                        logo_target = rasterize_svg_to_png(
                            validate_svg(logo_target), Path(logo_tmp) / "logo.png"
                        )
                    with Image.open(logo_target) as source:
                        source.thumbnail((max(16, int(width * 0.25)), 24))
                        picture = ImageTk.PhotoImage(source, master=self)
                self.images.append(picture)
                img_x = x_pos + (picture.width() / 2 if name == "left" else (-picture.width() / 2 if name == "right" else 0))
                self.create_image(img_x, y + 12, image=picture)
                max_bottom = max(max_bottom, y + 26)
                if name == "left" and text:
                    x_pos += picture.width() + 6
                elif name == "right" and text:
                    x_pos -= picture.width() + 6
            if text:
                item = self.create_text(x_pos, y, text=text, anchor=anchor, **appearance)
                max_bottom = max(max_bottom, self.bbox(item)[3] + 6)
        if role == "header":
            self.create_line(28, max_bottom, 28 + width, max_bottom, fill=band.border_color or "#d0d7de")
            max_bottom += 10
        return max_bottom

    def _text(self, value, x, y, width, role="body"):
        text = str(value)
        if isinstance(self.profile, DocumentStyleProfile) and self.profile.styles.resolved(role).all_caps:
            text = text.upper()
        item = self.create_text(
            x,
            y,
            text=text,
            width=max(1, width),
            anchor="nw",
            **self._appearance(role),
        )
        return self.bbox(item)[3] + 12

    def _resolve(self, text):
        value = "".join(
            f" ({part})" if is_note else part for is_note, part in note_fragments(text, self.footnotes)
        )
        value = value.replace("{{field:page_count}}", "…").replace("{{field:pages}}", "…")
        value = self.plan.strip_pagerefs(value)
        return self.citations.replace(self.plan.resolve(value))

    def _block(self, block, y, width, *, x=28):
        custom = preview_text("block", block)
        if custom is not None:
            return self._text(custom, x, y, width)
        if block.type == "figure":
            self._image(block.ref, x, y, width, width * 0.6)
            y += width * 0.6 + 12
            caption = self.plan.caption(block, self.resources.figure(block.ref).caption)
            if caption:
                y = self._text(self._resolve(caption), x, y, width, "figure_caption")
            return self._text(self._resolve(block.note), x, y, width, "note") if block.note else y
        if block.type == "figure_group":
            cols = min(block.columns, len(block.subfigures))
            cell_w = width / cols
            for idx, sub in enumerate(block.subfigures):
                col = idx % cols
                if idx and col == 0:
                    y += cell_w * 0.65 + 24
                self._image(sub.ref, x + col * cell_w, y, cell_w - 8, cell_w * 0.6)
            y += cell_w * 0.65 + 24
            caption = self.plan.caption(block)
            if caption:
                y = self._text(self._resolve(caption), x, y, width, "figure_caption")
            return self._text(self._resolve(block.note), x, y, width, "note") if block.note else y
        if block.type == "table":
            caption = self.plan.caption(block, self.resources.table(block.ref).caption)
            if caption:
                y = self._text(self._resolve(caption), x, y, width, "table_caption")
            y = self._table(block.ref, x, y, width, block=block)
            return self._text(self._resolve(block.note), x, y, width, "note") if block.note else y
        if block.type == "blockquote":
            bq = self.profile.blockquote
            top = y
            y = self._text(
                self._resolve(visible_text(block.text, block.markup, block.math)),
                x + 12,
                y + 4,
                max(20, width - 16),
                "blockquote",
            )
            if block.attribution:
                y = self._text(
                    self._resolve(visible_text(block.attribution, block.markup, block.math)),
                    x + 12,
                    y - 4,
                    max(20, width - 16),
                    "blockquote_attribution",
                )
            rect = self.create_rectangle(x + 2, top, x + width, y - 4, fill=bq.background_color or "", outline="")
            bar = self.create_rectangle(x + 2, top, x + 6, y - 4, fill=bq.border_color, outline="")
            self.tag_lower(rect)
            self.tag_raise(rect, self._paper)
            self.tag_raise(bar, rect)
            return y + 4
        if block.type == "callout":
            co = self.profile.callout.for_variant(block.variant)
            top = y
            y += 4
            title = block.resolved_title()
            if title:
                y = self._text(
                    self._resolve(visible_text(title, block.markup)),
                    x + 12,
                    y,
                    max(20, width - 16),
                    "callout_title",
                )
            if block.text is not None:
                y = self._text(
                    self._resolve(visible_text(block.text, block.markup, block.math)),
                    x + 12,
                    y - 4,
                    max(20, width - 16),
                    "callout",
                )
            elif block.content:
                for child in block.content:
                    y = self._block(child, y - 4, max(20, width - 16), x=x + 12)
            rect = self.create_rectangle(x + 2, top, x + width, y - 4, fill=co.background_color, outline="")
            bar = self.create_rectangle(x + 2, top, x + 7, y - 4, fill=co.border_color, outline="")
            self.tag_lower(rect)
            self.tag_raise(rect, self._paper)
            self.tag_raise(bar, rect)
            return y + 4
        if block.type == "code":
            caption = self.plan.caption(block)
            if caption:
                y = self._text(self._resolve(caption), x, y, width, "listing_caption")
            raw_lines = block.lines()
            if block.line_numbers and raw_lines:
                pad = len(str(len(raw_lines)))
                code_text = "\n".join(f"{n:>{pad}}  {line}" for n, line in enumerate(raw_lines, 1))
            else:
                code_text = block.code or ""
            top = y
            y = self._text(code_text, x + 6, y + 4, max(20, width - 12), "code")
            code_cfg = self.profile.code
            if code_cfg.background_color or code_cfg.border_color:
                has_border = bool(code_cfg.border_color and code_cfg.border_width_pt > 0)
                rect = self.create_rectangle(
                    x,
                    top,
                    x + width,
                    y - 4,
                    fill=code_cfg.background_color or "",
                    outline=code_cfg.border_color if has_border else "",
                    width=max(1, round(code_cfg.border_width_pt)) if has_border else 0,
                )
                self.tag_lower(rect)
                self.tag_raise(rect, self._paper)
            return y + 4
        role = "body"
        if block.type in ("bullet_list", "numbered_list"):
            role = "list"
            lists = self.profile.lists
            if block.type == "bullet_list":
                bullet = lists.level_bullet(block.level)
                value = "\n".join(f"{bullet} {item}" for item in block.items)
            else:
                fmt = block.format if block.format is not None else lists.level_number_format(block.level)
                if fmt == "letter":
                    alphabet = lists.level_letter_alphabet(block.level)
                    suffix = lists.level_letter_suffix(block.level)
                    value = "\n".join(
                        f"{alphabet[block.start - 1 + offset]}{suffix} {item}"
                        for offset, item in enumerate(block.items)
                    )
                else:
                    suffix = lists.level_number_suffix(block.level)
                    value = "\n".join(f"{i}{suffix} {item}" for i, item in enumerate(block.items, block.start))
        elif block.type == "form":
            role = "form"
            value = "\n".join("    ".join(cell.text for cell in row) for row in block.rows)
        elif block.type == "page_break":
            value = "— Разрыв страницы —"
        else:
            value = getattr(block, "text", None) or getattr(block, "expression", None) or block.type
        if block.type == "heading":
            role = f"heading_{block.level}"
            if prefix := self.plan.heading_prefix(block):
                value = f"{prefix} {value}"
        elif block.type == "formula":
            role = "formula"
        return self._text(self._resolve(value), x, y, width, role)
