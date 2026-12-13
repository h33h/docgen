"""Editable Word charts and their embedded workbook, without PowerPoint imports."""

from io import BytesIO
from zipfile import ZipFile

from docx.opc.constants import CONTENT_TYPE as CT, RELATIONSHIP_TYPE as RT
from docx.opc.part import Part, XmlPart
from docx.oxml import OxmlElement
from docx.oxml.ns import nsmap, qn
from lxml import etree
from matplotlib.colors import to_hex
from xlsxwriter import Workbook

from docgen.config.resources import ComboFigure, MultiSeriesFigure, PieFigure, ScatterFigure
from docgen.diagrams.base import palette


_TYPES = {
    "bar": "column", "horizontal_bar": "bar", "grouped_bar": "column",
    "stacked_bar": "column", "scatter": "scatter", "pie": "pie",
    "donut": "doughnut", "line": "line", "multi_line": "line", "area": "area",
}


def _number_format(options) -> str | None:
    if options.value_decimals is None and not options.value_suffix:
        return None
    digits = options.value_decimals
    base = "General" if digits is None else ("0." + "0" * digits if digits else "0")
    suffix = options.value_suffix.replace('"', '""')
    return base + (f'"{suffix}"' if suffix else "")


def _series_options(resource, index, *, is_line: bool = False):
    options = {}
    if isinstance(resource, PieFigure):
        if resource.options.show_percentages:
            options["data_labels"] = {"percentage": True}
    elif resource.options.show_values:
        labels = {"value": True}
        num_format = _number_format(resource.options)
        if num_format is not None:
            labels["num_format"] = num_format
        options["data_labels"] = labels
    colors = [to_hex(color) for color in palette(resource) or []]
    if colors:
        color = colors[index % len(colors)]
        if is_line or resource.type in ("line", "multi_line"):
            options["line"] = {"color": color}
        elif isinstance(resource, (MultiSeriesFigure, ComboFigure)) or resource.type == "area":
            options["fill"] = {"color": color}
        elif resource.type == "scatter":
            options["marker"] = {"type": "circle", "fill": {"color": color}, "border": {"color": color}}
        else:
            options["points"] = [
                {"fill": {"color": colors[i % len(colors)]}} for i in range(len(resource.labels))
            ]
    return options


def _combo_workbook(workbook: Workbook, sheet, resource: ComboFigure):
    categories = resource.labels
    bar_series = resource.bar_series()
    line_series = resource.line_series()
    sheet.write_column(1, 0, categories)

    bar_chart = workbook.add_chart({"type": "column"})
    line_chart = workbook.add_chart({"type": "line"})
    opts = resource.options
    use_secondary = bool(
        opts.secondary_axis or opts.secondary_ylabel is not None or opts.secondary_ylim is not None
    )

    col = 1
    for idx, (name, values) in enumerate(bar_series.items()):
        sheet.write_string(0, col, name)
        sheet.write_column(1, col, values)
        bar_chart.add_series({
            "name": ["Data", 0, col],
            "categories": ["Data", 1, 0, len(categories), 0],
            "values": ["Data", 1, col, len(values), col],
            **_series_options(resource, idx, is_line=False),
        })
        col += 1

    bar_count = len(bar_series)
    for l_idx, (name, values) in enumerate(line_series.items()):
        sheet.write_string(0, col, name)
        sheet.write_column(1, col, values)
        series_cfg = {
            "name": ["Data", 0, col],
            "categories": ["Data", 1, 0, len(categories), 0],
            "values": ["Data", 1, col, len(values), col],
            **_series_options(resource, bar_count + l_idx, is_line=True),
        }
        if use_secondary:
            series_cfg["y2_axis"] = True
        line_chart.add_series(series_cfg)
        col += 1

    metadata = col
    if use_secondary:
        y2_opts: dict = {}
        if opts.secondary_ylim:
            y2_opts["min"], y2_opts["max"] = opts.secondary_ylim
        if opts.secondary_ylabel:
            sheet.write_string(3, metadata, opts.secondary_ylabel)
            y2_opts["name"] = ["Data", 3, metadata]
        if y2_opts:
            line_chart.set_y2_axis(y2_opts)

    bar_chart.combine(line_chart)
    if resource.title:
        sheet.write_string(0, metadata, resource.title)
        bar_chart.set_title({"name": ["Data", 0, metadata]})
    if opts.legend == "off":
        bar_chart.set_legend({"none": True})
    for row, (setter, title, limits, numeric) in enumerate(
        (
            (bar_chart.set_x_axis, opts.xlabel, opts.xlim, False),
            (bar_chart.set_y_axis, opts.ylabel, opts.ylim, True),
        ),
        1,
    ):
        axis_opts = {}
        if row == 2:
            axis_opts["major_gridlines"] = {"visible": opts.grid}
        if numeric and limits:
            axis_opts["min"], axis_opts["max"] = limits
        if title:
            sheet.write_string(row, metadata, title)
            axis_opts["name"] = ["Data", row, metadata]
        setter(axis_opts)
    sheet.insert_chart("E5", bar_chart)


def _workbook(resource) -> bytes:
    stream = BytesIO()
    with Workbook(stream, {
        "in_memory": True, "strings_to_formulas": False, "strings_to_urls": False,
    }) as workbook:
        sheet = workbook.add_worksheet("Data")
        if isinstance(resource, ComboFigure):
            _combo_workbook(workbook, sheet, resource)
        else:
            setup = {"type": _TYPES[resource.type]}
            if resource.type == "stacked_bar":
                setup["subtype"] = "stacked"
            chart = workbook.add_chart(setup)
            if isinstance(resource, ScatterFigure):
                categories = resource.x
                series = {resource.title or resource.id: resource.y}
            elif isinstance(resource, MultiSeriesFigure):
                categories, series = resource.labels, resource.series
            else:
                categories = resource.labels
                series = {resource.title or resource.id: resource.values}
            sheet.write_column(1, 0, categories)
            for column, (name, values) in enumerate(series.items(), 1):
                # All strings are worksheet values. Only generated cell ranges become formulas.
                sheet.write_string(0, column, name)
                sheet.write_column(1, column, values)
                chart.add_series({
                    "name": ["Data", 0, column],
                    "categories": ["Data", 1, 0, len(categories), 0],
                    "values": ["Data", 1, column, len(values), column],
                    **_series_options(resource, column - 1),
                })
            metadata = len(series) + 1
            if resource.title:
                sheet.write_string(0, metadata, resource.title)
                chart.set_title({"name": ["Data", 0, metadata]})
            if not isinstance(resource, (MultiSeriesFigure, PieFigure)) or getattr(resource.options, "legend", "") == "off":
                chart.set_legend({"none": True})
            if not isinstance(resource, PieFigure):
                horizontal = resource.type == "horizontal_bar"
                for row, (setter, title, limits, numeric) in enumerate(
                    (
                        (
                            chart.set_x_axis,
                            resource.options.xlabel,
                            resource.options.xlim,
                            horizontal or isinstance(resource, ScatterFigure),
                        ),
                        (chart.set_y_axis, resource.options.ylabel, resource.options.ylim, not horizontal),
                    ),
                    1,
                ):
                    options = {}
                    if row == (1 if horizontal else 2):
                        options["major_gridlines"] = {"visible": resource.options.grid}
                    if numeric and limits:
                        options["min"], options["max"] = limits
                    if title:
                        sheet.write_string(row, metadata, title)
                        options["name"] = ["Data", row, metadata]
                    setter(options)
            sheet.insert_chart("E5", chart)
    return stream.getvalue()


def _add_parts(doc_part, workbook: bytes) -> str:
    """Reuse the generated OOXML chart and connect its data to the embedded copy."""
    with ZipFile(BytesIO(workbook)) as archive:
        root = etree.fromstring(archive.read("xl/charts/chart1.xml"))
    for settings in root.findall(qn("c:printSettings")):
        root.remove(settings)
    # Writer defaults omitted label switches to enabled when importing Word charts.
    # Maintain ECMA-376 CT_DLbls sequence order: numFmt, spPr, txPr, dLblPos, showLegendKey,
    # showVal, showCatName, showSerName, showPercent, showBubbleSize, separator, showLeaderLines, leaderLines, extLst.
    dlbls_order = (
        "dLbl",
        "delete",
        "numFmt",
        "spPr",
        "txPr",
        "dLblPos",
        "showLegendKey",
        "showVal",
        "showCatName",
        "showSerName",
        "showPercent",
        "showBubbleSize",
        "separator",
        "showLeaderLines",
        "leaderLines",
        "extLst",
    )
    order_rank = {qn("c:" + tag): idx for idx, tag in enumerate(dlbls_order)}
    for labels in root.iter(qn("c:dLbls")):
        for tag in ("showLegendKey", "showVal", "showCatName", "showSerName", "showPercent"):
            qtag = qn("c:" + tag)
            if labels.find(qtag) is None:
                rank = order_rank[qtag]
                insert_pos = len(labels)
                for idx, child in enumerate(labels):
                    if order_rank.get(child.tag, len(dlbls_order)) > rank:
                        insert_pos = idx
                        break
                labels.insert(insert_pos, etree.Element(qtag, val="0"))
    package = doc_part.package
    data = Part(package.next_partname("/word/embeddings/data%d.xlsx"), CT.SML_SHEET, workbook, package)
    chart = XmlPart(package.next_partname("/word/charts/chart%d.xml"), CT.DML_CHART, root, package)
    link = etree.SubElement(root, qn("c:externalData"))
    link.set(qn("r:id"), chart.relate_to(data, RT.PACKAGE))
    etree.SubElement(link, qn("c:autoUpdate"), val="0")
    return doc_part.relate_to(chart, RT.CHART)


def add_chart(paragraph, resource, width: int) -> None:
    rid = _add_parts(paragraph.part, _workbook(resource))
    shape_id = str(paragraph.part.next_id)
    w, h = resource.options.figsize
    inline = OxmlElement("wp:inline")
    etree.SubElement(inline, qn("wp:extent"), cx=str(width), cy=str(round(width * h / w)))
    etree.SubElement(inline, qn("wp:docPr"), id=shape_id, name=f"Chart {shape_id}")
    graphic = etree.SubElement(inline, qn("a:graphic"))
    data = etree.SubElement(graphic, qn("a:graphicData"), uri=nsmap["c"])
    etree.SubElement(data, qn("c:chart")).set(qn("r:id"), rid)
    paragraph.add_run()._r.add_drawing(inline)
