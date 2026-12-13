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


_LINE_STYLES = {"solid": "-", "dashed": "--", "dotted": ":", "dashdot": "-."}


def apply_axes_options(axes, resource) -> None:
    if resource.title:
        axes.set_title(resource.title)
    options = resource.options
    if isinstance(options, ChartOptions):
        if axes.name == "polar":
            if options.ylim:
                axes.set_ylim(*options.ylim)
            if options.grid:
                axes.grid(True, alpha=0.35)
            return
        if options.xscale != "linear":
            axes.set_xscale(options.xscale)
        if options.yscale != "linear":
            axes.set_yscale(options.yscale)
        if options.xlabel:
            axes.set_xlabel(options.xlabel)
        if options.ylabel:
            axes.set_ylabel(options.ylabel)
        if options.xlim:
            axes.set_xlim(*options.xlim)
        if options.ylim:
            axes.set_ylim(*options.ylim)
        if options.xtick_rotation:
            rot = options.xtick_rotation
            ha = "right" if 0 < rot < 90 else ("left" if -90 < rot < 0 else "center")
            for tick in axes.get_xticklabels():
                tick.set_rotation(rot)
                tick.set_horizontalalignment(ha)
        if options.grid:
            axis = "x" if resource.type in ("horizontal_bar", "stacked_horizontal_bar", "gantt") else "y"
            axes.grid(axis=axis, alpha=0.3)
        for ref_line in options.reference_lines:
            color = "black" if options.monochrome else (ref_line.color or foreground(options))
            linestyle = _LINE_STYLES[ref_line.style]
            if ref_line.axis == "y":
                axes.axhline(
                    ref_line.value,
                    color=color,
                    linestyle=linestyle,
                    linewidth=ref_line.width,
                    zorder=4,
                )
                if ref_line.label:
                    axes.text(
                        0.99,
                        ref_line.value,
                        ref_line.label,
                        transform=axes.get_yaxis_transform(),
                        ha="right",
                        va="bottom",
                        color=color,
                        fontsize=max(7, (options.font_size_pt or 10) - 1),
                        zorder=5,
                    )
            else:
                axes.axvline(
                    ref_line.value,
                    color=color,
                    linestyle=linestyle,
                    linewidth=ref_line.width,
                    zorder=4,
                )
                if ref_line.label:
                    axes.text(
                        ref_line.value,
                        0.98,
                        ref_line.label,
                        transform=axes.get_xaxis_transform(),
                        ha="right",
                        va="top",
                        rotation=90,
                        color=color,
                        fontsize=max(7, (options.font_size_pt or 10) - 1),
                        zorder=5,
                    )
        labels = getattr(resource, "labels", None)
        is_boxplot = getattr(resource, "type", None) == "boxplot"
        if labels is None:
            if is_boxplot and hasattr(resource, "series"):
                labels = list(resource.series)
            elif hasattr(resource, "columns"):
                labels = list(resource.columns)
        for ann in options.annotations:
            if isinstance(ann.x, str) and labels is not None:
                idx = labels.index(ann.x)
                x_val = idx + 1 if is_boxplot else idx
            else:
                x_val = (ann.x + 1) if is_boxplot else ann.x
            color = "black" if options.monochrome else (ann.color or foreground(options))
            arrowprops = {"arrowstyle": "->", "color": color, "lw": 1.0} if ann.arrow else None
            axes.annotate(
                ann.text,
                xy=(x_val, ann.y),
                xytext=(ann.dx, ann.dy),
                textcoords="offset points",
                color=color,
                fontsize=max(7, (options.font_size_pt or 10) - 1),
                ha="center",
                arrowprops=arrowprops,
                zorder=6,
            )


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
