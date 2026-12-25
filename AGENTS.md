# Kessel — AGENTS.md

## Designsystem (verbindlich)
Dieses Projekt hat ein verbindliches Designsystem (v2.1, „Editorial Warm": Terracotta
`#C05A2E`, warmes Creme/Tinte, runde Ecken 8–12 px, Haarlinien statt Schatten, Fraunces für
Titel, Archivo für alles Funktionale).
Lies vor jeder UI-Arbeit `design-system/DESIGN.md` und verwende ausschließlich die
Tokens aus `design-system/tokens.json` (implementiert in `src/kessel/theme.py`).
Keine hartcodierten Farben, Abstände oder Fonts außerhalb dieser Tokens.
Das alte StyleSeed-System (`STYLESEED.md`, `design-system/kessel/`) ist ersetzt und
darf nicht wiederhergestellt werden.

## Projekt
PySide6-Desktop-App (Qt Widgets, QSS) und CLI, lokale RAG-Wissensapp. Light + Dark folgen
dem macOS-System. Fonts werden aus `assets/fonts/` gebündelt (Archivo, Fraunces, OFL).
Inhalte kommen nur über `indexing.Indexer` in den Speicher. Ändert sich, wie Texte eingebettet
werden, muss `_EMBEDDING_FORMAT` in `embeddings.py` steigen, damit der Index neu aufgebaut wird.

## Aufbau der App
- `desktop.py` ist nur das Fenster: Navigation, Importe, beobachtete Ordner, Ollama.
  Jede Seite liegt in `src/kessel/pages/` und spricht mit dem Fenster über `pages.base.Host`.
- Langsames läuft in `worker.Worker`, nie im UI-Thread. Lange Listen nutzen `pages.base.CardList`.
- Vor einem Modellwechsel oder Änderungen an `rag.py`/`llm.py`:
  `uv run python scripts/evaluate_models.py <modell>`; „Invented" muss 0 bleiben.

## Checks
- Tests: `.venv/bin/python -m pytest tests/ -q`
- Lint/Format/Types: `uv run ruff check . && uv run ruff format --check . && uv run mypy src`
- Datenschutz: `python3 scripts/check_privacy.py`. Das Repo ist öffentlich: keine Namen,
  Mailadressen, Rechnernamen, eigenen Pfade oder Inhalte aus einer echten Bibliothek.
  Einmal pro Kopie `git config core.hooksPath .githooks`, dann prüft jeder Commit das selbst.
- Alle UI-Texte stehen in `src/kessel/i18n.py`, immer auf Englisch und Deutsch.
- Code, Kommentare und README sind englisch.
