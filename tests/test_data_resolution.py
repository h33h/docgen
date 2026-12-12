"""Contract tests for the shared dataset pipeline."""

import json

import pytest
from openpyxl import Workbook
from pydantic import ValidationError


def resolve(root, resources=None, **config):
    from docgen.config.data import DataConfig
    from docgen.data import resolve_data

    return resolve_data(DataConfig.model_validate(config), resources or {}, root)


ROWS = [["A", 120, 80], ["B", 150, 90], ["A", 180, 110]]
COLUMNS = ["method", "before", "after"]
INLINE = {"columns": COLUMNS, "rows": ROWS}


@pytest.mark.parametrize("kind", ["inline", "csv", "xlsx", "json"])
def test_one_source_drives_tables_charts_and_calculations(tmp_path, kind):
    source = {"path": f"results.{kind}"}
    if kind == "inline":
        source = INLINE
    elif kind == "csv":
        (tmp_path / "results.csv").write_text(
            "\ufeffmethod,before,after\nA,120,80\nB,150,90\nA,180,110\n", encoding="utf-8"
        )
    elif kind == "json":
        records = [dict(zip(COLUMNS, values)) for values in ROWS]
        (tmp_path / "results.json").write_text(json.dumps(records), encoding="utf-8")
    elif kind == "xlsx":
        book = Workbook()
        sheet = book.create_sheet("Results")
        sheet.append(COLUMNS)
        for row in ROWS:
            sheet.append(row)
        book.save(tmp_path / "results.xlsx")
        source["sheet"] = "Results"

    inputs = {
        "tables": [{"id": "grid", "dataset": "d", "columns": ["after", "method"]}],
        "figures": [
            {"type": "line", "id": "chart", "dataset": "d", "labels": "method", "values": "after"},
            {
                "type": "grouped_bar",
                "id": "bars",
                "dataset": "d",
                "labels": "method",
                "series": {"Before": "before", "After": "after"},
            },
        ],
    }
    resources, metrics = resolve(
        tmp_path,
        inputs,
        datasets={"d": source},
        metrics={
            "change": {"operation": "percent_change", "source": "initial", "other": "final", "round": 1},
            "initial": {"operation": "mean", "source": "d.before"},
            "final": {"operation": "mean", "source": "d.after"},
            "subset": {"operation": "sum", "source": "d.after", "where": {"method": "A"}},
            "median": {"operation": "median", "source": "d.after"},
            "double": {"operation": "multiply", "source": "initial", "other": 2},
        },
    )
    assert metrics == {
        "initial": 150,
        "final": 280 / 3,
        "change": -37.8,
        "subset": 190,
        "median": 90,
        "double": 300,
    }
    assert resources["tables"][0]["headers"] == ["after", "method"]
    assert resources["tables"][0]["rows"] == [["80", "A"], ["90", "B"], ["110", "A"]]
    assert resources["figures"][0]["labels"] == ["A", "B", "A"]
    assert resources["figures"][0]["values"] == [80, 90, 110]
    assert resources["figures"][1]["series"]["Before"] == [120, 150, 180]
    assert inputs["figures"][0]["values"] == "after"


def test_reusable_grouped_sorted_and_filtered_view(tmp_path):
    data = {
        "summary": {
            "source": "base",
            "group_by": ["method"],
            "aggregates": {"avg": {"operation": "mean", "column": "after"}},
            "sort_by": "avg",
        },
        "base": INLINE,
        "subset": {"source": "base", "where": {"method": "A"}, "sort_by": "after", "descending": True},
    }
    resources, metrics = resolve(
        tmp_path,
        {
            "tables": [{"id": "all", "dataset": "summary"}, {"id": "a", "dataset": "subset"}],
            "figures": [{"type": "auto", "purpose": "comparison", "dataset": "summary", "id": "result"}],
        },
        datasets=data,
        metrics={"best": {"operation": "min", "source": "summary.avg"}},
    )
    assert metrics == {"best": 90}
    assert resources["tables"][0]["rows"] == [["B", "90"], ["A", "95"]]
    assert resources["tables"][1]["rows"][0] == ["A", "180", "110"]
    chart = resources["figures"][0]
    assert chart["type"] == "bar" and chart["labels"] == ["B", "A"] and chart["values"] == [90, 95]


@pytest.mark.parametrize(
    "source",
    [
        {"columns": ["c", "c"], "rows": [[1, 2]]},
        {"columns": ["c"], "rows": [[1, 2]]},
        {"columns": ["c"], "rows": [[float("inf")]]},
        {"columns": ["c"], "rows": [[False]]},
        {**INLINE, "path": "results.json"},
        {**INLINE, "typo": 1},
        {"path": "data.csv", "sheet": "wrong"},
        {"path": "data.exe"},
        {"source": "a", "group_by": ["a"]},
    ],
)
def test_bad_dataset_rejected(tmp_path, source):
    with pytest.raises(ValidationError):
        resolve(tmp_path, datasets={"d": source})


@pytest.mark.parametrize(
    "metrics, message",
    [
        ({"mean": {"operation": "mean", "source": "d.method"}}, "numeric"),
        ({"mean": {"operation": "mean", "source": "d.unknown"}}, "unknown column"),
        ({"mean": {"operation": "mean", "source": "absent.after"}}, "unknown dataset"),
        (
            {
                "a": {"operation": "add", "source": "b", "other": 1},
                "b": {"operation": "add", "source": "a", "other": 1},
            },
            "cycle",
        ),
        ({"a": {"operation": "divide", "source": 1, "other": 0}}, "zero"),
        ({"a": {"operation": "multiply", "source": 1e308, "other": 1e308}}, "finite"),
        ({"a": {"operation": "min", "source": "d.after", "where": {"typo": "A"}}}, "unknown column"),
        ({"a": {"operation": "mean", "source": "d.after", "where": {"method": "Z"}}}, "empty"),
    ],
)
def test_missing_invalid_or_cyclic_metric_reports_issue(tmp_path, metrics, message):
    with pytest.raises(ValueError, match=message):
        resolve(tmp_path, datasets={"d": INLINE}, metrics=metrics)


def test_data_source_cannot_escape_or_read_missing_file(tmp_path):
    root = tmp_path / "project"
    root.mkdir()
    target = tmp_path / "secret.csv"
    target.write_text("column\n12\n")
    (root / "link.csv").symlink_to(target)
    for path in ("../secret.csv", "link.csv", "missing.csv"):
        with pytest.raises(ValueError, match="outside project root|not found"):
            resolve(root, datasets={"d": {"path": path}})


def test_invalid_resource_binding_is_rejected_before_render(tmp_path):
    for table in (
        {"dataset": "missing"},
        {"dataset": "d", "columns": ["typo"]},
        {"dataset": "d", "rows": [["ambiguous"]]},
    ):
        with pytest.raises(ValueError):
            resolve(tmp_path, {"tables": [{"id": "grid", **table}]}, datasets={"d": INLINE})


def test_dataset_cycle_reports_dependency(tmp_path):
    with pytest.raises(ValueError, match="cycle"):
        resolve(tmp_path, datasets={"first": {"source": "second"}, "second": {"source": "first"}})


def test_malformed_spreadsheet_and_bad_csv_header_include_path(tmp_path):
    for path, text in (("bad.xlsx", "broken"), ("bad.csv", "a,a\n1,2\n"), ("bad.json", '[{"a":1}, {"b":2}]')):
        (tmp_path / path).write_text(text)
        with pytest.raises(ValueError, match=path):
            resolve(tmp_path, datasets={"d": {"path": path}})


def test_dataset_and_inline_diagnostics_do_not_mix_alternative_formats(tmp_path):
    with pytest.raises(ValidationError) as err:
        resolve(
            tmp_path,
            {
                "figures": [
                    {
                        "id": "p",
                        "type": "bar",
                        "dataset": "d",
                        "labels": "name",
                        "values": "number",
                        "lables": "oops",
                    }
                ]
            },
            datasets={"d": INLINE},
        )
    assert [(e["loc"][-1], e["type"]) for e in err.value.errors()] == [("lables", "extra_forbidden")]
    with pytest.raises(ValidationError) as err:
        resolve(tmp_path, datasets={"d": {"path": "foo.csv", "delimter": ";"}})
    assert [(e["loc"][-1], e["type"]) for e in err.value.errors()] == [("delimter", "extra_forbidden")]
