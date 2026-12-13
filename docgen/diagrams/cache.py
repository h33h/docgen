"""Content-addressable local disk cache for rendered PNG/SVG charts."""

from __future__ import annotations

import json
import os
import sys
import xml.etree.ElementTree as ET
from contextlib import contextmanager
from contextvars import ContextVar
from hashlib import sha256
from pathlib import Path
from tempfile import NamedTemporaryFile

from PIL import Image

from docgen import __version__
from docgen.config.resources import FigureResource

from .base import foreground, palette

_CACHE_ENABLED: ContextVar[bool] = ContextVar("docgen_chart_cache", default=True)
_PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"


def _docgen_version() -> str:
    return __version__


def cache_dir() -> Path:
    """Resolve the local cache directory (DOCGEN_CACHE_DIR or OS user cache)."""
    override = os.environ.get("DOCGEN_CACHE_DIR", "").strip()
    if override:
        return Path(override).expanduser()
    if sys.platform == "darwin":
        return Path.home() / "Library" / "Caches" / "docgen" / "charts"
    if os.name == "nt":
        base = os.environ.get("LOCALAPPDATA") or str(Path.home() / "AppData" / "Local")
        return Path(base) / "docgen" / "charts"
    base = os.environ.get("XDG_CACHE_HOME") or str(Path.home() / ".cache")
    return Path(base) / "docgen" / "charts"


def is_cache_enabled() -> bool:
    return _CACHE_ENABLED.get()


@contextmanager
def use_chart_cache(enabled: bool):
    token = _CACHE_ENABLED.set(bool(enabled))
    try:
        yield
    finally:
        _CACHE_ENABLED.reset(token)


def cache_key(resource: FigureResource, fmt: str) -> str:
    """Compute a content-addressed SHA-256 key independent of resource ID."""
    normalized_fmt = fmt.lower().lstrip(".")
    options = resource.options
    payload = {
        "docgen_version": _docgen_version(),
        "format": normalized_fmt,
        "model": resource.model_dump(mode="json", by_alias=True, exclude={"id"}),
        "chart_style": options.model_dump(mode="json", by_alias=True),
        "render": {
            "dpi": options.dpi,
            "figsize": list(options.figsize),
            "transparent": options.transparent,
            "monochrome": options.monochrome,
            "foreground": foreground(options),
            "palette": list(palette(resource) or []),
        },
    }
    canonical = json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return sha256(canonical.encode("utf-8")).hexdigest()


def cached_path(key: str, fmt: str) -> Path:
    normalized_fmt = fmt.lower().lstrip(".")
    return cache_dir() / f"{key}.{normalized_fmt}"


def _is_valid_cached_file(path: Path, fmt: str) -> bool:
    try:
        if not path.is_file() or path.stat().st_size == 0:
            return False
        if fmt == "png":
            with path.open("rb") as handle:
                if handle.read(len(_PNG_SIGNATURE)) != _PNG_SIGNATURE:
                    return False
            with Image.open(path) as image:
                image.verify()
            return True
        if fmt == "svg":
            text = path.read_text(encoding="utf-8")
            root = ET.fromstring(text)
            return root.tag == "svg" or root.tag.endswith("}svg")
        return False
    except Exception:
        return False


def lookup(key: str, fmt: str) -> bytes | None:
    """Return validated cached bytes or None on miss/corruption (removing corrupt files)."""
    normalized_fmt = fmt.lower().lstrip(".")
    path = cached_path(key, normalized_fmt)
    if not path.exists():
        return None
    if _is_valid_cached_file(path, normalized_fmt):
        try:
            return path.read_bytes()
        except OSError:
            return None
    try:
        path.unlink(missing_ok=True)
    except OSError:
        pass
    return None


def store(key: str, fmt: str, data: bytes) -> Path | None:
    """Atomically store rendered bytes in the cache via os.replace."""
    normalized_fmt = fmt.lower().lstrip(".")
    directory = cache_dir()
    temp_path: Path | None = None
    try:
        directory.mkdir(parents=True, exist_ok=True)
        with NamedTemporaryFile(
            prefix=".docgen-cache-",
            suffix=f".{normalized_fmt}",
            dir=directory,
            delete=False,
        ) as handle:
            temp_path = Path(handle.name)
            handle.write(data)
        dest = directory / f"{key}.{normalized_fmt}"
        os.replace(temp_path, dest)
        temp_path = None
        return dest
    except OSError:
        return None
    finally:
        if temp_path is not None:
            try:
                temp_path.unlink(missing_ok=True)
            except OSError:
                pass
