"""Parse a documented, non-executable subset of Mermaid flowcharts."""

import re
from pathlib import Path

from docgen.config.paths import resolve_project_path
from docgen.config.resources import MermaidFigure

_HEADER = re.compile(r"(?:flowchart|graph)\s+(TB|TD|LR)")
_NODE = re.compile(
    r"(?P<id>\w+(?:-\w+)*)(?:\[(?P<rect>[^\]<>]+)\]|\(\((?P<circle>[^)<>]+)\)\)|\{(?P<diamond>[^}<>]+)\})?"
)
_EDGE = re.compile(r"-->\s*(?:\|([^|<>]+)\|)?")


def _split_statements(text: str) -> list[str]:
    parts: list[str] = []
    for raw_line in (text or "").splitlines():
        line = raw_line.strip()
        if not line:
            continue
        if line.startswith("%%"):
            if line.startswith("%%{"):
                parts.append(line)
            continue
        buf: list[str] = []
        in_quotes = False
        for ch in line:
            if ch == '"':
                in_quotes = not in_quotes
                buf.append(ch)
            elif ch == ";" and not in_quotes:
                stmt = "".join(buf).strip()
                if stmt:
                    parts.append(stmt)
                buf.clear()
            else:
                buf.append(ch)
        stmt = "".join(buf).strip()
        if stmt:
            parts.append(stmt)
    return parts


def structure(spec: MermaidFigure, root: Path | None) -> dict:
    text = spec.source
    if spec.path is not None:
        if root is None:
            raise ValueError("Mermaid paths require a project directory")
        text = resolve_project_path(root, spec.path).read_text(encoding="utf-8-sig")
    parts = _split_statements(text or "")
    header = _HEADER.fullmatch(parts[0]) if parts else None
    if not header:
        raise ValueError("expected Mermaid flowchart TD, TB or LR")
    nodes = {}
    edges = []
    for line in parts[1:]:
        previous = label = None
        rest = line
        while True:
            node = _NODE.match(rest)
            if not node:
                raise ValueError(f"invalid Mermaid node in {line!r}")
            key = node["id"]
            shape = node.lastgroup
            target = nodes.setdefault(key, {"id": key, "label": key})
            if shape != "id":
                name = node[shape].strip().strip('"').strip()
                if not name or ("shape" in target and (name != target["label"] or shape != target["shape"])):
                    raise ValueError(f"conflicting or empty Mermaid label for node {key!r}")
                target.update(label=name, shape=shape)
            if previous is not None:
                edges.append({"from": previous, "to": key, "label": label})
            rest = rest[node.end() :].lstrip()
            if not rest:
                break
            edge = _EDGE.match(rest)
            if not edge:
                raise ValueError(f"unsupported Mermaid syntax in {line!r}")
            edge_label = edge[1].strip() if edge[1] is not None else None
            previous, label = key, edge_label or None
            rest = rest[edge.end() :].lstrip()

    if not nodes:
        raise ValueError("expected Mermaid nodes")
    options = spec.options.model_dump(exclude_unset=True)
    options.update(
        layout="tree",
        layout_direction="LR" if header[1] == "LR" else "TB",
        node_spacing=0.25,
        level_spacing=0.35,
        adjust_overlaps=False,
    )
    base = spec.model_dump(exclude={"source", "path"}, exclude_unset=True)
    return {
        **base,
        "type": "structure",
        "nodes": list(nodes.values()),
        "connections": edges,
        "options": options,
    }
