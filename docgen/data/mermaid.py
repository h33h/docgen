"""Parse documented, non-executable subsets of Mermaid flowcharts, sequence, and ER diagrams."""

import re
from pathlib import Path

from docgen.config.paths import resolve_project_path
from docgen.config.resources import MermaidFigure

_FLOW_HEADER = re.compile(r"(?:flowchart|graph)\s+(TB|TD|LR)")
_NODE = re.compile(
    r"(?P<id>\w+(?:-\w+)*)(?:\[(?P<rect>[^\]<>]+)\]|\(\((?P<circle>[^)<>]+)\)\)|\{(?P<diamond>[^}<>]+)\})?"
)
_EDGE = re.compile(r"-->\s*(?:\|([^|<>]+)\|)?")

_SEQ_PARTICIPANT = re.compile(r"^(participant|actor)\s+([\w-]+)(?:\s+as\s+(.+))?$")
_SEQ_MESSAGE = re.compile(r"^([\w-]+)\s*(-->>|->>|-->|->)\s*([\w-]+)\s*:\s*(.*)$")
_SEQ_NOTE = re.compile(
    r"^[Nn]ote\s+(left of|right of|over)\s+([\w-]+)(?:\s*,\s*([\w-]+))?\s*:\s*(.+)$"
)

_ER_ENTITY_OPEN = re.compile(r"^([\w-]+)\s*\{$")
_ER_ENTITY_EMPTY = re.compile(r"^([\w-]+)\s*\{\s*\}$")
_ER_ENTITY_BARE = re.compile(r"^([\w-]+)$")
_ER_ATTR = re.compile(
    r"^([\w\[\]-]+(?:\([^()<>\"']+\))?)\s+([\w-]+)(?:\s+([^{}\"<>]+?))?(?:\s+\"([^\"<>]*)\")?$"
)
_ER_REL = re.compile(
    r"^([\w-]+)\s+(\|\||\|o|o\||\}\||\|\{|\}o|o\{)(--|\.\.)(\|\||\|o|o\||\}\||\|\{|\}o|o\{)\s+([\w-]+)\s*:\s*(.*)$"
)
_HTML_CHAR = re.compile(r"[<>]")


def _clean_lines(text: str) -> list[str]:
    lines: list[str] = []
    for raw_line in (text or "").splitlines():
        line = raw_line.strip()
        if not line:
            continue
        if line.startswith("%%"):
            if line.startswith("%%{"):
                raise ValueError("Mermaid directives are not supported")
            continue
        lines.append(line)
    return lines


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


def _parse_flowchart(text: str, spec: MermaidFigure) -> dict:
    parts = _split_statements(text)
    header = _FLOW_HEADER.fullmatch(parts[0]) if parts else None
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


def _reject_html(value: str, context: str) -> str:
    if _HTML_CHAR.search(value):
        raise ValueError(f"unsupported HTML characters in Mermaid {context}")
    return value


def _parse_sequence(lines: list[str], spec: MermaidFigure) -> dict:
    participants: dict[str, dict] = {}
    events: list[dict] = []

    def ensure_participant(pid: str) -> None:
        if pid not in participants:
            participants[pid] = {"id": pid, "label": pid, "kind": "participant"}

    for line in lines[1:]:
        if match := _SEQ_PARTICIPANT.fullmatch(line):
            kind, pid, alias = match[1], match[2], (match[3] or pid).strip()
            _reject_html(alias, "sequence participant")
            participants[pid] = {"id": pid, "label": alias, "kind": kind}
        elif match := _SEQ_MESSAGE.fullmatch(line):
            src, arrow, dst, msg = match[1], match[2], match[3], match[4].strip()
            _reject_html(msg, "sequence message")
            ensure_participant(src)
            ensure_participant(dst)
            events.append(
                {
                    "kind": "message",
                    "from": src,
                    "to": dst,
                    "text": msg,
                    "style": "dashed" if arrow.startswith("--") else "solid",
                }
            )
        elif match := _SEQ_NOTE.fullmatch(line):
            pos_raw, p1, p2, note_text = match[1], match[2], match[3], match[4].strip()
            _reject_html(note_text, "sequence note")
            position = pos_raw.replace(" ", "_")
            targets = [p1] + ([p2] if p2 else [])
            if position != "over" and len(targets) != 1:
                raise ValueError(f"invalid Mermaid sequence note in {line!r}")
            for pid in targets:
                ensure_participant(pid)
            events.append(
                {
                    "kind": "note",
                    "position": position,
                    "participants": targets,
                    "text": note_text,
                }
            )
        else:
            raise ValueError(f"unsupported Mermaid sequenceDiagram syntax in {line!r}")

    if not participants or not events:
        raise ValueError("Mermaid sequenceDiagram requires at least one message or note")
    base = spec.model_dump(exclude={"source", "path"}, exclude_unset=True)
    return {
        **base,
        "type": "sequence",
        "participants": list(participants.values()),
        "events": events,
    }


def _parse_er(lines: list[str], spec: MermaidFigure) -> dict:
    entities: dict[str, dict] = {}
    relations: list[dict] = []
    current_entity: str | None = None

    def ensure_entity(name: str) -> dict:
        return entities.setdefault(name, {"name": name, "attributes": []})

    for line in lines[1:]:
        if current_entity is not None:
            if line == "}":
                current_entity = None
                continue
            attr_match = _ER_ATTR.fullmatch(line)
            if not attr_match:
                raise ValueError(f"invalid Mermaid erDiagram attribute in {line!r}")
            dtype, aname, keys_raw, comment = (
                attr_match[1],
                attr_match[2],
                attr_match[3],
                attr_match[4],
            )
            keys: list[str] = []
            if keys_raw:
                for token in keys_raw.replace(",", " ").split():
                    upper = token.upper()
                    if upper not in {"PK", "FK", "UK"}:
                        raise ValueError(f"unsupported Mermaid ER attribute key {token!r}")
                    if upper not in keys:
                        keys.append(upper)
            attr: dict = {"data_type": dtype, "name": aname, "keys": keys}
            if comment is not None:
                attr["comment"] = comment
            entities[current_entity]["attributes"].append(attr)
            continue

        if match := _ER_ENTITY_OPEN.fullmatch(line):
            current_entity = match[1]
            ensure_entity(current_entity)
        elif match := _ER_ENTITY_EMPTY.fullmatch(line):
            ensure_entity(match[1])
        elif match := _ER_REL.fullmatch(line):
            left, lcard, connector, rcard, right, label_raw = (
                match[1],
                match[2],
                match[3],
                match[4],
                match[5],
                match[6].strip(),
            )
            label = label_raw.strip('"').strip()
            _reject_html(label, "ER relation label")
            ensure_entity(left)
            ensure_entity(right)
            relations.append(
                {
                    "left": left,
                    "right": right,
                    "left_cardinality": lcard,
                    "right_cardinality": rcard,
                    "style": "dashed" if connector == ".." else "solid",
                    "label": label,
                }
            )
        elif match := _ER_ENTITY_BARE.fullmatch(line):
            ensure_entity(match[1])
        else:
            raise ValueError(f"unsupported Mermaid erDiagram syntax in {line!r}")

    if current_entity is not None:
        raise ValueError(f"unclosed Mermaid erDiagram entity block {current_entity!r}")
    if not entities:
        raise ValueError("Mermaid erDiagram requires at least one entity")
    base = spec.model_dump(exclude={"source", "path"}, exclude_unset=True)
    return {
        **base,
        "type": "er",
        "entities": list(entities.values()),
        "relations": relations,
    }


def structure(spec: MermaidFigure, root: Path | None) -> dict:
    text = spec.source
    if spec.path is not None:
        if root is None:
            raise ValueError("Mermaid paths require a project directory")
        text = resolve_project_path(root, spec.path).read_text(encoding="utf-8-sig")
    lines = _clean_lines(text or "")
    if not lines:
        raise ValueError("expected Mermaid flowchart TD/TB/LR, sequenceDiagram or erDiagram")
    header = lines[0]
    if header == "sequenceDiagram":
        return _parse_sequence(lines, spec)
    if header == "erDiagram":
        return _parse_er(lines, spec)
    if _FLOW_HEADER.match(header.split(";", 1)[0].strip()):
        return _parse_flowchart(text or "", spec)
    raise ValueError("expected Mermaid flowchart TD/TB/LR, sequenceDiagram or erDiagram")
