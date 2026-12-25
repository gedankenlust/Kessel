# Changelog

## 0.5.0

A large update of the desktop app. Nothing needs to be imported again after upgrading from 0.4.0.

### Added

- Answers can be stopped. The question returns to the input, and the chat shows whether Kessel is
  searching, writing or checking.
- Several chats side by side, with copying of single answers and export as Markdown.
- Documents open inside Kessel, at the section that was found, with search in the text.
- Topics can be renamed and merged, and documents moved between them. Kessel never changes a name
  you chose.
- Watched folders: new, changed and deleted files are followed while the app is open.
- Backup and restore of the whole library, in the settings and on the command line.
- Sorting in the library, by name, date or topic.
- `scripts/evaluate_models.py` compares chat models on invented documents.

### Changed

- A new look, light and dark: graphite with one glowing orange, set in Geist. On the map, topics
  glow more the more they hold.
- The library opens at once even with thousands of documents.
- Models that always think before they answer have room to do so. Before, some of their steps were
  cut off, and changing context sizes made Ollama load large models again and again.
- Settings are grouped, explain what each model does and no longer wait for Ollama.
- Topic names are easier to read.

### Fixed

- Web imports check the address they really connect to, not only the one looked up before.
- Settings are saved in one step, so a crash cannot damage the file. Values from environment
  variables are no longer written into it.
- Clicking a card with the right mouse button, or letting go outside of it, opened it.
- Screen readers can switch pages in the sidebar.

## 0.4.0

Long imports can now be stopped. Nothing needs to be imported again after upgrading from 0.3.1.

### Added

- Running imports can be cancelled in the desktop app. Documents that are already stored are kept.

### Fixed

- If several imports ran at once, the app looked idle as soon as the first one had finished.
- Long file names could hide how many files of an import were done.

## 0.3.1

This release corrects how Kessel reads tables and finds answers.

The desktop app rebuilds the search index once on its first start, on the command line
`kessel reindex` does. Import CSV files, Word documents with tables, web pages and files with broken
umlauts again to benefit from the corrections below.

### Added

- Follow-up questions such as "And what does it cost?" are completed with what they refer to
  before Kessel searches.
- File names and the words in web addresses count in search, so similar documents such as two
  rental contracts are told apart.

### Fixed

- Empty table cells shifted the values behind them, which could produce wrong answers. Rows of CSV
  files, Word documents and web pages now keep the column name with every value.
- Umlauts and other special characters in files from older Windows programs and Excel were lost.
- Questions for a list only used the best matching document. They now cover all matching ones.
- "What is written about ..." gave up if the exact word was missing. Kessel now also searches by
  meaning, and shows the sections that mention the topic most often first.
- Bold words and links on web pages tore sentences apart.
- An import that was interrupted at the wrong moment left sections that keyword search never found.

## 0.3.0

Kessel now reads scanned PDFs. Import PDFs that contain scanned pages again: earlier versions left
those pages out or rejected the file.

### Added

- Scanned PDFs are read with text recognition, on your own computer. macOS uses its built-in
  recognition, Linux the vision model. In PDFs that mix both, only the scanned pages are recognized.
- Page progress while a scanned PDF is being read.

## 0.2.0

This release replaces most of the code behind the app. Existing libraries are kept: the desktop
app rebuilds the search index once on its first start, on the command line `kessel reindex` does.

### Added

- Topic map: related topics sit close together, and clicking one opens its content.
- Click a topic to browse everything stored under it, without entering a search.
- Choose installed models from a list in Settings, including the model for images.
- `kessel reindex`, `kessel --version` and progress output for long imports.
- Tables in Word documents, HTML files, and CSV files with `;`, tab or `|` as separator.
- Download progress when Kessel fetches missing Ollama models.

### Changed

- New default models: `embeddinggemma` for search, `qwen3.5:4b` for chat and images.
  In a small German/English test with 22 questions, `embeddinggemma` ranked the right text first
  every time, the previous default `nomic-embed-text` in 4 cases.
- Search combines meaning and keywords, and hides unrelated content.
- Every document belongs to one topic instead of being scattered across many.
- Importing a changed file replaces its old sections.
- PDFs are read with pypdfium2 instead of PyMuPDF, whose AGPL license did not fit Kessel's MIT license.
- `.env` files are no longer read. Use `~/.kessel/config.toml` or `KESSEL_*` variables.

### Fixed

- Models and chunk size saved in Settings were ignored after a restart.
- Environment variables did not override `config.toml`.
- Longer documents ended in dozens of overlapping fragments that crowded out real results.
- The chat stopped seeing recent messages once a conversation had more than ten.
- Quotation marks in a search caused an error, and questions never matched any keywords.
- Umlauts disappeared from topic names.
- Refining topics failed with most embedding models.
- A note or link was lost if saving it failed.
- Re-importing a file that no longer exists deleted the stored version.
- An import right after the start could fail because several tasks opened the database at once.
- Reading while the search index was being replaced could break the rebuild.
- Web imports requested a redirect target before checking whether it was a private address.
- The command line printed internal markers below chat answers.
- The app could crash when a background task finished.

## 0.1.0

First public version.
