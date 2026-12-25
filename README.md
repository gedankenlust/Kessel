<div align="center">
  <img src="assets/app_icons/macos-default.png" width="128" alt="Kessel logo">
  <h1>Kessel</h1>
  <p>
    <b>A local knowledge pot. Throw in notes, files, folders and web pages, then search them by
    meaning or ask questions and get answers with sources.</b>
  </p>
  <p>Everything runs on your own computer with <a href="https://ollama.com">Ollama</a>.</p>
  <p>
    <a href="https://github.com/gedankenlust/Kessel/actions/workflows/ci.yml"><img src="https://github.com/gedankenlust/Kessel/actions/workflows/ci.yml/badge.svg" alt="CI status"></a>
    <a href="CHANGELOG.md"><img src="https://img.shields.io/badge/version-0.5.0-C43306.svg" alt="Version 0.5.0"></a>
    <a href="pyproject.toml"><img src="https://img.shields.io/badge/python-3.11%E2%80%933.13-C43306.svg" alt="Python 3.11 to 3.13"></a>
    <a href="LICENSE"><img src="https://img.shields.io/badge/license-MIT-C43306.svg" alt="MIT license"></a>
  </p>
  <img src="assets/readme-main.png" alt="Kessel answers questions from stored notes and lists its sources" width="860">
</div>

## What it does

- **Answers with sources.** Kessel answers from your content only. A second pass checks every
  answer against the cited sections. If your sources do not contain the answer, Kessel says so and
  offers general knowledge as a separate, clearly marked step. A click on a source opens the
  document at the very section.
- **Finds by meaning.** Searching for "error on the heating unit" finds the heat pump manual that
  only mentions a fault code. Exact words count as well.
- **Sorts itself.** New content joins a matching topic or starts a new one. The map shows which
  topics are related. You can rename topics and move documents at any time.
- **Stays up to date.** Watched folders are kept in step while the app is open.
- **Reads what you have.** Text, Markdown, source code, PDF, Word, CSV, HTML, images and public web
  pages, one by one or as whole folders. Scanned PDFs work too.
- **Keeps your chats.** Several conversations side by side, each exportable as Markdown.
- **Works in a window or a terminal.** The desktop app and the command line share one library.
- **English and German**, light and dark, with optional voice input.

<table>
  <tr>
    <td><img src="assets/readme-map.png" alt="Topic map with related topics close together"></td>
    <td><img src="assets/readme-search.png" alt="Search results with topic and relevance"></td>
  </tr>
</table>

## Install

You need [Ollama](https://ollama.com/download) and [uv](https://docs.astral.sh/uv/). Kessel is
developed on macOS. The automated tests also run on Linux, but the desktop app is not tested by
hand there.

```bash
ollama pull embeddinggemma
ollama pull qwen3.5:4b
uv tool install git+https://github.com/gedankenlust/Kessel
```

Then start the app:

```bash
kessel desktop
```

If a model is missing, Kessel offers to download it. Any other Ollama model works too; pick it in
**Settings**.

### Upgrading from 0.1

Your library stays in place, but the search index has to be rebuilt once. The app does this on its
first start; on the command line, run `kessel reindex`. A model saved in `~/.kessel/config.toml`
stays selected, so switch to `embeddinggemma` in **Settings** for noticeably better search results.

## Command line

```bash
kessel add "The spare key is with Anna."       # store a note
kessel ingest ./notes                          # import a file, folder or web address
kessel search "who has the key?"               # search by meaning and keywords
kessel search "dough" --bucket baking-recipes  # search within a topic
kessel chat "How long does the dough rest?"    # ask your sources
kessel buckets                                 # list topics
kessel refine-buckets                          # let the chat model improve topic names
kessel backup kessel.zip                       # save the library and all chats
kessel restore kessel.zip                      # replace everything with a backup
kessel status                                  # show models, counts and index state
```

`kessel --help` lists all commands.

## Configuration

Change settings in the app or in `~/.kessel/config.toml`. Environment variables take precedence.

| `config.toml` | Environment variable | Default |
|---|---|---|
| `data_dir` | `KESSEL_DATA_DIR` | `~/.kessel/data` |
| `[ollama] ollama_url` | `KESSEL_OLLAMA_URL` | `http://localhost:11434` |
| `[ollama] embedding_model` | `KESSEL_EMBEDDING_MODEL` | `embeddinggemma` |
| `[ollama] chat_model` | `KESSEL_CHAT_MODEL` | `qwen3.5:4b` |
| `[ollama] vision_model` | `KESSEL_VISION_MODEL` | `qwen3.5:4b` |
| `[chunking] chunk_size` | `KESSEL_CHUNK_SIZE` | `800` characters per section |
| `[chunking] chunk_overlap` | `KESSEL_CHUNK_OVERLAP` | `100` characters |
| `[search] top_k` | `KESSEL_SEARCH_TOP_K` | `10` results |
| `[ui] language` | `KESSEL_LANGUAGE` | system language (`en` or `de`) |
| `[library] watched_folders` | `KESSEL_WATCHED_FOLDERS` | none, for example `["~/Documents/Notes"]` |

### Which chat model?

Larger models answer more thoroughly but take longer. Compare the ones you have installed on
invented documents; "Invented" should be 0:

```bash
uv run python scripts/evaluate_models.py qwen3.5:4b gemma4:e4b
```

The command needs a copy of this repository, see [Contributing](#contributing).

### More

Set `KESSEL_REDUCED_MOTION=1` to turn off animations. After a change of the embedding model,
Kessel rebuilds its index.

## Privacy and security

Your content, the index and the chat history stay in `~/.kessel/data`, readable only by your user
account. Kessel has no accounts and no telemetry. It uses the network in these cases:

- **Ollama:** text goes to the configured address, by default your own computer. Settings shows a
  warning if you enter a remote address.
- **Web imports:** Kessel loads the page you enter. Private and local addresses are blocked, also
  after redirects, and the address really connected to is checked once more.
- **Downloads:** missing Ollama models after you agree, and once the speech recognition model from
  Hugging Face when you first use voice input.

Answers come from a language model and can still be wrong. Click a source below an answer to read
the original section.

## Limits

- Scanned pages are read by the text recognition built into macOS, usually in under a second each.
  On Linux the vision model reads them, which takes much longer. Single characters can be wrong,
  especially in very small print.
- Images are read by the vision model.
- Watched folders are only followed while the app is open. Anything else you import is a copy:
  read it again from the library after a change.
- A backup contains the stored texts, topics and chats, but not your original files, and it is not
  encrypted.
- The macOS app is not notarized by Apple.

## Build the macOS app

```bash
uv sync --group build
uv run python scripts/build_macos_app.py
```

This creates `dist/Kessel.app` and a zip archive. macOS blocks the first start of an app that is not
notarized. After trying to open it once, allow it under **System Settings → Privacy & Security →
Open Anyway**.

## Contributing

Bug reports and pull requests are welcome.

```bash
git clone https://github.com/gedankenlust/Kessel.git
cd Kessel
uv sync
git config core.hooksPath .githooks
uv run pytest
uv run ruff check . && uv run ruff format --check . && uv run mypy src
```

The hooks in `.githooks` stop commits that contain personal data such as home folders, email
addresses or access keys. Tests never contact Ollama and never touch your own library. Interface
changes follow the [design system](design-system/DESIGN.md) (in German).

| Module | Purpose |
|---|---|
| `ingest.py`, `web.py`, `vision.py`, `audio.py` | Read files, web pages, images and speech |
| `indexing.py`, `embeddings.py`, `buckets.py` | Embed sections and sort them into topics |
| `store.py`, `search_index.py`, `search.py` | Vector store, keyword index and combined search |
| `sync.py`, `backup.py`, `chat_history.py` | Watched folders, backups and chats |
| `rag.py`, `direct_lookup.py`, `evidence.py`, `llm.py` | Verified answers with sources |
| `desktop.py`, `pages/`, `dialogs.py`, `settings_dialog.py`, `omnibox.py` | Window, pages and dialogs |
| `worker.py`, `voice.py`, `widgets.py`, `topic_map.py`, `reader.py`, `theme.py` | Background work and building blocks of the app |
| `cli.py` | Command line |

## Ideas for later

- Searching through past chats
- A signed and notarized macOS app

## License

[MIT](LICENSE). The bundled fonts Geist and Geist Mono are licensed under the SIL Open Font License,
the icons from [Lucide](https://lucide.dev) under the ISC license.
