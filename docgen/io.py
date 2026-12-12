"""Atomic output persistence shared by DOCX and PPTX generators."""

import os
import shutil
from contextlib import ExitStack, contextmanager
from pathlib import Path
from tempfile import NamedTemporaryFile, TemporaryDirectory
from typing import Callable


def atomic_save(save_callable: Callable[[str], None], target: Path) -> Path:
    target.parent.mkdir(parents=True, exist_ok=True)
    temporary_path: Path | None = None
    try:
        with NamedTemporaryFile(
            prefix=".docgen-",
            suffix=target.suffix,
            dir=target.parent,
            delete=False,
        ) as temporary:
            temporary_path = Path(temporary.name)
        save_callable(str(temporary_path))
        os.replace(temporary_path, target)
        temporary_path = None
        return target
    finally:
        if temporary_path is not None:
            temporary_path.unlink(missing_ok=True)


@contextmanager
def staged_outputs(targets: list[Path]):
    """Render everything first, then replace each file locally with rollback on error."""
    resolved = [target.resolve(strict=False) for target in targets]
    if len(set(resolved)) != len(resolved):
        raise ValueError("multiple outputs have the same path")
    for target in targets:
        if target.exists() and not target.is_file():
            raise ValueError(f"not an output file: {target}")
    with ExitStack() as stack:
        paths = []
        for target in targets:
            target.parent.mkdir(parents=True, exist_ok=True)
            folder = stack.enter_context(TemporaryDirectory(prefix=".docgen-", dir=target.parent))
            paths.append(Path(folder) / target.name)
        yield paths
        backups: dict[Path, tuple[str, Path | str | None]] = {}
        try:
            for path, target in zip(paths, targets):
                if target.is_symlink():
                    backup: tuple[str, Path | str | None] = ("symlink", os.readlink(target))
                elif target.exists():
                    saved = path.with_name("backup-" + target.name)
                    shutil.copy2(target, saved)
                    backup = ("file", saved)
                else:
                    backup = ("missing", None)
                os.replace(path, target)
                backups[target] = backup
        except BaseException:
            for target, (kind, saved) in backups.items():
                try:
                    if kind == "file" and isinstance(saved, Path):
                        os.replace(saved, target)
                    elif kind == "symlink" and isinstance(saved, str):
                        target.unlink(missing_ok=True)
                        os.symlink(saved, target)
                    else:
                        target.unlink(missing_ok=True)
                except OSError:
                    pass
            raise
