"""Single-pass text interpolation. Values are data, never expressions."""

import math
import re
from typing import Any

TOKEN = re.compile(r"\{\{(?:(var|metric|upper):)?([\w.-]+)(?:\|([^{}]*))?\}\}")


def expand_text(text: str, variables: dict, metrics: dict) -> str:
    def replace(match):
        kind, key, modifier = match.groups()
        if modifier is not None and (kind != "metric" or modifier != "comma"):
            raise ValueError(f"unsupported placeholder modifier in {match[0]}")
        value = metrics if kind == "metric" else variables
        for part in [key] if key in value else key.split("."):
            if not isinstance(value, dict) or part not in value:
                raise ValueError(f"unknown {kind or 'variable'}: {key}")
            value = value[part]
        if isinstance(value, float):
            if not math.isfinite(value):
                raise ValueError(f"non-finite value: {key}")
            if value.is_integer():
                return str(int(value))
        if isinstance(value, bool) or not isinstance(value, (str, int, float)):
            raise ValueError(f"expected scalar value: {key}")
        if modifier == "comma":
            return str(value).replace(".", ",")
        return str(value).upper() if kind == "upper" else str(value)

    return TOKEN.sub(replace, text)


def expand(value: Any, variables: dict, metrics: dict) -> Any:
    if isinstance(value, dict):
        return {key: expand(item, variables, metrics) for key, item in value.items()}
    if isinstance(value, list):
        return [expand(item, variables, metrics) for item in value]
    if isinstance(value, str) and "{{" in value:
        return expand_text(value, variables, metrics)
    return value
