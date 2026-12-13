"""Build the four non-overlapping wheels with uv, without editing the checkout."""

from __future__ import annotations

import argparse
import json
import shutil
import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZipFile

try:
    import tomllib
except ModuleNotFoundError:  # Python 3.10
    import tomli as tomllib

ROOT = Path(__file__).resolve().parents[1]
# Each optional renderer owns only its implementation. The input contracts are shared.
OWNERS = {
    "document": "docgen-doc",
    "presentation": "docgen-slides",
    "diagrams": "docgen-charts",
    "charts.py": "docgen-charts",
    "chart_preview.py": "docgen-charts",
}
COMMANDS = {
    "docgen-core": "docgen",
    "docgen-charts": "docgen-charts",
    "docgen-doc": "docgen-doc",
    "docgen-slides": "docgen-slides",
}
DESCRIPTIONS = {
    "docgen-core": "Load and validate docgen projects and run the shared CLI and interactive editors.",
    "docgen-charts": "Render charts from docgen projects and export PNG and SVG files.",
    "docgen-doc": "Generate editable DOCX documents from validated docgen projects.",
    "docgen-slides": "Generate editable PPTX presentations from standalone or linked docgen projects.",
}


def partition(source: Path) -> dict[str, list[str]]:
    groups = {name: [] for name in COMMANDS}
    for path in sorted(source.rglob("*")):
        if path.suffix not in {".py", ".md", ".json", ".csv"} or not path.is_file():
            continue
        relative = path.relative_to(source)
        name = OWNERS.get(relative.parts[0], "docgen-core")
        groups[name].append((Path("docgen") / relative).as_posix())
    return groups


def metadata(project, name):
    extra = project["optional-dependencies"]
    version = project["version"]
    if name == "docgen-core":
        dependencies = project["dependencies"]
    elif name == "docgen-charts":
        dependencies = [f"docgen-core=={version}"]
    else:
        engine = "document" if name == "docgen-doc" else "presentation"
        dependencies = [f"docgen-charts=={version}", *extra[engine]]
    command = COMMANDS[name]
    readme = (
        f"# {name}\n\n{DESCRIPTIONS[name]}\n\n"
        f"Install the matching component wheels from [GitHub Releases]({project['urls']['Releases']}) "
        f"in an environment separate from the full docgen package. Run `{command} --help` to get started."
    )
    urls = "\n".join(f"{key} = {json.dumps(value)}" for key, value in project["urls"].items())
    return f"""
[build-system]
requires = ["setuptools>=77"]
build-backend = "setuptools.build_meta"

[project]
name = "{name}"
version = "{version}"
description = {json.dumps(DESCRIPTIONS[name])}
readme = {{text = {json.dumps(readme)}, content-type = "text/markdown"}}
license = {json.dumps(project["license"])}
license-files = ["LICENSE"]
requires-python = "{project["requires-python"]}"
dependencies = {json.dumps(dependencies)}

[project.urls]
{urls}

[project.optional-dependencies]
math = {json.dumps(extra["math"])}
mcp = {json.dumps(extra["mcp"])}
highlight = {json.dumps(extra["highlight"])}

[project.scripts]
{command} = "{project["scripts"][command]}"

[tool.setuptools.packages.find]
include = ["docgen*"]
namespaces = true

[tool.setuptools.package-data]
"*" = ["*.md", "*.csv", "*.json"]
"""


def build(out: Path):
    project = tomllib.loads((ROOT / "pyproject.toml").read_text())["project"]
    out.mkdir(parents=True, exist_ok=True)
    for name, sources in partition(ROOT / "docgen").items():
        with TemporaryDirectory(prefix="docgen-wheel-") as directory:
            root = Path(directory)
            for path in sources:
                (root / path).parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(ROOT / path, root / path)
            shutil.copyfile(ROOT / "LICENSE", root / "LICENSE")
            (root / "pyproject.toml").write_text(metadata(project, name))
            subprocess.run(
                ["uv", "build", "--no-sources", "--wheel", "--out-dir", str(root / "dist")],
                cwd=root,
                check=True,
            )
            (wheel,) = (root / "dist").glob("*.whl")
            with ZipFile(wheel) as package:
                files = {f for f in package.namelist() if f.startswith("docgen/")}
                if files != set(sources):
                    raise ValueError(f"{name} wheel mismatch: {files.symmetric_difference(sources)}")
            shutil.copyfile(wheel, out / wheel.name)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=ROOT / "dist" / "components")
    build(parser.parse_args().out)
