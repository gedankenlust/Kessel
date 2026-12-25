"""Kessel command line interface."""

from __future__ import annotations

import re
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Annotated

import typer
from rich.console import Console
from rich.markup import escape
from rich.panel import Panel
from rich.progress import Progress
from rich.table import Table

from kessel import __version__
from kessel.backup import create_backup, restore_backup
from kessel.buckets import refine_all_bucket_names
from kessel.chat_history import clear_all
from kessel.config import get_settings
from kessel.embeddings import EmbeddingClient, EmbeddingError
from kessel.evidence import display_source_name
from kessel.i18n import t, tn
from kessel.indexing import Indexer, IndexOutdatedError, rebuild_index
from kessel.ingest import ingest_file, ingest_text, ingest_url, is_supported, iter_files
from kessel.models import DocumentChunk
from kessel.rag import ChatError, chat_stream
from kessel.search import search
from kessel.store import DocumentStore
from kessel.web import is_url

app = typer.Typer(help="Kessel: a local knowledge pot with RAG.", no_args_is_help=True)
console = Console()

Force = Annotated[bool, typer.Option("--force", "-f", help="Do not ask for confirmation.")]


def _print_version(value: bool) -> None:
    if value:
        console.print(f"Kessel {__version__}")
        raise typer.Exit


@app.callback()
def main(
    version: Annotated[
        bool,
        typer.Option("--version", callback=_print_version, is_eager=True, help="Show version."),
    ] = False,
) -> None:
    """Load the settings before any command runs."""
    get_settings()


def _fail(message: object) -> typer.Exit:
    console.print(f"[red]{escape(str(message))}[/red]")
    return typer.Exit(1)


@contextmanager
def _report_errors() -> Iterator[None]:
    """Show expected problems as one line instead of a traceback."""
    try:
        yield
    except (
        EmbeddingError,
        IndexOutdatedError,
        ChatError,
        ValueError,
        RuntimeError,
        OSError,
    ) as exc:
        raise _fail(exc) from exc


def _report_saved(count: int) -> None:
    message = tn("toast.saved", count) if count else t("toast.unchanged")
    console.print(f"[green]{message}[/green]")


def _index(chunks: list[DocumentChunk]) -> None:
    if not chunks:
        raise _fail(t("cli.nothing_to_save"))
    _report_saved(Indexer(DocumentStore(), EmbeddingClient()).add(chunks))


def _page_label(file: Path, page: int, total: int) -> str:
    return escape(t("file.reading_page", name=file.name, page=page, total=total))


@app.command()
def add(text: Annotated[str, typer.Argument(help="Text to store.")]) -> None:
    """Throw a text into the pot."""
    with _report_errors():
        _index(ingest_text(text))


@app.command()
def ingest(
    target: Annotated[str, typer.Argument(help="File, folder or URL to import.")],
) -> None:
    """Import a file, a folder or a web page. Importing again updates the stored version."""
    with _report_errors():
        if is_url(target):
            _index(ingest_url(target))
            return

        path = Path(target).expanduser()
        if not path.exists():
            raise _fail(t("cli.path_not_found", path=path))
        if path.is_file():
            with console.status(escape(path.name)) as status:
                chunks = ingest_file(
                    path, lambda page, total: status.update(_page_label(path, page, total))
                )
            _index(chunks)
            return

        files = [file for file in iter_files(path) if is_supported(file)]
        if not files:
            raise _fail(t("cli.no_supported_files"))
        indexer = Indexer(DocumentStore(), EmbeddingClient())
        saved = 0
        with Progress(console=console, transient=True) as progress:
            task = progress.add_task("", total=len(files))
            for file in files:
                progress.update(task, description=escape(file.name))

                def show_page(page: int, total: int, file: Path = file) -> None:
                    progress.update(task, description=_page_label(file, page, total))

                try:
                    chunks = ingest_file(file, show_page)
                except Exception as exc:
                    message = t("toast.import_error", name=file.name, error=exc)
                    progress.console.print(f"[yellow]{escape(message)}[/yellow]")
                else:
                    saved += indexer.add(chunks)
                progress.advance(task)
        _report_saved(saved)


@app.command(name="search")
def search_cmd(
    query: Annotated[str, typer.Argument(help="What to look for.")],
    top_k: Annotated[int, typer.Option("--top-k", "-k", min=1, help="Number of results.")] = 5,
    bucket: Annotated[str | None, typer.Option("--bucket", "-b", help="Limit to a topic.")] = None,
) -> None:
    """Search by meaning and keywords."""
    with _report_errors():
        results = search(query, top_k=top_k, filter_bucket=bucket)
    if not results:
        console.print(f"[yellow]{t('search.no_results')}[/yellow]")
        return

    table = Table(title=escape(t("cli.results_for", query=query)))
    table.add_column(t("sources.source"), style="cyan")
    table.add_column(t("cli.topic"), style="blue")
    table.add_column(t("cli.score"), style="magenta", justify="right")
    table.add_column(t("cli.content"))
    for result in results:
        content = result.chunk.content.replace("\n", " ")
        table.add_row(
            escape(display_source_name(result.chunk.source)),
            escape(result.chunk.bucket or "-"),
            f"{result.score:.0%}",
            escape(content if len(content) <= 200 else f"{content[:200]}…"),
        )
    console.print(table)


@app.command(name="chat")
def chat_cmd(
    question: Annotated[str, typer.Argument(help="Question for your sources.")],
    top_k: Annotated[int, typer.Option("--top-k", "-k", min=1, help="Sections to consult.")] = 10,
) -> None:
    """Ask a question; the answer comes from your sources only."""
    with _report_errors():
        stream = chat_stream(question, top_k=top_k)
        answer = "".join(stream)
    answer = re.sub(r"\[K(\d+)\]", r"[\1]", answer)
    sources = ", ".join(
        f"[{number}] {display_source_name(ref.source)}"
        for number, ref in enumerate(stream.evidence, start=1)
    )
    console.print(
        Panel(
            escape(answer),
            title="Kessel",
            subtitle=escape(f"{t('cli.sources')}: {sources}") if stream.evidence else None,
            border_style="green",
        )
    )


@app.command()
def buckets() -> None:
    """List the automatically detected topics."""
    counts = DocumentStore().bucket_counts()
    if not counts:
        console.print(f"[yellow]{t('cli.no_topics')}[/yellow]")
        return
    table = Table()
    table.add_column(t("cli.topic"), style="blue")
    table.add_column(t("cli.sections"), style="magenta", justify="right")
    for name, count in counts.items():
        table.add_row(escape(name), str(count))
    console.print(table)


@app.command(name="refine-buckets")
def refine_buckets() -> None:
    """Let the chat model find better topic names."""
    with console.status(t("topics.refining")):
        renamed = refine_all_bucket_names()
    if not renamed:
        console.print(f"[yellow]{t('cli.nothing_renamed')}[/yellow]")
        return
    table = Table()
    table.add_column(t("cli.old_name"), style="cyan")
    table.add_column(t("cli.new_name"), style="green")
    for old, new in renamed.items():
        table.add_row(escape(old), escape(new))
    console.print(table)


@app.command()
def reindex() -> None:
    """Rebuild the index, for example after changing the embedding model."""
    with _report_errors(), Progress(console=console, transient=True) as progress:
        task = progress.add_task(t("index.rebuilding"), total=None)
        count = rebuild_index(
            DocumentStore(),
            EmbeddingClient(),
            progress=lambda done, total: progress.update(task, completed=done, total=total),
        )
    console.print(f"[green]{t('index.rebuilt', count=count)}[/green]")


@app.command()
def backup(
    path: Annotated[Path, typer.Argument(help="File to write, for example kessel.zip.")],
) -> None:
    """Save the whole library and all chats to one file."""
    with _report_errors():
        count = create_backup(DocumentStore(), path.expanduser())
    console.print(f"[green]{t('toast.backup_saved', count=count)}[/green]")


@app.command()
def restore(
    path: Annotated[Path, typer.Argument(help="Backup to read.")], force: Force = False
) -> None:
    """Replace the library and all chats with a backup."""
    if not force:
        typer.confirm(t("settings.restore_confirm"), abort=True)
    with _report_errors():
        count = restore_backup(DocumentStore(), path.expanduser())
    console.print(f"[green]{t('toast.backup_restored', count=count)}[/green]")


@app.command()
def status() -> None:
    """Show settings and the state of the library."""
    settings = get_settings()
    store = DocumentStore()
    embedder = EmbeddingClient()

    def yes_no(value: bool) -> str:
        return t("cli.yes") if value else t("cli.no")

    table = Table()
    table.add_column(t("cli.setting"), style="cyan")
    table.add_column(t("cli.value"))
    table.add_row(t("settings.data_folder"), escape(str(settings.data_dir)))
    table.add_row(t("settings.embedding_model"), escape(settings.embedding_model))
    table.add_row(t("settings.chat_model"), escape(settings.chat_model))
    table.add_row(t("settings.vision_model"), escape(settings.vision_model))
    table.add_row(t("cli.sources"), str(len(store.source_counts())))
    table.add_row(t("cli.sections"), str(store.count()))
    table.add_row(t("header.topics"), str(len(store.bucket_counts())))
    table.add_row(t("cli.index_current"), yes_no(not store.needs_rebuild(embedder.signature)))
    table.add_row(t("cli.ollama_reachable"), yes_no(embedder.health_check()))
    console.print(table)


@app.command()
def reset(force: Force = False) -> None:
    """Delete all stored content. Original files stay untouched."""
    if not force:
        typer.confirm(t("cli.reset_confirm"), abort=True)
    DocumentStore().reset()
    console.print(f"[green]{t('cli.reset_done')}[/green]")


@app.command(name="clear-history")
def clear_history_cmd(force: Force = False) -> None:
    """Delete the chat history."""
    if not force:
        typer.confirm(t("cli.history_confirm"), abort=True)
    clear_all()
    console.print(f"[green]{t('toast.history_cleared')}[/green]")


@app.command()
def desktop() -> None:
    """Start the desktop app."""
    from kessel.desktop import run_desktop

    run_desktop()


if __name__ == "__main__":
    app()
