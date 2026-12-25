"""Background work for the desktop app."""

from __future__ import annotations

import threading
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import ollama
from PySide6.QtCore import QThread, Signal

from kessel.backup import create_backup, restore_backup
from kessel.buckets import move_source, refine_all_bucket_names, rename_topic, topic_map
from kessel.chat_history import clear_all
from kessel.config import get_settings
from kessel.embeddings import EmbeddingClient, EmbeddingError
from kessel.health import check_ollama_health
from kessel.i18n import t
from kessel.indexing import Indexer, IndexOutdatedError, rebuild_index
from kessel.ingest import ingest_file, ingest_text, ingest_url, is_supported, iter_files
from kessel.llm import Cancelled, list_models
from kessel.models import DocumentChunk, SearchResult, SourceInfo
from kessel.rag import ChatError, chat_stream, general_chat
from kessel.search import search
from kessel.store import DocumentStore
from kessel.sync import FolderChanges, file_stamp, find_changes
from kessel.vision import VisionError
from kessel.web import is_url


@dataclass
class ImportSummary:
    """Outcome of importing one or more files."""

    saved: int = 0
    skipped: int = 0
    errors: list[str] = field(default_factory=list)
    removed: int = 0


class ImportCancelled(Exception):
    """Raised inside an import after the user cancelled it."""

    def __init__(self, summary: ImportSummary | None = None) -> None:
        super().__init__()
        self.summary = summary or ImportSummary()


class Worker(QThread):
    """Run one blocking task off the UI thread."""

    succeeded = Signal(object)
    failed = Signal(str)
    cancelled = Signal(object)
    progress = Signal(str)

    # Writers take turns. Reading, chatting and downloads never wait for each other.
    _write_lock = threading.Lock()
    _WRITING_TASKS = frozenset(
        {
            "add",
            "backup",
            "clear",
            "delete",
            "ingest",
            "ingest_url",
            "move",
            "refine_buckets",
            "reindex",
            "reingest",
            "rename_topic",
            "restore",
            "sync",
        }
    )

    def __init__(self, task: str, **kwargs: Any) -> None:
        super().__init__()
        self.task = task
        self.kwargs = kwargs
        self.cancel_requested = False

    def cancel(self) -> None:
        """Stop an import or an answer at its next step. Other tasks run to their end."""
        self.cancel_requested = True

    def run(self) -> None:
        """Execute the task and report its outcome."""
        try:
            handler = getattr(self, f"_{self.task}")
            if self.task in self._WRITING_TASKS:
                with Worker._write_lock:
                    self._stop_if_cancelled()
                    result = handler(**self.kwargs)
            else:
                result = handler(**self.kwargs)
        except ImportCancelled as exc:
            self.cancelled.emit(exc.summary)
        except Cancelled:
            self.cancelled.emit(None)
        except (EmbeddingError, ChatError, IndexOutdatedError, ValueError, RuntimeError) as exc:
            self.failed.emit(str(exc))
        except Exception as exc:
            self.failed.emit(t("worker.error", error=exc))
        else:
            self.succeeded.emit(result)

    def _stop_if_cancelled(self, *_: object) -> None:
        """Serve as a progress callback too: a document is stored only after its last step."""
        if self.cancel_requested:
            raise ImportCancelled

    # -- writing ----------------------------------------------------------------------------

    def _store(self, chunks: list[DocumentChunk]) -> int:
        indexer = Indexer(DocumentStore(), EmbeddingClient())
        return indexer.add(chunks, self._stop_if_cancelled)

    def _add(self, text: str) -> int:
        return self._store(ingest_text(text))

    def _ingest_url(self, url: str) -> int:
        return self._store(ingest_url(url))

    def _ingest(self, paths: list[Path]) -> ImportSummary:
        summary = ImportSummary()
        try:
            self._ingest_files(paths, summary)
        except ImportCancelled:
            raise ImportCancelled(summary) from None
        return summary

    def _ingest_files(self, paths: list[Path], summary: ImportSummary) -> None:
        files: list[Path] = []
        for path in paths:
            for file in iter_files(path) if path.is_dir() else [path]:
                self._stop_if_cancelled()
                files.append(file)
        indexer = Indexer(DocumentStore(), EmbeddingClient())
        for position, file in enumerate(files, start=1):
            self._stop_if_cancelled()
            if not is_supported(file):
                summary.skipped += 1
                continue
            self.progress.emit(f"{position}/{len(files)}: {file.name}")
            try:
                chunks = ingest_file(file, self._page_progress(file))
            except ImportCancelled:
                raise
            except Exception as exc:
                summary.errors.append(t("toast.import_error", name=file.name, error=exc))
            else:
                summary.saved += indexer.add(chunks, self._stop_if_cancelled)

    def _page_progress(self, file: Path) -> Callable[[int, int], None]:
        def show_page(page: int, total: int) -> None:
            self._stop_if_cancelled()
            self.progress.emit(t("file.reading_page", name=file.name, page=page, total=total))

        return show_page

    def _reingest(self, source: str) -> int:
        # Reading comes first: if it fails, the stored version stays as it is.
        if is_url(source):
            chunks = ingest_url(source)
        else:
            path = Path(source)
            chunks = ingest_file(path, self._page_progress(path))
        return self._store(chunks)

    def _sync(self, changes: FolderChanges) -> ImportSummary:
        """Bring the library up to date with the watched folders."""
        summary = ImportSummary()
        store = DocumentStore()
        for source in changes.removed:
            store.delete_source(source)
            store.search_index.set_file_stamp(source, None)
            summary.removed += 1
        indexer = Indexer(store, EmbeddingClient())
        try:
            for position, path in enumerate(changes.changed, start=1):
                self._stop_if_cancelled()
                self.progress.emit(f"{position}/{len(changes.changed)}: {path.name}")
                self._sync_file(path, store, indexer, summary)
        except ImportCancelled:
            raise ImportCancelled(summary) from None
        return summary

    def _sync_file(
        self, path: Path, store: DocumentStore, indexer: Indexer, summary: ImportSummary
    ) -> None:
        source = str(path.resolve())
        stamp = ""
        try:
            stamp = file_stamp(path)
            chunks = ingest_file(path, self._page_progress(path))
        except ImportCancelled:
            raise
        except FileNotFoundError:
            return  # Moved or deleted since the folder was read; the next look finds out.
        except Exception as exc:
            summary.errors.append(t("toast.import_error", name=path.name, error=exc))
            # A damaged file is tried again once it changes. A model that is missing right
            # now may be there next time.
            if stamp and not isinstance(exc, VisionError):
                store.search_index.set_file_stamp(source, stamp)
            return
        if chunks:
            summary.saved += indexer.add(chunks, self._stop_if_cancelled)
        else:
            store.delete_source(source)
        store.search_index.set_file_stamp(source, stamp)

    def _delete(self, source: str) -> None:
        DocumentStore().delete_source(source)

    def _move(self, source: str, topic: str) -> str:
        return move_source(DocumentStore(), source, topic)

    def _rename_topic(self, old_name: str, new_name: str) -> str:
        return rename_topic(DocumentStore(), old_name, new_name)

    def _clear(self) -> None:
        DocumentStore().reset()
        clear_all()

    def _backup(self, path: Path) -> int:
        return create_backup(DocumentStore(), path)

    def _restore(self, path: Path) -> int:
        return restore_backup(DocumentStore(), path)

    def _refine_buckets(self) -> dict[str, str]:
        return refine_all_bucket_names(DocumentStore())

    def _reindex(self) -> int:
        return rebuild_index(
            DocumentStore(),
            EmbeddingClient(),
            progress=lambda done, total: self.progress.emit(
                t("index.rebuilding_progress", done=done, total=total)
            ),
        )

    # -- reading ----------------------------------------------------------------------------

    def _search(self, query: str, bucket: str | None) -> list[SearchResult]:
        store = DocumentStore()
        if query:
            return search(query, store=store, embedder=EmbeddingClient(), filter_bucket=bucket)
        if bucket:
            return [SearchResult(chunk=chunk) for chunk in store.get_bucket_chunks(bucket, 50)]
        return []

    def _topics(self) -> dict[str, int]:
        return DocumentStore().bucket_counts()

    def _map(self) -> Any:
        return topic_map(DocumentStore())

    def _library(self) -> list[SourceInfo]:
        return DocumentStore().sources()

    def _document(self, source: str) -> list[DocumentChunk]:
        return DocumentStore().get_source_chunks(source)

    def _find_changes(self, folders: list[str]) -> FolderChanges:
        return find_changes(DocumentStore(), folders)

    def _chat(self, question: str, session_id: str) -> str:
        stream = chat_stream(
            question,
            store=DocumentStore(),
            embedder=EmbeddingClient(),
            session_id=session_id,
            on_step=self.progress.emit,
            is_cancelled=lambda: self.cancel_requested,
        )
        for _ in stream:
            pass
        return stream.full_answer

    def _chat_general(self, question: str, session_id: str) -> str:
        self.progress.emit("answer")
        return general_chat(question, session_id, lambda: self.cancel_requested)

    # -- Ollama -----------------------------------------------------------------------------

    def _health_check(self) -> tuple[list[str], str | None, bool]:
        missing, error = check_ollama_health()
        outdated = DocumentStore().needs_rebuild(EmbeddingClient().signature)
        return missing, error, outdated

    def _models(self) -> list[str]:
        return list_models()

    def _pull_models(self, models: list[str]) -> list[str]:
        client = ollama.Client(host=get_settings().ollama_url)
        for model in models:
            try:
                for step in client.pull(model, stream=True):
                    if step.total:
                        percent = int(100 * (step.completed or 0) / step.total)
                        self.progress.emit(t("health.pulling", model=model, percent=percent))
            except Exception as exc:
                raise RuntimeError(t("health.pull_failed", model=model, error=exc)) from exc
        return models


class AudioTranscriber(QThread):
    """Convert a recording to text off the UI thread."""

    succeeded = Signal(str)
    failed = Signal(str)

    def __init__(self, samples: Any) -> None:
        super().__init__()
        self._samples = samples

    def run(self) -> None:
        """Transcribe the recording."""
        try:
            from kessel.audio import transcribe_audio

            self.succeeded.emit(transcribe_audio(self._samples))
        except Exception as exc:
            self.failed.emit(str(exc))
