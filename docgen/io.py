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
    if len(set(targets)) != len(targets):
        raise ValueError("multiple outputs have the same path")
    with ExitStack() as stack:
        paths = []
        for target in targets:
            if target.exists() and not target.is_file():
                raise ValueError(f"not an output file: {target}")
            target.parent.mkdir(parents=True, exist_ok=True)
            folder = stack.enter_context(TemporaryDirectory(prefix=".docgen-", dir=target.parent))
            paths.append(Path(folder) / target.name)
        yield paths
        backups = {}
        try:
            for path, target in zip(paths, targets):
                backup = None
                if target.exists():
                    backup = path.with_name("backup-" + target.name)
                    shutil.copy2(target, backup)
                os.replace(path, target)
                backups[target] = backup
        except OSError:
            for target, backup in backups.items():
                if backup is not None:
                    os.replace(backup, target)
                else:
                    target.unlink(missing_ok=True)
            raise
