"""Render selected PDF pages to PNG images using available local rasterizers."""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

from docgen.io import staged_outputs


def _rasterize_pypdfium2(pdf_path: Path, page_numbers: list[int], targets: list[Path], dpi: int) -> bool:
    try:
        import pypdfium2 as pdfium
    except ImportError:
        return False
    doc = pdfium.PdfDocument(str(pdf_path))
    try:
        scale = dpi / 72.0
        for number, out in zip(page_numbers, targets):
            page = doc[number - 1]
            try:
                bitmap = page.render(scale=scale)
                try:
                    bitmap.to_pil().save(out, format="PNG")
                finally:
                    if hasattr(bitmap, "close"):
                        bitmap.close()
            finally:
                page.close()
    finally:
        doc.close()
    return True


def _rasterize_pymupdf(pdf_path: Path, page_numbers: list[int], targets: list[Path], dpi: int) -> bool:
    try:
        import fitz
    except ImportError:
        return False
    doc = fitz.open(str(pdf_path))
    try:
        for number, out in zip(page_numbers, targets):
            pix = doc[number - 1].get_pixmap(dpi=dpi)
            pix.save(str(out))
    finally:
        doc.close()
    return True


def _rasterize_pdftoppm(pdf_path: Path, page_numbers: list[int], targets: list[Path], dpi: int) -> bool:
    exe = shutil.which("pdftoppm")
    if not exe:
        return False
    with TemporaryDirectory(prefix="docgen-ppm-") as tmp:
        root = Path(tmp)
        for number, out in zip(page_numbers, targets):
            prefix = root / f"page-{number}"
            result = subprocess.run(
                [exe, "-png", "-singlefile", "-r", str(dpi), "-f", str(number), "-l", str(number), str(pdf_path), str(prefix)],
                capture_output=True,
                text=True,
                timeout=60,
            )
            generated = prefix.with_suffix(".png")
            if result.returncode or not generated.is_file():
                raise RuntimeError(f"pdftoppm failed: {result.stderr.strip() or 'missing PNG'}")
            shutil.copyfile(generated, out)
    return True


def _rasterize_mutool(pdf_path: Path, page_numbers: list[int], targets: list[Path], dpi: int) -> bool:
    exe = shutil.which("mutool")
    if not exe:
        return False
    for number, out in zip(page_numbers, targets):
        result = subprocess.run(
            [exe, "draw", "-F", "png", "-r", str(dpi), "-o", str(out), str(pdf_path), str(number)],
            capture_output=True,
            text=True,
            timeout=60,
        )
        if result.returncode or not out.is_file():
            raise RuntimeError(f"mutool failed: {result.stderr.strip() or 'missing PNG'}")
    return True


def _rasterize_gs(pdf_path: Path, page_numbers: list[int], targets: list[Path], dpi: int) -> bool:
    exe = shutil.which("gs") or shutil.which("gswin64c") or shutil.which("gswin32c")
    if not exe:
        return False
    # Write to a clean temp filename first so Ghostscript never interprets '%' in target paths.
    with TemporaryDirectory(prefix="docgen-gs-") as tmp:
        root = Path(tmp)
        for number, out in zip(page_numbers, targets):
            generated = root / f"page-{number}.png"
            result = subprocess.run(
                [
                    exe,
                    "-q",
                    "-dSAFER",
                    "-dBATCH",
                    "-dNOPAUSE",
                    "-sDEVICE=png16m",
                    f"-r{dpi}",
                    f"-dFirstPage={number}",
                    f"-dLastPage={number}",
                    f"-sOutputFile={generated}",
                    str(pdf_path),
                ],
                capture_output=True,
                text=True,
                timeout=60,
            )
            if result.returncode or not generated.is_file():
                raise RuntimeError(f"Ghostscript failed: {result.stderr.strip() or 'missing PNG'}")
            shutil.copyfile(generated, out)
    return True


def _rasterize_sips(pdf_path: Path, page_numbers: list[int], targets: list[Path], dpi: int) -> bool:
    sips = "/usr/bin/sips"
    if sys.platform != "darwin" or not os.access(sips, os.X_OK):
        return False
    from pypdf import PdfReader, PdfWriter

    reader = PdfReader(pdf_path)
    with TemporaryDirectory(prefix="docgen-sips-") as tmp:
        root = Path(tmp)
        for number, out in zip(page_numbers, targets):
            single = root / f"page-{number}.pdf"
            writer = PdfWriter()
            writer.add_page(reader.pages[number - 1])
            writer.write(single)
            result = subprocess.run(
                [sips, "-s", "format", "png", str(single), "--out", str(out)],
                capture_output=True,
                text=True,
                timeout=60,
            )
            if result.returncode or not out.is_file():
                raise RuntimeError(f"sips failed: {result.stderr.strip() or 'missing PNG'}")
    return True


def rasterize_pdf(
    pdf_path: Path, page_numbers: list[int], dest_dir: Path, dpi: int = 150
) -> list[Path]:
    """Rasterize 1-based PDF page numbers into dest_dir/page-NNN.png atomically."""
    if not page_numbers:
        return []
    dest_dir.mkdir(parents=True, exist_ok=True)
    outputs = [dest_dir / f"page-{num:03d}.png" for num in page_numbers]
    with staged_outputs(outputs) as staged:
        for backend in (
            _rasterize_pypdfium2,
            _rasterize_pymupdf,
            _rasterize_pdftoppm,
            _rasterize_mutool,
            _rasterize_gs,
            _rasterize_sips,
        ):
            try:
                if backend(pdf_path, page_numbers, staged, dpi):
                    return outputs
            except subprocess.TimeoutExpired as error:
                raise RuntimeError("PDF rasterization timed out") from error
        raise RuntimeError(
            "PDF-to-PNG rasterization requires pdftoppm, mutool, Ghostscript, pypdfium2, PyMuPDF, or macOS sips"
        )
