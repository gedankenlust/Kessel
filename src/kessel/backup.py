"""Save the whole library to one file and bring it back.

The file holds the texts, their embeddings and the chats, not the database itself. It can
therefore be read by any later version, and restoring never leaves a half-written database.
"""

from __future__ import annotations

import io
import json
import os
import tempfile
import zipfile
from pathlib import Path
from typing import Any

import numpy as np

from kessel import chat_history
from kessel.i18n import t
from kessel.models import DocumentChunk
from kessel.store import DocumentStore

_FORMAT = 1
_MANIFEST = "kessel-backup.json"
_CHUNKS = "chunks.jsonl"
_VECTORS = "vectors.npy"
_CHATS = "chats.json"


def create_backup(store: DocumentStore, path: Path) -> int:
    """Write everything to a file and return the number of stored sections."""
    chunks, vectors = store.export()
    manifest = {
        "format": _FORMAT,
        "chunks": len(chunks),
        "signature": store.signature,
        "named_topics": sorted(store.named_topics()),
    }
    array = io.BytesIO()
    np.save(array, vectors, allow_pickle=False)

    # An older backup is only replaced by a complete one.
    handle, name = tempfile.mkstemp(dir=path.parent, prefix=".kessel-backup-")
    temporary = Path(name)
    try:
        with (
            os.fdopen(handle, "wb") as file,
            zipfile.ZipFile(file, "w", zipfile.ZIP_DEFLATED) as archive,
        ):
            archive.writestr(_MANIFEST, json.dumps(manifest, ensure_ascii=False))
            archive.writestr(_CHUNKS, "\n".join(chunk.model_dump_json() for chunk in chunks))
            archive.writestr(_VECTORS, array.getvalue())
            archive.writestr(_CHATS, json.dumps(chat_history.export_all(), ensure_ascii=False))
        os.replace(temporary, path)
    except BaseException:
        temporary.unlink(missing_ok=True)
        raise
    return len(chunks)


def _read(path: Path) -> tuple[dict[str, Any], list[DocumentChunk], np.ndarray, Any]:
    with zipfile.ZipFile(path) as archive:
        manifest = json.loads(archive.read(_MANIFEST))
        if manifest["format"] > _FORMAT:
            return manifest, [], np.empty(0), []
        lines = archive.read(_CHUNKS).decode("utf-8").split("\n")
        chunks = [DocumentChunk.model_validate_json(line) for line in lines if line]
        vectors = np.load(io.BytesIO(archive.read(_VECTORS)), allow_pickle=False)
        chats = json.loads(archive.read(_CHATS))
    if not len(chunks) == len(vectors) == manifest["chunks"]:
        raise KeyError(_CHUNKS)
    # Fails here rather than halfway through replacing the chats.
    for message in chats:
        for column in ("session_id", "role", "content", "created_at"):
            if not isinstance(message[column], str):
                raise KeyError(column)
    return manifest, chunks, vectors, chats


def restore_backup(store: DocumentStore, path: Path) -> int:
    """Replace the library with a backup and return the number of restored sections.

    The file is read and checked completely before anything is replaced.
    """
    try:
        manifest, chunks, vectors, chats = _read(path)
        signature = str(manifest.get("signature", ""))
        named = {str(name) for name in manifest.get("named_topics", [])}
    except (OSError, EOFError, zipfile.BadZipFile, KeyError, TypeError, ValueError) as exc:
        raise ValueError(t("error.backup_invalid", name=path.name)) from exc
    if manifest["format"] > _FORMAT:
        raise ValueError(t("error.backup_newer"))
    if chunks:
        store.replace_all(chunks, vectors.tolist(), signature)
    else:
        store.reset()
    store.set_named_topics(named)
    # Watched files may have changed since the backup was made.
    store.search_index.forget_files()
    chat_history.replace_all(chats)
    return len(chunks)
