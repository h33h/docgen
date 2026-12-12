import json
import re
import shlex
from pathlib import Path

import pytest
from docx import Document
from pptx import Presentation

from docgen.cli import main


def examples(path, kind):
    text = Path(path).read_text(encoding="utf-8")
    for snippet in re.findall(r"```json\n(.*?)\n```", text, re.DOTALL):
        value = json.loads(snippet)
        if isinstance(value, dict) and value.get("kind") == kind:
            yield value


@pytest.mark.parametrize("readme", ["README.md", "README.ru.md"])
def test_quick_start_builds_the_report_and_slides(tmp_path, monkeypatch, readme):
    text = Path(readme).read_text(encoding="utf-8")
    monkeypatch.chdir(tmp_path)
    (commands,) = re.findall(r"```bash\n(docgen init .*?)\n```", text, re.DOTALL)
    for line in commands.splitlines():
        program, *args = shlex.split(line)
        assert program == "docgen"
        assert main(args) == 0
    report = tmp_path / "report"
    title = json.loads((report / "variables.json").read_text(encoding="utf-8"))["title"]
    word = Document(report / "output/report.docx")
    slides = Presentation(report / "output/slides.pptx")
    assert any(title in paragraph.text for paragraph in word.paragraphs)
    assert any(title in getattr(shape, "text", "") for shape in slides.slides[0].shapes)


@pytest.mark.parametrize("readme", ["README.md", "README.ru.md"])
def test_readme_project_builds_both_files(tmp_path, readme):
    for kind in ("document", "presentation", "project"):
        (config,) = examples(readme, kind)
        (tmp_path / f"{kind}.json").write_text(json.dumps(config), encoding="utf-8")

    assert main(["build", str(tmp_path)]) == 0
    assert Document(tmp_path / "document.docx").paragraphs
    assert Presentation(tmp_path / "presentation.pptx").slides


@pytest.mark.parametrize("guide", ["REFERENCE.md", "REFERENCE.ru.md"])
@pytest.mark.parametrize(("kind", "suffix"), [("document", ".docx"), ("presentation", ".pptx")])
def test_guide_profiles_work_in_starter_projects(tmp_path, kind, suffix, guide):
    assert main(["init", str(tmp_path), "--kind", kind]) == 0
    profiles = list(examples(f"docgen/{kind}/{guide}", f"{kind}_style"))
    assert profiles
    for profile in profiles:
        (tmp_path / "styles" / f"{kind}.json").write_text(json.dumps(profile), encoding="utf-8")
        output = tmp_path / f"{kind}{suffix}"
        assert main(["build", str(tmp_path)]) == 0
        assert output.stat().st_size > 0
        output.unlink()


@pytest.mark.parametrize("guide", ["REFERENCE.md", "REFERENCE.ru.md"])
def test_project_guide_reuses_an_external_style(tmp_path, guide):
    assert main(["init", str(tmp_path), "--template", "research"]) == 0
    styles = tmp_path / "styles"
    (styles / "presentation.json").rename(styles / "base.json")
    for kind in ("document", "presentation"):
        (profile,) = examples(f"docgen/project/{guide}", f"{kind}_style")
        (styles / f"{kind}.json").write_text(json.dumps(profile))
    assert main(["build", str(tmp_path)]) == 0
    word = Document(tmp_path / "output/report.docx")
    assert str(word.styles["Heading 1"].font.color.rgb) == "245B85"
    deck = Presentation(tmp_path / "output/slides.pptx")
    assert str(deck.slides[1].shapes[0].text_frame.paragraphs[0].font.color.rgb) == "245B85"


@pytest.mark.parametrize("guide", ["REFERENCE.md", "REFERENCE.ru.md"])
@pytest.mark.parametrize("kind", ["document", "presentation"])
def test_complete_projects_in_format_guides(tmp_path, guide, kind):
    path = Path("docgen") / kind / guide
    projects = list(examples(path, kind))
    assert projects
    for index, config in enumerate(projects):
        folder = tmp_path / str(index)
        folder.mkdir()
        if "source_document" in config:
            (source,) = examples(path, "document")
            (folder / config["source_document"]).write_text(json.dumps(source), encoding="utf-8")
        target = folder / f"{kind}.json"
        target.write_text(json.dumps(config), encoding="utf-8")
        assert main(["build", str(target)]) == 0
        if kind == "document":
            assert Document(target.with_suffix(".docx")).paragraphs
        else:
            assert Presentation(target.with_suffix(".pptx")).slides


@pytest.mark.parametrize("guide", ["REFERENCE.md", "REFERENCE.ru.md"])
def test_checks_guide_rules_validate(guide):
    from docgen.config.rules import RuleSet

    text = Path("docgen/checks", guide).read_text(encoding="utf-8")
    snippets = re.findall(r"```json\n(.*?)\n```", text, re.DOTALL)
    assert snippets
    for snippet in snippets:
        RuleSet.model_validate(json.loads(snippet))


def test_documentation_links_and_images_exist():
    docs = [Path("README.md"), Path("README.ru.md"), *sorted(Path("docgen").glob("*/*.md"))]
    for doc in docs:
        cleaned = re.sub(r"```.*?```", "", doc.read_text(encoding="utf-8"), flags=re.DOTALL)
        for target in re.findall(r"!?\[[^\]]*\]\(([^)]+)\)", cleaned):
            if target.startswith(("http://", "https://", "mailto:", "#")):
                continue
            path_part = target.partition("#")[0]
            assert (doc.parent / path_part).resolve().exists(), f"{doc}: broken link {target}"
