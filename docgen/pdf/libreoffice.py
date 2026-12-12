"""Headless LibreOffice with an isolated user profile per conversion."""

import os
import shutil
import subprocess
from pathlib import Path


def label(suffix: str) -> str:
    return "LibreOffice"


def find(suffix: str) -> str | None:
    configured = os.environ.get("DOCGEN_SOFFICE")
    candidates = (
        [configured]
        if configured
        else [
            "soffice",
            "libreoffice",
            "/Applications/LibreOffice.app/Contents/MacOS/soffice",
            r"C:\Program Files\LibreOffice\program\soffice.exe",
        ]
    )
    return next((path for name in candidates if (path := shutil.which(name))), None)


def prepare(source: Path, work: Path) -> None:
    if work.suffix == ".docx":
        from docgen.document.sections.toc import prepare_for_pdf

        prepare_for_pdf(source, work)
    else:
        shutil.copyfile(source, work)


def render(application: str, work: Path, pdf: Path) -> None:
    try:
        result = subprocess.run(
            [
                application,
                "-env:UserInstallation=" + (work.parent / "profile").as_uri(),
                "--headless",
                "--convert-to",
                "pdf",
                "--outdir",
                str(pdf.parent),
                str(work),
            ],
            capture_output=True,
            timeout=120,
            text=True,
            errors="replace",
        )
    except subprocess.TimeoutExpired as error:
        raise RuntimeError("LibreOffice conversion timed out") from error
    if result.returncode or not pdf.is_file():
        raise RuntimeError(f"LibreOffice conversion failed: {result.stderr or result.stdout}")
