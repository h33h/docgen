"""Neither standalone CLI may load the other Office implementation."""

import subprocess
import sys

import pytest


@pytest.mark.parametrize(
    ("kind", "absent", "suffix"),
    [
        ("document", "pptx", ".docx"),
        ("presentation", "docx", ".pptx"),
    ],
)
def test_one_renderer_can_run_without_the_other(tmp_path, kind, absent, suffix):
    script = f"""
import sys
sys.modules['{absent}'] = None
from docgen.cli import main
from pathlib import Path
directory = Path({str(tmp_path)!r})/'project'
assert main(['init', str(directory), '--kind', '{kind}']) == 0
assert main(['build', str(directory/'{kind}.json')]) == 0
"""
    result = subprocess.run([sys.executable, "-c", script], capture_output=True, text=True)
    assert result.returncode == 0, result.stderr
    assert (tmp_path / "project" / (kind + suffix)).is_file()


def test_resources_dont_require_office_models():
    result = subprocess.run(
        [
            sys.executable,
            "-c",
            """
import sys
from docgen.config.resources import ResourcesConfig
from docgen.resources import ResourceRegistry
assert ResourceRegistry(ResourcesConfig(tables=[{'id': 'test', 'rows': [['data']]}])).table('test').rows == [['data']]
assert 'docgen.config.document' not in sys.modules
assert 'docgen.config.presentation' not in sys.modules
""",
        ],
        capture_output=True,
        text=True,
    )
    assert result.returncode == 0, result.stderr
