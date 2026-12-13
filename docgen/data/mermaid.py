"""Parse documented, non-executable subsets of Mermaid flowchart, sequence, ER, class, and state diagrams."""

from __future__ import annotations

import re
from pathlib import Path

from docgen.config.paths import resolve_project_path
from docgen.config.resources import MermaidFigure

_FLOW_HEADER = re.compile(r"(?:flowchart|graph)\s+(TB|TD|LR)")
_NODE = re.compile(
    r"(?P<id>\w+(?:-\w+)*)"
    r"(?:"
    r"\[\((?P<cylinder>[^)<>]+)\)\]"
    r"|\(\[(?P<stadium>[^\]<>]+)\]\)"
    r"|\(\((?P<circle>[^)<>]+)\)\)"
    r"|\[(?P<rect>[^\]<>]+)\]"
    r"|\{(?P<diamond>[^}<>]+)\}"
    r")?"
)
_EDGE = re.compile(
    r"(?:"
    r"(?P<arrow>-\.->|==>|-->)\s*(?:\|(?P<pipe>[^|<>]+)\|)?"
    r"|-\.\s*(?P<dlabel>[^.<>][^<>]*?)\s*\.->"
    r"|==\s*(?P<tlabel>[^=<>][^<>]*?)\s*==>"
    r"|--\s*(?P<slabel>[^-<>][^<>]*?)\s*-->"
    r")"
)
_SUBGRAPH_BRACKET = re.compile(r"^subgraph\s+([\w-]+)\s*\[([^\]]+)\]$")
_SUBGRAPH_QUOTED = re.compile(r'^subgraph\s+"([^"]+)"$')
_SUBGRAPH_PLAIN = re.compile(r"^subgraph\s+(.+)$")

_SEQ_ID = r"\w+(?:-\w+)*"
_SEQ_PARTICIPANT = re.compile(rf"^(participant|actor)\s+({_SEQ_ID})(?:\s+as\s+(.+))?$")
_SEQ_MESSAGE = re.compile(rf"^({_SEQ_ID})\s*(-->>|->>|-->|->)([+-])?\s*({_SEQ_ID})\s*:\s*(.*)$")
_SEQ_NOTE = re.compile(
    rf"^[Nn]ote\s+(left of|right of|over)\s+({_SEQ_ID})(?:\s*,\s*({_SEQ_ID}))?\s*:\s*(.+)$"
)
_SEQ_ACTIVATE = re.compile(rf"^(activate|deactivate)\s+({_SEQ_ID})$")
_SEQ_BLOCK_OPEN = re.compile(r"^(alt|opt|loop)(?:\s+(.*))?$")
_SEQ_ELSE = re.compile(r"^else(?:\s+(.*))?$")

_ER_ENTITY_OPEN = re.compile(r"^([\w-]+)\s*\{$")
_ER_ENTITY_EMPTY = re.compile(r"^([\w-]+)\s*\{\s*\}$")
_ER_ENTITY_BARE = re.compile(r"^([\w-]+)$")
_ER_ATTR = re.compile(
    r"^([\w\[\]-]+(?:\([^()<>\"']+\))?)\s+([\w-]+)(?:\s+([^{}\"<>]+?))?(?:\s+\"([^\"<>]*)\")?$"
)
_ER_REL = re.compile(
    r"^([\w-]+)\s+(\|\||\|o|o\||\}\||\|\{|\}o|o\{)(--|\.\.)(\|\||\|o|o\||\}\||\|\{|\}o|o\{)\s+([\w-]+)\s*:\s*(.*)$"
)

_CLASS_OPEN = re.compile(r"^class\s+([\w-]+)\s*\{$")
_CLASS_EMPTY = re.compile(r"^class\s+([\w-]+)\s*\{\s*\}$")
_CLASS_BARE = re.compile(r"^class\s+([\w-]+)$")
_CLASS_STEREOTYPE = re.compile(r"^<<([^<>]+)>>$")
_CLASS_MEMBER_LINE = re.compile(r"^([\w-]+)\s*:\s*(.+)$")
_CLASS_REL = re.compile(
    r"^([\w-]+)\s+"
    r'(?:"([^"<>]+)"\s+)?'
    r"(<\|--|--\|>|<\|\.\.|\.\.\|>|\*--|--\*|o--|--o|-->|<--|\.\.>|\.\.<|<\.\.|--|\.\.)"
    r'(?:\s+"([^"<>]+)")?'
    r"\s+([\w-]+)"
    r"(?:\s*:\s*(.*))?$"
)

_STATE_COMP_NAMED = re.compile(r'^state\s+"([^"<>]+)"\s+as\s+([\w-]+)\s*\{$')
_STATE_COMP_BARE = re.compile(r"^state\s+([\w-]+)\s*\{$")
_STATE_ALIAS = re.compile(r'^state\s+"([^"<>]+)"\s+as\s+([\w-]+)$')
_STATE_TRANS = re.compile(r"^(\[\*\]|[\w-]+)\s*-->\s*(\[\*\]|[\w-]+)(?:\s*:\s*(.*))?$")
_STATE_DESC = re.compile(r"^([\w-]+)\s*:\s*(.+)$")

_HTML_CHAR = re.compile(r"[<>]")


def _reject_html(value: str, context: str) -> str:
    if _HTML_CHAR.search(value):
        raise ValueError(f"unsupported HTML characters in Mermaid {context}")
    return value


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
    nodes: dict[str, dict] = {}
    edges: list[dict] = []
    subgraphs: list[dict] = []
    sg_stack: list[dict] = []
    sg_ids: set[str] = set()

    def make_sg_id(raw_id: str) -> str:
        slug = re.sub(r"[^\w-]+", "_", raw_id).strip("_") or "subgraph"
        candidate = slug
        suffix = 2
        while candidate in sg_ids:
            candidate = f"{slug}_{suffix}"
            suffix += 1
        sg_ids.add(candidate)
        return candidate

    for line in parts[1:]:
        if line == "end":
            if not sg_stack:
                raise ValueError("unexpected Mermaid 'end' without matching subgraph")
            sg_stack.pop()
            continue
        if line.startswith("subgraph ") or line == "subgraph":
            if m := _SUBGRAPH_BRACKET.fullmatch(line):
                sg_id = make_sg_id(m[1])
                sg_label = m[2].strip().strip('"').strip()
            elif m := _SUBGRAPH_QUOTED.fullmatch(line):
                sg_label = m[1].strip()
                sg_id = make_sg_id(sg_label)
            elif m := _SUBGRAPH_PLAIN.fullmatch(line):
                sg_label = m[1].strip().strip('"').strip()
                sg_id = make_sg_id(sg_label)
            else:
                raise ValueError(f"invalid Mermaid subgraph syntax in {line!r}")
            if not sg_label:
                raise ValueError(f"empty Mermaid subgraph label in {line!r}")
            _reject_html(sg_label, "subgraph title")
            sg = {"id": sg_id, "label": sg_label, "nodes": []}
            if sg_stack:
                sg["parent"] = sg_stack[-1]["id"]
            subgraphs.append(sg)
            sg_stack.append(sg)
            continue

        previous = label = edge_style = None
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
            if sg_stack and key not in sg_stack[-1]["nodes"]:
                # Only assign newly declared or active-subgraph nodes not already owned by an outer graph unless inside
                already_owned = any(key in sg["nodes"] for sg in subgraphs)
                if not already_owned:
                    sg_stack[-1]["nodes"].append(key)
            if previous is not None:
                conn = {"from": previous, "to": key, "label": label}
                if edge_style and edge_style != "solid":
                    conn["style"] = edge_style
                edges.append(conn)
            rest = rest[node.end() :].lstrip()
            if not rest:
                break
            edge = _EDGE.match(rest)
            if not edge:
                raise ValueError(f"unsupported Mermaid syntax in {line!r}")
            if edge["arrow"] is not None:
                arrow = edge["arrow"]
                edge_style = "dashed" if arrow == "-.->" else ("thick" if arrow == "==>" else "solid")
                raw_lbl = edge["pipe"]
            elif edge["dlabel"] is not None:
                edge_style = "dashed"
                raw_lbl = edge["dlabel"]
            elif edge["tlabel"] is not None:
                edge_style = "thick"
                raw_lbl = edge["tlabel"]
            else:
                edge_style = "solid"
                raw_lbl = edge["slabel"]
            edge_label = raw_lbl.strip() if raw_lbl is not None else None
            if edge_label:
                _reject_html(edge_label, "flowchart edge label")
            previous, label = key, edge_label or None
            rest = rest[edge.end() :].lstrip()

    if sg_stack:
        raise ValueError(f"unclosed Mermaid subgraph {sg_stack[-1]['label']!r}")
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
    result = {
        **base,
        "type": "structure",
        "nodes": list(nodes.values()),
        "connections": edges,
        "options": options,
    }
    if subgraphs:
        result["subgraphs"] = subgraphs
    return result


def _parse_sequence(lines: list[str], spec: MermaidFigure) -> dict:
    participants: dict[str, dict] = {}
    root_events: list[dict] = []
    # Stack items: {"block": dict, "target": list[dict]}
    frame_stack: list[dict] = []

    def current_events() -> list[dict]:
        return frame_stack[-1]["target"] if frame_stack else root_events

    def ensure_participant(pid: str) -> None:
        if pid not in participants:
            participants[pid] = {"id": pid, "label": pid, "kind": "participant"}

    for line in lines[1:]:
        if line == "end":
            if not frame_stack:
                raise ValueError("unexpected Mermaid sequenceDiagram 'end'")
            frame = frame_stack.pop()
            if not frame["target"]:
                raise ValueError(f"empty Mermaid sequenceDiagram {frame['block']['operator']!r} block")
            current_events().append(frame["block"])
            continue
        if match := _SEQ_BLOCK_OPEN.fullmatch(line):
            op, lbl = match[1], (match[2] or "").strip()
            _reject_html(lbl, f"sequence {op} block")
            block: dict = {"kind": "block", "operator": op, "label": lbl, "events": []}
            frame_stack.append({"block": block, "target": block["events"]})
            continue
        if match := _SEQ_ELSE.fullmatch(line):
            if not frame_stack or frame_stack[-1]["block"]["operator"] != "alt":
                raise ValueError("Mermaid sequenceDiagram 'else' is only valid inside 'alt'")
            if not frame_stack[-1]["target"]:
                raise ValueError("empty branch before 'else' in Mermaid sequenceDiagram")
            lbl = (match[1] or "").strip()
            _reject_html(lbl, "sequence else branch")
            branch: dict = {"label": lbl, "events": []}
            frame_stack[-1]["block"].setdefault("branches", []).append(branch)
            frame_stack[-1]["target"] = branch["events"]
            continue
        if match := _SEQ_PARTICIPANT.fullmatch(line):
            kind, pid, alias = match[1], match[2], (match[3] or match[2]).strip()
            _reject_html(alias, "sequence participant")
            participants[pid] = {"id": pid, "label": alias, "kind": kind}
        elif match := _SEQ_ACTIVATE.fullmatch(line):
            action, pid = match[1], match[2]
            ensure_participant(pid)
            current_events().append({"kind": "activation", "participant": pid, "active": action == "activate"})
        elif match := _SEQ_MESSAGE.fullmatch(line):
            src, arrow, modifier, dst, msg = match[1], match[2], match[3], match[4], match[5].strip()
            _reject_html(msg, "sequence message")
            ensure_participant(src)
            ensure_participant(dst)
            ev: dict = {
                "kind": "message",
                "from": src,
                "to": dst,
                "text": msg,
                "style": "dashed" if arrow.startswith("--") else "solid",
            }
            if modifier == "+":
                ev["activate_target"] = True
            elif modifier == "-":
                ev["deactivate_source"] = True
            current_events().append(ev)
        elif match := _SEQ_NOTE.fullmatch(line):
            pos_raw, p1, p2, note_text = match[1], match[2], match[3], match[4].strip()
            _reject_html(note_text, "sequence note")
            position = pos_raw.replace(" ", "_")
            targets = [p1] + ([p2] if p2 else [])
            if position != "over" and len(targets) != 1:
                raise ValueError(f"invalid Mermaid sequence note in {line!r}")
            for pid in targets:
                ensure_participant(pid)
            current_events().append(
                {
                    "kind": "note",
                    "position": position,
                    "participants": targets,
                    "text": note_text,
                }
            )
        else:
            raise ValueError(f"unsupported Mermaid sequenceDiagram syntax in {line!r}")

    if frame_stack:
        raise ValueError(f"unclosed Mermaid sequenceDiagram {frame_stack[-1]['block']['operator']!r} block")
    if not participants or not root_events:
        raise ValueError("Mermaid sequenceDiagram requires at least one message or note")
    base = spec.model_dump(exclude={"source", "path"}, exclude_unset=True)
    return {
        **base,
        "type": "sequence",
        "participants": list(participants.values()),
        "events": root_events,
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


def _parse_class_member(raw: str) -> dict:
    text = raw.strip()
    _reject_html(text, "class member")
    visibility = None
    if text and text[0] in "+-#~":
        visibility = text[0]
        text = text[1:].strip()
    if not text:
        raise ValueError(f"empty Mermaid classDiagram member in {raw!r}")
    paren_idx = text.find("(")
    if paren_idx != -1:
        close_idx = text.rfind(")")
        if close_idx < paren_idx:
            raise ValueError(f"invalid Mermaid classDiagram method in {raw!r}")
        name = text[:paren_idx].strip()
        params = text[paren_idx + 1 : close_idx].strip()
        ret = text[close_idx + 1 :].strip().lstrip(":").strip() or None
        if not name:
            raise ValueError(f"invalid Mermaid classDiagram method name in {raw!r}")
        member: dict = {"name": name, "kind": "method"}
        if visibility:
            member["visibility"] = visibility
        if params:
            member["parameters"] = params
        if ret:
            member["member_type"] = ret
        return member
    tokens = text.split()
    if len(tokens) == 1:
        member = {"name": tokens[0], "kind": "field"}
    else:
        member = {"member_type": " ".join(tokens[:-1]), "name": tokens[-1], "kind": "field"}
    if visibility:
        member["visibility"] = visibility
    return member


_CLASS_ARROWS = {
    "<|--": ("inheritance", True),
    "--|>": ("inheritance", False),
    "<|..": ("realization", True),
    "..|>": ("realization", False),
    "*--": ("composition", False),
    "--*": ("composition", True),
    "o--": ("aggregation", False),
    "--o": ("aggregation", True),
    "-->": ("association", False),
    "<--": ("association", True),
    "--": ("association", False),
    "..>": ("dependency", False),
    "<..": ("dependency", True),
    "..<": ("dependency", True),
    "..": ("dependency", False),
}


def _parse_class(lines: list[str], spec: MermaidFigure) -> dict:
    classes: dict[str, dict] = {}
    relations: list[dict] = []
    current_class: str | None = None

    def ensure_class(name: str) -> dict:
        return classes.setdefault(name, {"name": name, "fields": [], "methods": []})

    for line in lines[1:]:
        if current_class is not None:
            if line == "}":
                current_class = None
                continue
            if st := _CLASS_STEREOTYPE.fullmatch(line):
                classes[current_class]["stereotype"] = st[1].strip()
                continue
            member = _parse_class_member(line)
            bucket = "methods" if member["kind"] == "method" else "fields"
            classes[current_class][bucket].append(member)
            continue

        if match := _CLASS_OPEN.fullmatch(line):
            current_class = match[1]
            ensure_class(current_class)
        elif match := _CLASS_EMPTY.fullmatch(line):
            ensure_class(match[1])
        elif match := _CLASS_BARE.fullmatch(line):
            ensure_class(match[1])
        elif match := _CLASS_REL.fullmatch(line):
            left, lcard, arrow, rcard, right, label_raw = (
                match[1],
                match[2],
                match[3],
                match[4],
                match[5],
                (match[6] or "").strip(),
            )
            _reject_html(label_raw, "class relation label")
            ensure_class(left)
            ensure_class(right)
            kind, reversed_dir = _CLASS_ARROWS[arrow]
            src, dst = (right, left) if reversed_dir else (left, right)
            scard, tcard = (rcard, lcard) if reversed_dir else (lcard, rcard)
            rel: dict = {"source": src, "target": dst, "kind": kind, "label": label_raw}
            if scard:
                rel["source_cardinality"] = scard
            if tcard:
                rel["target_cardinality"] = tcard
            relations.append(rel)
        elif match := _CLASS_MEMBER_LINE.fullmatch(line):
            cname, mraw = match[1], match[2].strip()
            ensure_class(cname)
            if st := _CLASS_STEREOTYPE.fullmatch(mraw):
                classes[cname]["stereotype"] = st[1].strip()
            else:
                member = _parse_class_member(mraw)
                bucket = "methods" if member["kind"] == "method" else "fields"
                classes[cname][bucket].append(member)
        else:
            raise ValueError(f"unsupported Mermaid classDiagram syntax in {line!r}")

    if current_class is not None:
        raise ValueError(f"unclosed Mermaid classDiagram block {current_class!r}")
    if not classes:
        raise ValueError("Mermaid classDiagram requires at least one class")
    base = spec.model_dump(exclude={"source", "path"}, exclude_unset=True)
    return {
        **base,
        "type": "class",
        "classes": list(classes.values()),
        "relations": relations,
    }


def _parse_state(lines: list[str], spec: MermaidFigure) -> dict:
    states: dict[str, dict] = {}
    transitions: list[dict] = []
    scope_stack: list[str] = []

    def current_parent() -> str | None:
        return scope_stack[-1] if scope_stack else None

    def ensure_state(sid: str, *, kind: str = "state", label: str | None = None, parent: str | None = None) -> dict:
        if sid not in states:
            node: dict = {"id": sid, "kind": kind}
            if label is not None:
                node["label"] = label
            if parent is not None:
                node["parent"] = parent
            states[sid] = node
        else:
            if label is not None:
                states[sid]["label"] = label
            if kind == "composite":
                states[sid]["kind"] = "composite"
            if parent is not None and "parent" not in states[sid]:
                states[sid]["parent"] = parent
        return states[sid]

    def pseudostate_id(role: str) -> str:
        parent = current_parent()
        sid = f"{parent}.__{role}__" if parent else f"__{role}__"
        ensure_state(sid, kind=role, parent=parent)
        return sid

    for line in lines[1:]:
        if line == "}":
            if not scope_stack:
                raise ValueError("unexpected '}' in Mermaid stateDiagram")
            scope_stack.pop()
            continue
        if match := _STATE_COMP_NAMED.fullmatch(line):
            lbl, sid = match[1].strip(), match[2]
            _reject_html(lbl, "state label")
            ensure_state(sid, kind="composite", label=lbl, parent=current_parent())
            scope_stack.append(sid)
            continue
        if match := _STATE_COMP_BARE.fullmatch(line):
            sid = match[1]
            ensure_state(sid, kind="composite", label=sid, parent=current_parent())
            scope_stack.append(sid)
            continue
        if match := _STATE_ALIAS.fullmatch(line):
            lbl, sid = match[1].strip(), match[2]
            _reject_html(lbl, "state label")
            ensure_state(sid, label=lbl, parent=current_parent())
            continue
        if match := _STATE_TRANS.fullmatch(line):
            raw_src, raw_dst, lbl = match[1], match[2], (match[3] or "").strip()
            _reject_html(lbl, "state transition label")
            src = pseudostate_id("start") if raw_src == "[*]" else raw_src
            dst = pseudostate_id("end") if raw_dst == "[*]" else raw_dst
            if raw_src != "[*]":
                ensure_state(src, parent=current_parent())
            if raw_dst != "[*]":
                ensure_state(dst, parent=current_parent())
            transitions.append({"source": src, "target": dst, "label": lbl})
            continue
        if match := _STATE_DESC.fullmatch(line):
            sid, desc = match[1], match[2].strip()
            _reject_html(desc, "state description")
            ensure_state(sid, label=desc, parent=current_parent())
            continue
        raise ValueError(f"unsupported Mermaid stateDiagram syntax in {line!r}")

    if scope_stack:
        raise ValueError(f"unclosed Mermaid composite state {scope_stack[-1]!r}")
    if not states:
        raise ValueError("Mermaid stateDiagram requires at least one state")
    base = spec.model_dump(exclude={"source", "path"}, exclude_unset=True)
    return {
        **base,
        "type": "state",
        "states": list(states.values()),
        "transitions": transitions,
    }


def structure(spec: MermaidFigure, root: Path | None) -> dict:
    text = spec.source
    if spec.path is not None:
        if root is None:
            raise ValueError("Mermaid paths require a project directory")
        text = resolve_project_path(root, spec.path).read_text(encoding="utf-8-sig")
    lines = _clean_lines(text or "")
    if not lines:
        raise ValueError(
            "expected Mermaid flowchart TD/TB/LR, sequenceDiagram, erDiagram, classDiagram or stateDiagram-v2"
        )
    header = lines[0]
    if header == "sequenceDiagram":
        return _parse_sequence(lines, spec)
    if header == "erDiagram":
        return _parse_er(lines, spec)
    if header == "classDiagram":
        return _parse_class(lines, spec)
    if header in {"stateDiagram-v2", "stateDiagram"}:
        return _parse_state(lines, spec)
    if _FLOW_HEADER.match(header.split(";", 1)[0].strip()):
        return _parse_flowchart(text or "", spec)
    raise ValueError(
        "expected Mermaid flowchart TD/TB/LR, sequenceDiagram, erDiagram, classDiagram or stateDiagram-v2"
    )
