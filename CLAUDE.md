# Kessel — CLAUDE.md

## Designsystem (verbindlich)
Dieses Projekt hat ein verbindliches Designsystem (v2.1, „Editorial Warm": Terracotta
`#C05A2E`, warmes Creme/Tinte, runde Ecken 8–12 px, Haarlinien statt Schatten, Fraunces für
Titel, Archivo für alles Funktionale).
Lies vor jeder UI-Arbeit `design-system/DESIGN.md` und verwende ausschließlich die
Tokens aus `design-system/tokens.json` (implementiert in `src/kessel/theme.py`).
Keine hartcodierten Farben, Abstände oder Fonts außerhalb dieser Tokens.
Das alte StyleSeed-System (`STYLESEED.md`, `design-system/kessel/`) ist ersetzt und
darf nicht wiederhergestellt werden.

## Checks
- Tests: `.venv/bin/python -m pytest tests/ -q`
- Lint/Format/Types: `uv run ruff check . && uv run ruff format --check . && uv run mypy src`
- Alle UI-Texte stehen in `src/kessel/i18n.py`, immer auf Englisch und Deutsch.
- Code, Kommentare und README sind englisch.
