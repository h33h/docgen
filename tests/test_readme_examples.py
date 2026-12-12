import json
import re
from pathlib import Path

from docgen.cli import main


def test_document_readme_example_builds(tmp_path: Path):
    project = tmp_path / "document"
    project.mkdir()
    config = {
        "kind": "document",
        "output": "result.docx",
        "sections": [
            {
                "type": "content",
                "title": "Overview",
                "content": [{"type": "paragraph", "text": "Hello."}],
            }
        ],
    }
    source = project / "document.json"
    source.write_text(json.dumps(config), encoding="utf-8")
    assert main(["build", str(source)]) == 0
    assert (project / "result.docx").stat().st_size > 0


def test_presentation_readme_example_builds(tmp_path: Path):
    project = tmp_path / "slides"
    project.mkdir()
    config = {
        "kind": "presentation",
        "title": "Demo",
        "slides": [
            {"type": "title"},
            {"type": "text", "title": "One", "text": "Hello."},
        ],
    }
    source = project / "presentation.json"
    source.write_text(json.dumps(config), encoding="utf-8")
    assert main(["build", str(source)]) == 0
    assert (project / "presentation.pptx").stat().st_size > 0


def test_readme_style_profile_examples_build(tmp_path: Path):
    snippets = re.findall(r"```json\n(.*?)\n```", Path("README.md").read_text(encoding="utf-8"), re.DOTALL)
    profiles = [json.loads(snippet) for snippet in snippets]
    profiles = [value for value in profiles if isinstance(value, dict) and value.get("kind") in {"document_style", "presentation_style"}]
    assert len(profiles) == 2
    for profile in profiles:
        kind = "document" if profile["kind"] == "document_style" else "presentation"
        config = {"kind": kind, "style_profile": profile}
        if kind == "document":
            config["sections"] = [{"type": "content", "title": "Heading", "content": [{"type": "paragraph", "text": "Body"}]}]
            suffix = ".docx"
        else:
            config.update(title="Demo", slides=[{"type": "text", "title": "Heading", "text": "Body"}])
            suffix = ".pptx"
        source = tmp_path / f"{kind}.json"
        source.write_text(json.dumps(config), encoding="utf-8")
        assert main(["build", str(source)]) == 0
        assert (tmp_path / f"{kind}{suffix}").stat().st_size > 0
