"""Kessel-CLI."""

from __future__ import annotations

from pathlib import Path
from typing import Annotated

import typer
from rich.console import Console
from rich.panel import Panel
from rich.table import Table

from kessel.buckets import assign_buckets, list_buckets, refine_all_bucket_names
from kessel.chat_history import clear_history
from kessel.config import get_settings
from kessel.desktop import run_desktop
from kessel.embeddings import EmbeddingClient, EmbeddingError
from kessel.ingest import ingest_directory, ingest_file, ingest_text, ingest_url, is_url
from kessel.models import DocumentChunk
from kessel.rag import ChatError, chat
from kessel.search import search
from kessel.store import DocumentStore

app = typer.Typer(
    help="Kessel – lokaler Wissens-Topf mit RAG.",
    no_args_is_help=True,
)
console = Console()


def _index_chunks(chunks: list[DocumentChunk], path: Path | str | None = None) -> int:
    """Hilfsfunktion: Embeddings erzeugen, Buckets zuweisen und speichern."""
    store = DocumentStore()
    embedder = EmbeddingClient()

    try:
        embeddings = embedder.embed_batch([c.content for c in chunks])
    except EmbeddingError as exc:
        console.print(f"[red]{exc}[/red]")
        raise typer.Exit(1) from exc

    buckets = assign_buckets(chunks, embeddings, store=store, embedder=embedder)
    ids = store.add(chunks, embeddings, buckets=buckets)
    return len(ids)


@app.command()
def add(
    text: Annotated[str, typer.Argument(help="Text, der in den Kessel soll.")],
) -> None:
    """Wirft einen Text in den Kessel."""
    chunks = ingest_text(text)
    if not chunks:
        console.print("[yellow]Kein Inhalt zum Speichern.[/yellow]")
        raise typer.Exit(1)

    count = _index_chunks(chunks)
    console.print(f"[green]{count} Chunk(s) im Kessel gespeichert.[/green]")


@app.command()
def ingest(
    target: Annotated[str, typer.Argument(help="Datei, Ordner oder URL zum Importieren.")],
) -> None:
    """Importiert eine Datei, einen Ordner oder eine URL in den Kessel."""
    if is_url(target):
        chunks = ingest_url(target)
        count = _index_chunks(chunks, path=target)
        console.print(f"[green]{count} Chunk(s) aus URL indexiert.[/green]")
        return

    path = Path(target)
    if not path.exists():
        console.print(f"[red]Pfad nicht gefunden: {path}[/red]")
        raise typer.Exit(1)

    chunks = ingest_file(path) if path.is_file() else ingest_directory(path)

    if not chunks:
        console.print("[yellow]Keine unterstützten Dateien gefunden.[/yellow]")
        raise typer.Exit(1)

    count = _index_chunks(chunks, path=path)
    console.print(f"[green]{count} Chunk(s) aus {path} indexiert.[/green]")


@app.command(name="search")
def search_cmd(
    query: Annotated[str, typer.Argument(help="Suchanfrage.")],
    top_k: Annotated[int, typer.Option("--top-k", "-k", help="Anzahl Ergebnisse.")] = 5,
    bucket: Annotated[
        str | None, typer.Option("--bucket", "-b", help="Auf Bucket eingrenzen.")
    ] = None,
) -> None:
    """Durchsucht den Kessel semantisch."""
    try:
        results = search(query, top_k=top_k, filter_bucket=bucket)
    except EmbeddingError as exc:
        console.print(f"[red]{exc}[/red]")
        raise typer.Exit(1) from exc

    if not results:
        console.print("[yellow]Keine Treffer gefunden.[/yellow]")
        return

    table = Table(title=f"Ergebnisse für: {query}")
    table.add_column("Quelle", style="cyan", no_wrap=True)
    table.add_column("Bucket", style="blue")
    table.add_column("Score", style="magenta")
    table.add_column("Inhalt")

    for result in results:
        distance = result.distance
        # ChromaDB mit Cosinus-Distanz: 0 = identisch, 2 = maximal verschieden
        score = max(0.0, 1.0 - distance / 2.0)
        preview = result.chunk.content.replace("\n", " ")[:200]
        table.add_row(
            result.chunk.source,
            result.chunk.bucket or "-",
            f"{score:.2f}",
            f"{preview}..." if len(result.chunk.content) > 200 else preview,
        )

    console.print(table)


@app.command(name="chat")
def chat_cmd(
    question: Annotated[str, typer.Argument(help="Frage an den Kessel.")],
    top_k: Annotated[int, typer.Option("--top-k", "-k", help="Anzahl Kontext-Chunks.")] = 5,
) -> None:
    """Startet einen RAG-Chat über den Kessel-Inhalt."""
    try:
        answer = chat(question, top_k=top_k)
    except (EmbeddingError, ChatError) as exc:
        console.print(f"[red]{exc}[/red]")
        raise typer.Exit(1) from exc

    console.print(Panel(answer, title="Kessel", border_style="green"))


@app.command(name="buckets")
def buckets_cmd() -> None:
    """Zeigt alle automatisch erkannten Buckets an."""
    buckets = list_buckets()
    if not buckets:
        console.print("[yellow]Noch keine Buckets vorhanden.[/yellow]")
        return

    table = Table(title="Kessel-Buckets")
    table.add_column("Bucket", style="blue")
    table.add_column("Chunks", style="magenta", justify="right")

    for name, count in buckets.items():
        table.add_row(name, str(count))

    console.print(table)


@app.command()
def status() -> None:
    """Zeigt den aktuellen Status des Kessels an."""
    settings = get_settings()
    store = DocumentStore()
    embedder = EmbeddingClient()

    table = Table(title="Kessel-Status")
    table.add_column("Einstellung", style="cyan")
    table.add_column("Wert")

    table.add_row("Datenverzeichnis", str(settings.data_dir))
    table.add_row("Embedding-Modell", settings.embedding_model)
    table.add_row("Chat-Modell", settings.chat_model)
    table.add_row("Chunks gespeichert", str(store.count()))
    table.add_row("Buckets", str(len(list_buckets(store))))
    table.add_row("Ollama erreichbar", "ja" if embedder.health_check() else "nein")

    console.print(table)


@app.command()
def reset(
    force: Annotated[bool, typer.Option("--force", "-f", help="Löschung bestätigen.")] = False,
) -> None:
    """Löscht alle gespeicherten Daten."""
    if not force:
        console.print("[red]Dies löscht alle Daten. Nutze --force, um fortzufahren.[/red]")
        raise typer.Exit(1)

    store = DocumentStore()
    store.reset()
    console.print("[green]Kessel geleert.[/green]")


@app.command(name="refine-buckets")
def refine_buckets_cmd(
    force: Annotated[bool, typer.Option("--force", "-f", help="Bestätigen.")] = False,
) -> None:
    """Benennt alle Buckets mit Hilfe des Chat-Modells um."""
    if not force:
        console.print(
            "[yellow]Dies ruft das LLM für jeden Bucket auf und kann etwas dauern. "
            "Nutze --force, um fortzufahren.[/yellow]"
        )
        raise typer.Exit(1)

    mapping = refine_all_bucket_names()
    if not mapping:
        console.print("[yellow]Keine Buckets zum Umbenennen gefunden.[/yellow]")
        return

    table = Table(title="Buckets verfeinert")
    table.add_column("Alt", style="cyan")
    table.add_column("Neu", style="green")
    for old, new in mapping.items():
        table.add_row(old, new)
    console.print(table)


@app.command(name="clear-history")
def clear_history_cmd(
    force: Annotated[bool, typer.Option("--force", "-f", help="Löschung bestätigen.")] = False,
) -> None:
    """Löscht den gesamten Chat-Verlauf."""
    if not force:
        console.print("[red]Dies löscht den Chat-Verlauf. Nutze --force, um fortzufahren.[/red]")
        raise typer.Exit(1)

    clear_history()
    console.print("[green]Chat-Verlauf gelöscht.[/green]")


@app.command()
def desktop() -> None:
    """Startet die Desktop-Oberfläche."""
    run_desktop()


if __name__ == "__main__":
    app()
