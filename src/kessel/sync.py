"""Keep the library in step with folders the user wants to watch."""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass, field
from pathlib import Path

from kessel.ingest import is_supported, iter_files
from kessel.store import DocumentStore


@dataclass
class FolderChanges:
    """What happened in the watched folders since the last look."""

    changed: list[Path] = field(default_factory=list)
    removed: list[str] = field(default_factory=list)

    def __bool__(self) -> bool:
        return bool(self.changed or self.removed)


def file_stamp(path: Path) -> str:
    """Return a value that changes whenever the file is written."""
    state = path.stat()
    return f"{state.st_mtime_ns}:{state.st_size}"


def _is_gone(path: Path) -> bool:
    try:
        path.stat()
    except (FileNotFoundError, NotADirectoryError):
        return True
    except OSError:
        return False  # Unreadable is not deleted.
    return False


def find_changes(store: DocumentStore, folders: Iterable[str]) -> FolderChanges:
    """Compare the watched folders with what was imported from them."""
    known = store.search_index.get_file_stamps()
    changes = FolderChanges()
    seen: set[str] = set()
    for name in folders:
        folder = Path(name).expanduser().resolve()
        # An unplugged drive must not empty the library.
        if not folder.is_dir():
            continue
        for path in iter_files(folder):
            source = str(path.resolve())
            if source in seen or not is_supported(path):
                continue
            seen.add(source)
            try:
                if known.get(source) != file_stamp(path):
                    changes.changed.append(path)
            except OSError:
                continue
        changes.removed += [
            source
            for source in known
            if source not in seen
            and source not in changes.removed
            and Path(source).is_relative_to(folder)
            and _is_gone(Path(source))
        ]
    return changes


def is_same_or_inside(folder: str, others: Iterable[str]) -> bool:
    """Return whether a folder is already covered by a watched one."""
    path = Path(folder).expanduser().resolve()
    return any(path.is_relative_to(Path(other).expanduser().resolve()) for other in others)
