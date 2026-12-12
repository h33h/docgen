from pathlib import Path

from docgen import __version__
from tools.build_packages import tomllib


def test_package_exposes_version():
    project = tomllib.loads(Path("pyproject.toml").read_text(encoding="utf-8"))["project"]
    assert __version__ == project["version"] == "1.0.0rc1"
