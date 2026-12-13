"""Resolve a PDF renderer per format and keep it for all passes of that target."""

from __future__ import annotations

import os
import shutil
from dataclasses import dataclass
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Protocol

from docgen.io import atomic_save

from . import libreoffice, microsoft


class Adapter(Protocol):
    def label(self, suffix: str) -> str: ...
    def find(self, suffix: str) -> str | None: ...
    def prepare(self, source: Path, work: Path) -> None: ...
    def render(self, application: str, work: Path, pdf: Path) -> str | None: ...


_ADAPTERS: dict[str, Adapter] = {"microsoft": microsoft, "libreoffice": libreoffice}
ENGINES = ("auto", *_ADAPTERS)


@dataclass(frozen=True)
class PdfRenderer:
    suffix: str
    adapter: Adapter
    application: str

    @property
    def label(self) -> str:
        return self.adapter.label(self.suffix)

    def convert(self, source: Path, destination: Path, *, sync_fields: bool = False) -> list[str]:
        try:
            return self._convert(source, destination, sync_fields=sync_fields)
        except RuntimeError as error:
            if self.adapter is microsoft:
                raise RuntimeError(
                    f"{error} To use LibreOffice instead, pass --engine libreoffice."
                ) from error
            raise

    def sync_fields(self, source: Path) -> int:
        if self.suffix != ".docx":
            return 0
        try:
            return self._sync_fields(source)
        except RuntimeError as error:
            if self.adapter is microsoft:
                raise RuntimeError(
                    f"{error} To use LibreOffice instead, pass --engine libreoffice."
                ) from error
            raise

    def _read_pdf_pages(self, pdf: Path) -> list[str]:
        from pypdf import PdfReader
        from pypdf.errors import PyPdfError

        with pdf.open("rb") as stream:
            if stream.read(5) != b"%PDF-":
                raise RuntimeError(f"{self.label} produced an unreadable PDF")
        try:
            reader = PdfReader(pdf, strict=True)
            pages = [page.extract_text() or "" for page in reader.pages]
        except PyPdfError as error:
            raise RuntimeError(f"{self.label} produced an unreadable PDF: {error}") from error
        if not pages:
            raise RuntimeError(f"{self.label} produced an empty document")
        return pages

    def _sync_fields_via_probe(self, source: Path, bookmarks: list[str], has_numpages: bool) -> int:
        from docgen.document.field_cache import (
            apply_cached_fields,
            build_probe_docx,
            parse_field_markers,
        )

        with TemporaryDirectory(prefix="docgen-fields-") as directory:
            root = Path(directory).resolve()
            work = root / (root.name + self.suffix)
            pdf = work.with_suffix(".pdf")
            build_probe_docx(source, work, bookmarks, include_numpages=has_numpages)
            self.adapter.render(self.application, work, pdf)
            pages = self._read_pdf_pages(pdf)
        probe_pages = [page for page in pages if "DOCGEN_BM|" in page or "DOCGEN_NP|" in page]
        if not probe_pages:
            return 0
        bm_map, numpages = parse_field_markers("\n".join(probe_pages), probe_pages=len(probe_pages))
        return apply_cached_fields(source, bm_map, numpages=numpages)

    def _sync_fields(self, source: Path) -> int:
        from docgen.document.field_cache import (
            apply_cached_fields,
            parse_field_markers,
            referenced_fields,
        )

        bookmarks, has_numpages = referenced_fields(source)
        if not bookmarks and not has_numpages:
            return 0
        if self.adapter is microsoft:
            with TemporaryDirectory(prefix="docgen-fields-") as directory:
                root = Path(directory).resolve()
                work = root / (root.name + self.suffix)
                pdf = work.with_suffix(".pdf")
                self.adapter.prepare(source, work)
                raw_meta = self.adapter.render(self.application, work, pdf) or ""
                self._read_pdf_pages(pdf)
            bm_map, numpages = parse_field_markers(raw_meta)
            return apply_cached_fields(source, bm_map, numpages=numpages)
        return self._sync_fields_via_probe(source, bookmarks, has_numpages)

    def _convert(self, source: Path, destination: Path, *, sync_fields: bool = False) -> list[str]:
        with TemporaryDirectory(prefix="docgen-pdf-") as directory:
            root = Path(directory).resolve()
            work = root / (root.name + self.suffix)
            pdf = work.with_suffix(".pdf")
            self.adapter.prepare(source, work)
            raw_meta = self.adapter.render(self.application, work, pdf) or ""
            pages = self._read_pdf_pages(pdf)
            atomic_save(lambda name: shutil.copyfile(pdf, name), destination)
        if sync_fields and self.suffix == ".docx":
            if raw_meta and ("DOCGEN_BM|" in raw_meta or "DOCGEN_NP|" in raw_meta):
                from docgen.document.field_cache import apply_cached_fields, parse_field_markers

                bm_map, numpages = parse_field_markers(raw_meta)
                apply_cached_fields(source, bm_map, numpages=numpages)
            elif self.adapter is libreoffice:
                from docgen.document.field_cache import referenced_fields

                bookmarks, has_numpages = referenced_fields(source)
                if bookmarks or has_numpages:
                    self._sync_fields_via_probe(source, bookmarks, has_numpages)
        return pages


def _preference(engine: str | None) -> str:
    if engine is None:
        engine = os.environ.get("DOCGEN_PDF_ENGINE") or (
            "libreoffice" if os.environ.get("DOCGEN_SOFFICE") else "auto"
        )
    if engine not in ENGINES:
        raise ValueError(f"Unknown PDF engine {engine!r}. Choose from {', '.join(ENGINES)}.")
    return engine


def _detect(suffix: str, preference: str) -> dict:
    paths = {name: adapter.find(suffix) for name, adapter in _ADAPTERS.items()}
    access = microsoft.automation_status(suffix) if paths["microsoft"] else None
    choices = list(paths) if preference == "auto" else [preference]
    if preference == "auto" and paths["libreoffice"] and access in {"denied", "needs-consent", "pending"}:
        choices = ["libreoffice"]
    selected = next((name for name in choices if paths[name]), None)
    return {**paths, "selected": selected, "automation": access}


def doctor() -> dict:
    """Inspect installed files without opening an Office app or a project."""
    preference = _preference(None)
    return {ext: _detect("." + ext, preference) for ext in ("docx", "pptx")}


def resolve(suffix: str, engine: str | None = None) -> PdfRenderer:
    if suffix not in (".docx", ".pptx"):
        raise ValueError(f"Unsupported PDF source: {suffix}")
    preference = _preference(engine)
    if preference == "auto":
        status = _detect(suffix, preference)
        selected = status["selected"]
        if selected is None:
            raise RuntimeError(
                f"No PDF engine for {suffix}. Install {microsoft.label(suffix)} on macOS/Windows or LibreOffice."
            )
        return PdfRenderer(suffix, _ADAPTERS[selected], status[selected])
    adapter = _ADAPTERS[preference]
    application = adapter.find(suffix)
    if not application:
        if preference == "microsoft":
            raise RuntimeError(
                f"{microsoft.label(suffix)} not found. Microsoft PDF export requires Word/PowerPoint on macOS or Windows."
            )
        raise RuntimeError("LibreOffice not found. Set DOCGEN_SOFFICE to the soffice executable.")
    return PdfRenderer(suffix, adapter, application)
