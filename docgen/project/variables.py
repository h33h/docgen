"""Single-pass text interpolation. Values are data, never expressions."""

import math
import re
from dataclasses import dataclass
from typing import Any

TOKEN = re.compile(r"\{\{(?:(var|metric|upper):)?([\w.-]+)(?:\|([^{}]*))?\}\}")
_PRECISION = re.compile(r"\.(\d+)f")
_MAX_PRECISION = 15


@dataclass(frozen=True)
class _MetricFormat:
    plus: bool = False
    comma: bool = False
    space: bool = False
    precision: int | None = None


def _parse_metric_modifier(modifier: str, token: str) -> _MetricFormat:
    if not modifier:
        raise ValueError(f"unsupported placeholder modifier in {token}")
    segments = re.split(r"[:|]", modifier)
    if any(not segment for segment in segments):
        raise ValueError(f"unsupported placeholder modifier in {token}")
    plus = False
    comma = False
    space = False
    precision: int | None = None
    for segment in segments:
        rest = segment
        if rest.startswith("+"):
            if plus:
                raise ValueError(f"duplicate '+' modifier in {token}")
            plus = True
            rest = rest[1:]
            if not rest:
                continue
        if rest == "comma":
            if comma:
                raise ValueError(f"duplicate 'comma' modifier in {token}")
            comma = True
        elif rest == "space":
            if space:
                raise ValueError(f"duplicate 'space' modifier in {token}")
            space = True
        elif match := _PRECISION.fullmatch(rest):
            digits = int(match[1])
            if precision is not None or digits > _MAX_PRECISION:
                raise ValueError(f"unsupported placeholder modifier in {token}")
            precision = digits
        else:
            raise ValueError(f"unsupported placeholder modifier in {token}")
    return _MetricFormat(plus=plus, comma=comma, space=space, precision=precision)


def _format_metric(value: str | int | float, fmt: _MetricFormat, token: str) -> str:
    if isinstance(value, str):
        if fmt.plus or fmt.space or fmt.precision is not None:
            raise ValueError(f"numeric metric required for modifier in {token}")
        return value.replace(".", ",") if fmt.comma else value

    number: int | float = value
    if number == 0:
        number = 0 if isinstance(number, int) else 0.0

    if fmt.precision is not None:
        if round(float(number), fmt.precision) == 0:
            number = 0.0
        sign_spec = "+" if fmt.plus else ""
        sep_spec = "," if fmt.space else ""
        formatted = f"{number:{sign_spec}{sep_spec}.{fmt.precision}f}"
    else:
        if isinstance(number, float) and number.is_integer():
            number = int(number)
        if isinstance(number, int):
            sign_spec = "+" if fmt.plus else ""
            sep_spec = "," if fmt.space else ""
            formatted = f"{number:{sign_spec}{sep_spec}d}"
        else:
            sign = "+" if fmt.plus and number >= 0 else ("-" if number < 0 else "")
            abs_str = str(abs(number))
            if "e" in abs_str or "E" in abs_str:
                formatted = sign + abs_str
            else:
                int_part, dot, frac_part = abs_str.partition(".")
                if fmt.space:
                    int_part = f"{int(int_part):,}"
                formatted = f"{sign}{int_part}{dot}{frac_part}"

    if fmt.space:
        formatted = formatted.replace(",", "\u00a0")
    if fmt.comma:
        formatted = formatted.replace(".", ",")
    return formatted


def expand_text(text: str, variables: dict, metrics: dict) -> str:
    def replace(match):
        kind, key, modifier = match.groups()
        metric_fmt = None
        if modifier is not None:
            if kind != "metric":
                raise ValueError(f"unsupported placeholder modifier in {match[0]}")
            metric_fmt = _parse_metric_modifier(modifier, match[0])
        value = metrics if kind == "metric" else variables
        for part in [key] if key in value else key.split("."):
            if not isinstance(value, dict) or part not in value:
                raise ValueError(f"unknown {kind or 'variable'}: {key}")
            value = value[part]
        if isinstance(value, bool) or not isinstance(value, (str, int, float)):
            raise ValueError(f"expected scalar value: {key}")
        if isinstance(value, float) and not math.isfinite(value):
            raise ValueError(f"non-finite value: {key}")
        if metric_fmt is not None:
            return _format_metric(value, metric_fmt, match[0])
        if isinstance(value, float) and value.is_integer():
            return str(int(value))
        return str(value).upper() if kind == "upper" else str(value)

    return TOKEN.sub(replace, text)


def expand(value: Any, variables: dict, metrics: dict) -> Any:
    if isinstance(value, dict):
        if value.get("type") == "code":
            return {
                key: (item if key == "code" else expand(item, variables, metrics))
                for key, item in value.items()
            }
        return {key: expand(item, variables, metrics) for key, item in value.items()}
    if isinstance(value, list):
        return [expand(item, variables, metrics) for item in value]
    if isinstance(value, str) and "{{" in value:
        return expand_text(value, variables, metrics)
    return value
