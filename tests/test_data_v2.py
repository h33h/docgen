"""TDD tests for Data 2.0: TSV, declarative where predicates, views (limit/computed/join), and statistics."""

from __future__ import annotations

import json
import math
import statistics

import pytest
from pydantic import ValidationError

from docgen.config.data import DataConfig
from docgen.config.loader import load_project
from docgen.data import resolve_data
from docgen.data.calculations import calculate_metrics, load_datasets
from docgen.data.units import metric_units


def resolve(root, resources=None, **config):
    return resolve_data(DataConfig.model_validate(config), resources or {}, root)


SAMPLES = {
    "columns": ["id", "group", "before", "after", "tag"],
    "rows": [
        [1, "alpha", 100, 80, "fast-gpu"],
        [2, "alpha", 120, 90, "slow-cpu"],
        [3, "beta", 150, 120, "fast-cpu"],
        [4, "beta", 200, 160, "fast-gpu"],
        [5, "gamma", 250, 210, "slow-gpu"],
    ],
}


def test_tsv_dataset_loads_with_default_tab_delimiter(tmp_path):
    (tmp_path / "metrics.tsv").write_text(
        "\ufeffname\tscore\tlatency\nModel A\t0.92\t12.5\nModel B\t0.95\t18.0\n",
        encoding="utf-8",
    )
    resources, metrics = resolve(
        tmp_path,
        {"tables": [{"id": "t1", "dataset": "m"}]},
        datasets={"m": {"path": "metrics.tsv"}},
        metrics={"avg_score": {"operation": "mean", "source": "m.score", "round": 3}},
    )
    assert resources["tables"][0]["headers"] == ["name", "score", "latency"]
    assert resources["tables"][0]["rows"] == [["Model A", "0.92", "12.5"], ["Model B", "0.95", "18.0"]]
    assert metrics["avg_score"] == 0.935


def test_tsv_rejects_sheet_option_and_path_escape(tmp_path):
    with pytest.raises(ValidationError):
        DataConfig.model_validate({"datasets": {"m": {"path": "metrics.tsv", "sheet": "S1"}}})
    root = tmp_path / "proj"
    root.mkdir()
    (tmp_path / "outside.tsv").write_text("a\tb\n1\t2\n", encoding="utf-8")
    with pytest.raises(ValueError, match="outside project root"):
        resolve(root, datasets={"m": {"path": "../outside.tsv"}})


def test_declarative_where_predicates_in_views_and_metrics(tmp_path):
    _, metrics = resolve(
        tmp_path,
        datasets={
            "s": SAMPLES,
            "range_view": {
                "source": "s",
                "where": {
                    "before": {"gte": 120, "lt": 250},
                    "group": {"in": ["alpha", "beta"]},
                    "tag": {"contains": "fast"},
                    "after": {"ne": 120},
                },
            },
            "gt_lte_view": {
                "source": "s",
                "where": {"after": {"gt": 80, "lte": 160}},
            },
        },
        metrics={
            "range_count": {"operation": "count", "source": "range_view.id"},
            "range_sum": {"operation": "sum", "source": "range_view.after"},
            "gt_lte_count": {"operation": "count", "source": "gt_lte_view.id"},
            "direct_metric": {
                "operation": "mean",
                "source": "s.after",
                "where": {"tag": {"contains": "gpu"}, "before": {"gt": 100}},
            },
        },
    )
    # Only id=4 matches: before=200 (120<=200<250), group=beta, tag=fast-gpu, after=160 != 120.
    assert metrics["range_count"] == 1
    assert metrics["range_sum"] == 160
    # after in (80, 160] -> 90, 120, 160 -> 3 rows.
    assert metrics["gt_lte_count"] == 3
    # tag contains gpu AND before > 100 -> id=4 (160), id=5 (210) -> mean 185.
    assert metrics["direct_metric"] == 185


@pytest.mark.parametrize(
    "bad_where",
    [
        {"before": {}},
        {"before": {"eval": "1+1"}},
        {"before": {"gt": True}},
        {"before": {"lt": float("nan")}},
        {"before": {"gte": float("inf")}},
        {"group": {"in": []}},
    ],
)
def test_invalid_where_predicates_rejected(bad_where):
    with pytest.raises(ValidationError):
        DataConfig.model_validate({"datasets": {"s": SAMPLES, "v": {"source": "s", "where": bad_where}}})


def test_where_numeric_predicate_on_non_numeric_column_fails(tmp_path):
    with pytest.raises(ValueError, match="numeric"):
        resolve(tmp_path, datasets={"s": SAMPLES, "v": {"source": "s", "where": {"group": {"gt": 10}}}})


def test_dataset_view_limit_and_sorting(tmp_path):
    resources, _ = resolve(
        tmp_path,
        {"tables": [{"id": "top2", "dataset": "top2"}]},
        datasets={
            "s": SAMPLES,
            "top2": {"source": "s", "sort_by": "after", "descending": True, "limit": 2},
        },
    )
    assert [row[0] for row in resources["tables"][0]["rows"]] == ["5", "4"]
    for bad in (0, -1, True):
        with pytest.raises(ValidationError):
            DataConfig.model_validate({"datasets": {"s": SAMPLES, "v": {"source": "s", "limit": bad}}})


def test_dataset_view_computed_columns_all_ops_and_chaining(tmp_path):
    resources, metrics = resolve(
        tmp_path,
        {"tables": [{"id": "t", "dataset": "calc"}]},
        datasets={
            "s": SAMPLES,
            "calc": {
                "source": "s",
                "where": {"id": {"lte": 2}},
                "computed_columns": {
                    "sum_col": {"operation": "add", "left": "before", "right": "after"},
                    "diff_col": {"operation": "subtract", "left": "before", "right": "after"},
                    "scaled": {"operation": "multiply", "left": "diff_col", "right": 2},
                    "ratio": {"operation": "divide", "left": "after", "right": "before", "round": 3},
                    "pct": {"operation": "percent", "left": "after", "right": "before", "round": 1},
                    "chg": {"operation": "percent_change", "left": "before", "right": "after", "round": 1},
                },
                "sort_by": "chg",
            },
        },
        metrics={"avg_pct": {"operation": "mean", "source": "calc.pct", "round": 1}},
    )
    headers = resources["tables"][0]["headers"]
    assert headers[-6:] == ["sum_col", "diff_col", "scaled", "ratio", "pct", "chg"]
    # Row id=2: before=120, after=90 -> diff=30, scaled=60, ratio=0.75, pct=75, chg=-25
    # Row id=1: before=100, after=80 -> diff=20, scaled=40, ratio=0.8, pct=80, chg=-20
    rows = resources["tables"][0]["rows"]
    assert rows[0][0] == "2"
    assert rows[0][-6:] == ["210", "30", "60", "0.75", "75", "-25"]
    assert rows[1][0] == "1"
    assert rows[1][-6:] == ["180", "20", "40", "0.8", "80", "-20"]
    assert metrics["avg_pct"] == 77.5


def test_computed_columns_pre_and_post_aggregate(tmp_path):
    resources, _ = resolve(
        tmp_path,
        {"tables": [{"id": "t", "dataset": "grouped"}]},
        datasets={
            "s": SAMPLES,
            "grouped": {
                "source": "s",
                "group_by": ["group"],
                "aggregates": {
                    "sum_before": {"operation": "sum", "column": "before"},
                    "sum_after": {"operation": "sum", "column": "after"},
                    "sum_saving": {"operation": "sum", "column": "saving"},
                },
                "computed_columns": {
                    "saving": {"operation": "subtract", "left": "before", "right": "after"},
                    "pct_drop": {
                        "operation": "percent_change",
                        "left": "sum_before",
                        "right": "sum_after",
                        "round": 1,
                    },
                },
            },
        },
    )
    assert resources["tables"][0]["headers"] == ["group", "sum_before", "sum_after", "sum_saving", "pct_drop"]
    rows = resources["tables"][0]["rows"]
    # alpha: before=220, after=170, saving=50, pct_drop=-22.7
    assert rows[0] == ["alpha", "220", "170", "50", "-22.7"]


@pytest.mark.parametrize(
    "computed, match",
    [
        ({"z": {"operation": "divide", "left": "after", "right": 0}}, "zero"),
        ({"z": {"operation": "percent_change", "left": 0, "right": "after"}}, "zero"),
        ({"z": {"operation": "multiply", "left": 1e308, "right": 1e308}}, "finite"),
        ({"z": {"operation": "add", "left": "missing", "right": 1}}, "unknown column"),
        (
            {
                "a": {"operation": "add", "left": "b", "right": 1},
                "b": {"operation": "add", "left": "a", "right": 1},
            },
            "cycle",
        ),
        ({"before": {"operation": "add", "left": "after", "right": 1}}, "already exists|duplicate"),
    ],
)
def test_computed_columns_errors(tmp_path, computed, match):
    with pytest.raises(ValueError, match=match):
        resolve(tmp_path, datasets={"s": SAMPLES, "v": {"source": "s", "computed_columns": computed}})


def test_dataset_view_inner_and_left_join(tmp_path):
    left_ds = {"columns": ["id", "score", "val"], "rows": [[1, 80, 10], [2, 90, 20], [3, 95, 30]]}
    right_ds = {"columns": ["id", "owner", "val"], "rows": [[1, "Alice", 100], [2, "Bob", 200], [4, "Eve", 400]]}
    resources, _ = resolve(
        tmp_path,
        {"tables": [{"id": "inner", "dataset": "j_inner"}, {"id": "left", "dataset": "j_left"}]},
        datasets={
            "j_inner": {"source": "left_ds", "join": {"right": "right_ds", "on": "id", "how": "inner"}},
            "j_left": {"source": "left_ds", "join": {"right": "right_ds", "on": "id", "how": "left"}},
            "left_ds": left_ds,
            "right_ds": right_ds,
        },
    )
    inner_table, left_table = resources["tables"]
    assert inner_table["headers"] == ["id", "score", "val", "owner", "val_right"]
    assert inner_table["rows"] == [["1", "80", "10", "Alice", "100"], ["2", "90", "20", "Bob", "200"]]
    assert left_table["rows"] == [
        ["1", "80", "10", "Alice", "100"],
        ["2", "90", "20", "Bob", "200"],
        ["3", "95", "30", "", ""],
    ]


def test_dataset_join_composite_keys_and_cycle_detection(tmp_path):
    a = {"columns": ["k1", "k2", "x"], "rows": [["u", 1, 10], ["u", 2, 20]]}
    b = {"columns": ["k1", "k2", "y"], "rows": [["u", 2, 200]]}
    resources, _ = resolve(
        tmp_path,
        {"tables": [{"id": "t", "dataset": "j"}]},
        datasets={"a": a, "b": b, "j": {"source": "a", "join": {"right": "b", "on": ["k1", "k2"]}}},
    )
    assert resources["tables"][0]["rows"] == [["u", "2", "20", "200"]]

    with pytest.raises(ValueError, match="cycle"):
        resolve(
            tmp_path,
            datasets={
                "x": {"source": "y", "join": {"right": "y", "on": "k1"}},
                "y": {"source": "x"},
            },
        )
    with pytest.raises(ValueError, match="unknown dataset"):
        resolve(tmp_path, datasets={"a": a, "j": {"source": "a", "join": {"right": "missing", "on": "k1"}}})
    with pytest.raises(ValidationError):
        DataConfig.model_validate(
            {"datasets": {"a": a, "j": {"source": "a", "join": {"right": "a", "on": "k1", "how": "outer"}}}}
        )


def test_extended_operations_stdev_variance_first_last_percentile(tmp_path):
    vals = [10, 20, 30, 40, 50]
    ds = {"columns": ["grp", "label", "v"], "rows": [["g1", f"r{i}", v] for i, v in enumerate(vals, 1)]}
    resources, metrics = resolve(
        tmp_path,
        {"tables": [{"id": "agg", "dataset": "summary"}]},
        datasets={
            "ds": ds,
            "summary": {
                "source": "ds",
                "group_by": ["grp"],
                "aggregates": {
                    "sd": {"operation": "stdev", "column": "v", "round": 3},
                    "var": {"operation": "variance", "column": "v", "round": 3},
                    "first_lbl": {"operation": "first", "column": "label"},
                    "last_v": {"operation": "last", "column": "v"},
                    "p50": {"operation": "percentile", "column": "v", "p": 50},
                    "p95": {"operation": "percentile", "column": "v", "p": 95},
                    "p99": {"operation": "percentile", "column": "v", "p": 99, "round": 2},
                },
            },
        },
        metrics={
            "m_sd": {"operation": "stdev", "source": "ds.v", "round": 3},
            "m_var": {"operation": "variance", "source": "ds.v", "round": 3},
            "m_first": {"operation": "first", "source": "ds.v"},
            "m_last": {"operation": "last", "source": "ds.v"},
            "m_p0": {"operation": "percentile", "source": "ds.v", "p": 0},
            "m_p50": {"operation": "percentile", "source": "ds.v", "p": 50},
            "m_p95": {"operation": "percentile", "source": "ds.v", "p": 95},
            "m_p100": {"operation": "percentile", "source": "ds.v", "p": 100},
        },
    )
    expected_sd = round(statistics.stdev(vals), 3)
    expected_var = round(statistics.variance(vals), 3)
    assert metrics["m_sd"] == expected_sd
    assert metrics["m_var"] == expected_var
    assert metrics["m_first"] == 10
    assert metrics["m_last"] == 50
    assert metrics["m_p0"] == 10
    assert metrics["m_p50"] == 30
    assert metrics["m_p95"] == 48
    assert metrics["m_p100"] == 50
    assert resources["tables"][0]["rows"] == [
        ["g1", str(expected_sd), str(expected_var), "r1", "50", "30", "48", "49.6"]
    ]


def test_stdev_variance_min_observations_and_percentile_validation(tmp_path):
    single = {"columns": ["v"], "rows": [[42]]}
    for op in ("stdev", "variance"):
        with pytest.raises(ValueError, match="at least 2"):
            resolve(tmp_path, datasets={"s": single}, metrics={"m": {"operation": op, "source": "s.v"}})
    # Invalid percentile definitions
    for bad in (
        {"operation": "percentile", "source": "s.v"},
        {"operation": "percentile", "source": "s.v", "p": -1},
        {"operation": "percentile", "source": "s.v", "p": 100.1},
        {"operation": "percentile", "source": "s.v", "p": True},
        {"operation": "mean", "source": "s.v", "p": 50},
    ):
        with pytest.raises(ValidationError):
            DataConfig.model_validate({"datasets": {"s": single}, "metrics": {"m": bad}})


def test_units_propagate_through_join_computed_columns_and_new_ops(tmp_path):
    spec = DataConfig.model_validate(
        {
            "datasets": {
                "a": {"columns": ["id", "before", "after"], "rows": [[1, 100, 80], [2, 120, 90]]},
                "b": {"columns": ["id", "cost"], "rows": [[1, 10], [2, 12]]},
                "joined": {
                    "source": "a",
                    "join": {"right": "b", "on": "id"},
                    "computed_columns": {
                        "delta": {"operation": "subtract", "left": "before", "right": "after"},
                        "pct": {"operation": "percent_change", "left": "before", "right": "after"},
                    },
                },
            },
            "units": {"a.before": "ms", "a.after": "ms", "b.cost": "USD"},
            "metrics": {
                "sd": {"operation": "stdev", "source": "joined.delta"},
                "var": {"operation": "variance", "source": "joined.delta"},
                "p95": {"operation": "percentile", "source": "joined.cost", "p": 95},
                "pct_first": {"operation": "first", "source": "joined.pct"},
            },
        }
    )
    datasets = load_datasets(spec, tmp_path)
    metrics = calculate_metrics(spec, datasets)
    units = metric_units(spec, datasets, metrics)
    assert units == {"sd": "ms", "var": "ms²", "p95": "USD", "pct_first": "%"}

    # Incompatible units in computed_columns must fail
    bad_spec = DataConfig.model_validate(
        {
            "datasets": {
                "a": {"columns": ["id", "before"], "rows": [[1, 100]]},
                "b": {"columns": ["id", "cost"], "rows": [[1, 10]]},
                "bad": {
                    "source": "a",
                    "join": {"right": "b", "on": "id"},
                    "computed_columns": {"invalid": {"operation": "add", "left": "before", "right": "cost"}},
                },
            },
            "units": {"a.before": "ms", "b.cost": "USD"},
            "metrics": {},
        }
    )
    bad_datasets = load_datasets(bad_spec, tmp_path)
    with pytest.raises(ValueError, match="incompatible units"):
        metric_units(bad_spec, bad_datasets, {})


def test_data_v2_end_to_end_in_document_project(tmp_path):
    (tmp_path / "runs.tsv").write_text("id\tlatency\n1\t10\n2\t20\n3\t30\n4\t40\n", encoding="utf-8")
    (tmp_path / "doc.json").write_text(
        json.dumps(
            {
                "kind": "document",
                "datasets": {
                    "runs": {"path": "runs.tsv"},
                    "fast": {"source": "runs", "where": {"latency": {"lte": 30}}, "limit": 2},
                },
                "metrics": {
                    "p95": {"operation": "percentile", "source": "runs.latency", "p": 95, "round": 1},
                    "sd": {"operation": "stdev", "source": "runs.latency", "round": 2},
                },
                "sections": [
                    {
                        "type": "content",
                        "title": "Benchmarks",
                        "content": [{"type": "paragraph", "text": "p95={{metric:p95}}, sd={{metric:sd}}"}],
                    }
                ],
            }
        ),
        encoding="utf-8",
    )
    loaded = load_project(tmp_path / "doc.json")
    assert loaded.metrics["p95"] == 38.5
    assert math.isclose(loaded.metrics["sd"], round(statistics.stdev([10, 20, 30, 40]), 2))
    assert loaded.config.sections[0].content[0].text == "p95=38.5, sd=12.91"
