"""Small dependency-aware local watcher, shared by both generators."""

from contextlib import nullcontext
import sys
import time
from pathlib import Path

from .application import build_loaded, find_source, load_targets
from .config.paths import track_inputs
from .config.project import BuildOptions


def _version(path: Path):
    try:
        stat = path.stat()
        return stat.st_ino, stat.st_mtime_ns, stat.st_size
    except OSError:
        return None


class Watcher:
    def __init__(
        self,
        source: Path,
        only=None,
        *,
        html=False,
        pdf=False,
        update_fields=False,
        speech=False,
        engine=None,
        tool=None,
        options: BuildOptions | None = None,
    ):
        self.source = Path(source)
        self.only = only
        self.tool = tool
        self.options = options
        self.extras = {
            "html": html,
            "pdf": pdf,
            "update_fields": update_fields,
            "speech": speech,
            "engine": engine,
        }
        self.inputs: dict[Path, tuple[int, int, int] | None] = {}
        self.manifest: Path | None = None
        self.has_run = False
        self.pending_changes: set[Path] = set()

    def _directory_probes(self) -> set[Path]:
        resolved = self.source.resolve(strict=False)
        if not resolved.is_dir():
            return {resolved}
        return {resolved / f"{name}.json" for name in ("project", "document", "presentation")}

    def poll_loaded(self) -> tuple[bool, list]:
        """Reload tracked targets when any input changed, without writing Office outputs."""
        pre_versions = {path: _version(path) for path in self.inputs}
        changed = {path for path, version in self.inputs.items() if pre_versions[path] != version}
        if self.has_run and not changed:
            return False, []
        probes = self._directory_probes()
        tracked: set[Path] = set(probes)
        seen: set[Path] = set()
        try:
            with track_inputs(self.source.resolve(strict=False)) as seen:
                self.manifest = find_source(self.source, self.only or self.tool)
                tracked.add(self.manifest)
                projects = load_targets(self.manifest, self.only, tool=self.tool, options=self.options)
        except Exception:
            tracked.update(seen)
            tracked.update(self.inputs)
            if self.manifest is not None:
                tracked.add(self.manifest)
            self.inputs = {
                p: pre_versions.get(p, _version(p)) for p in tracked if not p.is_dir()
            }
            self.pending_changes |= changed
            self.has_run = True
            raise

        deps = {p for project in projects for p in project.dependencies} | {self.manifest} | probes
        self.inputs = {
            p: pre_versions[p] if p in pre_versions and pre_versions[p] is not None else _version(p)
            for p in deps
            if not p.is_dir()
        }
        self.pending_changes.clear()
        self.has_run = True
        return True, projects

    def update(self) -> list[Path]:
        pre_versions = {path: _version(path) for path in self.inputs}
        changed = {path for path, version in self.inputs.items() if pre_versions[path] != version}
        if self.has_run and not changed:
            return []
        effective_changed = changed | self.pending_changes
        reload_all = not self.has_run or self.manifest in effective_changed
        if self.source.is_dir() and (self.source.resolve(strict=False) / "project.json") in effective_changed:
            reload_all = True
        probes = self._directory_probes()
        tracked: set[Path] = set(probes)
        seen: set[Path] = set()
        try:
            with track_inputs(self.source.resolve(strict=False)) as seen:
                self.manifest = find_source(self.source, self.only or self.tool)
                tracked.add(self.manifest)
                projects = load_targets(self.manifest, self.only, tool=self.tool, options=self.options)
        except Exception:
            tracked.update(seen)
            tracked.update(self.inputs)
            if self.manifest is not None:
                tracked.add(self.manifest)
            self.inputs = {
                p: pre_versions.get(p, _version(p)) for p in tracked if not p.is_dir()
            }
            self.pending_changes |= changed
            self.has_run = True
            raise

        deps = {p for project in projects for p in project.dependencies} | {self.manifest} | probes
        current = {
            p: pre_versions[p] if p in pre_versions and pre_versions[p] is not None else _version(p)
            for p in deps
            if not p.is_dir()
        }
        selected = [
            p
            for p in projects
            if reload_all
            or bool(p.exports & {"report", "charts", "manifest"})
            or effective_changed.intersection(p.dependencies)
        ]
        batch = selected or projects
        if self.extras.get("speech") and not any(p.config.kind == "presentation" for p in projects):
            self.inputs = current
            self.pending_changes |= changed
            self.has_run = True
            raise ValueError("speech export requires a presentation target")
        extras = dict(self.extras)
        if extras.get("speech") and not any(p.config.kind == "presentation" for p in batch):
            extras["speech"] = False
        cache_ctx = nullcontext()
        if self.options and self.options.no_cache:
            try:
                from .diagrams.cache import use_chart_cache
            except ModuleNotFoundError:
                pass
            else:
                cache_ctx = use_chart_cache(False)
        try:
            with cache_ctx:
                paths = build_loaded(batch, **extras)
        except Exception:
            self.inputs = current
            self.pending_changes |= changed
            self.has_run = True
            raise
        self.inputs = current
        self.pending_changes.clear()
        self.has_run = True
        return paths


def watch(
    source: Path,
    only=None,
    *,
    html=False,
    pdf=False,
    update_fields=False,
    speech=False,
    engine=None,
    prog: str = "docgen",
    tool=None,
    options: BuildOptions | None = None,
):
    watcher = Watcher(
        source,
        only,
        html=html,
        pdf=pdf,
        update_fields=update_fields,
        speech=speech,
        engine=engine,
        tool=tool,
        options=options,
    )
    last_error = None
    try:
        while True:
            try:
                for path in watcher.update():
                    print(f"Built {path}", flush=True)
                last_error = None
            except (OSError, ValueError, RuntimeError, ImportError) as error:
                if str(error) != last_error:
                    print(f"{prog}: error: {error}", file=sys.stderr)
                last_error = str(error)
            time.sleep(0.5)
    except KeyboardInterrupt:
        return 0
