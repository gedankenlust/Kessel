<div align="center">
  <img src="assets/app_icons/macos-default.png" width="128" alt="Kessel logo in Terracotta">
  <h1>Kessel</h1>

  <p>
    <b>A local knowledge pot with RAG. Throw in text, files, folders or web pages, and Kessel remembers everything, automatically sorts it into topic buckets and lets you search semantically or chat with it later.</b><br>
    <i>Everything runs completely locally on your machine via Ollama.</i>
  </p>

  <p>
    <a href="https://github.com/gedankenlust/Kessel/releases"><img src="https://img.shields.io/badge/version-0.1.0%20Beta-blue.svg" alt="Version"></a>
    <a href="https://www.python.org/"><img src="https://img.shields.io/badge/python-3.11%20%7C%203.12-blue.svg" alt="Python Version"></a>
    <a href="https://ollama.com/"><img src="https://img.shields.io/badge/AI-Ollama-black.svg" alt="Ollama"></a>
    <a href="LICENSE"><img src="https://img.shields.io/badge/license-MIT-green.svg" alt="License"></a>
  </p>
</div>

<br>

<div align="center">
  <img src="assets/readme-main.png" alt="Kessel Desktop App" width="800">
</div>

<br>

> Source code and documentation are in English; the app UI can be switched between English and German.

## Features

- **Desktop app** : Modern PySide6 UI with sections for Add, Search, Topics, Library, Chat and Settings.
- **CLI** : All features are also available from the terminal.
- **Semantic search** : Find content by meaning, not just keywords.
- **Auto-buckets** : Kessel sorts your content into thematic buckets automatically.
- **RAG chat** : Ask questions about your stored knowledge; answers include source citations.
- **Chat history** : Conversations are persisted and available after restart.
- **Dark mode** : Switch between light and dark themes.
- **Multilingual** : UI in English or German.
- **Many formats** : TXT, Markdown, code files, PDF, DOCX, CSV, URLs.
- **Settings** : Language, models, chunk size and Ollama URL adjustable directly in the app.
- **Clear data** : Reset all stored entries and chat history from Settings.
- **Web import** : Throw web pages directly into the pot.
- **Drag & drop** : Drag files and folders into the desktop app.
- **Local & private** : Runs via [Ollama](https://ollama.com) on your machine. Your data never leaves your device.

## Requirements

- Python 3.11+
- [Ollama](https://ollama.com/download) installed and running
- Recommended models:
  ```bash
  ollama pull nomic-embed-text
  ollama pull llama3.2
  ```

## Installation

```bash
# Clone the repository
git clone https://github.com/gedankenlust/Kessel.git
cd Kessel

# Create environment and install dependencies
uv sync --all-extras

# Optional: activate the virtual environment
source .venv/bin/activate
```

## Quick start

### Desktop app

```bash
kessel desktop
```

### CLI

```bash
# Add text
kessel add "RAG stands for Retrieval-Augmented Generation."

# Import a file or folder
kessel ingest document.pdf
kessel ingest ./my-notes/

# Import a web page
kessel ingest https://example.com/article

# Search semantically
kessel search "What does RAG mean?"

# Narrow search to a bucket
kessel search "pets" --bucket cats

# Show auto-detected buckets
kessel buckets

# Chat with your knowledge
kessel chat "Explain RAG simply."

# Show status
kessel status
```

## Configuration

Settings are stored centrally in `~/.kessel/config.toml`. You can edit the file by hand or change values in the app's **Settings** dialog. Environment variables (`KESSEL_*`) still work as an override.

| Variable | Description | Default |
|---|---|---|
| `KESSEL_DATA_DIR` | Storage location for databases | `~/.kessel/data` |
| `KESSEL_OLLAMA_URL` | Ollama URL | `http://localhost:11434` |
| `KESSEL_EMBEDDING_MODEL` | Embedding model | `nomic-embed-text` |
| `KESSEL_CHAT_MODEL` | Chat model | `llama3.2` |
| `KESSEL_CHUNK_SIZE` | Max characters per chunk | `512` |
| `KESSEL_CHUNK_OVERLAP` | Overlap between chunks | `50` |
| `KESSEL_SEARCH_TOP_K` | Number of search results | `10` |
| `KESSEL_LANGUAGE` | UI language (`en` or `de`) | `en` |

### What is a chunk?

Long texts are split into small sections (chunks) before they are sent to the embedding model. The chunk size sets the maximum number of characters such a section may contain. A smaller value makes search more precise; a larger value keeps more context per section.

Example `~/.kessel/config.toml`:

```toml
data_dir = "~/.kessel/data"

[ollama]
ollama_url = "http://localhost:11434"
embedding_model = "nomic-embed-text"
chat_model = "llama3.2"

[chunking]
chunk_size = 512
chunk_overlap = 50

[search]
top_k = 10

[ui]
language = "en"
```

## Where is data stored?

Kessel keeps everything on your local machine. No data is sent to the network.

| Location | Content |
|---|---|
| `~/.kessel/config.toml` | App settings |
| `~/.kessel/data/chroma/` | Vector database with all text chunks and embeddings (ChromaDB) |
| `~/.kessel/data/blobs/` | Original contents (e.g. downloaded web pages, extracted texts) |
| `~/.kessel/data/chat_history.db` | SQLite database with chat history |

The data directory has permissions `0700` so only your user can read it. In the desktop app, **Settings** contains a button to open the current data folder in Finder / Explorer.

## Security notes

- URL imports are restricted to public addresses; private IPs, localhost and redirect loops are blocked. The downloaded content is limited to 10 MB and must be text/HTML.
- Single files larger than 256 MB are rejected during ingestion.
- Chat output is HTML-escaped before rendering and remote images are stripped.

## Build a standalone macOS app

You can package the desktop UI as a real `.app` bundle that you can drag into **Applications**:

```bash
uv run python scripts/build_macos_app.py
```

The bundle is created at `dist/Kessel.app` (about 260 MB). You can start it directly from there:

```bash
open dist/Kessel.app
```

Or move it to **Applications**:

```bash
cp -R dist/Kessel.app /Applications/
```

Because the app is not signed with an Apple Developer ID, macOS shows a security warning on the first launch. Open it with **Right-click → Open** instead of a double-click.

## Development

```bash
# Run tests
uv run pytest -v

# Lint and format
uv run ruff check src tests
uv run ruff format src tests
uv run mypy src
```

## Architecture

```
src/kessel/
├── cli.py        # Terminal commands
├── desktop.py    # PySide6 UI
├── config.py     # Settings & paths
├── ingest.py     # Text extraction & chunking
├── embeddings.py # Ollama embeddings client
├── store.py      # ChromaDB storage
├── search.py     # Semantic search
├── rag.py        # RAG chat
├── buckets.py    # Auto-categorization
├── chat_history.py # Chat persistence
├── i18n.py       # Translations
└── models.py     # Data models
```

## License

MIT. See [LICENSE](LICENSE).
