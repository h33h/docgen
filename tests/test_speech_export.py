"""Defense speech generation from PresentationConfig and require_slide_notes rule."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest
from docx import Document

from docgen.cli import main
from docgen.config.rules import RuleSet


def _write(path: Path, data) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    return path


def _make_deck_project(root: Path, *, with_doc: bool = True, exports: list[str] | None = None) -> Path:
    if with_doc:
        _write(
            root / "styles/document.json",
            {
                "kind": "document_style",
                "styles": {"body": {"font_name": "Georgia", "font_size_pt": 13}},
            },
        )
        _write(
            root / "document.json",
            {
                "kind": "document",
                "output": "output/thesis.docx",
                "style_profile": "styles/document.json",
                "sections": [{"type": "content", "title": "Intro", "content": [{"type": "paragraph", "text": "Body"}]}],
            },
        )
    deck = {
        "kind": "presentation",
        "output": "output/slides.pptx",
        "title": "Защита дипломной работы",
        "subtitle": "Система анализа данных",
        "author": "Иванов И. И.",
        "slides": [
            {
                "type": "title",
                "duration_seconds": 30,
                "notes": "Добрый день, уважаемые члены комиссии.\n\nПредставляю дипломную работу.",
            },
            {
                "type": "bullets",
                "title": "Постановка задачи",
                "items": ["Цель", "Задачи"],
                "duration_seconds": 45,
                "notes": "На данном слайде сформулированы цель и задачи исследования.",
            },
            {
                "type": "text",
                "title": "Результаты",
                "text": "Ускорение в 2 раза.",
                "duration_seconds": 45,
                "notes": "Ключевой результат — двукратное ускорение обработки.",
            },
            {
                "type": "thanks",
                "title": "Спасибо за внимание",
            },
        ],
    }
    if with_doc:
        deck["source_document"] = "document.json"
    _write(root / "presentation.json", deck)
    manifest = {"kind": "project", "presentation": "presentation.json"}
    if with_doc:
        manifest["document"] = "document.json"
    if exports:
        manifest["exports"] = exports
    return _write(root / "project.json", manifest)


def test_build_speech_docx_and_html_with_linked_document_style(tmp_path):
    manifest = _make_deck_project(tmp_path, with_doc=True)
    assert main(["build", str(manifest), "--speech", "--html"]) == 0

    speech_docx = tmp_path / "output/slides-speech.docx"
    speech_html = tmp_path / "output/slides-speech.html"
    assert speech_docx.is_file()
    assert speech_html.is_file()

    doc = Document(speech_docx)
    full_text = "\n".join(p.text for p in doc.paragraphs)
    assert "Защита дипломной работы" in full_text
    assert "4" in full_text  # total slides
    assert "02:00" in full_text  # total duration (30 + 45 + 45 = 120s)
    assert "Слайд 1 · 00:00–00:30" in full_text
    assert "Слайд 2 · 00:30–01:15" in full_text
    assert "Слайд 3 · 01:15–02:00" in full_text
    assert "Постановка задачи" in full_text
    assert "Результаты" in full_text
    assert "Добрый день, уважаемые члены комиссии." in full_text
    assert "Ключевой результат — двукратное ускорение обработки." in full_text
    # Uses linked DocumentStyleProfile (Georgia 13pt)
    assert doc.styles["Normal"].font.name == "Georgia"
    assert doc.styles["Normal"].font.size.pt == pytest.approx(13.0)

    html = speech_html.read_text(encoding="utf-8")
    assert "Слайд 3 · 01:15–02:00" in html
    assert "02:00" in html


def test_workspace_exports_speech_and_standalone_default_style(tmp_path):
    manifest = _make_deck_project(tmp_path, with_doc=False, exports=["speech", "html"])
    assert main(["build", str(manifest)]) == 0

    speech_docx = tmp_path / "output/slides-speech.docx"
    speech_html = tmp_path / "output/slides-speech.html"
    assert speech_docx.is_file()
    assert speech_html.is_file()
    doc = Document(speech_docx)
    assert any("Слайд 3 · 01:15–02:00" in p.text for p in doc.paragraphs)


def test_speech_requires_docx_lazily(tmp_path):
    manifest = _make_deck_project(tmp_path, with_doc=False)
    script = f"""
import sys
sys.modules['docx'] = None
from docgen.cli import main
# Normal PPTX build succeeds without python-docx
assert main(['build', {str(manifest)!r}]) == 0
# Speech export fails gracefully with ImportError message mentioning python-docx
assert main(['build', {str(manifest)!r}, '--speech']) == 1
"""
    result = subprocess.run([sys.executable, "-c", script], text=True, capture_output=True)
    assert result.returncode == 0, result.stderr
    assert "python-docx" in result.stderr


def test_require_slide_notes_rule_warns_in_check(tmp_path, capsys):
    manifest = _make_deck_project(tmp_path, with_doc=False)
    deck_path = tmp_path / "presentation.json"
    deck = json.loads(deck_path.read_text(encoding="utf-8"))
    deck["rules"] = [{"require_slide_notes": True}]
    _write(deck_path, deck)

    assert main(["check", str(manifest), "--json"]) == 0
    report = json.loads(capsys.readouterr().out)
    assert report["valid"] is True
    assert report["errors"] == []
    warnings = [w for w in report["warnings"] if w["code"] == "missing_slide_notes"]
    assert len(warnings) == 1
    assert warnings[0]["path"] == "slides.3.notes"

    # RuleSet rejects require_slide_notes on document
    rule = RuleSet.model_validate({"require_slide_notes": True})
    from docgen.config.document_style import DocumentStyleProfile

    with pytest.raises(ValueError, match="presentation"):
        rule.validate_for("document", DocumentStyleProfile)
