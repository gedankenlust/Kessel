# Kessel — CLAUDE.md

## Designsystem (verbindlich)
Dieses Projekt hat ein verbindliches Designsystem (v2, „Editorial-Brutalismus":
Burgund `#A62639`, Tinte/Papier, scharfe Ecken, Haarlinien statt Schatten, Archivo).
Lies vor jeder UI-Arbeit `design-system/DESIGN.md` und verwende ausschließlich die
Tokens aus `design-system/tokens.json` (implementiert in `src/kessel/theme.py`).
Keine hartcodierten Farben, Abstände oder Fonts außerhalb dieser Tokens.
Das alte StyleSeed-System (`STYLESEED.md`, `design-system/kessel/`) ist ersetzt und
darf nicht wiederhergestellt werden.

## Checks
- Tests: `.venv/bin/python -m pytest tests/ -q`
