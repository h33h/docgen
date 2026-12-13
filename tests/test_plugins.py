"""Integration with isolated installed metadata, without invoking pip."""

import importlib
import json
import sys

import pytest

from docgen.config.loader import load_project


@pytest.fixture
def installed(tmp_path, monkeypatch):
    metadata = tmp_path / "sample_academic-1.0.dist-info"
    metadata.mkdir()
    (metadata / "METADATA").write_text("Metadata-Version: 2.1\nName: sample-academic\nVersion: 1.0\n")
    (metadata / "entry_points.txt").write_text(
        "[docgen.checks]\nreview = sample_plugin:review\n"
        "[docgen.templates]\nsample-report = sample_plugin:starter\n"
    )
    starter = tmp_path / "starter"
    starter.mkdir()
    source = starter / "document.json"
    source.write_text(json.dumps({"kind": "document", "sections": [{"type": "content", "content": []}]}))
    (tmp_path / "sample_plugin.py").write_text("""
from pathlib import Path
from docgen.checks import Issue

def starter():
    return Path(__file__).parent / "starter"

def review(project):
    yield Issue(code="external_review", source=str(project.source), path="kind",
                message=project.config.kind)
""")
    monkeypatch.syspath_prepend(str(tmp_path))
    monkeypatch.delenv("DOCGEN_PLUGINS", raising=False)
    importlib.invalidate_caches()
    try:
        yield load_project(source)
    finally:
        sys.modules.pop("sample_plugin", None)


def test_installed_plugins_are_inert_by_default_and_require_exact_allowlisting(installed, monkeypatch):
    from docgen import plugins

    assert not plugins.describe()
    assert not list(plugins.run_checks(installed))
    assert not plugins.templates()
    assert "sample_plugin" not in sys.modules
    monkeypatch.setenv("DOCGEN_PLUGINS", "sample")
    assert not plugins.templates()
    assert "sample_plugin" not in sys.modules


def test_allowlisted_metadata_drives_checks_and_starter_discovery(installed, monkeypatch):
    from docgen import plugins

    monkeypatch.setenv("DOCGEN_PLUGINS", "Sample_Academic")
    info = plugins.describe()
    assert {item["kind"] for item in info} == {"checks", "templates"}
    assert all(item["distribution"] == "sample-academic" and item["version"] == "1.0" for item in info)
    assert "sample_plugin" not in sys.modules
    assert plugins.templates() == {"sample-report": installed.root}
    (issue,) = plugins.run_checks(installed)
    assert issue.message == "document" and issue.code == "external_review"


def test_invalid_plugin_results_fail_with_plugin_id(installed, monkeypatch):
    import sample_plugin

    from docgen import plugins

    monkeypatch.setenv("DOCGEN_PLUGINS", "sample-academic")
    monkeypatch.setattr(sample_plugin, "review", lambda project: ["bad"])
    with pytest.raises(ValueError, match="review"):
        list(plugins.run_checks(installed))
    monkeypatch.setattr(sample_plugin, "starter", lambda: installed.source)
    with pytest.raises(ValueError, match="sample-report"):
        plugins.templates()


def test_cli_installs_plugin_starter_and_reports_its_checks(installed, monkeypatch, capsys, tmp_path):
    from docgen.cli import main

    monkeypatch.setenv("DOCGEN_PLUGINS", "sample-academic")
    target = tmp_path / "copy"
    assert main(["init", str(target), "--template", "sample-report"]) == 0
    assert (target / "document.json").read_text() == installed.source.read_text()
    capsys.readouterr()
    assert main(["check", str(target), "--json"]) == 0
    warnings = json.loads(capsys.readouterr().out)["warnings"]
    assert any(item["code"] == "external_review" for item in warnings)


def test_plugin_starter_containing_symlink_is_rejected(installed, monkeypatch, tmp_path):
    from docgen import plugins

    monkeypatch.setenv("DOCGEN_PLUGINS", "sample-academic")
    (installed.root / "escape").symlink_to(tmp_path, target_is_directory=True)
    with pytest.raises(ValueError, match="link"):
        plugins.templates()


def test_plugin_template_supports_description_and_multi_target_kit(tmp_path, monkeypatch, capsys):
    from docgen.cli import main

    pkg_root = tmp_path / "pkg"
    meta = pkg_root / "uni_kit-1.0.dist-info"
    meta.mkdir(parents=True)
    (meta / "METADATA").write_text("Metadata-Version: 2.1\nName: uni-kit\nVersion: 1.0\n")
    (meta / "entry_points.txt").write_text("[docgen.templates]\ndiploma-kit = uni_kit:starter\n")
    starter = pkg_root / "starter"
    starter.mkdir()
    (starter / "thesis.json").write_text(
        json.dumps(
            {
                "kind": "document",
                "output": "output/thesis.docx",
                "sections": [{"type": "content", "title": "Intro", "content": [{"type": "paragraph", "text": "Hi"}]}],
            }
        )
    )
    (starter / "slides.json").write_text(
        json.dumps(
            {
                "kind": "presentation",
                "output": "output/slides.pptx",
                "source_document": "thesis.json",
                "title": "Defense",
                "slides": [{"type": "title"}],
            }
        )
    )
    (starter / "project.json").write_text(
        json.dumps({"kind": "project", "targets": {"thesis": "thesis.json", "slides": "slides.json"}})
    )
    (pkg_root / "uni_kit.py").write_text(
        "from pathlib import Path\n"
        "def starter():\n"
        "    return {'path': Path(__file__).parent / 'starter', 'description': 'University diploma defense kit'}\n"
    )
    monkeypatch.syspath_prepend(str(pkg_root))
    monkeypatch.setenv("DOCGEN_PLUGINS", "uni-kit")
    importlib.invalidate_caches()
    try:
        assert main(["templates", "list"]) == 0
        out = capsys.readouterr().out
        assert "diploma-kit" in out and "University diploma defense kit" in out
        dest = tmp_path / "my-diploma"
        assert main(["init", str(dest), "--template", "diploma-kit"]) == 0
        assert (dest / "project.json").is_file()
        assert main(["build", str(dest)]) == 0
        assert (dest / "output/thesis.docx").is_file() and (dest / "output/slides.pptx").is_file()
    finally:
        sys.modules.pop("uni_kit", None)
