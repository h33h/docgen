"""Reproducible project bundling (.zip) and release manifest generation."""

from __future__ import annotations

import json
from hashlib import sha256
from pathlib import Path, PurePosixPath
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

from . import __version__
from .application import find_source, load_targets
from .config.paths import ConfigLoadError
from .config.project import BuildOptions, Workspace
from .io import atomic_save
from .project.files import read_json

_FIXED_ZIP_TIME = (2020, 1, 1, 0, 0, 0)


def _safe_arcname(rel: PurePosixPath) -> str:
    text = rel.as_posix()
    if not text or text.startswith("/") or "\\" in text or ".." in rel.parts or ":" in rel.parts[0]:
        raise ConfigLoadError(f"unsafe archive member path: {text!r}")
    return text


def _filtered_workspace_bytes(raw: dict, workspace: Workspace, selected_names: set[str]) -> bytes:
    """Keep only selected targets in an archived project.json so unpacked bundles rebuild cleanly."""
    payload: dict = {"kind": "project"}
    if "$schema" in raw:
        payload["$schema"] = raw["$schema"]
    if workspace.targets is not None:
        payload["targets"] = {
            name: str(path.as_posix())
            for name, path in workspace.targets.items()
            if name in selected_names
        }
    else:
        if "document" in selected_names and workspace.document is not None:
            payload["document"] = str(workspace.document.as_posix())
        if "presentation" in selected_names and workspace.presentation is not None:
            payload["presentation"] = str(workspace.presentation.as_posix())
    if workspace.exports:
        payload["exports"] = list(workspace.exports)
    if workspace.profiles:
        payload["profiles"] = {
            name: prof.model_dump(mode="json", exclude_defaults=True)
            for name, prof in workspace.profiles.items()
        }
    return (json.dumps(payload, ensure_ascii=False, indent=2) + "\n").encode("utf-8")


def bundle_project(
    source: Path,
    output: Path,
    *,
    only: str | None = None,
    tool: str | None = None,
    options: BuildOptions | None = None,
) -> tuple[Path, list[str]]:
    """Package a validated project and all tracked input dependencies into a reproducible .zip."""
    target = Path(output).resolve(strict=False)
    if target.suffix.lower() != ".zip":
        raise ValueError("bundle output must use .zip extension")
    if target.exists() and target.is_dir():
        raise ValueError(f"bundle output must be a file: {target}")

    manifest = find_source(source, only or tool)
    projects = load_targets(manifest, only, tool=tool, options=options)
    project_root = manifest.parent.resolve(strict=True)

    entries: dict[str, bytes] = {}
    raw_manifest = read_json(manifest)
    if isinstance(raw_manifest, dict) and raw_manifest.get("kind") == "project":
        workspace = Workspace.model_validate(raw_manifest)
        all_target_names = set(workspace.target_entries())
        selected_names = {p.target_name for p in projects}
        manifest_rel = _safe_arcname(PurePosixPath(manifest.resolve(strict=True).relative_to(project_root).as_posix()))
        if selected_names == all_target_names:
            entries[manifest_rel] = manifest.read_bytes()
        else:
            entries[manifest_rel] = _filtered_workspace_bytes(raw_manifest, workspace, selected_names)

    for project in projects:
        for dep in project.dependencies:
            resolved = dep.resolve(strict=True)
            if resolved.is_dir():
                continue
            if not resolved.is_file():
                raise ConfigLoadError(f"dependency is not a regular file: {dep}")
            if not resolved.is_relative_to(project_root):
                raise ConfigLoadError(f"dependency is outside project root: {dep}")
            if resolved == target:
                raise ValueError("bundle output cannot overwrite a project input")
            arcname = _safe_arcname(PurePosixPath(resolved.relative_to(project_root).as_posix()))
            if arcname not in entries:
                entries[arcname] = resolved.read_bytes()

    sorted_names = sorted(entries)

    def write_zip(tmp_path: str) -> None:
        with ZipFile(tmp_path, "w", compression=ZIP_DEFLATED) as zf:
            for name in sorted_names:
                info = ZipInfo(filename=name, date_time=_FIXED_ZIP_TIME)
                info.compress_type = ZIP_DEFLATED
                info.external_attr = 0o644 << 16
                zf.writestr(info, entries[name])

    written = atomic_save(write_zip, target)
    return written, sorted_names


def build_release_manifest(
    projects,
    file_pairs: list[tuple[Path, Path]],
    base_root: Path,
    *,
    target_outputs: list[Path] | None = None,
) -> dict:
    """Construct release-manifest.json payload from staged build outputs."""
    resolved_root = base_root.resolve(strict=False)
    files: list[dict] = []
    for logical_path, staged_path in file_pairs:
        data = staged_path.read_bytes()
        resolved_logical = logical_path.resolve(strict=False)
        try:
            rel = resolved_logical.relative_to(resolved_root).as_posix()
        except ValueError:
            rel = resolved_logical.name
        files.append(
            {
                "path": rel,
                "size_bytes": len(data),
                "sha256": sha256(data).hexdigest(),
            }
        )

    targets_info: list[dict] = []
    metrics_by_target: dict[str, dict] = {}
    all_include: list[str] = []
    all_exclude: list[str] = []
    resolved_targets = target_outputs or [None] * len(projects)
    for p, actual_out in zip(projects, resolved_targets):
        try:
            src_rel = p.source.resolve(strict=False).relative_to(resolved_root).as_posix()
        except ValueError:
            src_rel = p.source.name
        if actual_out is not None:
            resolved_out = actual_out.resolve(strict=False)
            try:
                out_rel = resolved_out.relative_to(resolved_root).as_posix()
            except ValueError:
                out_rel = resolved_out.name
        else:
            out_rel = p.config.output.as_posix()
        all_include.extend(p.include_tags)
        all_exclude.extend(p.exclude_tags)
        targets_info.append(
            {
                "name": p.target_name,
                "kind": p.config.kind,
                "source": src_rel,
                "output": out_rel,
                "tags": {
                    "include": list(p.include_tags),
                    "exclude": list(p.exclude_tags),
                },
                "metrics": p.metrics,
                "metric_units": p.metric_units,
            }
        )
        metrics_by_target[p.target_name] = p.metrics

    first = projects[0]
    return {
        "kind": "release_manifest",
        "docgen_version": __version__,
        "profile": first.active_profile,
        "tags": {
            "include": list(dict.fromkeys(all_include)),
            "exclude": list(dict.fromkeys(all_exclude)),
        },
        "targets": targets_info,
        "metrics": metrics_by_target,
        "files": files,
    }
