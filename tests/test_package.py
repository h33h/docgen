from pathlib import Path

from docgen import __version__
from tools.build_packages import COMMANDS, metadata, tomllib


def test_package_exposes_version():
    project = tomllib.loads(Path("pyproject.toml").read_text(encoding="utf-8"))["project"]
    assert __version__ == project["version"] == "1.4.0"
    assert project["license"] == "MIT"
    assert Path("LICENSE").is_file()
    extras = project["optional-dependencies"]
    assert "highlight" in extras
    assert any(dep.startswith("Pygments") for dep in extras["highlight"])
    assert any("highlight" in dep for dep in extras["all"])


def test_component_metadata_identifies_each_wheel_and_its_release():
    project = tomllib.loads(Path("pyproject.toml").read_text(encoding="utf-8"))["project"]
    for package, script in COMMANDS.items():
        component = tomllib.loads(metadata(project, package))["project"]
        assert component["version"] == project["version"]
        assert component["license"] == project["license"]
        assert component["scripts"] == {script: project["scripts"][script]}
        assert component["description"]
        assert package in component["readme"]["text"]
        assert component["readme"]["content-type"] == "text/markdown"
        assert component["urls"] == project["urls"]
        assert component["optional-dependencies"]["highlight"] == project["optional-dependencies"]["highlight"]
