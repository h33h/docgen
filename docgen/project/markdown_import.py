"""Import a Markdown document into a multi-section validated docgen project."""

from __future__ import annotations

import json
import re
import shutil
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.parse import unquote, urlsplit

from docgen.config.images import validate_image
from docgen.config.paths import ConfigLoadError, resolve_project_path
from docgen.config.style_common import PROFILE_DIR
from docgen.io import atomic_save

_FENCE_RE = re.compile(r"^ {0,3}(?:(`{3,})[^`]*|(~{3,}).*)$")
_H1_RE = re.compile(r"^ {0,3}#(?:\s+)(.+?)(?:\s+#+\s*)?$")
_MD_IMAGE_RE = re.compile(r"^!\[([^\]]*)\]\(([^)\s]+)(?:\s+[\"'][^\"']*[\"'])?\)$")


def _json_dump(data) -> str:
    return json.dumps(data, ensure_ascii=False, indent=2) + "\n"


def _slug(title: str, fallback: str) -> str:
    cleaned = re.sub(r"[^\w-]+", "-", title.strip().lower(), flags=re.UNICODE).strip("-_")
    return cleaned[:48] or fallback


def _split_by_h1(text: str) -> list[tuple[str | None, list[str]]]:
    """Split Markdown lines by level-1 ATX headings while ignoring fenced code blocks."""
    lines = text.replace("\r\n", "\n").replace("\r", "\n").split("\n")
    chapters: list[tuple[str | None, list[str]]] = []
    current_title: str | None = None
    current_lines: list[str] = []
    fence_char: str | None = None
    fence_len = 0

    for line in lines:
        if fence_char is not None:
            stripped = line.lstrip(" ")
            if stripped.startswith(fence_char * fence_len) and stripped.strip(fence_char).strip() == "":
                fence_char = None
                fence_len = 0
            current_lines.append(line)
            continue

        fence_match = _FENCE_RE.match(line)
        if fence_match:
            marker = fence_match[1] or fence_match[2]
            fence_char = marker[0]
            fence_len = len(marker)
            current_lines.append(line)
            continue

        h1_match = _H1_RE.match(line)
        if h1_match:
            if current_title is not None or any(item.strip() for item in current_lines):
                chapters.append((current_title, current_lines))
            current_title = h1_match[1].strip()
            current_lines = []
        else:
            current_lines.append(line)

    if current_title is not None or any(item.strip() for item in current_lines) or not chapters:
        chapters.append((current_title, current_lines))
    return chapters


def _rewrite_chapter_images(
    lines: list[str],
    source_root: Path,
    assets_dir: Path,
    seen_files: dict[tuple[Path, str | None], str],
    figures: list[dict],
) -> str:
    """Copy local images safely inside source_root into assets/ and emit {{figure:...}} directives."""
    rewritten: list[str] = []
    fence_char: str | None = None
    fence_len = 0
    need_blank_after = False

    for line in lines:
        if need_blank_after and line.strip():
            rewritten.append("")
        need_blank_after = False

        if fence_char is not None:
            stripped = line.lstrip(" ")
            if stripped.startswith(fence_char * fence_len) and stripped.strip(fence_char).strip() == "":
                fence_char = None
                fence_len = 0
            rewritten.append(line)
            continue

        fence_match = _FENCE_RE.match(line)
        if fence_match:
            marker = fence_match[1] or fence_match[2]
            fence_char = marker[0]
            fence_len = len(marker)
            rewritten.append(line)
            continue

        match = _MD_IMAGE_RE.fullmatch(line.strip())
        if not match:
            rewritten.append(line)
            continue

        alt = match[1].strip()
        raw_target = unquote(match[2].strip())
        parsed = urlsplit(raw_target)
        if parsed.scheme or parsed.netloc:
            raise ConfigLoadError(f"remote Markdown images are not supported: {raw_target}")

        img_path = resolve_project_path(source_root, Path(raw_target))
        if not img_path.is_file():
            raise ConfigLoadError(f"image not found: {raw_target}")
        validate_image(img_path, "document")

        unsafe_alt = bool(alt and any(ch in alt for ch in "{}|\r\n"))
        resource_caption = (
            alt.replace("{{", "{ {").replace("}}", "} }") if unsafe_alt else None
        )
        cache_key = (img_path, resource_caption)
        if cache_key in seen_files:
            fig_id = seen_files[cache_key]
        else:
            fig_id = f"fig-{len(figures) + 1:03d}"
            ext = img_path.suffix.lower() or ".png"
            dest_name = f"{fig_id}{ext}"
            assets_dir.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(img_path, assets_dir / dest_name)
            entry: dict = {"id": fig_id, "type": "image", "path": f"assets/{dest_name}"}
            if resource_caption:
                entry["caption"] = resource_caption
            figures.append(entry)
            seen_files[cache_key] = fig_id

        directive = f"{{{{figure:{fig_id}|{alt}}}}}" if (alt and not unsafe_alt) else f"{{{{figure:{fig_id}}}}}"
        if rewritten and rewritten[-1].strip():
            rewritten.append("")
        rewritten.append(directive)
        need_blank_after = True

    return "\n".join(rewritten).strip() + "\n"


def import_markdown(source: Path, output_dir: Path) -> Path:
    """Split a Markdown file by level-1 headings into an editable validated docgen project."""
    from docgen.application import load_targets

    resolved = Path(source).resolve()
    if not resolved.is_file():
        raise ValueError(f"Markdown file not found: {source}")
    raw_output = Path(output_dir)
    if raw_output.is_symlink():
        raise ValueError(f"target directory cannot be a symlink: {output_dir}")
    target_dir = raw_output.resolve(strict=False)
    if target_dir.exists() and (not target_dir.is_dir() or any(target_dir.iterdir())):
        raise ValueError(f"target directory is not empty: {output_dir}")

    try:
        raw_text = resolved.read_text(encoding="utf-8")
    except UnicodeDecodeError as error:
        raise ValueError(f"Markdown file is not UTF-8: {source}") from error

    source_root = resolved.parent.resolve(strict=True)
    chapters = _split_by_h1(raw_text)

    with TemporaryDirectory(prefix="docgen-import-md-") as staging_str:
        staging = Path(staging_str)
        content_dir = staging / "content"
        styles_dir = staging / "styles"
        assets_dir = staging / "assets"
        content_dir.mkdir(parents=True, exist_ok=True)
        styles_dir.mkdir(parents=True, exist_ok=True)
        assets_dir.mkdir(parents=True, exist_ok=True)

        shutil.copyfile(PROFILE_DIR / "document.json", styles_dir / "document.json")

        figures: list[dict] = []
        seen_files: dict[tuple[Path, str | None], str] = {}
        sections: list[dict] = []
        used_filenames: set[str] = set()

        for index, (title, lines) in enumerate(chapters, start=1):
            base_slug = _slug(title or "intro", f"section-{index:02d}")
            filename = f"{index:02d}-{base_slug}.md"
            suffix = 2
            while filename in used_filenames:
                filename = f"{index:02d}-{base_slug}-{suffix}.md"
                suffix += 1
            used_filenames.add(filename)

            chapter_text = _rewrite_chapter_images(lines, source_root, assets_dir, seen_files, figures)
            (content_dir / filename).write_text(chapter_text, encoding="utf-8")

            sec: dict = {"type": "content", "content_file": f"content/{filename}"}
            if title is not None:
                sec["title"] = title
            sections.append(sec)

        doc_config: dict = {
            "kind": "document",
            "output": "document.docx",
            "style_profile": "styles/document.json",
            "sections": sections,
        }
        if figures:
            resources_dir = staging / "resources"
            resources_dir.mkdir(parents=True, exist_ok=True)
            (resources_dir / "objects.json").write_text(
                _json_dump({"tables": [], "figures": figures}), encoding="utf-8"
            )
            doc_config["resources"] = "resources/objects.json"

        (staging / "document.json").write_text(_json_dump(doc_config), encoding="utf-8")
        load_targets(staging / "document.json")

        target_dir.mkdir(parents=True, exist_ok=True)
        for item in staging.iterdir():
            dest = target_dir / item.name
            if item.is_dir():
                shutil.copytree(item, dest)
            else:
                atomic_save(lambda name, src_item=item: shutil.copyfile(src_item, name), dest)

    result_path = target_dir / "document.json"
    load_targets(result_path)
    return result_path
