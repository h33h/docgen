"""Tests for docgen bundle and build --release-manifest."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from zipfile import ZipFile

from docx import Document
from PIL import Image
from pptx import Presentation

from docgen import __version__
from docgen.cli import main
from docgen.project.starters import init_project


def test_bundle_is_reproducible_self_contained_and_builds_after_unpack(tmp_path):
    proj = tmp_path / "report"
    init_project(proj, "project", "research")

    # Add an image asset and base_template to verify all real dependencies are bundled
    img = proj / "assets" / "logo.png"
    Image.new("RGB", (32, 32), color=(20, 80, 140)).save(img)
    tpl = proj / "base.docx"
    d = Document()
    d.add_paragraph("{{content}}")
    d.save(tpl)

    doc_json = json.loads((proj / "document.json").read_text(encoding="utf-8"))
    doc_json["base_template"] = "base.docx"
    (proj / "document.json").write_text(json.dumps(doc_json, ensure_ascii=False, indent=2), encoding="utf-8")

    # Put a stray build artifact inside project that must NOT be bundled
    (proj / "output").mkdir(exist_ok=True)
    (proj / "output" / "stale.docx").write_bytes(b"not-an-input")

    zip1 = tmp_path / "bundle1.zip"
    zip2 = tmp_path / "bundle2.zip"
    assert main(["bundle", str(proj), "-o", str(zip1)]) == 0
    assert main(["bundle", str(proj), "-o", str(zip2)]) == 0

    # Reproducible byte-for-byte archive
    assert zip1.read_bytes() == zip2.read_bytes()

    with ZipFile(zip1) as zf:
        names = zf.namelist()
        assert "project.json" in names
        assert "document.json" in names
        assert "presentation.json" in names
        assert "base.docx" in names
        assert "resources/results.csv" in names
        assert "styles/document.json" in names
        assert "styles/presentation.json" in names
        assert "styles/charts.json" in names
        assert "output/stale.docx" not in names
        # No zip-slip or absolute paths
        for name in names:
            assert not name.startswith("/")
            assert ".." not in Path(name).parts

    # Unpack into a fresh directory and build cleanly
    unpacked = tmp_path / "unpacked"
    with ZipFile(zip1) as zf:
        zf.extractall(unpacked)
    assert main(["build", str(unpacked)]) == 0
    assert Document(unpacked / "output/report.docx").paragraphs
    assert Presentation(unpacked / "output/slides.pptx").slides


def test_bundle_with_only_filters_project_manifest_for_clean_rebuild(tmp_path, capsys):
    proj = tmp_path / "pair"
    init_project(proj, "project", "research")

    archive = tmp_path / "doc-only.zip"
    assert main(["bundle", str(proj), "--only", "document", "-o", str(archive), "--json"]) == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["output"] == str(archive.resolve())
    assert "document.json" in payload["files"]
    assert "presentation.json" not in payload["files"]

    unpacked = tmp_path / "unpacked_doc"
    with ZipFile(archive) as zf:
        zf.extractall(unpacked)
    assert main(["build", str(unpacked)]) == 0
    assert (unpacked / "output/report.docx").is_file()
    assert not (unpacked / "output/slides.pptx").exists()


def test_bundle_rejects_bad_extension_and_outside_symlink(tmp_path):
    proj = tmp_path / "p"
    proj.mkdir()
    outside = tmp_path / "secret.json"
    outside.write_text('{"a": "b"}', encoding="utf-8")
    (proj / "vars.json").symlink_to(outside)
    (proj / "document.json").write_text(
        json.dumps(
            {
                "kind": "document",
                "variables": "vars.json",
                "sections": [{"type": "content", "content": [{"type": "paragraph", "text": "{{a}}"}]}],
            }
        ),
        encoding="utf-8",
    )
    assert main(["bundle", str(proj), "-o", str(tmp_path / "out.zip")]) == 1
    assert main(["bundle", str(proj), "-o", str(tmp_path / "out.tar")]) == 1


def test_release_manifest_flag_and_workspace_export(tmp_path):
    proj = tmp_path / "release_proj"
    init_project(proj, "project", "research")

    # Add a profile to project.json
    ws = json.loads((proj / "project.json").read_text(encoding="utf-8"))
    ws["profiles"] = {"public": {"variables": {"title": "Released Report"}}}
    (proj / "project.json").write_text(json.dumps(ws, ensure_ascii=False, indent=2), encoding="utf-8")

    assert main(["build", str(proj), "--profile", "public", "--html", "--release-manifest"]) == 0

    manifest_path = proj / "output" / "release-manifest.json"
    assert manifest_path.is_file()
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    assert manifest["kind"] == "release_manifest"
    assert manifest["docgen_version"] == __version__
    assert manifest["profile"] == "public"
    assert "document" in manifest["metrics"]
    assert "after" in manifest["metrics"]["document"]

    files_by_path = {entry["path"]: entry for entry in manifest["files"]}
    assert "output/report.docx" in files_by_path
    assert "output/slides.pptx" in files_by_path
    assert "output/report.html" in files_by_path
    assert "output/slides.html" in files_by_path
    assert "output/release-manifest.json" not in files_by_path

    # Verify exact sizes and SHA-256 checksums
    for rel, entry in files_by_path.items():
        actual = (proj / rel).read_bytes()
        assert entry["size_bytes"] == len(actual)
        assert entry["sha256"] == hashlib.sha256(actual).hexdigest()

    # Also test "manifest" in Workspace.exports without CLI flag
    manifest_path.unlink()
    ws["exports"] = ["manifest"]
    (proj / "project.json").write_text(json.dumps(ws, ensure_ascii=False, indent=2), encoding="utf-8")
    assert main(["build", str(proj)]) == 0
    assert manifest_path.is_file()
