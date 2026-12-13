"""PowerPoint charts with editable embedded Excel data."""

from io import BytesIO

from lxml import etree
from matplotlib.colors import to_hex
from pptx.chart.data import CategoryChartData, XyChartData
from pptx.dml.color import RGBColor
from pptx.enum.chart import XL_CHART_TYPE, XL_DATA_LABEL_POSITION
from xlsxwriter import Workbook

from docgen.config.resources import ComboFigure, MultiSeriesFigure, ScatterFigure

_C_NS = "http://schemas.openxmlformats.org/drawingml/2006/chart"
_A_NS = "http://schemas.openxmlformats.org/drawingml/2006/main"

_CHART_TYPES = {
    "bar": XL_CHART_TYPE.COLUMN_CLUSTERED,
    "horizontal_bar": XL_CHART_TYPE.BAR_CLUSTERED,
    "line": XL_CHART_TYPE.LINE,
    "multi_line": XL_CHART_TYPE.LINE,
    "area": XL_CHART_TYPE.AREA,
    "combo": XL_CHART_TYPE.COLUMN_CLUSTERED,
    "grouped_bar": XL_CHART_TYPE.COLUMN_CLUSTERED,
    "stacked_bar": XL_CHART_TYPE.COLUMN_STACKED,
    "pie": XL_CHART_TYPE.PIE,
    "donut": XL_CHART_TYPE.DOUGHNUT,
    "scatter": XL_CHART_TYPE.XY_SCATTER,
}


class _LiteralWorkbook:
    @property
    def xlsx_blob(self):
        # Keep python-pptx's cell ranges but do not interpret user data as
        # formulas or external links in the embedded spreadsheet.
        stream = BytesIO()
        with Workbook(
            stream,
            {
                "in_memory": True,
                "strings_to_formulas": False,
                "strings_to_urls": False,
            },
        ) as workbook:
            self._workbook_writer._populate_worksheet(workbook, workbook.add_worksheet())
        return stream.getvalue()


class _CategoryData(_LiteralWorkbook, CategoryChartData):
    pass


class _XyData(_LiteralWorkbook, XyChartData):
    pass


def _c(tag: str) -> str:
    return f"{{{_C_NS}}}{tag}"


def _a(tag: str) -> str:
    return f"{{{_A_NS}}}{tag}"


def _data(resource):
    if isinstance(resource, ScatterFigure):
        data = _XyData()
        series = data.add_series(resource.title or resource.id)
        for x, y in zip(resource.x, resource.y):
            series.add_data_point(x, y)
        return data
    data = _CategoryData()
    data.categories = resource.labels
    if isinstance(resource, ComboFigure):
        for name, values in resource.bar_series().items():
            data.add_series(name, values)
        for name, values in resource.line_series().items():
            data.add_series(name, values)
    elif isinstance(resource, MultiSeriesFigure):
        for name, values in resource.series.items():
            data.add_series(name, values)
    else:
        data.add_series(resource.title or resource.id, resource.values)
    return data


def _insert_sp_pr(ser) -> etree._Element:
    """Return existing <c:spPr> or insert it at the schema-valid CT_BarSer/CT_LineSer position."""
    sp_pr = ser.find(_c("spPr"))
    if sp_pr is not None:
        return sp_pr
    sp_pr = etree.Element(_c("spPr"))
    # CT_BarSer / CT_LineSer order: idx, order, tx?, spPr?, ...
    insert_at = 0
    for idx, child in enumerate(ser):
        if child.tag in {_c("idx"), _c("order"), _c("tx")}:
            insert_at = idx + 1
    ser.insert(insert_at, sp_pr)
    return sp_pr


def _num_format_code(options) -> str | None:
    if options.value_decimals is None and not options.value_suffix:
        return None
    digits = options.value_decimals
    base = "General" if digits is None else ("0." + "0" * digits if digits else "0")
    suffix = options.value_suffix.replace('"', '""')
    return base + (f'"{suffix}"' if suffix else "")


def _apply_combo_xml(chart, resource: ComboFigure) -> None:
    from docgen.diagrams.base import palette

    plot_area = chart._chartSpace.chart.plotArea
    bar_chart = plot_area.find(_c("barChart"))
    if bar_chart is None:
        return
    bar_count = len(resource.bar_series())
    all_sers = bar_chart.findall(_c("ser"))
    bar_sers = all_sers[:bar_count]
    line_sers = all_sers[bar_count:]

    colors = palette(resource) or []
    hex_colors = [to_hex(color)[1:].upper() for color in colors]
    for idx, ser in enumerate(bar_sers):
        if hex_colors:
            sp_pr = _insert_sp_pr(ser)
            for old in list(sp_pr):
                sp_pr.remove(old)
            fill = etree.SubElement(sp_pr, _a("solidFill"))
            etree.SubElement(fill, _a("srgbClr"), val=hex_colors[idx % len(hex_colors)])

    opts = resource.options
    use_secondary = bool(
        opts.secondary_axis or opts.secondary_ylabel is not None or opts.secondary_ylim is not None
    )
    bar_ax_ids = [ax.get("val") for ax in bar_chart.findall(_c("axId"))]
    if use_secondary:
        existing_ids = {
            int(node.get("val"))
            for node in plot_area.findall(f".//{_c('axId')}")
            if node.get("val") and node.get("val").isdigit()
        }
        cat2_id = str(max(existing_ids, default=60000000) + 1)
        val2_id = str(int(cat2_id) + 1)
        line_ax_ids = [cat2_id, val2_id]
    else:
        line_ax_ids = bar_ax_ids

    line_chart = etree.Element(_c("lineChart"))
    etree.SubElement(line_chart, _c("grouping"), val="standard")
    for l_idx, ser in enumerate(line_sers):
        bar_chart.remove(ser)
        if hex_colors:
            color_hex = hex_colors[(bar_count + l_idx) % len(hex_colors)]
            sp_pr = _insert_sp_pr(ser)
            for old in list(sp_pr):
                sp_pr.remove(old)
            ln = etree.SubElement(sp_pr, _a("ln"), w="25400")
            fill = etree.SubElement(ln, _a("solidFill"))
            etree.SubElement(fill, _a("srgbClr"), val=color_hex)
        line_chart.append(ser)
    if opts.show_values:
        dlbls = etree.SubElement(line_chart, _c("dLbls"))
        fmt_code = _num_format_code(opts)
        if fmt_code is not None:
            etree.SubElement(dlbls, _c("numFmt"), formatCode=fmt_code, sourceLinked="0")
        etree.SubElement(dlbls, _c("dLblPos"), val="t")
        etree.SubElement(dlbls, _c("showLegendKey"), val="0")
        etree.SubElement(dlbls, _c("showVal"), val="1")
        etree.SubElement(dlbls, _c("showCatName"), val="0")
        etree.SubElement(dlbls, _c("showSerName"), val="0")
        etree.SubElement(dlbls, _c("showPercent"), val="0")
    etree.SubElement(line_chart, _c("marker"), val="1")
    for ax_id in line_ax_ids:
        etree.SubElement(line_chart, _c("axId"), val=ax_id)

    bar_index = list(plot_area).index(bar_chart)
    plot_area.insert(bar_index + 1, line_chart)

    if use_secondary:
        val2 = etree.SubElement(plot_area, _c("valAx"))
        etree.SubElement(val2, _c("axId"), val=val2_id)
        scaling = etree.SubElement(val2, _c("scaling"))
        etree.SubElement(scaling, _c("orientation"), val="minMax")
        if opts.secondary_ylim:
            etree.SubElement(scaling, _c("max"), val=str(opts.secondary_ylim[1]))
            etree.SubElement(scaling, _c("min"), val=str(opts.secondary_ylim[0]))
        etree.SubElement(val2, _c("delete"), val="0")
        etree.SubElement(val2, _c("axPos"), val="r")
        if opts.secondary_ylabel:
            title_el = etree.SubElement(val2, _c("title"))
            tx = etree.SubElement(title_el, _c("tx"))
            rich = etree.SubElement(tx, _c("rich"))
            etree.SubElement(rich, _a("bodyPr"), rot="-5400000", vert="horz")
            etree.SubElement(rich, _a("lstStyle"))
            p = etree.SubElement(rich, _a("p"))
            r = etree.SubElement(p, _a("r"))
            t = etree.SubElement(r, _a("t"))
            t.text = opts.secondary_ylabel
            etree.SubElement(title_el, _c("layout"))
            etree.SubElement(title_el, _c("overlay"), val="0")
        etree.SubElement(val2, _c("numFmt"), formatCode="General", sourceLinked="1")
        etree.SubElement(val2, _c("tickLblPos"), val="nextTo")
        etree.SubElement(val2, _c("crossAx"), val=cat2_id)
        etree.SubElement(val2, _c("crosses"), val="max")
        etree.SubElement(val2, _c("crossBetween"), val="between")

        cat2 = etree.SubElement(plot_area, _c("catAx"))
        etree.SubElement(cat2, _c("axId"), val=cat2_id)
        cat_scaling = etree.SubElement(cat2, _c("scaling"))
        etree.SubElement(cat_scaling, _c("orientation"), val="minMax")
        etree.SubElement(cat2, _c("delete"), val="1")
        etree.SubElement(cat2, _c("axPos"), val="b")
        etree.SubElement(cat2, _c("tickLblPos"), val="none")
        etree.SubElement(cat2, _c("crossAx"), val=val2_id)
        etree.SubElement(cat2, _c("crosses"), val="autoZero")
        etree.SubElement(cat2, _c("auto"), val="1")
        etree.SubElement(cat2, _c("lblAlgn"), val="ctr")
        etree.SubElement(cat2, _c("lblOffset"), val="100")


def add_chart(slide, geometry, resource):
    shape = slide.shapes.add_chart(_CHART_TYPES[resource.type], *geometry, _data(resource))
    chart = shape.chart
    chart.has_title = False
    multi = isinstance(resource, (MultiSeriesFigure, ComboFigure))
    circular = resource.type in ("pie", "donut")
    chart.has_legend = circular or (multi and resource.options.legend != "off")
    if chart.has_legend:
        chart.legend.include_in_layout = False
    plot = chart.plots[0]
    if resource.type == "stacked_bar":
        plot.overlap = 100
    if circular:
        plot.has_data_labels = resource.options.show_percentages
        if plot.has_data_labels:
            plot.data_labels.show_value = False
            plot.data_labels.show_percentage = True
    else:
        _axes(chart, resource)
    if isinstance(resource, ComboFigure):
        _apply_combo_xml(chart, resource)
    else:
        _colors(chart, resource)
    return shape


def _axes(chart, resource):
    options = resource.options
    plot = chart.plots[0]
    # python-pptx exposes no data labels on scatter plots.
    if not isinstance(resource, ScatterFigure):
        plot.has_data_labels = options.show_values
        if plot.has_data_labels:
            labels = plot.data_labels
            labels.show_value = True
            if resource.type in ("line", "multi_line"):
                labels.position = XL_DATA_LABEL_POSITION.ABOVE
            if options.value_decimals is not None or options.value_suffix:
                digits = options.value_decimals
                base = "General" if digits is None else ("0." + "0" * digits if digits else "0")
                suffix = options.value_suffix.replace('"', '""')
                labels.number_format = base + (f'"{suffix}"' if suffix else "")
    chart.value_axis.has_major_gridlines = options.grid
    horizontal = resource.type == "horizontal_bar"
    x, y = chart.category_axis, chart.value_axis
    if horizontal:
        x, y = y, x
    for axis, title, limits, numeric in (
        (x, options.xlabel, options.xlim, horizontal or isinstance(resource, ScatterFigure)),
        (y, options.ylabel, options.ylim, not horizontal),
    ):
        if title:
            axis.axis_title.text_frame.text = title
        if numeric and limits:
            axis.minimum_scale, axis.maximum_scale = limits


def _colors(chart, resource):
    from docgen.diagrams.base import palette

    colors = palette(resource)
    if not colors:
        return
    palette_rgb = [RGBColor.from_string(to_hex(color)[1:]) for color in colors]
    if resource.type in ("line", "multi_line"):
        for index, series in enumerate(chart.series):
            series.format.line.color.rgb = palette_rgb[index % len(palette_rgb)]
        return
    if resource.type == "scatter":
        series = chart.series[0]
        series.format.line.fill.background()
        series.marker.format.fill.solid()
        series.marker.format.fill.fore_color.rgb = palette_rgb[0]
        series.marker.format.line.color.rgb = palette_rgb[0]
        return
    if resource.type == "area":
        fill = chart.series[0].format.fill
        fill.solid()
        fill.fore_color.rgb = palette_rgb[0]
        return
    targets = chart.series if isinstance(resource, MultiSeriesFigure) else chart.series[0].points
    for index, target in enumerate(targets):
        fill = target.format.fill
        fill.solid()
        fill.fore_color.rgb = palette_rgb[index % len(palette_rgb)]
