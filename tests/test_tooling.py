import json
import subprocess
import sysconfig
from importlib.metadata import distribution
from pathlib import Path

from docgen.cli import main
from docgen.config.loader import load_project


def test_installed_tools_and_standard_help():
    scripts = {e.name for e in distribution("docgen").entry_points}
    assert {"docgen-doc", "docgen-slides", "docgen-charts"} <= scripts
    for cmd in ("docgen-doc", "docgen-slides", "docgen-charts"):
        result = subprocess.run(
            [str(Path(sysconfig.get_path("scripts")) / cmd), "--help"], capture_output=True, text=True
        )
        assert result.returncode == 0
        assert "usage:" in result.stdout


def test_title_uppercase_and_average_are_derived_from_source(tmp_path):
    assert main(["init", str(tmp_path), "--template", "research"]) == 0
    source = tmp_path / "document.json"
    config = json.loads(source.read_text())
    config["metadata"]["title"] = "{{upper:title}}"
    source.write_text(json.dumps(config))
    loaded = load_project(source)
    assert loaded.metrics["after"] == 93.3
    assert loaded.config.variables["title"].upper() == loaded.config.metadata.title


def test_refuse_arbitrary_shape_in_variables_and_missing_kind(tmp_path):
    source = tmp_path / "source.json"
    for payload in [
        {"template": "structure.json"},
        {"kind": "document", "variables": [], "sections": [{"type": "content", "content": []}]},
    ]:
        source.write_text(json.dumps(payload))
        assert main(["build", str(source)]) == 1
