"""TDD tests for Offline Mermaid 2.0: flowchart subgraphs/arrows/shapes, sequence blocks/activations, classDiagram, stateDiagram-v2."""

from __future__ import annotations

import json

import pytest
from pydantic import ValidationError

from docgen.chart_preview import chart_details
from docgen.cli import main
from docgen.config.loader import ConfigLoadError, load_project
from docgen.config.schema import describe
from docgen.diagrams import DiagramRegistry
from docgen.document import DocumentGenerator


FLOW_V2 = """
flowchart LR
    Start([Client Request]) ==> GW[API Gateway]
    subgraph Backend [Core Services]
        GW -.->|Auth| Auth[Auth Service]
        GW ==> App[Order Service]
        App -.-> DB[(PostgreSQL)]
    end
    App --> Done([Response])
"""

SEQ_V2 = """
sequenceDiagram
    participant C as Client
    participant API as Gateway
    participant DB as Database
    C->>+API: POST /orders
    alt Valid token
        API->>+DB: INSERT order
        loop Retry up to 3x
            DB-->>API: ACK
        end
        deactivate DB
        opt Send webhook
            API->>C: Webhook event
        end
        API-->>-C: 201 Created
    else Invalid token
        API-->>C: 401 Unauthorized
    end
"""

CLASS_V2 = """
classDiagram
    class Repository {
        <<interface>>
        +save(item) bool
        +find(id) Item
    }
    class SqlRepository {
        -str dsn
        #int timeout
        +save(item) bool
    }
    class Order {
        +int id
        -float total
        +addItem(item) void
    }
    class LineItem {
        +str sku
        +int qty
    }
    class Customer {
        +str name
    }
    Repository <|.. SqlRepository : implements
    Order *-- LineItem : contains
    Customer o-- Order : owns
    SqlRepository --> Order : persists
"""

STATE_V2 = """
stateDiagram-v2
    [*] --> Idle
    Idle --> Active : start
    state Active {
        [*] --> Running
        Running --> Paused : pause
        Paused --> Running : resume
        Running --> [*]
    }
    Active --> Done : finish
    Done --> [*]
"""


def test_mermaid_flowchart_v2_subgraphs_arrows_and_shapes(tmp_path):
    doc_path = tmp_path / "doc.json"
    doc_path.write_text(
        json.dumps(
            {
                "kind": "document",
                "resources": {"figures": [{"id": "flow", "type": "mermaid", "source": FLOW_V2, "title": "Flow"}]},
                "sections": [{"type": "content", "content": [{"type": "figure", "ref": "flow"}]}],
            }
        ),
        encoding="utf-8",
    )
    loaded = load_project(doc_path)
    fig = loaded.config.resources.figures[0]
    assert fig.type == "structure"
    shapes = {n.id: n.shape for n in fig.nodes}
    assert shapes["Start"] == "stadium"
    assert shapes["Done"] == "stadium"
    assert shapes["DB"] == "cylinder"
    styles = {(c.from_id, c.to_id): c.style for c in fig.connections}
    assert styles[("Start", "GW")] == "thick"
    assert styles[("GW", "Auth")] == "dashed"
    assert styles[("App", "Done")] == "solid"
    assert len(fig.subgraphs) == 1
    assert fig.subgraphs[0].label == "Core Services"
    assert set(fig.subgraphs[0].nodes) >= {"Auth", "App", "DB"}

    png = DiagramRegistry.export(fig, tmp_path / "flow.png")
    svg = DiagramRegistry.export(fig, tmp_path / "flow.svg")
    assert png.stat().st_size > 200
    svg_text = svg.read_text(encoding="utf-8")
    assert "Core Services" in svg_text
    assert "PostgreSQL" in svg_text


def test_mermaid_sequence_v2_blocks_and_activations(tmp_path):
    doc_path = tmp_path / "doc.json"
    doc_path.write_text(
        json.dumps(
            {
                "kind": "document",
                "resources": {"figures": [{"id": "seq", "type": "mermaid", "source": SEQ_V2, "title": "Seq"}]},
                "sections": [{"type": "content", "content": [{"type": "figure", "ref": "seq"}]}],
            }
        ),
        encoding="utf-8",
    )
    loaded = load_project(doc_path)
    fig = loaded.config.resources.figures[0]
    assert fig.type == "sequence"
    assert any(ev.kind == "block" and ev.operator == "alt" and len(ev.branches) == 1 for ev in fig.events)
    png = DiagramRegistry.export(fig, tmp_path / "seq.png")
    svg = DiagramRegistry.export(fig, tmp_path / "seq.svg")
    assert png.stat().st_size > 200
    svg_text = svg.read_text(encoding="utf-8")
    assert "Valid token" in svg_text
    assert "Invalid token" in svg_text
    assert "Retry up to 3x" in svg_text
    assert "201 Created" in chart_details(fig)


def test_mermaid_class_and_state_diagrams_end_to_end(tmp_path):
    (tmp_path / "charts.json").write_text(
        json.dumps(
            {
                "kind": "charts",
                "output": "out",
                "resources": {
                    "figures": [
                        {"id": "cls", "type": "mermaid", "source": CLASS_V2, "title": "Domain Model"},
                        {"id": "st", "type": "mermaid", "source": STATE_V2, "title": "Lifecycle"},
                    ]
                },
            }
        ),
        encoding="utf-8",
    )
    assert main(["charts", "export", str(tmp_path / "charts.json"), "--format", "svg"]) == 0
    assert main(["charts", "export", str(tmp_path / "charts.json"), "--format", "png"]) == 0
    svg_cls = (tmp_path / "out/chart-001.svg").read_text(encoding="utf-8")
    svg_st = (tmp_path / "out/chart-002.svg").read_text(encoding="utf-8")
    assert "SqlRepository" in svg_cls and "Repository" in svg_cls
    assert "Running" in svg_st and "Active" in svg_st

    assert {"class", "state"} <= set(DiagramRegistry.types())
    assert "classes" in describe("chart", "class")["properties"]
    assert "states" in describe("chart", "state")["properties"]

    # Also build DOCX with both direct ClassFigure and StateFigure
    doc_path = tmp_path / "doc.json"
    doc_path.write_text(
        json.dumps(
            {
                "kind": "document",
                "resources": {
                    "figures": [
                        {"id": "cls", "type": "mermaid", "source": CLASS_V2},
                        {"id": "st", "type": "mermaid", "source": STATE_V2},
                    ]
                },
                "sections": [
                    {
                        "type": "content",
                        "content": [
                            {"type": "figure", "ref": "cls"},
                            {"type": "figure", "ref": "st"},
                        ],
                    }
                ],
            }
        ),
        encoding="utf-8",
    )
    loaded = load_project(doc_path)
    cls_fig, st_fig = loaded.config.resources.figures
    assert cls_fig.type == "class"
    assert st_fig.type == "state"
    assert "SqlRepository" in chart_details(cls_fig)
    assert "Running" in chart_details(st_fig)
    assert DocumentGenerator(loaded).generate().stat().st_size > 0


def test_typed_class_and_state_figure_validation():
    from docgen.config.resources import ClassFigure, StateFigure

    # Valid direct models
    cf = ClassFigure.model_validate(
        {
            "id": "c1",
            "type": "class",
            "classes": [
                {"name": "Base", "methods": [{"name": "run", "visibility": "+", "kind": "method"}]},
                {"name": "Sub", "fields": [{"name": "x", "visibility": "-", "member_type": "int"}]},
            ],
            "relations": [{"source": "Sub", "target": "Base", "kind": "inheritance"}],
        }
    )
    assert cf.type == "class"

    sf = StateFigure.model_validate(
        {
            "id": "s1",
            "type": "state",
            "states": [
                {"id": "start", "kind": "start"},
                {"id": "group", "label": "Group", "kind": "composite"},
                {"id": "work", "label": "Work", "parent": "group"},
                {"id": "end", "kind": "end"},
            ],
            "transitions": [
                {"source": "start", "target": "work"},
                {"source": "work", "target": "end", "label": "done"},
            ],
        }
    )
    assert sf.type == "state"

    # Negative tests: extra_forbidden, duplicate ids, unknown refs, invalid parent
    with pytest.raises(ValidationError):
        ClassFigure.model_validate({"id": "c", "type": "class", "classes": [{"name": "A"}], "typo": 1})
    with pytest.raises(ValidationError, match="duplicate"):
        ClassFigure.model_validate({"id": "c", "type": "class", "classes": [{"name": "A"}, {"name": "A"}]})
    with pytest.raises(ValidationError, match="unknown"):
        ClassFigure.model_validate(
            {"id": "c", "type": "class", "classes": [{"name": "A"}], "relations": [{"source": "A", "target": "B"}]}
        )
    with pytest.raises(ValidationError, match="unknown"):
        StateFigure.model_validate(
            {"id": "s", "type": "state", "states": [{"id": "A"}], "transitions": [{"source": "A", "target": "B"}]}
        )
    with pytest.raises(ValidationError, match="composite"):
        StateFigure.model_validate(
            {
                "id": "s",
                "type": "state",
                "states": [{"id": "A", "kind": "state"}, {"id": "B", "parent": "A"}],
            }
        )


@pytest.mark.parametrize(
    "bad_mermaid",
    [
        "flowchart LR\nsubgraph Unclosed\nA --> B",
        "flowchart LR\nend\nA --> B",
        "sequenceDiagram\nalt Cond\nA->>B: Hi",
        "sequenceDiagram\nopt Cond\nA->>B: Hi\nelse Bad\nB-->>A: No\nend",
        "sequenceDiagram\nA->>B: Hi\ndeactivate B",
        "classDiagram\n",
        "classDiagram\nclass A {\n+int x",
        "classDiagram\nclass A\nclass B\nA --> B : <script>x</script>",
        "stateDiagram-v2\n",
        "stateDiagram-v2\nstate Open {\n[*] --> S1",
        "stateDiagram-v2\n[*] --> A : <script>",
    ],
)
def test_mermaid_v2_invalid_syntax_rejected(tmp_path, bad_mermaid):
    doc_path = tmp_path / "bad.json"
    doc_path.write_text(
        json.dumps(
            {
                "kind": "document",
                "resources": {"figures": [{"id": "m", "type": "mermaid", "source": bad_mermaid}]},
                "sections": [{"type": "content", "content": [{"type": "figure", "ref": "m"}]}],
            }
        ),
        encoding="utf-8",
    )
    with pytest.raises(ConfigLoadError):
        load_project(doc_path)
