# Kessel

> Ein lokaler Wissens-Topf mit RAG. Wirf Texte, Dateien, Ordner oder Webseiten hinein – Kessel merkt sich alles, sortiert es automatisch in Themen-Eimer und lässt dich später semantisch suchen oder darüber chatten. Alles läuft lokal auf deinem Rechner.
>
> Der Quellcode ist auf Englisch, die App-Oberfläche lässt sich über `KESSEL_LANGUAGE` zwischen Englisch und Deutsch umschalten.

> Hinweis: Die Desktop-Oberfläche befindet sich in aktiver Entwicklung und wird laufend verbessert.

## Features

- **Desktop-App** – Moderne PySide6-Oberfläche mit Tabs für Hinzufügen, Suche, Buckets und Chat.
- **CLI** – Alle Funktionen auch über das Terminal nutzbar.
- **Semantische Suche** – Finde Inhalte nach Bedeutung, nicht nur nach Stichworten.
- **Auto-Buckets** – Der Kessel sortiert Texte selbstständig in thematische Eimer.
- **RAG-Chat** – Stelle Fragen an deinen gespeicherten Wissensbestand, mit Quellenangaben.
- **Chat-Verlauf** – Gespräche werden gespeichert und sind nach Neustart wieder da.
- **Dark Mode** – Umschaltbar zwischen hellem und dunklem Erscheinungsbild.
- **Mehrsprachig** – Oberfläche auf Englisch oder Deutsch.
- **Viele Formate** – TXT, Markdown, Code-Dateien, PDF, DOCX, CSV, URLs.
- **Einstellungen** – Sprache, Modelle, Chunk-Größe und Ollama-URL direkt in der App anpassbar.
- **Daten löschen** – Alle gespeicherten Einträge und den Chat-Verlauf über die Settings zurücksetzen.
- **Web-Import** – Webseiten direkt in den Kessel werfen.
- **Drag & Drop** – Dateien und Ordner in die Desktop-App ziehen.
- **Lokal & privat** – Läuft über [Ollama](https://ollama.com) auf deinem Rechner. Deine Daten verlassen niemals dein Gerät.

## Voraussetzungen

- Python 3.11+
- [Ollama](https://ollama.com/download) installiert und gestartet
- Empfohlene Modelle:
  ```bash
  ollama pull nomic-embed-text
  ollama pull llama3.2
  ```

## Installation

```bash
# Repository klonen
git clone https://github.com/gedankenlust/Kessel.git
cd Kessel

# Umgebung erstellen und Dependencies installieren
uv sync --all-extras

# CLI verfügbar machen (optional)
source .venv/bin/activate
```

## Schnellstart

### Desktop-App

```bash
kessel desktop
```

### CLI

```bash
# Text hinzufügen
kessel add "RAG steht für Retrieval-Augmented Generation."

# Datei oder Ordner importieren
kessel ingest dokument.pdf
kessel ingest ./meine-notizen/

# Webseite importieren
kessel ingest https://example.com/artikel

# Semantisch suchen
kessel search "Was bedeutet RAG?"

# Suche auf einen Bucket eingrenzen
kessel search "Haustiere" --bucket katzen

# Automatisch erkannte Buckets anzeigen
kessel buckets

# Chat über den Inhalt
kessel chat "Erkläre RAG einfach."

# Status anzeigen
kessel status
```

## Konfiguration

Kessel liest Einstellungen aus Umgebungsvariablen oder einer `.env`-Datei im Projektordner.

| Variable | Beschreibung | Standard |
|---|---|---|
| `KESSEL_DATA_DIR` | Speicherort für Datenbanken | `~/.kessel/data` |
| `KESSEL_OLLAMA_URL` | Ollama-URL | `http://localhost:11434` |
| `KESSEL_EMBEDDING_MODEL` | Embedding-Modell | `nomic-embed-text` |
| `KESSEL_CHAT_MODEL` | Chat-Modell | `llama3.1` |
| `KESSEL_CHUNK_SIZE` | Chunk-Größe | `512` |
| `KESSEL_LANGUAGE` | Oberflächensprache (`en` oder `de`) | `en` |

**Was ist ein Chunk?** Lange Texte werden in kleine Abschnitte (Chunks) geschnitten, bevor sie an das Embedding-Modell geschickt werden. Die Chunk-Größe legt fest, wie viele Zeichen ein solcher Abschnitt maximal enthält. Ein kleinerer Wert macht die Suche präziser, ein größerer Wert behält mehr Zusammenhang pro Abschnitt.

Beispiel `.env`:

```bash
KESSEL_EMBEDDING_MODEL=nomic-embed-text
KESSEL_CHAT_MODEL=llama3.2
KESSEL_LANGUAGE=de
```

In der Desktop-App kannst du die Einstellungen auch direkt über den Reiter **Einstellungen** anpassen.

## Wo werden Daten gespeichert?

Kessel speichert alles lokal auf deinem Rechner – es werden keine Daten ins Netzwerk geschickt.

| Speicherort | Inhalt |
|---|---|
| `~/.kessel/data/chroma/` | Vektordatenbank mit allen Text-Chunks und Embeddings (ChromaDB) |
| `~/.kessel/data/blobs/` | Originalinhalte (z. B. heruntergeladene Webseiten, extrahierte Texte) |
| `~/.kessel/data/chat_history.db` | SQLite-Datenbank mit dem Chat-Verlauf |

Den Pfad kannst du über `KESSEL_DATA_DIR` ändern. In der Desktop-App findest du in den **Einstellungen** einen Button, um den aktuellen Datenordner direkt im Finder/Explorer zu öffnen.

## Entwicklung

```bash
# Tests
uv run pytest -v

# Linting
uv run ruff check src tests
uv run ruff format src tests
uv run mypy src
```

## Architektur

```
src/kessel/
├── cli.py        # Terminal-Befehle
├── desktop.py    # PySide6-Oberfläche
├── config.py     # Einstellungen
├── ingest.py     # Text-Extraktion & Chunking
├── embeddings.py # Ollama-Embeddings
├── store.py      # ChromaDB-Speicher
├── search.py     # Semantische Suche
├── rag.py        # RAG-Chat
├── buckets.py    # Auto-Kategorisierung
└── models.py     # Datenmodelle
```

## Lizenz

MIT – siehe [LICENSE](LICENSE).
