"""Rendering utilities shared by all chart types."""

from matplotlib import cycler, rcParams
from matplotlib.colors import to_rgba

from docgen.config.data import ChartStyle
from docgen.config.resources import ChartOptions

_GRAY = ["#444444", "#aaaaaa", "#696969", "#cdcdcd", "#888888", "#222222"]


def foreground(options: ChartStyle) -> str:
    return "black" if options.monochrome else options.foreground_color or rcParams["text.color"]


def theme(options: ChartStyle) -> dict:
    settings = {
        "axes.spines.top": False,
        "axes.spines.right": False,
        "axes.axisbelow": True,
        "axes.facecolor": "white" if options.monochrome else options.background_color,
        "text.usetex": False,
    }
    if options.foreground_color or options.monochrome:
        color = foreground(options)
        for key in (
            "text.color",
            "axes.labelcolor",
            "axes.edgecolor",
            "xtick.color",
            "ytick.color",
            "grid.color",
        ):
            settings[key] = color
    if options.font_name:
        settings["font.family"] = [options.font_name]
    if options.font_size_pt:
        settings["font.size"] = options.font_size_pt
    palette = _GRAY if options.monochrome else options.palette
    if palette:
        settings["axes.prop_cycle"] = cycler(color=[to_rgba(color) for color in palette])
    return settings


def palette(resource):
    if resource.options.monochrome:
        return _GRAY
    return getattr(resource, "colors", None) or resource.options.palette


def apply_axes_options(axes, resource) -> None:
    if resource.title:
        axes.set_title(resource.title)
    options = resource.options
    if isinstance(options, ChartOptions):
        if options.xlabel:
            axes.set_xlabel(options.xlabel)
        if options.ylabel:
            axes.set_ylabel(options.ylabel)
        if options.xlim:
            axes.set_xlim(*options.xlim)
        if options.ylim:
            axes.set_ylim(*options.ylim)
        if options.grid:
            axis = "x" if resource.type in ("horizontal_bar", "gantt") else "y"
            axes.grid(axis=axis, alpha=0.3)


def label(value: float, options: ChartOptions) -> str:
    precision = options.value_decimals
    text = f"{value:g}" if precision is None else f"{value:.{precision}f}"
    return text + options.value_suffix


def label_bars(axes, bars, options: ChartOptions, center: bool = False) -> None:
    if options.show_values:
        axes.bar_label(
            bars,
            labels=[label(value, options) for value in bars.datavalues],
            label_type="center" if center else "edge",
            padding=0 if center else 3,
        )
