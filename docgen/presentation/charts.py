"""PowerPoint charts with editable embedded Excel data."""

from io import BytesIO

from matplotlib.colors import to_hex
from pptx.chart.data import CategoryChartData, XyChartData
from pptx.dml.color import RGBColor
from pptx.enum.chart import XL_CHART_TYPE, XL_DATA_LABEL_POSITION
from xlsxwriter import Workbook

from docgen.config.resources import MultiSeriesFigure, ScatterFigure

_CHART_TYPES = {
    "bar": XL_CHART_TYPE.COLUMN_CLUSTERED,
    "horizontal_bar": XL_CHART_TYPE.BAR_CLUSTERED,
    "line": XL_CHART_TYPE.LINE,
    "multi_line": XL_CHART_TYPE.LINE,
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


def _data(resource):
    if isinstance(resource, ScatterFigure):
        data = _XyData()
        series = data.add_series(resource.title or resource.id)
        for x, y in zip(resource.x, resource.y):
            series.add_data_point(x, y)
        return data
    data = _CategoryData()
    data.categories = resource.labels
    if isinstance(resource, MultiSeriesFigure):
        for name, values in resource.series.items():
            data.add_series(name, values)
    else:
        data.add_series(resource.title or resource.id, resource.values)
    return data


def add_chart(slide, geometry, resource):
    shape = slide.shapes.add_chart(_CHART_TYPES[resource.type], *geometry, _data(resource))
    chart = shape.chart
    chart.has_title = False
    multi = isinstance(resource, MultiSeriesFigure)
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
    targets = chart.series if isinstance(resource, MultiSeriesFigure) else chart.series[0].points
    for index, target in enumerate(targets):
        fill = target.format.fill
        fill.solid()
        fill.fore_color.rgb = palette_rgb[index % len(palette_rgb)]
