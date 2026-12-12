"""Local PDF export with Word or PowerPoint on macOS, using only private copies."""

import os
import shutil
import subprocess
import sys
from pathlib import Path
from subprocess import TimeoutExpired, run

_OSASCRIPT = "/usr/bin/osascript"
_APPS = {".docx": "Microsoft Word", ".pptx": "Microsoft PowerPoint"}

# The paths are arguments, never script source. Address the unique temporary file
# by name even if the user switches windows during conversion.
_WORD = """
on run argv
    set workName to item 1 of argv
    set sourceFile to POSIX file (item 2 of argv) as alias
    set pdfPath to item 3 of argv
    tell application id "com.microsoft.Word"
        with timeout of 90 seconds
            count of documents
            open sourceFile confirm conversions false add to recent files false
            try
                set workDoc to document workName
                repaginate workDoc
                repeat with n from 1 to count of tables of contents of workDoc
                    update (table of contents n of workDoc)
                end repeat
                repaginate workDoc
                repeat with n from 1 to count of tables of contents of workDoc
                    update page numbers (table of contents n of workDoc)
                end repeat
                repeat with n from 1 to count of fields of workDoc
                    set fieldKind to field type of field n of workDoc
                    if fieldKind is field num pages or fieldKind is field page ref then
                        update field (field n of workDoc)
                    end if
                end repeat
                save as workDoc file name pdfPath file format format PDF add to recent files false
            on error messageText number errCode
                try
                    close document workName saving no
                end try
                error messageText number errCode
            end try
            close document workName saving no
        end timeout
    end tell
end run
"""

_POWERPOINT = """
on run argv
    set workName to item 1 of argv
    set sourceFile to POSIX file (item 2 of argv) as alias
    set pdfFile to POSIX file (item 3 of argv)
    tell application id "com.microsoft.Powerpoint"
        with timeout of 90 seconds
            count of presentations
            open sourceFile
            try
                save presentation workName in pdfFile as save as PDF
            on error messageText number errCode
                try
                    close presentation workName saving no
                end try
                error messageText number errCode
            end try
            close presentation workName saving no
        end timeout
    end tell
end run
"""


def label(suffix: str) -> str:
    return _APPS[suffix]


def find(suffix: str) -> str | None:
    if sys.platform != "darwin" or not os.access(_OSASCRIPT, os.X_OK):
        return None
    name = label(suffix)
    for folder in (Path("/Applications"), Path.home() / "Applications"):
        app = folder / (name + ".app")
        if os.access(app / "Contents" / "MacOS" / name, os.X_OK):
            return str(app)
    return None


def automation_status(suffix: str) -> str:
    """Status is only available for running apps. Never open files to test access."""
    bundle = "com.microsoft.Word" if suffix == ".docx" else "com.microsoft.Powerpoint"
    try:
        check = subprocess.run(
            [sys.executable, "-I", str(Path(__file__).with_name("_automation.py")), bundle],
            timeout=3,
            capture_output=True,
            text=True,
        )
    except TimeoutExpired:
        return "pending"
    except OSError:
        return "unknown"
    return {"0": "allowed", "-1743": "denied", "-1744": "needs-consent", "-600": "not-running"}.get(
        check.stdout.strip(), "unknown"
    )


def prepare(source: Path, work: Path) -> None:
    if work.suffix != ".docx":
        shutil.copyfile(source, work)
        return
    # Word asks about external links if asked to refresh *all* fields on open.
    # Retain the native TOC and update only pagination fields in the script.
    from docx import Document

    doc = Document(source)
    for update in doc.settings.element.xpath("./w:updateFields"):
        update.getparent().remove(update)
    doc.save(work)


def _cache_root() -> Path:
    return Path.home() / "Library" / "Caches" / "docgen"


def render(application: str, work: Path, pdf: Path) -> None:
    # Office remembers the user's save permission for a specific folder.
    # Use a dedicated one per app, with unique names from the private work dir.
    word = work.suffix == ".docx"
    cache = _cache_root() / ("word-pdf" if word else "powerpoint-pdf")
    if cache.parent.is_symlink() or cache.is_symlink():
        raise RuntimeError(f"{label(work.suffix)} PDF cache cannot be a symbolic link: {cache}")
    cache.mkdir(parents=True, mode=0o700, exist_ok=True)
    output = cache / pdf.name
    if output.exists() or output.is_symlink():
        raise RuntimeError(f"{label(work.suffix)} temporary PDF already exists: {output}")
    try:
        _export(_WORD if word else _POWERPOINT, work, output)
        shutil.copyfile(output, pdf)
    finally:
        output.unlink(missing_ok=True)


def _export(script: str, work: Path, pdf: Path) -> None:
    name = label(work.suffix)
    try:
        result = run(
            [_OSASCRIPT, "-", work.name, str(work), str(pdf)],
            input=script,
            capture_output=True,
            timeout=120,
            text=True,
            errors="replace",
        )
    except TimeoutExpired as error:
        raise RuntimeError(f"{name} timed out. Check for a dialog or macOS Automation prompt.") from error
    if result.returncode or not pdf.is_file():
        detail = result.stderr.strip() or result.stdout.strip() or "missing PDF"
        if "-1743" in detail or "-1744" in detail:
            detail += ". Allow automation in System Settings > Privacy & Security > Automation."
        elif "-1712" in detail:
            detail += ". Check for an open dialog or macOS Automation prompt."
        elif "-1708" in detail:
            detail += f". Close any open dialog and allow {name} to save PDFs in {pdf.parent}."
        elif "-1728" in detail:
            detail += f". Check for an open {name} dialog and retry."
        raise RuntimeError(f"{name} PDF export failed: {detail}")
