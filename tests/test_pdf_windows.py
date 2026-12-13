"""Unit tests for Windows Microsoft Office COM PDF export and discovery (mocked, cross-platform)."""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path
from subprocess import CompletedProcess, TimeoutExpired

import pytest
from pypdf import PdfReader, PdfWriter

from docgen.cli import main
from docgen.pdf import libreoffice, microsoft


def test_windows_find_discovers_office_via_registry_and_standard_paths_without_launching(
    tmp_path, monkeypatch
):
    word_exe = tmp_path / "Program Files/Microsoft Office/root/Office16/WINWORD.EXE"
    word_exe.parent.mkdir(parents=True)
    word_exe.write_bytes(b"MZ")

    ppt_exe = tmp_path / "RegistryOffice/POWERPNT.EXE"
    ppt_exe.parent.mkdir(parents=True)
    ppt_exe.write_bytes(b"MZ")

    monkeypatch.setattr(microsoft, "_platform", lambda: "win32")
    monkeypatch.setattr(microsoft, "_find_powershell", lambda: r"C:\Windows\System32\WindowsPowerShell\v1.0\powershell.exe")
    monkeypatch.setattr(
        microsoft,
        "_find_windows_registry",
        lambda exe: str(ppt_exe) if exe == "POWERPNT.EXE" else None,
    )
    monkeypatch.setenv("ProgramFiles", str(tmp_path / "Program Files"))
    monkeypatch.delenv("ProgramFiles(x86)", raising=False)
    monkeypatch.delenv("LOCALAPPDATA", raising=False)
    # Must never invoke subprocess.run during discovery
    monkeypatch.setattr(microsoft, "run", lambda *a, **k: pytest.fail("discovery must not run subprocesses"))

    assert microsoft.find(".docx") == str(word_exe)
    assert microsoft.find(".pptx") == str(ppt_exe)
    assert microsoft.automation_status(".docx") is None

    # Without PowerShell available, Windows COM engine reports unavailable
    monkeypatch.setattr(microsoft, "_find_powershell", lambda: None)
    assert microsoft.find(".docx") is None
    assert microsoft.find(".pptx") is None


def test_windows_doctor_and_com_export_success_and_cleanup(tmp_path, monkeypatch, capsys):
    project_dir = tmp_path / "proj"
    assert main(["init", str(project_dir), "--kind", "project"]) == 0
    capsys.readouterr()

    monkeypatch.setattr(microsoft, "_platform", lambda: "win32")
    monkeypatch.setattr(microsoft, "_find_powershell", lambda: "powershell.exe")
    monkeypatch.setattr(
        microsoft,
        "find",
        lambda ext: r"C:\Office\WINWORD.EXE" if ext == ".docx" else r"C:\Office\POWERPNT.EXE",
    )
    monkeypatch.setattr(libreoffice, "find", lambda ext: None)
    monkeypatch.delenv("DOCGEN_PDF_ENGINE", raising=False)
    monkeypatch.delenv("DOCGEN_SOFFICE", raising=False)

    assert main(["doctor", "--json"]) == 0
    info = json.loads(capsys.readouterr().out)
    assert info["docx"]["selected"] == "microsoft"
    assert info["pptx"]["selected"] == "microsoft"
    assert info["docx"]["automation"] is None

    invocations = []

    def fake_run(command, **kwargs):
        env = kwargs["env"]
        script = kwargs["input"]
        work = Path(env["DOCGEN_WORK_PATH"])
        pdf = Path(env["DOCGEN_PDF_PATH"])
        assert command[0] == "powershell.exe"
        assert "-NoProfile" in command and "-NonInteractive" in command
        assert work.is_file() and not pdf.exists()
        assert "try {" in script and "finally {" in script
        assert ".Close(" in script and ".Quit(" in script
        if work.suffix == ".docx":
            assert "Word.Application" in script
        else:
            assert "PowerPoint.Application" in script
        invocations.append((work.suffix, work))
        writer = PdfWriter()
        writer.add_blank_page(width=400, height=600)
        writer.write(pdf)
        return CompletedProcess(command, 0, "", "")

    monkeypatch.setattr(microsoft, "run", fake_run)

    assert main(["build", str(project_dir), "--pdf", "--engine", "microsoft"]) == 0

    assert [ext for ext, _ in invocations] == [".docx", ".pptx"]
    # Temporary private copies must be cleaned up
    assert all(not work.exists() for _, work in invocations)
    assert len(PdfReader(project_dir / "output/report.pdf").pages) == 1
    assert len(PdfReader(project_dir / "output/slides.pdf").pages) == 1


@pytest.mark.parametrize("failure", ["timeout", "com_error", "missing_pdf", "corrupt_pdf"])
def test_windows_com_failure_preserves_existing_outputs(tmp_path, monkeypatch, capsys, failure):
    monkeypatch.setattr(microsoft, "_platform", lambda: "win32")
    monkeypatch.setattr(microsoft, "_find_powershell", lambda: "powershell.exe")
    monkeypatch.setattr(microsoft, "find", lambda ext: r"C:\Office\WINWORD.EXE")
    monkeypatch.delenv("DOCGEN_PDF_ENGINE", raising=False)
    monkeypatch.delenv("DOCGEN_SOFFICE", raising=False)

    def fail_run(command, **kwargs):
        pdf = Path(kwargs["env"]["DOCGEN_PDF_PATH"])
        if failure == "timeout":
            raise TimeoutExpired(command, 120)
        if failure == "com_error":
            return CompletedProcess(command, 1, "", "COM exception: RPC server unavailable")
        if failure == "corrupt_pdf":
            pdf.write_bytes(b"corrupt")
            return CompletedProcess(command, 0, "", "")
        return CompletedProcess(command, 0, "", "")

    monkeypatch.setattr(microsoft, "run", fail_run)

    assert main(["init", str(tmp_path)]) == 0
    docx_out = tmp_path / "document.docx"
    pdf_out = tmp_path / "document.pdf"
    docx_out.write_bytes(b"old-docx")
    pdf_out.write_bytes(b"old-pdf")
    capsys.readouterr()

    assert main(["build", str(tmp_path), "--pdf", "--engine", "microsoft", "--json"]) == 1
    msg = json.loads(capsys.readouterr().out)["errors"][0]["message"]
    assert "Microsoft Word" in msg and "--engine libreoffice" in msg
    assert docx_out.read_bytes() == b"old-docx"
    assert pdf_out.read_bytes() == b"old-pdf"
    assert not list(tmp_path.glob(".docgen-*"))


@pytest.mark.skipif(
    sys.platform != "win32" or not os.getenv("DOCGEN_TEST_MICROSOFT"),
    reason="opens real Word and PowerPoint via Windows COM automation",
)
def test_windows_microsoft_exports_real_office(report_with_toc):
    assert main(["build", str(report_with_toc), "--pdf", "--engine", "microsoft"]) == 0
    assert len(PdfReader(report_with_toc / "output/report.pdf", strict=True).pages) >= 1
    assert len(PdfReader(report_with_toc / "output/slides.pdf", strict=True).pages) == 5
