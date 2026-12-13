"""Local PDF export with Word or PowerPoint on macOS and Windows, using only private copies."""

import os
import shutil
import subprocess
import sys
from pathlib import Path
from subprocess import TimeoutExpired, run

_OSASCRIPT = "/usr/bin/osascript"
_APPS = {".docx": "Microsoft Word", ".pptx": "Microsoft PowerPoint"}
_WIN_EXES = {".docx": "WINWORD.EXE", ".pptx": "POWERPNT.EXE"}

# The paths are arguments, never script source. Address the unique temporary file
# by name even if the user switches windows during conversion.
_WORD = """
on run argv
    set workName to item 1 of argv
    set sourceFile to POSIX file (item 2 of argv) as alias
    set pdfPath to item 3 of argv
    set fieldLines to {}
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
                try
                    set show hidden bookmarks of workDoc to true
                    repeat with n from 1 to count of bookmarks of workDoc
                        try
                            set bm to bookmark n of workDoc
                            set bmName to name of bm
                            set bmPage to get range information (text object of bm) information type active end adjusted page number
                            set end of fieldLines to "DOCGEN_BM|" & bmName & "|" & bmPage
                        end try
                    end repeat
                    set totalPages to get range information (text object of workDoc) information type number of pages in document
                    set end of fieldLines to "DOCGEN_NP|" & totalPages
                end try
            on error messageText number errCode
                try
                    close document workName saving no
                end try
                error messageText number errCode
            end try
            close document workName saving no
        end timeout
    end tell
    set AppleScript's text item delimiters to linefeed
    return fieldLines as text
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


_WORD_WIN = r"""
$ErrorActionPreference = 'Stop'
$source = $env:DOCGEN_WORK_PATH
$target = $env:DOCGEN_PDF_PATH
$word = $null
$doc = $null
try {
    $word = New-Object -ComObject Word.Application
    $word.Visible = $false
    $word.DisplayAlerts = 0
    $doc = $word.Documents.Open($source, $false, $true, $false)
    $doc.Repaginate()
    foreach ($toc in @($doc.TablesOfContents)) {
        $toc.Update()
    }
    $doc.Repaginate()
    foreach ($toc in @($doc.TablesOfContents)) {
        $toc.UpdatePageNumbers()
    }
    foreach ($field in @($doc.Fields)) {
        if ($field.Type -eq 26 -or $field.Type -eq 37) {
            $field.Update() | Out-Null
        }
    }
    $doc.SaveAs2([ref]$target, [ref]17)
    try {
        $doc.Bookmarks.ShowHidden = $true
        foreach ($bm in @($doc.Bookmarks)) {
            try {
                $pg = $bm.Range.Information(1)
                Write-Output ("DOCGEN_BM|" + $bm.Name + "|" + $pg)
            } catch {}
        }
        $np = $doc.Range().Information(4)
        Write-Output ("DOCGEN_NP|" + $np)
    } catch {}
} finally {
    if ($doc -ne $null) {
        try { $doc.Close($false) } catch {}
        try { [void][System.Runtime.InteropServices.Marshal]::ReleaseComObject($doc) } catch {}
    }
    if ($word -ne $null) {
        try { $word.Quit($false) } catch {}
        try { [void][System.Runtime.InteropServices.Marshal]::ReleaseComObject($word) } catch {}
    }
}
"""

_POWERPOINT_WIN = r"""
$ErrorActionPreference = 'Stop'
$source = $env:DOCGEN_WORK_PATH
$target = $env:DOCGEN_PDF_PATH
$ppt = $null
$pres = $null
$hadOpen = $false
try {
    $ppt = New-Object -ComObject PowerPoint.Application
    try { $ppt.DisplayAlerts = 1 } catch {}
    $hadOpen = ($ppt.Presentations.Count -gt 0)
    $pres = $ppt.Presentations.Open($source, -1, 0, 0)
    $pres.SaveAs($target, 32)
} finally {
    if ($pres -ne $null) {
        try { $pres.Close() } catch {}
        try { [void][System.Runtime.InteropServices.Marshal]::ReleaseComObject($pres) } catch {}
    }
    if ($ppt -ne $null) {
        if (-not $hadOpen -and $ppt.Presentations.Count -eq 0) {
            try { $ppt.Quit() } catch {}
        }
        try { [void][System.Runtime.InteropServices.Marshal]::ReleaseComObject($ppt) } catch {}
    }
}
"""


def label(suffix: str) -> str:
    return _APPS[suffix]


def _platform() -> str:
    return sys.platform


def _find_powershell() -> str | None:
    for candidate in ("powershell.exe", "pwsh.exe", "powershell"):
        found = shutil.which(candidate)
        if found:
            return found
    return None


def _find_windows_registry(exe: str) -> str | None:
    try:
        import winreg
    except ImportError:
        return None
    subkeys = (
        rf"SOFTWARE\Microsoft\Windows\CurrentVersion\App Paths\{exe}",
        rf"SOFTWARE\WOW6432Node\Microsoft\Windows\CurrentVersion\App Paths\{exe}",
    )
    for hive in (winreg.HKEY_LOCAL_MACHINE, winreg.HKEY_CURRENT_USER):
        for subkey in subkeys:
            try:
                with winreg.OpenKey(hive, subkey) as key:
                    value, _ = winreg.QueryValueEx(key, "")
            except OSError:
                continue
            if isinstance(value, str) and value.strip():
                expanded = os.path.expandvars(value.strip().strip('"'))
                candidate = Path(expanded)
                if candidate.is_file():
                    return str(candidate)
    return None


def _find_windows(suffix: str) -> str | None:
    if not _find_powershell():
        return None
    exe = _WIN_EXES[suffix]
    found = _find_windows_registry(exe)
    if found:
        return found
    roots = [
        Path(value)
        for key in ("ProgramFiles", "ProgramW6432", "ProgramFiles(x86)", "LOCALAPPDATA")
        if (value := os.environ.get(key))
    ]
    subdirs = (
        Path("Microsoft Office") / "root" / "Office16",
        Path("Microsoft Office") / "Office16",
        Path("Microsoft Office") / "Office15",
        Path("Microsoft Office") / "Office14",
    )
    for root in roots:
        for sub in subdirs:
            candidate = root / sub / exe
            if candidate.is_file():
                return str(candidate)
    return None


def find(suffix: str) -> str | None:
    if _platform() == "win32":
        return _find_windows(suffix)
    if _platform() != "darwin" or not os.access(_OSASCRIPT, os.X_OK):
        return None
    name = label(suffix)
    for folder in (Path("/Applications"), Path.home() / "Applications"):
        app = folder / (name + ".app")
        if os.access(app / "Contents" / "MacOS" / name, os.X_OK):
            return str(app)
    return None


def automation_status(suffix: str) -> str | None:
    """Status is only available for running apps on macOS. Never open files to test access."""
    if _platform() != "darwin":
        return None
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
    # Mirror hidden `_...` bookmarks under a non-hidden `DG_...` alias on the
    # private copy because Word's TOC update replaces hidden heading bookmarks
    # with `_Toc...` names.
    from docx import Document
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn

    doc = Document(source)
    for update in doc.settings.element.xpath("./w:updateFields"):
        update.getparent().remove(update)
    root = doc._element
    existing_names = set(root.xpath(".//w:bookmarkStart/@w:name"))
    next_id = max((int(val) for val in root.xpath(".//w:bookmarkStart/@w:id") if val.isdigit()), default=0)
    for bm in list(root.xpath(".//w:bookmarkStart")):
        name = bm.get(qn("w:name")) or ""
        if name.startswith("_"):
            mirror = "DG" + name
            if len(mirror) <= 40 and mirror not in existing_names:
                next_id += 1
                start = OxmlElement("w:bookmarkStart")
                start.set(qn("w:id"), str(next_id))
                start.set(qn("w:name"), mirror)
                end = OxmlElement("w:bookmarkEnd")
                end.set(qn("w:id"), str(next_id))
                bm.addprevious(start)
                bm.addnext(end)
                existing_names.add(mirror)
    doc.save(work)


def _cache_root() -> Path:
    return Path.home() / "Library" / "Caches" / "docgen"


def render(application: str, work: Path, pdf: Path) -> str | None:
    word = work.suffix == ".docx"
    if _platform() == "win32":
        return _export_windows(_WORD_WIN if word else _POWERPOINT_WIN, work, pdf)
    # Office remembers the user's save permission for a specific folder on macOS.
    # Use a dedicated one per app, with unique names from the private work dir.
    cache = _cache_root() / ("word-pdf" if word else "powerpoint-pdf")
    if cache.parent.is_symlink() or cache.is_symlink():
        raise RuntimeError(f"{label(work.suffix)} PDF cache cannot be a symbolic link: {cache}")
    cache.mkdir(parents=True, mode=0o700, exist_ok=True)
    output = cache / pdf.name
    if output.exists() or output.is_symlink():
        raise RuntimeError(f"{label(work.suffix)} temporary PDF already exists: {output}")
    try:
        meta = _export(_WORD if word else _POWERPOINT, work, output)
        shutil.copyfile(output, pdf)
        return meta
    finally:
        output.unlink(missing_ok=True)


def _export_windows(script: str, work: Path, pdf: Path) -> str:
    name = label(work.suffix)
    shell = _find_powershell()
    if not shell:
        raise RuntimeError(f"{name} PDF export requires PowerShell on Windows.")
    env = {
        **os.environ,
        "DOCGEN_WORK_PATH": str(work.resolve()),
        "DOCGEN_PDF_PATH": str(pdf.resolve(strict=False)),
    }
    try:
        result = run(
            [shell, "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-Command", "-"],
            input=script,
            env=env,
            capture_output=True,
            timeout=120,
            text=True,
            errors="replace",
        )
    except TimeoutExpired as error:
        raise RuntimeError(f"{name} timed out while exporting PDF via COM automation.") from error
    if result.returncode or not pdf.is_file():
        detail = result.stderr.strip() or result.stdout.strip() or "missing PDF"
        raise RuntimeError(f"{name} PDF export failed: {detail}")
    return result.stdout or ""


def _export(script: str, work: Path, pdf: Path) -> str:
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
    return result.stdout or ""
