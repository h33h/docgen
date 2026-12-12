"""Small dependency-aware local watcher, shared by both generators."""

import sys
import time
from pathlib import Path

from .application import build_loaded, find_source, load_targets


def _version(path: Path):
    try:
        stat = path.stat()
        return stat.st_ino, stat.st_mtime_ns, stat.st_size
    except OSError:
        return None


class Watcher:
    def __init__(self, source: Path, only=None, *, html=False, pdf=False, engine=None):
        self.source = source
        self.only = only
        self.extras = {"html": html, "pdf": pdf, "engine": engine}
        self.inputs = {}
        self.manifest = None
        self.failed = True

    def update(self) -> list[Path]:
        changed = {path for path, version in self.inputs.items() if _version(path) != version}
        if not self.failed and not changed:
            return []
        reload_all = not self.inputs or self.manifest in changed
        self.failed = True
        self.manifest = find_source(self.source, self.only)
        projects = load_targets(self.manifest, self.only)
        current = {p: _version(p) for project in projects for p in (project.dependencies | {self.manifest})}
        selected = [p for p in projects if reload_all or p.exports or changed.intersection(p.dependencies)]
        paths = build_loaded(selected or projects, **self.extras)
        self.inputs = current
        self.failed = False
        return paths


def watch(source: Path, only=None, *, html=False, pdf=False, engine=None):
    watcher = Watcher(source, only, html=html, pdf=pdf, engine=engine)
    last_error = None
    try:
        while True:
            try:
                for path in watcher.update():
                    print(f"Built {path}", flush=True)
                last_error = None
            except (OSError, ValueError, RuntimeError) as error:
                if str(error) != last_error:
                    print(f"docgen: error: {error}", file=sys.stderr)
                last_error = str(error)
            time.sleep(0.5)
    except KeyboardInterrupt:
        return 0
